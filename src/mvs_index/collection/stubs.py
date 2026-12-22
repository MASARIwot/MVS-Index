class StubCollector:
    """Placeholder collector used until live sources are wired."""

    def __init__(self, name: str) -> None:
        self.name = name

    async def collect(self) -> str:
        return f"{self.name}:stub"


def default_stub_collectors() -> list[StubCollector]:
    return [
        StubCollector("prices"),
        StubCollector("fx"),
        StubCollector("news"),
        StubCollector("anilist"),
        StubCollector("steam"),
    ]
