"""What the tests of both evaluations share: a client that is closed, and a run that fails."""


class Closing:
    """A model client that says whether it was closed."""

    model = endpoint = "stand-in"

    def __init__(self) -> None:
        self.closed = False

    async def aclose(self) -> None:
        self.closed = True


async def broken(*args: object, **kwargs: object) -> None:
    raise RuntimeError("the run failed")
