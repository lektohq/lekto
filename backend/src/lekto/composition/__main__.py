"""`lekto [--env-file FILE] [--config FILE] [COMMAND]`, the command line of Lekto
(`[project.scripts]`; also `python -m lekto.composition`). What the commands do:
`docs/run/commands.md`; for developers `api`, `worker` (each until SIGTERM or SIGINT, only with a
`LEKTO_ROLE` that has it) and the evaluations (`evaluation/README.md`).

`COMMANDS` holds what each runs, `HELP` its line in the help, `_parser` its options, which follow
the command; without one it is `check`. `_run` runs the work of a command that ends by itself and
turns its outcome into the exit status, `_queue` makes a command that only queues jobs for the
worker.

The settings come from the `LEKTO_` environment variables, in the image from the container's
environment, and below them from the configuration file `LEKTO_CONFIG_FILE` or `--config FILE`
names (`config_file`). `--env-file FILE` takes the variables from a file of `KEY=value` lines
instead (`env_file`), for the development instance in the devcontainer. As root, `lekto` warns and
stops (in the image: `lekto-run lekto ...` runs it as `PUID:PGID`), unless `PUID=0` says root is
meant.

Exits with status 1 when the command fails: with the message on stderr when the configuration (or
the evaluation set) does not let it work, otherwise with the error in the log, as when the command
does not fit `LEKTO_ROLE`.

Why it is built so: `.knowledge/architecture/lekto-reasons-composition.md`.
"""

import argparse
import asyncio
import os
import sys
from collections.abc import Awaitable, Callable, Coroutine, Mapping, Sequence
from pathlib import Path

import structlog

from lekto.adapters.inbound.evaluation import EvaluationSetError, Run
from lekto.adapters.outbound.liquid import LiquidTemplateRenderer
from lekto.adapters.outbound.pyyaml.text import PyYamlText
from lekto.adapters.outbound.sql import SchemaState
from lekto.adapters.outbound.webpush.sender import new_private_key, private_key_of, public_bytes
from lekto.composition.api import run_api
from lekto.composition.calibrate import run_calibration
from lekto.composition.container import Services, build_container, build_services
from lekto.composition.database import check_schema, migrate_database
from lekto.composition.endpoints import external_endpoints, unguarded_search
from lekto.composition.env_file import apply_env_file
from lekto.composition.errors import ConfigurationError
from lekto.composition.evaluation import run_evaluation
from lekto.composition.logging_setup import configure_logging
from lekto.composition.presets_check import check_presets
from lekto.composition.reindex import run_reindex
from lekto.composition.search_evaluation import (
    DEFAULT_RATIOS,
    parse_ratios,
    run_search_evaluation,
)
from lekto.composition.settings import (
    API_ROLES,
    CONFIG_FILE_VARIABLE,
    ONE_API_ONLY,
    WORKER_ROLES,
    Settings,
    find_unknown_variables,
    load_settings,
    named,
    variable_of,
)
from lekto.composition.train import run_training
from lekto.composition.worker import run_worker
from lekto.core.domain.encoding import base64url
from lekto.core.domain.errors import LogoFetchDisabledError
from lekto.core.domain.pipeline import Node

log = structlog.get_logger("lekto.composition")

# Services and the roles that run them.
SERVICES = {"api": API_ROLES, "worker": WORKER_ROLES}

type Command = Callable[[Settings, argparse.Namespace], int]


def main(argv: Sequence[str] = ()) -> int:
    arguments = _parser().parse_args(argv)
    command: str = arguments.command or "check"

    if _as_root():
        print(ROOT_WARNING, file=sys.stderr)
        return 1
    if command == "vapid-key":
        # Before the settings: it needs no configuration.
        return _vapid_key()
    if command == "presets":
        return _presets(arguments)
    try:
        if arguments.env_file is not None:
            apply_env_file(arguments.env_file)
        if arguments.config is not None:
            os.environ[CONFIG_FILE_VARIABLE] = str(arguments.config)
        settings = load_settings()
    except ConfigurationError as error:
        print(error, file=sys.stderr)
        return 1

    configure_logging(settings)
    for variable in find_unknown_variables():
        log.warning("unknown configuration variable", variable=variable)
    for warning in settings.config_warnings:
        log.warning(warning, config_file=str(settings.config_file))
    log.info(
        "configuration valid",
        config_file=None if settings.config_file is None else str(settings.config_file),
        sources={
            source: sorted(name for name, of in settings.sources.items() if of == source)
            for source in ("environment", "file")
        },
        **settings.describe(),
    )
    for name in settings.ignored:
        variable = variable_of(name)
        selector = ONE_API_ONLY[name][0]
        chosen = named(selector, getattr(settings, selector))
        log.warning(f"{named(name)} does not apply to {chosen} and is ignored", variable=variable)
    for variable, host in external_endpoints(settings).items():
        log.warning(
            f"document content is sent to {host}, outside the local network",
            variable=variable,
            host=host,
        )
    if (key := unguarded_search(settings)) is not None:
        log.warning(
            "the search index is used without a key: if Meilisearch has no master key, anyone "
            "who reaches it reads every document",
            variable=key,
        )

    if command in SERVICES and settings.role not in SERVICES[command]:
        log.error(
            f"the {command} does not run with {named('role', settings.role)}",
            command=command,
            role=settings.role,
        )
        return 1
    return COMMANDS[command](settings, arguments)


