import pytest

from mvs_index.collection.stubs import default_stub_collectors


class _Session:
    pass


@pytest.mark.asyncio
async def test_stub_collectors_do_not_call_live_sources() -> None:
    session = _Session()
    results = [await collector.collect(session) for collector in default_stub_collectors()]
    assert results == [
        "prices:stub",
        "fx:stub",
        "news:stub",
        "anilist:stub",
        "steam:stub",
    ]
