"""Lekto suggests the space: what the language model is asked, what the judge does with its
answer, and how a person accepts or keeps a suggestion in the inbox.

Why it is built so: `.knowledge/architecture/lekto-reasons-tests-services-judging.md`."""

from typing import Any

import pytest

from lekto.adapters.outbound.memory import FakeLanguageModel
from lekto.core.domain.classification import SPACE, checks_from_json
from lekto.core.domain.classifier import OWN_SPACE
from lekto.core.domain.documents import Document, DocumentChanges
from lekto.core.domain.errors import NotFoundError
from lekto.core.domain.identifiers import Identifier, IdentifierKind
from lekto.core.domain.inbox import InboxTab
from lekto.core.domain.pipeline import Lane, Node, Outcome, ProcessingStatus
from lekto.core.domain.profiles import Profile
from lekto.core.domain.rights import Actor
from lekto.core.domain.rules import RuleScope
from lekto.core.domain.spaces import Space, SpaceRole
from lekto.core.domain.users import User
from lekto.core.services._executors import NodeExecutor
from lekto.core.services._spaces import SpaceCandidates
from lekto.core.services.classification.nodes import JudgeNode
from lekto.core.services.classification.prompts import SPACES_HEADING
from lekto.core.services.classification.signals import (
    ClassifierSignal,
    FactsSignal,
    NeighboursSignal,
    _candidate_spaces,
)
from lekto.core.services.inbox import open_nodes
from lekto.core.services.objects import text_key
from lekto.core.services.pipeline import MetadataResult
from lekto.core.services.rules import RuleService
from tests import builders, person_numbers
from tests.builders import incoming
from tests.unit.services.classification_support import (
    INVOICE,
    extraction,
    fields_step,
    judge,
    model,
    proposal,
    responder,
    rules_step,
    seed,
    signal_step,
)
from tests.unit.services.rules_support import ZONE, FakeMatcher, files_into
from tests.unit.services.support import World


async def household(
    world: World, *, erika_in_john: SpaceRole | None = None
) -> tuple[User, User, Space]:
    """John and Erika edit "Haushalt"; Erika described her personal space (only for her) and
    has the role `erika_in_john` in John's."""
    john, erika = await world.user("john"), await world.user("erika")
    shared = builders.space(john, "Haushalt", editors=[erika])
    shared.describe("Wohnung, Nebenkosten, Versorger")
    async with world.uow() as uow:
        await uow.spaces.add(shared)
        erikas = await uow.spaces.get_personal(erika.id)
        erikas.describe("Erikas Arbeit")
        await uow.spaces.update(erikas)
        if erika_in_john is not None:
            home = await uow.spaces.get_personal(john.id)
            home.set_member(erika.id, erika_in_john)
            await uow.spaces.update(home)
        await uow.commit()
    return john, erika, shared


async def johns_invoice(world: World, john: User) -> Document:
    document = builders.document(john, await world.personal_space(john))
    async with world.uow() as uow:
        await uow.documents.add(document)
        await uow.commit()
    await world.object_store.put(
        text_key(document.id), INVOICE.encode(), content_type="text/markdown; charset=utf-8"
    )
    return document


def space_check(result: MetadataResult) -> Any:
    return next(c for c in checks_from_json(result.result.output["fields"]) if c.field == SPACE)


KINDS = {"a shared space", "the uploader's personal space", "another user's personal space"}
NAMES = ("Haushalt", "Wohnung", "Erikas Arbeit", "john", "erika", "Jane Doe")


def named_by_kind(check: Any) -> None:
    """The check's candidates name a space by its kind, its reason no one
    (`SpaceCandidates._kind`); the web names what its viewer sees."""
    assert check.candidates and {c.label for c in check.candidates} <= KINDS
    said = " ".join([str(check.reason), *(c.label for c in check.candidates)]).lower()
    assert not [name for name in NAMES if name.lower() in said]


