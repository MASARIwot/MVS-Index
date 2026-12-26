import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_market_history_uses_stored_sessions() -> None:
    node = shutil.which("node")
    assert node, "node is required to check market history helpers"
    result = subprocess.run(
        [node, str(ROOT / "tests/unit/market_history_helpers.js")],
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr or result.stdout
    assert "market history helpers ok" in result.stdout
