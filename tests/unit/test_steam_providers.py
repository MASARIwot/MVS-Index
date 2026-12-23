from pathlib import Path

import pytest

from mvs_index.collection.errors import ProviderError
from mvs_index.collection.steam import SteamCurrentPlayersProvider, parse_steam_players
from tests.unit.fakes import FakeFetcher

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"


def test_steam_fixture_keeps_current_player_count() -> None:
    payload = (FIXTURES / "steam_players.json").read_text(encoding="utf-8")
    assert parse_steam_players(payload) == 18422


def test_steam_missing_result_is_rejected() -> None:
    payload = (FIXTURES / "steam_missing.json").read_text(encoding="utf-8")
    with pytest.raises(ProviderError):
        parse_steam_players(payload)


@pytest.mark.asyncio
async def test_steam_provider_asks_only_for_the_app_id() -> None:
    fetcher = FakeFetcher(
        {"appid=730": (FIXTURES / "steam_players.json").read_text(encoding="utf-8")}
    )
    count = await SteamCurrentPlayersProvider(fetcher).current_players("730")
    assert count == 18422
    assert fetcher.urls == [
        "https://api.steampowered.com/ISteamUserStats/GetNumberOfCurrentPlayers/v1/?appid=730"
    ]


@pytest.mark.asyncio
async def test_steam_provider_rejects_non_numeric_app_id() -> None:
    with pytest.raises(ProviderError):
        await SteamCurrentPlayersProvider(FakeFetcher({})).current_players("counter-strike")