async def test_the_model_chooses_among_the_spaces_the_uploader_may_file_into(world: World) -> None:
    """The uploader's own personal space first, shared spaces with their description, other
    users' personal spaces by their user only: what Erika wrote about hers is hers."""
    await seed(world)
    john, erika, shared = await household(world)
    document = await johns_invoice(world, john)
    fake = model(proposal(space="s2"))

    result = await signal_step(world, fake).run(document)

    request, _facts = fake.requests
    listed = request.task.split(SPACES_HEADING, 1)[1].split("\n\n", 1)[0]
    assert listed.strip().splitlines() == [
        "- s1: own personal space of the uploader",
        "- s2: Haushalt: Wohnung, Nebenkosten, Versorger",
        "- s3: personal space of erika",
    ]
    assert "Erikas Arbeit" not in request.task
    schema: Any = request.schema
    assert schema["properties"]["space"]["anyOf"][0]["enum"] == ["s1", "s2", "s3"]
    out: Any = result.output
    assert out["proposal"]["space"] == str(shared.id)
    sent: Any = result.input
    assert sent["spaces"]["s3"] == str((await world.personal_space(erika)).id)


async def test_the_uploader_s_own_description_of_their_personal_space_is_listed(
    world: World,
) -> None:
    """What John wrote about his personal space goes with his own documents only."""
    await seed(world)
    john, _, _ = await household(world)
    async with world.uow() as uow:
        home = await uow.spaces.get_personal(john.id)
        home.describe("Arbeit, Gesundheit")
        await uow.spaces.update(home)
        await uow.commit()
    document = await johns_invoice(world, john)
    fake = model(proposal(space="s1"))

    await signal_step(world, fake).run(document)

    request, _facts = fake.requests
    listed = request.task.split(SPACES_HEADING, 1)[1].split("\n\n", 1)[0]
    assert listed.strip().splitlines()[0] == (
        "- s1: own personal space of the uploader: Arbeit, Gesundheit"
    )


async def test_a_user_with_nowhere_else_to_file_is_not_asked(world: World) -> None:
    await seed(world)
    john = await world.user("john")
    document = await johns_invoice(world, john)
    fake = model(proposal())
    result = await signal_step(world, fake).run(document)
    request, _facts = fake.requests
    assert SPACES_HEADING not in request.task
    schema: Any = request.schema
    assert "space" not in schema["properties"]
    out: Any = result.output
    assert out["proposal"]["space"] is None
    judged = await judge(world, document, model(proposal()))
    assert isinstance(judged, MetadataResult)
    assert all(c.field != SPACE for c in checks_from_json(judged.result.output["fields"]))


async def test_a_wider_space_is_suggested_and_the_document_stays(world: World) -> None:
    await seed(world)
    john, _, shared = await household(world)
    document = await johns_invoice(world, john)
    result = await judge(world, document, model(proposal(space="s2")))
    assert isinstance(result, MetadataResult)
    check = space_check(result)
    assert check.outcome is Outcome.UNCERTAIN
    assert check.suggestion == str(shared.id)
    assert check.reason == "suggests another space, which shows it to more people or more of it"
    named_by_kind(check)
    assert result.space is None
    assert result.result.outcome is Outcome.UNCERTAIN


async def test_a_space_that_shows_it_to_no_one_new_is_moved_to(world: World) -> None:
    """Erika edits John's personal space already: Haushalt shows it to no one new."""
    await seed(world)
    john, _, shared = await household(world, erika_in_john=SpaceRole.EDIT)
    document = await johns_invoice(world, john)
    result = await judge(world, document, model(proposal(space="s2")))
    assert isinstance(result, MetadataResult)
    assert space_check(result).value == str(shared.id)
    assert result.space == shared.id
    async with world.uow() as uow:
        stored = await uow.documents.get(document.id)
        await result.apply(uow, stored, builders.NOW)
    assert stored.space_id == shared.id
    assert stored.space_confirmed_at is None  # the pipeline placed it


