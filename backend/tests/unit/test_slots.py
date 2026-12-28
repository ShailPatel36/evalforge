import os
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize("slot,ok", [("14", True), ("15", False), ("20", False), ("-1", False)])
def test_only_slots_with_their_own_redis_database_are_allowed(slot, ok):
    """Slot 15 would be Redis database 0, the development one, which the tests would then empty."""
    done = subprocess.run(
        [sys.executable, "-c", "import tests.conftest"],
        env=os.environ | {"EVALFORGE_TEST_SLOT": slot},
        cwd=Path(__file__).parents[2],
        capture_output=True,
        text=True,
    )
    assert (done.returncode == 0) is ok
    assert ok or "0 to 14" in done.stderr
