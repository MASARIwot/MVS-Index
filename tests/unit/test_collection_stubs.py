import pytest

from mvs_index.collection.stubs import default_stub_collectors


@pytest.mark.asyncio
async def test_stub_collectors_do_not_call_live_sources() -> None:
    results = [await collector.collect() for collector in default_stub_collectors()]
    assert results == [
        "prices:stub",
        "fx:stub",
        "news:stub",
        "anilist:stub",
        "steam:stub",
    ]