async def test_a_space_where_a_reader_would_edit_is_only_suggested(world: World) -> None:
    """Erika only reads John's personal space, the green documents; in Haushalt she would see
    this one before it is confirmed."""
    await seed(world)
    john, _, shared = await household(world, erika_in_john=SpaceRole.READ)
    document = await johns_invoice(world, john)
    result = await judge(world, document, model(proposal(space="s2")))
    assert isinstance(result, MetadataResult)
    check = space_check(result)
    assert (check.outcome, check.suggestion) == (Outcome.UNCERTAIN, str(shared.id))
    assert [reason.code.value for reason in check.reasons] == ["space_shows_more"]
    assert result.space is None


async def test_a_space_a_person_decided_is_left(world: World) -> None:
    await seed(world)
    john, _, _ = await household(world)
    document = await johns_invoice(world, john)
    document.confirm_space(builders.NOW)
    async with world.uow() as uow:
        await uow.documents.update(document)
        await uow.commit()
    result = await judge(world, document, model(proposal(space="s2")))
    assert isinstance(result, MetadataResult)
    check = space_check(result)
    assert (check.outcome, check.value, check.reason) == (
        Outcome.OK,
        None,
        "a person chose the space",
    )


# --- through the pipeline and the inbox -------------------------------------------------------


async def arrive(world: World, uploader: User, answer: dict[str, Any]) -> Document:
    fake = FakeLanguageModel(responder(answer, extraction()))
    executors: dict[Node, NodeExecutor] = {
        Node.SIGNAL_LLM: signal_step(world, fake),
        Node.SIGNAL_FACTS: FactsSignal(world.uow, world.object_store),
        Node.SIGNAL_CLASSIFIER: ClassifierSignal(world.object_store, None, world.uow),
        Node.SIGNAL_NEIGHBOURS: NeighboursSignal(
            world.uow, world.object_store, None, None, builders.NEIGHBOURS
        ),
        Node.JUDGE: JudgeNode(
            world.uow,
            world.object_store,
            world.clock,
            builders.CLASSIFICATION,
            thresholds=builders.THRESHOLDS,
            zone=world.zone,
        ),
        Node.FIELDS: fields_step(world, fake),
        Node.APPLY_RULES: rules_step(world),
    }
    pipeline = world.pipeline(executors)
    received = await pipeline.receive(
        Actor(uploader.id), incoming(b"%PDF-1.7\n%%EOF\n"), filename="a.pdf"
    )
    await world.object_store.put(
        text_key(received.id), INVOICE.encode(), content_type="text/markdown; charset=utf-8"
    )
    await world.drain(pipeline)
    async with world.uow() as uow:
        return await uow.documents.get(received.id)


async def test_accepting_the_suggestion_moves_it_and_it_is_new_for_the_others(
    world: World,
) -> None:
    await seed(world)
    john, erika, shared = await household(world)
    document = await arrive(world, john, proposal(space="s2"))
    assert document.lane is Lane.YELLOW
    assert document.processing.status is ProcessingStatus.REVIEW
    assert document.space_id == (await world.personal_space(john)).id
    with pytest.raises(NotFoundError):  # not shown to her yet
        await world.documents.get(Actor(erika.id), document.id)

    await world.pipeline({Node.APPLY_RULES: rules_step(world)}).confirm(
        Actor(john.id), document.id, DocumentChanges(), accept_suggestions=True
    )
    await world.drain(world.pipeline({Node.APPLY_RULES: rules_step(world)}))
    async with world.uow() as uow:
        moved = await uow.documents.get(document.id)
    assert moved.space_id == shared.id
    assert moved.space_confirmed_at is not None
    assert moved.lane is Lane.GREEN
    tabs = await world.inbox.summary(Actor(erika.id))
    assert tabs.counts.get(InboxTab.NEW, 0) == 1