def public_key_of(private: str) -> str:
    return base64url(public_bytes(private_key_of(private)))


def _vapid_key() -> int:
    """A new key for web push, as the line of an environment file, and its public key."""
    private = new_private_key()
    print(f"{variable_of('push_vapid_private_key')}={private}")
    print(f"# public key (browsers get it from GET /api/v1/push): {public_key_of(private)}")
    return 0


def _presets(arguments: argparse.Namespace) -> int:
    """`presets check DIR`: the problems on stdout, status 1 if there is one."""
    directory: Path = arguments.directory
    if not directory.is_dir():
        print(f"{directory}: no folder", file=sys.stderr)
        return 1
    # The locale only writes values; which a template names does not depend on it.
    templates = LiquidTemplateRenderer(locale="en", currency="EUR")
    problems = check_presets(directory, PyYamlText(), templates)
    for problem in problems:
        print(problem)
    return 1 if problems else 0


def cli() -> None:
    """The `lekto` command (`[project.scripts]`)."""
    sys.exit(main(sys.argv[1:]))


ROOT_WARNING = (
    "warning: lekto runs as root, and what it writes would belong to root: stopped. In the "
    "image, run it as `lekto-run lekto ...` (as PUID:PGID); with PUID=0, root is meant."
)


def _as_root() -> bool:
    """Root, and not as the image's `PUID=0` asks for."""
    return os.geteuid() == 0 and os.environ.get("PUID") != "0"


HELP: Mapping[str, str] = {
    "check": "validate the configuration and print it without secrets (the default)",
    "migrate": "bring the database to the newest schema",
    "check-schema": "exit 0 if the database is at the newest schema",
    "api": "serve the REST API until SIGTERM or Ctrl-C",
    "worker": "run the worker until SIGTERM or Ctrl-C",
    "evaluate": "run the evaluation set against the language model and write a report",
    "evaluate-search": "compare embedding models on the evaluation set",
    "reindex": "rebuild the search index, in the foreground",
    "render-pages": "queue the page images of documents from before the pages node",
    "read-facts": "queue reading the facts of every document again",
    "relate": "queue finding the relations of every document",
    "fetch-logos": "queue fetching the logos of contacts without one",
    "reparse": "queue reading the text of every document again",
    "train": "train the classifier from the confirmed documents now",
    "calibrate": "measure the classifier's thresholds and the neighbours' least similarities",
    "vapid-key": (
        f"print a new VAPID key for notifications ({variable_of('push_vapid_private_key')})"
    ),
    "presets": "check preset files as lektohq/lekto-presets holds them (presets check DIR)",
}
ENV_FILE = (
    "take the LEKTO_ settings from this file of KEY=value lines instead of the environment; "
    "/dev/null clears them (the development instance: with --config .devcontainer/dev.local.yaml)"
)
CONFIG = (
    "the configuration file (YAML, TOML or JSON) for what the environment does not set; "
    f"instead of {CONFIG_FILE_VARIABLE}"
)


