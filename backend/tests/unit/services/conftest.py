import pytest

from tests.unit.services.classification_support import Seeded, seed
from tests.unit.services.support import World


@pytest.fixture
def world() -> World:
    return World()


@pytest.fixture
async def seeded(world: World) -> Seeded:
    """The master data of the classification's tests, stored in the world."""
    return await seed(world)
