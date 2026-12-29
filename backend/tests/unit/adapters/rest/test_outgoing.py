"""The requests Lekto sends, in the OpenAPI document (`webhooks`)."""

from tests.api_breaks import uses
from tests.unit.adapters.rest.support import Api

MAY_LACK = {
    "EventBody": {"date", "day", "document"},
    "ListedField": {"choices", "description"},
    "RuleAskBody": {"document", "steps"},
    "RuleSendBody": {"document"},
}
"""What a request leaves out: the document of a body `thin`, and what only some have."""


def test_the_contract_describes_every_request_lekto_sends(api: Api) -> None:
    schema = api.app.openapi()
    webhooks = schema["webhooks"]
    assert set(webhooks) == {
        "events",
        "rule.send",
        "rule.ask",
        "external.propose",
        "external.extract",
    }
    for name, item in webhooks.items():
        operation = item["post"]
        body = operation["requestBody"]["content"]["application/json"]["schema"]
        assert body["$ref"].startswith("#/components/schemas/"), name
        assert set(operation["responses"]) == {"2XX"}, name
        headers = {parameter["name"] for parameter in operation["parameters"]}
        assert {"webhook-id", "webhook-timestamp", "webhook-signature"} <= headers, name
        if name in ("rule.ask", "external.propose", "external.extract"):
            assert {"lekto-task-id", "lekto-callback", "lekto-task-token"} <= headers, name
    components = schema["components"]["schemas"]
    assert components["ProposeContext"]["properties"]["contract"]["const"] == "propose-ext-1"
    assert "webhook.test" in components["EventBody"]["properties"]["type"]["enum"]


def test_a_request_requires_every_field_it_always_has(api: Api) -> None:
    schema = api.app.openapi()
    _, sent = uses({**schema, "paths": {}})
    schemas = schema["components"]["schemas"]

    def fields(name: str) -> set[str]:
        return set(schemas[name].get("properties", {}))

    lacking = {
        name: missing
        for name in sent
        if (missing := fields(name) - set(schemas[name].get("required", [])))
    }
    assert lacking == MAY_LACK, "no default at a field that is always sent"
