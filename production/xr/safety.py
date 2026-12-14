"""Hard research-only guard. Called at every entry point; the project contains no order code, and this refuses to
run if the configuration was edited to allow live trading."""

from xr.config import Settings

FORBIDDEN_MT5_CALLS = ("order_send", "order_check", "positions_get", "Buy", "Sell")


class SafetyError(RuntimeError):
    pass


def assert_research_only(settings: Settings) -> None:
    s = settings["safety"]
    if s.get("LIVE_TRADING") is not False or s.get("allow_broker_orders") is not False:
        raise SafetyError("LIVE_TRADING must be false: XAUUSD AI RESEARCH never trades")