def _parser() -> argparse.ArgumentParser:
    """A subcommand each, with its own options; none is `check`. `--env-file` and `--config` go
    before or after the command."""
    parser = argparse.ArgumentParser(
        prog="lekto",
        description=(
            "Lekto's commands, with the settings of the LEKTO_ environment variables and the "
            "configuration file."
        ),
    )
    parser.add_argument("--env-file", type=Path, metavar="FILE", help=ENV_FILE)
    parser.add_argument("--config", type=Path, metavar="FILE", help=CONFIG)
    shared = argparse.ArgumentParser(add_help=False)
    shared.add_argument(
        "--env-file", type=Path, metavar="FILE", help=ENV_FILE, default=argparse.SUPPRESS
    )
    shared.add_argument(
        "--config", type=Path, metavar="FILE", help=CONFIG, default=argparse.SUPPRESS
    )
    commands = parser.add_subparsers(dest="command", metavar="COMMAND")
    parsers = {
        name: commands.add_parser(name, parents=[shared], help=HELP[name], description=HELP[name])
        for name in COMMANDS
    }
    parsers["check"].add_argument(
        "--environment",
        action="store_true",
        help="also print the values the image's scripts go by, as NAME=value lines",
    )
    parsers["check-schema"].add_argument(
        "--wait", type=float, default=0, help="seconds to wait (default: 0)"
    )
    evaluate, evaluate_search = parsers["evaluate"], parsers["evaluate-search"]
    for each in (evaluate, evaluate_search):
        each.add_argument("--cases", type=Path, help="the set (default: evaluation)")
        each.add_argument("--output", type=Path, help="where to write the report")
    evaluate.add_argument("--fake", action="store_true", help="use the fixed answers")
    evaluate.add_argument(
        "--runs",
        type=_runs,
        default=list(Run),
        help="cold, trained or both (default), comma separated",
    )
    evaluate_search.add_argument("--fake", action="store_true", help="fake embeddings and index")
    evaluate_search.add_argument(
        "--words-only", action="store_true", help="no embeddings, words alone"
    )
    evaluate_search.add_argument("--models", help="embedding models, comma separated")
    evaluate_search.add_argument("--ratios", help="semantic ratios (default: 0,0.5,1)")
    evaluate_search.add_argument("--queries", type=Path, help="the queries file")
    parsers["calibrate"].add_argument(
        "--output", type=Path, help="where to write the report (default: calibration.md)"
    )
    parsers["presets"].add_argument("action", choices=["check"], help="what to do: check")
    parsers["presets"].add_argument("directory", type=Path, help="the folder of preset files")
    return parser


def _run[T](
    settings: Settings,
    command: Callable[[Settings], Coroutine[object, object, T]],
    *,
    failed: str,
    done: str | None = None,
    fields: Callable[[T], Mapping[str, object]] = lambda _: {},
    status: Callable[[T], int] = lambda _: 0,
) -> int:
    """Run `command` to its end; log `done` with the `fields` of its result and exit with its
    `status`. A configuration or an evaluation set it cannot work with exits with 1 and the
    message on stderr, anything else that goes wrong with 1 and `failed` in the log."""
    try:
        result = asyncio.run(command(settings))
    except (ConfigurationError, EvaluationSetError) as error:
        print(error, file=sys.stderr)
        return 1
    except Exception:
        log.exception(failed)
        return 1
    if done is not None:
        log.info(done, **fields(result))
    return status(result)


IMAGE_SETTINGS = (
    "role",
    "db_type",
    "db_sqlite_path",
    "storage_type",
    "storage_path",
    "api_host",
    "api_port",
)
"""The settings the image's scripts go by (`check --environment`): which services start, which
folders of the volume they own, where the health check asks the API. The scripts take them as
Lekto reads them (whitespace removed, a blank value as not set, choices in lower case, its
defaults), not from the environment as it is."""


def _check(settings: Settings, arguments: argparse.Namespace) -> int:
    if not getattr(arguments, "environment", False):
        return 0  # the configuration is valid and logged
    lines = []
    for name in IMAGE_SETTINGS:
        value = str(getattr(settings, name))
        if "\n" in value or "\r" in value:
            print(f"{variable_of(name)} must be a single line", file=sys.stderr)
            return 1
        lines.append(f"{variable_of(name)}={value}")
    print("\n".join(lines))
    return 0


def _migrate(settings: Settings, arguments: argparse.Namespace) -> int:
    return _run(
        settings,
        migrate_database,
        failed="database migration failed",
        done="database migrated",
        fields=lambda _: {"db_type": settings.db_type},
    )


def _check_schema(settings: Settings, arguments: argparse.Namespace) -> int:
    def status(state: SchemaState) -> int:
        if state == "current":
            log.info("database schema is current", db_type=settings.db_type)
            return 0
        if state == "newer":
            log.error("the database was migrated by a newer version of Lekto: update this image")
        else:
            log.error("the database schema is not migrated", db_type=settings.db_type)
        return 1

    return _run(
        settings,
        lambda settings: check_schema(settings, wait=arguments.wait),
        failed="checking the database schema failed",
        status=status,
    )


def _service(name: str, run: Callable[[Settings], Coroutine[object, object, None]]) -> Command:
    """Serve until SIGTERM or SIGINT."""
    return lambda settings, arguments: _run(settings, run, failed=f"{name} failed")


def _reindex(settings: Settings, arguments: argparse.Namespace) -> int:
    return _run(
        settings,
        lambda settings: run_reindex(settings, progress=True),
        failed="rebuilding the search index failed",
        done="reindex finished",
        fields=lambda result: {
            "documents": result.documents,
            "queued": result.queued,
            "removed": result.removed,
        },
    )


