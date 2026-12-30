"""The unit tests that may take more CPU time than `tests/budget.py::BUDGET`."""

from collections.abc import Mapping

EXCEPTIONS: Mapping[str, tuple[float, str]] = {
    "adapters/http_client/test_clients.py::test_only_the_factory_makes_a_client": (
        3,
        "parses every source file of the backend",
    ),
    "adapters/ocrmypdf/test_image_dpi.py::test_the_pages_of_a_fax_are_prepared_one_at_a_time": (
        3,
        "writes and prepares 40 pages of A4 at 300 dpi",
    ),
    "adapters/pdfium/test_child.py::test_a_page_pdfium_cannot_load_is_a_pdf_it_cannot_read": (
        2,
        "five readings of a PDF, each in a child process",
    ),
    "adapters/pdfium/test_child.py::"
    "test_a_pdf_that_needs_too_much_memory_fails_its_step_not_the_worker": (
        4,
        "a child process reads a PDF until it has filled the memory it may take",
    ),
    "adapters/pdfium/test_layout_labels.py::test_a_value_below_its_label_on_a_printed_page": (
        3,
        "parses a page and locates a quote on it, three times",
    ),
    "adapters/pillow/test_images.py::test_refuses_a_jpeg_of_many_scans_before_decoding_it": (
        2,
        "builds a JPEG of 29,000 scans",
    ),
    "adapters/rest/test_authentication.py::test_every_other_route_needs_authentication": (
        3,
        "asks every route of the API",
    ),
    "adapters/rest/test_health_and_openapi.py::"
    "test_the_guards_of_the_bodies_look_behind_references_and_into_form_fields": (
        2,
        "copies the OpenAPI document and walks through every body of it",
    ),
    "adapters/rest/test_migration_flow.py": (
        2,
        "a whole migration by the migration client against the API",
    ),
    "adapters/sklearn/test_classifier.py::TestSklearnClassifier::"
    "test_a_class_and_a_tag_are_learned_from_enough_examples_on": (
        3,
        "trains the classifier on corpora of growing size",
    ),
    "adapters/sklearn/test_classifier.py::test_the_prediction_is_scikit_learns": (
        2,
        "trains the classifier twice, by the adapter and by scikit-learn alone",
    ),
    "adapters/sklearn/test_classifier.py::test_with_more_classes_too": (
        3,
        "trains the classifier twice, by the adapter and by scikit-learn alone",
    ),
    "adapters/sql/test_before.py::"
    "test_a_table_before_a_revision_has_the_columns_the_migrations_gave_it": (
        10,
        "migrates revision by revision and reads the tables before each",
    ),
    "adapters/sql/test_sqlite.py::TestSqliteAdapter::test_a_day_is_counted_as_the_core_counts_it": (
        4,
        "counts around every change of the offset of five time zones",
    ),
    "adapters/sql/test_sqlite.py::TestSqliteAdapterOneKeyPerQuery::"
    "test_a_day_is_counted_as_the_core_counts_it": (
        3,
        "counts around every change of the offset of five time zones",
    ),
    "adapters/sql/test_sqlite.py::TestSqliteMigrations": (
        4,
        "each migrates a database file to a revision or to the newest, and most of them back",
    ),
    "adapters/sql/test_sqlite.py::TestSqliteUnitOfWork::test_the_table_of_filters_and_orders": (
        4,
        "asks every row of the table of filters and orders in five ways",
    ),
    "adapters/sql/test_sqlite.py::TestSqliteUnitOfWorkOneKeyPerQuery::"
    "test_the_table_of_filters_and_orders": (
        5,
        "asks every row of the table of filters and orders in five ways",
    ),
    "adapters/zxing/test_reader.py::test_a_long_document_is_read_as_far_as_the_limit": (
        3,
        "renders the pages of a PDF and reads their codes",
    ),
    "domain/test_things.py::test_the_code_names_no_thing_the_list_lacks": (
        4,
        "parses every source file of the backend",
    ),
    "services/test_rule_notices.py::"
    "test_a_rule_with_more_documents_than_the_limit_in_a_quiet_minute_counts_them_all": (
        7,
        "files one document more than a notice lists through the pipeline",
    ),
    "test_core_settings_names.py::test_the_core_names_no_setting_in_its_messages": (
        2,
        "reads every source file of the core",
    ),
    "test_dev_setup.py": (2, "each runs the setup script of the devcontainer as a process"),
    "test_docs.py::test_every_link_to_a_page_finds_one": (
        2,
        "reads every tracked text of the repository",
    ),
    "test_editors_only.py::test_every_place_that_decides_what_readers_see_stands_in_the_table": (
        3,
        "parses every source file of the backend",
    ),
    "test_evaluation.py::test_green_with_a_wrong_value_counts": (
        11,
        "an evaluation of one case, cold and trained on the whole corpus",
    ),
    "test_evaluation.py::test_the_command": (
        13,
        "an evaluation of one case as the command runs it, twice",
    ),
    "test_evaluation.py::test_the_trained_run_learns_from_the_corpus": (
        13,
        "an evaluation of one case, trained on the whole corpus",
    ),
    "test_local_day.py::test_the_core_takes_a_day_with_local_day": (
        2,
        "parses every source file of the core",
    ),
    "test_main.py::test_check_schema_tells_whether_the_database_is_migrated": (
        2,
        "migrates an empty database to the newest revision",
    ),
    "test_main.py::test_check_schema_waits_for_the_migration": (
        2,
        "migrates an empty database to the newest revision",
    ),
    "test_main.py::test_migrate_sets_up_an_empty_sqlite_database": (
        2,
        "migrates an empty database to the newest revision",
    ),
    "test_main.py::test_the_api_serves_health_and_stops_on_sigterm": (
        13,
        "starts the API as a process of its own",
    ),
    "test_main.py::test_the_worker_stops_cleanly_on_sigterm": (
        25,
        "migrates a database and starts the worker, each as a process of its own",
    ),
    "test_openapi.py::test_the_command_writes_the_document": (
        4,
        "builds the app and its OpenAPI document as the command does",
    ),
    "test_search_evaluation.py::test_the_fake_run_finds_by_words_and_writes_a_report": (
        9,
        "the search evaluation over the whole set",
    ),
    "test_who_and_when.py::test_no_text_carries_the_id_of_a_finding": (
        2,
        "reads every tracked text of the repository",
    ),
    "test_worker_only_settings.py::"
    "test_every_adapter_built_from_the_settings_shows_in_what_the_api_or_the_worker_holds": (
        6,
        "builds the containers of the API and of the worker from two sets of settings",
    ),
}
"""The seconds each may take, and what it does that takes them. A key is the id of a test below
`tests/unit/`, or its beginning up to a file, a class or a function (for all its cases): the
longest key that fits a test counts."""
