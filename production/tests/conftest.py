import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


import subprocess as _sp  # noqa: E402

import pytest  # noqa: E402

_REAL_RUN = _sp.run


@pytest.fixture(autouse=True)
def _no_real_scheduled_tasks(monkeypatch):
    """2026-12-10 D2 (production incident): Doctor tests ran the REAL `schtasks /run XAU_AI_PaperTrader`, launching
    the production trader from the test suite. Tests may query tasks, never run / change / end / create / delete."""
    def guarded(args, *a, **k):
        if isinstance(args, (list, tuple)) and args and str(args[0]).lower().startswith("schtasks") and \
                any(str(x).lower() in ("/run", "/change", "/end", "/create", "/delete") for x in args):
            return _sp.CompletedProcess(args, 0, b"", b"")
        return _REAL_RUN(args, *a, **k)
    monkeypatch.setattr(_sp, "run", guarded)


@pytest.fixture(autouse=True)
def _no_real_telegram(monkeypatch):
    """2026-12-10: the operator's Telegram env vars are now set for real alerts. A test (also the Doctor's daily
    self-test) must never reach Telegram: notifications written by tests stay local files only."""
    for k in ("XAU_TG_BOT_TOKEN", "XAU_TG_CHAT_ID"):
        monkeypatch.delenv(k, raising=False)
