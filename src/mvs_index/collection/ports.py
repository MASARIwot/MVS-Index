from typing import Protocol


class Collector(Protocol):
    """One collection source. The worker depends on this interface, not a vendor SDK."""

    name: str

    async def collect(self) -> str:
        """Collect one batch and return a short status string."""