async def test_keeping_the_space_is_a_decision(world: World) -> None:
    await seed(world)
    john, _, _ = await household(world)
    home = await world.personal_space(john)
    document = await arrive(world, john, proposal(space="s2"))
    await world.pipeline({Node.APPLY_RULES: rules_step(world)}).confirm(
        Actor(john.id), document.id, DocumentChanges()
    )
    async with world.uow() as uow:
        kept = await uow.documents.get(document.id)
    assert kept.space_id == home.id
    assert kept.space_confirmed_at is not None  # the judge leaves it from now on


async def test_sure_it_stays_does_not_hold_back_a_rule_that_files_it(world: World) -> None:
    """The model names the uploader's own space (alone, nothing else knows it): no model
    value, so a trusted rule files it into Haushalt as it would without an answer."""
    await seed(world)
    john, _, shared = await household(world)
    rules = RuleService(
        world.uow, world.clock, builders.TEMPLATES, FakeMatcher(), zone=ZONE, language="en"
    )
    await rules.create(Actor(john.id), RuleScope.SPACE, files_into(shared))
    document = await arrive(world, john, proposal(space="s1"))
    assert document.space_id == shared.id
    assert document.lane is Lane.GREEN


async def test_rules_that_file_it_into_the_suggested_space_settle_the_suggestion(
    world: World,
) -> None:
    await seed(world)
    john, _, shared = await household(world)
    rules = RuleService(
        world.uow, world.clock, builders.TEMPLATES, FakeMatcher(), zone=ZONE, language="en"
    )
    await rules.create(Actor(john.id), RuleScope.SPACE, files_into(shared))
    document = await arrive(world, john, proposal(space="s2"))
    assert document.space_id == shared.id
    assert document.lane is Lane.GREEN
    async with world.uow() as uow:
        log = await uow.processing_log.list_for(document.id)
    assert open_nodes(document, log) == ()


async def test_a_suggestion_the_confirming_editor_cannot_take_keeps_the_space(
    world: World,
) -> None:
    """Bob edits John's personal space, not Haushalt: confirming with the suggestions decides
    the rest and keeps the space, instead of refusing the whole confirmation."""
    await seed(world)
    john, _, _ = await household(world)
    bob = await world.user("bob")
    home = await world.personal_space(john)
    async with world.uow() as uow:
        stored = await uow.spaces.get(home.id)
        stored.set_member(bob.id, SpaceRole.EDIT)
        await uow.spaces.update(stored)
        await uow.commit()
    document = await arrive(world, john, proposal(space="s2"))
    assert document.lane is Lane.YELLOW
    await world.pipeline({Node.APPLY_RULES: rules_step(world)}).confirm(
        Actor(bob.id), document.id, DocumentChanges(), accept_suggestions=True
    )
    async with world.uow() as uow:
        kept = await uow.documents.get(document.id)
    assert kept.space_id == home.id
    assert kept.space_confirmed_at is not None


def test_own_and_the_id_of_the_uploader_s_personal_space_add_up() -> None:
    """Documents handed over to Erika are labelled with her space's id, her own uploads "own":
    for her, both are her personal space."""
    erika = builders.user("erika")
    erikas = builders.personal_space(erika)
    house = builders.space(erika, "Haushalt")
    candidates = SpaceCandidates(
        uploader=erika, personal=erikas.id, spaces={erikas.id: erikas, house.id: house}, people={}
    )
    ranked, known = _candidate_spaces(
        [(OWN_SPACE, 0.4), (str(house.id), 0.35), (str(erikas.id), 0.25)], candidates
    )
    assert ranked[0][0] == erikas.id
    assert ranked[0][1] == pytest.approx(0.65)
    assert [space for space, _ in ranked] == [erikas.id, house.id]
    assert known == {erikas.id, house.id}


async def erikas_profile(world: World, erika: User, *, tax: str | None = None) -> None:
    """Erika's display name, and her tax ID if given."""
    async with world.uow() as uow:
        user = await uow.users.get(erika.id)
        user.display_name = "Jane Doe"
        await uow.users.update(user)
        if tax is not None:
            await uow.profiles.add(
                Profile(
                    id=erika.id,
                    identifiers=[Identifier.parse(IdentifierKind.TAX_ID, tax)],
                    version=1,
                )
            )
        await uow.commit()


