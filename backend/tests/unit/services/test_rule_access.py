"""Who may do what with a rule, the same on every way that asks: changing, switching, deleting
and exporting it as a preset need the right to change it; reading, applying and those four find
no deleted rule."""

from collections.abc import Awaitable, Callable
from typing import Any

import pytest

from lekto.core.domain.errors import ConflictError, NotFoundError, PermissionDeniedError
from lekto.core.domain.ids import DocumentId, RuleId, new_id
from lekto.core.domain.presets import PresetKind
from lekto.core.domain.reasons import Action, ReasonCode, because
from lekto.core.domain.rights import Actor, TokenRight
from lekto.core.domain.rules import ForceReview, RuleScope
from tests.unit.services.rules_support import RuleWorld, channel_api, definition, rule_world
from tests.unit.services.support import World
from tests.unit.services.test_presets import presets

REVIEW = definition("Check", channel_api(), ForceReview("check"))

type Way = Callable[[RuleWorld, Actor, RuleId], Awaitable[Any]]

MANAGING: dict[str, Way] = {
    "change": lambda r, actor, id: r.rules.change(actor, id, REVIEW),
    "switch": lambda r, actor, id: r.rules.set_enabled(actor, id, False),
    "export": lambda r, actor, id: presets(r.world).export(actor, PresetKind.RULE, id),
    "delete": lambda r, actor, id: r.rules.delete(actor, id),
}
"""The ways that need the right to change the rule."""

READING: dict[str, Way] = {
    "get": lambda r, actor, id: r.rules.get(actor, id),
    "preview": lambda r, actor, id: r.applications.preview(actor, id),
    "hits": lambda r, actor, id: r.applications.hits(actor, id, DocumentId(new_id())),
    "apply": lambda r, actor, id: r.applications.start(
        actor, id, version=1, documents=[DocumentId(new_id())]
    ),
}
"""The ways open to who sees the rule."""


@pytest.mark.parametrize("way", MANAGING.values(), ids=MANAGING)
async def test_a_global_rule_is_changed_by_an_admin_with_the_right_to_manage(
    world: World, way: Way
) -> None:
    r = await rule_world(world)
    user = await world.user()
    rule = await r.global_rule(REVIEW)

    with pytest.raises(PermissionDeniedError) as refused:
        await way(r, Actor(user.id), rule.id)
    assert refused.value.reason == because(
        ReasonCode.ADMINS_ONLY, action=Action.CHANGE_GLOBAL_RULES.value
    )
    without = Actor(r.admin.id, frozenset(TokenRight) - {TokenRight.ADMIN_MANAGE})
    with pytest.raises(PermissionDeniedError) as refused:
        await way(r, without, rule.id)
    assert refused.value.reason == because(
        ReasonCode.TOKEN_LACKS_RIGHT, right=TokenRight.ADMIN_MANAGE.value
    )
    await way(r, Actor(r.admin.id, frozenset({TokenRight.ADMIN_MANAGE})), rule.id)


@pytest.mark.parametrize("way", MANAGING.values(), ids=MANAGING)
async def test_the_rule_of_a_title_pattern_is_changed_by_nobody(world: World, way: Way) -> None:
    r = await rule_world(world)
    admin = Actor(r.admin.id)
    await world.master_data.create_document_type(admin, "Invoice", title_pattern="{{ filename }}")
    (rule,) = await r.rules.list_rules(admin)

    with pytest.raises(ConflictError) as refused:
        await way(r, admin, rule.id)
    assert refused.value.reason == because(ReasonCode.RULE_FOLLOWS_TYPE, type="Invoice")


@pytest.mark.parametrize("way", (MANAGING | READING).values(), ids=MANAGING | READING)
@pytest.mark.parametrize("scope", RuleScope)
async def test_a_deleted_rule_is_found_by_its_versions_only(
    world: World, scope: RuleScope, way: Way
) -> None:
    r = await rule_world(world)
    admin = Actor(r.admin.id)
    rule = await r.rules.create(admin, scope, REVIEW)
    await r.rules.delete(admin, rule.id)

    with pytest.raises(NotFoundError, match="rule"):
        await way(r, admin, rule.id)
    assert [version.number for version in await r.rules.versions(admin, rule.id)] == [1]
    assert (await r.rules.version(admin, rule.id, 1)).number == 1
