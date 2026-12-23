from __future__ import annotations

import json

from mvs_index.collection.errors import ProviderError
from mvs_index.collection.ports import TextFetcher

STEAM_PLAYERS_URL = (
    "https://api.steampowered.com/ISteamUserStats/GetNumberOfCurrentPlayers/v1/"
)


def parse_steam_players(payload: str) -> int:
    try:
        body = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise ProviderError("steam returned invalid JSON") from exc
    response = body.get("response") if isinstance(body, dict) else None
    if not isinstance(response, dict):
        raise ProviderError("steam returned an unusable payload")
    if response.get("result") != 1:
        raise ProviderError("steam returned no current player count")
    count = response.get("player_count")
    if isinstance(count, bool) or not isinstance(count, int) or count < 0:
        raise ProviderError("steam player count is not numeric")
    return count


class SteamCurrentPlayersProvider:
    """Current Steam player count. The public endpoint has no history to backfill."""

    name = "steam"

    def __init__(self, fetcher: TextFetcher, base_url: str = STEAM_PLAYERS_URL) -> None:
        self._fetcher = fetcher
        self._base_url = base_url

    async def current_players(self, app_id: str) -> int:
        if not app_id.isdigit():
            raise ProviderError(f"steam app id is not numeric: {app_id}")
        url = f"{self._base_url}?appid={app_id}"
        payload = await self._fetcher.get_text(url)
        return parse_steam_players(payload)