def _train(settings: Settings, arguments: argparse.Namespace) -> int:
    return _run(
        settings,
        run_training,
        failed="training the classifier failed",
        done="classifier trained",
        fields=lambda model: {
            "number": model.number,
            "examples": model.examples,
            "summary": model.summary,
        },
    )


def _calibrate(settings: Settings, arguments: argparse.Namespace) -> int:
    return _run(
        settings,
        lambda settings: run_calibration(settings, output=arguments.output, progress=True),
        failed="calibration failed",
        done="calibration finished",
        fields=lambda run: {"report": str(run.report), "held_out": run.calibration.held},
    )


def _queue(
    work: Callable[[Services], Awaitable[int]],
    *,
    counted: str,
    failed: str,
) -> Command:
    """A command that queues jobs for the worker through the services (`work`, returning how
    many); it logs how many (as `counted`)."""

    async def run(settings: Settings) -> int:
        container = build_container(settings)
        try:
            return await work(build_services(container, settings))
        finally:
            await container.aclose()

    def command(settings: Settings, arguments: argparse.Namespace) -> int:
        name: str = arguments.command
        done = f"{name} queued"
        return _run(settings, run, failed=failed, done=done, fields=lambda n: {counted: n})

    return command


async def _fetch_logos(services: Services) -> int:
    try:
        return await services.logos.request_all()
    except LogoFetchDisabledError as error:
        raise ConfigurationError(
            f"{error}: set {named('master_data_contact_logo_fetch_enabled', 'true')}"
        ) from None


QUEUES: dict[str, Command] = {
    # The page images of documents from before the pages node existed (it was skipped).
    "render-pages": _queue(
        lambda services: services.pipeline.catch_up(Node.PAGES),
        counted="documents",
        failed="queueing the page images failed",
    ),
    "read-facts": _queue(
        lambda services: services.pipeline.request_facts(),
        counted="documents",
        failed="queueing the facts failed",
    ),
    "relate": _queue(
        lambda services: services.pipeline.request_relations(),
        counted="documents",
        failed="queueing the relations failed",
    ),
    "fetch-logos": _queue(_fetch_logos, counted="contacts", failed="queueing the logos failed"),
    "reparse": _queue(
        lambda services: services.pipeline.reparse(),
        counted="documents",
        failed="queueing the texts to read again failed",
    ),
}


def _evaluate(settings: Settings, arguments: argparse.Namespace) -> int:
    return _run(
        settings,
        lambda settings: run_evaluation(
            settings,
            cases=arguments.cases or Path("evaluation"),
            fake=arguments.fake,
            output=arguments.output,
            progress=True,
            runs=arguments.runs,
        ),
        failed="evaluation failed",
        done="evaluation finished",
        fields=lambda result: {
            "report": str(result.report),
            "cases": len(result.results),
            "false_green": result.false_green,
            "green_but_wrong": result.green_but_wrong,
            "violations": result.violations,
        },
        status=lambda result: (
            1 if result.false_green or result.green_but_wrong or result.violations else 0
        ),
    )


def _evaluate_search(settings: Settings, arguments: argparse.Namespace) -> int:
    return _run(
        settings,
        lambda settings: run_search_evaluation(
            settings,
            cases=arguments.cases or Path("evaluation"),
            queries=arguments.queries,
            fake=arguments.fake,
            words_only=arguments.words_only,
            models=_names(arguments.models),
            ratios=parse_ratios(arguments.ratios) if arguments.ratios else DEFAULT_RATIOS,
            output=arguments.output,
            progress=True,
        ),
        failed="search evaluation failed",
        done="search evaluation finished",
        fields=lambda result: {"report": str(result.report), "models": len(result.models)},
    )


def _names(text: str | None) -> list[str]:
    return [name.strip() for name in (text or "").split(",") if name.strip()]


def _runs(text: str) -> list[Run]:
    """`--runs`: the runs named, each once; all if none is."""
    names = _names(text)
    if unknown := set(names) - {run.value for run in Run}:
        raise argparse.ArgumentTypeError(f"unknown {', '.join(sorted(unknown))}")
    return [Run(name) for name in dict.fromkeys(names)] or list(Run)


COMMANDS: dict[str, Command] = {
    "check": _check,
    "migrate": _migrate,
    "check-schema": _check_schema,
    "api": _service("api", run_api),
    "worker": _service("worker", run_worker),
    "evaluate": _evaluate,
    "evaluate-search": _evaluate_search,
    "reindex": _reindex,
    **QUEUES,
    "train": _train,
    "calibrate": _calibrate,
    "vapid-key": lambda settings, arguments: _vapid_key(),
    "presets": lambda settings, arguments: _presets(arguments),
}


if __name__ == "__main__":
    cli()