async def johns_upload_of(world: World, john: User, text: str) -> Document:
    document = builders.document(john, await world.personal_space(john))
    async with world.uow() as uow:
        await uow.documents.add(document)
        await uow.commit()
    await world.object_store.put(
        text_key(document.id), text.encode(), content_type="text/markdown; charset=utf-8"
    )
    return document


async def test_erika_s_tax_id_in_john_s_upload_suggests_handing_it_over(world: World) -> None:
    """No signal names a space; Erika's tax ID stands in the text (hard evidence): Lekto
    suggests handing it over to her, it never hands over by itself."""
    await seed(world)
    john, erika, _ = await household(world)
    tax = person_numbers.tax_id()
    await erikas_profile(world, erika, tax=tax)
    document = await johns_upload_of(world, john, f"{INVOICE}\n\nSteuer-ID: {tax}\n")

    result = await judge(world, document, model(proposal()))

    assert isinstance(result, MetadataResult)
    check = space_check(result)
    assert check.outcome is Outcome.UNCERTAIN
    assert check.suggestion == str((await world.personal_space(erika)).id)
    named_by_kind(check)
    assert result.space is None
    out: Any = result.result.output
    assert out["persons"] == [{"user_id": str(erika.id), "strength": "hard"}]
    assert tax not in str(out)  # ids and strengths only


async def test_the_model_s_recipient_only_warns(world: World) -> None:
    """The letter is addressed to Erika (the model's recipient, medium evidence): it stays with
    John, never yellow for that, and the check says Erika would not see it."""
    await seed(world)
    john, erika, _ = await household(world)
    await erikas_profile(world, erika)
    document = await johns_invoice(world, john)

    result = await judge(world, document, model(proposal(recipient="Frau Jane Doe")))

    assert isinstance(result, MetadataResult)
    check = space_check(result)
    assert check.outcome is Outcome.OK
    assert check.unseen_by == (str(erika.id),)
    assert check.reason == "names someone who would not see it there"
    assert result.space is None


async def test_the_model_proposing_the_recipient_s_space_marks_the_hand_over(
    world: World,
) -> None:
    """The model proposes Erika's personal space and reads Erika as the recipient (by her
    display name): the candidate says so (`recipient`), and the judge suggests the hand-over;
    against similar documents that stay with John too (`test_space_persons`)."""
    await seed(world)
    john, erika, _ = await household(world)
    await erikas_profile(world, erika)
    document = await johns_invoice(world, john)

    result = await judge(world, document, model(proposal(space="s3", recipient="Frau Jane Doe")))

    assert isinstance(result, MetadataResult)
    check = space_check(result)
    erikas = (await world.personal_space(erika)).id
    assert check.outcome is Outcome.UNCERTAIN
    assert check.suggestion == str(erikas)
    assert result.space is None  # never by itself
    proposed = next(c for c in check.candidates if c.value == str(erikas))
    assert any(source.recipient for source in proposed.sources)


async def test_the_recipient_is_matched_by_display_names_not_usernames(world: World) -> None:
    await seed(world)
    john, _, _ = await household(world)
    document = await johns_invoice(world, john)
    result = await judge(world, document, model(proposal(recipient="erika")))
    assert isinstance(result, MetadataResult)
    assert space_check(result).unseen_by == ()  # "erika" is her username, she gave no name


async def test_others_personal_spaces_are_listed_by_display_name(world: World) -> None:
    await seed(world)
    john, erika, _ = await household(world)
    await erikas_profile(world, erika)
    document = await johns_invoice(world, john)
    fake = model(proposal())
    await signal_step(world, fake).run(document)
    request, _facts = fake.requests
    assert "- s3: personal space of Jane Doe" in request.task
