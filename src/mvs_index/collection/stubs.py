from sqlalchemy.ext.asyncio import AsyncSession


class StubCollector:
    """Placeholder collector used until a later issue wires this source."""

    def __init__(self, name: str) -> None:
        self.name = name

    async def collect(self, session: AsyncSession) -> str:
        del session
        return f"{self.name}:stub"


def default_stub_collectors() -> list[StubCollector]:
    return [
        StubCollector("prices"),
        StubCollector("fx"),
        StubCollector("news"),
        StubCollector("anilist"),
        StubCollector("steam"),
    ]
