"""No operation reads one query parameter name twice over its dependencies: FastAPI would give
each of them the same value, and the OpenAPI document would name it once."""

from collections import Counter

from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute, iter_route_contexts

from tests.unit.adapters.rest.support import Api


def _query_names(dependant: Dependant) -> list[str]:
    """The names of the query parameters of `dependant` and of every dependency below it."""
    names = [param.alias for param in dependant.query_params]
    for dependency in dependant.dependencies:
        names += _query_names(dependency)
    return names


def test_no_operation_reads_a_query_name_twice(api: Api) -> None:
    operations = [
        context
        for context in iter_route_contexts(api.app.routes)
        if isinstance(context.original_route, APIRoute)
    ]
    assert len(operations) > 150
    twice = [
        (sorted(context.methods or ()), context.path_format, name)
        for context in operations
        for name, count in Counter(_query_names(context.dependant)).items()
        if count > 1
    ]
    assert twice == []
