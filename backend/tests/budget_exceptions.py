"""The unit tests that may take more CPU time than `tests/budget.py::BUDGET`."""

from collections.abc import Mapping

EXCEPTIONS: Mapping[str, tuple[float, str]] = {
    "adapters/http_client/test_clients.py::test_only_the_factory_makes_a_client": (
        4,
        "parses every source file of the backend",
    ),
    "adapters/logos/test_fetcher.py::test_a_favicon_is_measured_by_its_directory_not_decoded": (
        2,
        "builds icons and pictures of up to 5000 pixels a side",
    ),
    "adapters/mcp/test_guards.py": (2, "each builds an app of its own, with the MCP endpoint"),
    "adapters/mcp/test_mcp.py": (2, "each builds an app of its own, with the MCP endpoint"),
    "adapters/ocrmypdf/test_image_dpi.py::test_the_pages_of_a_fax_are_prepared_one_at_a_time": (
        5,
        "writes and prepares 40 pages of A4 at 300 dpi",
    ),
    "adapters/pdfium/test_child.py::test_a_page_pdfium_cannot_load_is_a_pdf_it_cannot_read": (
        4,
        "five readings of a PDF, each in a child process",
    ),
    "adapters/pdfium/test_child.py::"
    "test_a_pdf_that_needs_too_much_memory_fails_its_step_not_the_worker": (
        6,
        "a child process reads a PDF until it has filled the memory it may take",
    ),
    "adapters/pdfium/test_layout_labels.py": (
        4,
        "each parses a page and locates quotes on it, two or three times",
    ),
    "adapters/pdfium/test_pages.py::test_a_page_image_goes_to_a_model_at_the_size_a_model_takes": (
        2,
        "renders a page as the picture a model takes",
    ),
    "adapters/pillow/test_images.py::test_refuses_a_jpeg_of_many_scans_before_decoding_it": (
        3,
        "builds a JPEG of 29,000 scans",
    ),
    "adapters/pyyaml/test_text.py::TestPyYamlText::test_refuses_with_the_line": (
        3,
        "one of its texts is nested deeper than a YAML text may be",
    ),
    "adapters/regex/test_size.py::test_never_counts_less_than_regex_spells_out": (
        2,
        "compares 4000 generated patterns",
    ),
    "adapters/rest/test_authentication.py::test_every_other_route_needs_authentication": (
        4,
        "asks every route of the API",
    ),
    "adapters/rest/test_documents.py::test_a_form_of_many_unknown_fields_is_refused_in_time": (
        2,
        "sends a form of 60,000 fields to an app of its own",
    ),
    "adapters/rest/test_editing.py::test_a_file_whose_pages_cannot_be_read_is_refused_saying_why": (
        2,
        "edits a document on an app of its own, with the adapters that read PDF files",
    ),
    "adapters/rest/test_editing.py::"
    "test_the_bounds_of_the_parts_refuse_nothing_their_bytes_let_through": (
        2,
        "builds and validates lists of parts longer than their bounds",
    ),
    "adapters/rest/test_health_and_openapi.py::"
    "test_the_guards_of_the_bodies_look_behind_references_and_into_form_fields": (
        3,
        "copies the OpenAPI document and walks through every body of it",
    ),
    "adapters/rest/test_migration_flow.py": (
        3,
        "a whole migration by the migration client against the API",
    ),
    "adapters/sklearn/test_classifier.py::TestSklearnClassifier::"
    "test_a_class_and_a_tag_are_learned_from_enough_examples_on": (
        4,
        "trains the classifier on corpora of growing size",
    ),
    "adapters/sklearn/test_classifier.py::test_the_prediction_is_scikit_learns": (
        3,
        "trains the classifier twice, by the adapter and by scikit-learn alone",
    ),
    "adapters/sklearn/test_classifier.py::test_with_more_classes_too": (
        4,
        "trains the classifier twice, by the adapter and by scikit-learn alone",
    ),
    "adapters/sql/test_before.py::"
    "test_a_table_before_a_revision_has_the_columns_the_migrations_gave_it": (
        15,
        "migrates revision by revision and reads the tables before each",
    ),
    "adapters/sql/test_sqlite.py::TestSqliteAdapter::test_a_day_is_counted_as_the_core_counts_it": (
        6,
        "counts around every change of the offset of five time zones",
    ),
    "adapters/sql/test_sqlite.py::TestSqliteAdapterOneKeyPerQuery::"
    "test_a_day_is_counted_as_the_core_counts_it": (
        4,
        "counts around every change of the offset of five time zones",
    ),
    "adapters/sql/test_sqlite.py::TestSqliteMigrations": (
        5,
        "each migrates a database file to a revision or to the newest, and most of them back",
    ),
    "adapters/sql/test_sqlite.py::TestSqliteUnitOfWork::"
    "test_query_asks_the_conditions_of_a_filter": (
        2,
        "asks every condition a filter takes, in groups, turned around and as a lens",
    ),
    "adapters/sql/test_sqlite.py::TestSqliteUnitOfWork::test_the_table_of_filters_and_orders": (
        6,
        "asks every row of the table of filters and orders in five ways",
    ),
    "adapters/sql/test_sqlite.py::TestSqliteUnitOfWorkOneKeyPerQuery::"
    "test_query_asks_the_conditions_of_a_filter": (
        2,
        "asks every condition a filter takes, in groups, turned around and as a lens",
    ),
    "adapters/sql/test_sqlite.py::TestSqliteUnitOfWorkOneKeyPerQuery::"
    "test_the_table_of_filters_and_orders": (
        7,
        "asks every row of the table of filters and orders in five ways",
    ),
    "adapters/system/test_process.py::test_every_child_is_limited_from_its_first_instruction": (
        3,
        "many child processes at once, each allocating memory",
    ),
    "adapters/zxing/test_reader.py": (4, "each renders the pages of a PDF and reads their codes"),
    "domain/test_things.py::test_the_code_names_no_thing_the_list_lacks": (
        6,
        "parses every source file of the backend",
    ),
    "services/test_mail_intake.py::test_the_server_is_asked_about_as_many_mails_as_a_run_takes": (
        3,
        "delivers and fetches the mails of three runs",
    ),
    "services/test_rule_notices.py::"
    "test_a_rule_with_more_documents_than_the_limit_in_a_quiet_minute_counts_them_all": (
        11,
        "files one document more than a notice lists through the pipeline",
    ),
    "services/test_rule_retroactive.py::test_a_long_application_continues_in_a_new_job": (
        2,
        "files one document more than a job applies a rule to",
    ),
    "services/test_world_wiring.py::test_a_test_builds_a_service_only_to_replace_something": (
        2,
        "parses every file of the services' tests",
    ),
    "test_container.py::test_health_checks_reach_database_and_store": (
        2,
        "migrates a database file and checks it and an object store",
    ),
    "test_container.py::test_the_services_take_each_setting_as_set": (
        2,
        "creates an RSA key and builds the services from settings",
    ),
    "test_core_settings_names.py::test_the_core_names_no_setting_in_its_messages": (
        3,
        "reads every source file of the core",
    ),
    "test_dev_setup.py": (3, "each runs the setup script of the devcontainer as a process"),
    "test_docs.py::test_every_link_to_a_page_finds_one": (
        3,
        "reads every tracked text of the repository",
    ),
    "test_editors_only.py::test_every_place_that_decides_what_readers_see_stands_in_the_table": (
        6,
        "parses every source file of the backend",
    ),
    "test_evaluation.py::test_green_with_a_wrong_value_counts": (
        18,
        "an evaluation of one case, cold and trained on the whole corpus",
    ),
    "test_evaluation.py::test_the_command": (
        20,
        "an evaluation of one case as the command runs it, twice",
    ),
    "test_evaluation.py::test_the_trained_run_learns_from_the_corpus": (
        19,
        "an evaluation of one case, trained on the whole corpus",
    ),
    "test_import_contract.py::"
    "test_the_core_contract_names_each_module_of_each_runtime_dependency": (
        2,
        "reads the metadata of every installed package",
    ),
    "test_import_contract.py::test_the_core_contract_names_only_what_is_installed": (
        2,
        "reads the metadata of every installed package",
    ),
    "test_local_day.py::test_the_core_takes_a_day_with_local_day": (
        3,
        "parses every source file of the core",
    ),
    "test_main.py::test_check_schema_tells_whether_the_database_is_migrated": (
        3,
        "migrates an empty database to the newest revision",
    ),
    "test_main.py::test_check_schema_waits_for_the_migration": (
        3,
        "migrates an empty database to the newest revision",
    ),
    "test_main.py::test_migrate_sets_up_an_empty_sqlite_database": (
        3,
        "migrates an empty database to the newest revision",
    ),
    "test_main.py::test_the_api_serves_health_and_stops_on_sigterm": (
        20,
        "starts the API as a process of its own",
    ),
    "test_main.py::test_the_worker_stops_cleanly_on_sigterm": (
        38,
        "migrates a database and starts the worker, each as a process of its own",
    ),
    "test_openapi.py::test_the_command_writes_the_document": (
        6,
        "builds the app and its OpenAPI document as the command does",
    ),
    "test_search_evaluation.py::test_the_fake_run_finds_by_words_and_writes_a_report": (
        14,
        "the search evaluation over the whole set",
    ),
    "test_who_and_when.py::test_no_file_names_who_decided_or_an_issue": (
        2,
        "reads every tracked text of the repository",
    ),
    "test_who_and_when.py::test_no_text_carries_the_id_of_a_finding": (
        3,
        "reads every tracked text of the repository",
    ),
    "test_worker_only_settings.py::"
    "test_every_adapter_built_from_the_settings_shows_in_what_the_api_or_the_worker_holds": (
        9,
        "builds the containers of the API and of the worker from two sets of settings",
    ),
}
"""The seconds each may take, and what it does that takes them. A key is the id of a test below
`tests/unit/`, or its beginning up to a file, a class or a function (for all its cases): the
longest key that fits a test counts."""
