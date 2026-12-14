"""READ-ONLY MT5 terminal readiness check (XM MT5 DEMO preparation, 2026-12-07).

Usage:  python scripts/mt5_readiness.py [--terminal PATH] [--expect-broker XM] [--report FILE]
Only these MetaTrader5 calls are used: initialize, terminal_info, account_info, symbol_info, symbol_select,
symbol_info_tick, last_error, shutdown. No order, position or history function is called. Passwords are never read
(the terminal keeps its own saved login); the account login number and server name are shown, nothing else."""

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

SEARCH = [Path(r"C:\Program Files"), Path(r"C:\Program Files (x86)"), Path.home() / "AppData" / "Local" / "Programs"]


def installed_terminals() -> list:
    out = []
    for base in SEARCH:
        if base.exists():
            for d in base.iterdir():
                exe = d / "terminal64.exe"
                if d.is_dir() and exe.exists():
                    out.append(str(exe))
    return out


def running_terminals() -> list:
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Get-Process terminal64 -ErrorAction SilentlyContinue | ForEach-Object { $_.Path }"],
                       capture_output=True, text=True)
    return [x.strip() for x in r.stdout.splitlines() if x.strip()]


def check(terminal: str, expect: str) -> dict:
    res = {"checked_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "terminal": terminal, "items": []}

    def item(name, ok, detail=""):
        res["items"].append({"check": name, "result": "PASS" if ok else "FAIL", "detail": detail})
        return ok

    inst = installed_terminals()
    run = running_terminals()
    is_broker = expect.lower() in terminal.lower()
    item(f"{expect} MT5 Desktop installed", any(expect.lower() in x.lower() for x in inst),
         f"installed terminals: {inst}")
    item(f"{expect} MT5 Desktop running", any(expect.lower() in x.lower() for x in run), f"running: {run}")
    try:
        import MetaTrader5 as mt5
        item("Python MetaTrader5 package", True, f"version {mt5.__version__}")
    except ImportError as e:
        item("Python MetaTrader5 package", False, str(e))
        return res
    if not Path(terminal).exists():
        item("terminal path exists", False, terminal)
        return res
    if not mt5.initialize(path=terminal):
        item("Python -> terminal connection", False, str(mt5.last_error()))
        return res
    try:
        ti = mt5.terminal_info()
        item("Python -> terminal connection", ti is not None, f"{ti.name if ti else ''} build {ti.build if ti else ''}")
        item("terminal connected to broker server", bool(ti and ti.connected), f"connected={getattr(ti, 'connected', None)}")
        item("terminal AutoTrading switch OFF (extra safety)", bool(ti) and not ti.trade_allowed,
             f"trade_allowed={getattr(ti, 'trade_allowed', None)} (informational: orders are disabled in code anyway)")
        ai = mt5.account_info()
        if ai is None:
            item("account logged in", False, str(mt5.last_error()))
            return res
        mode = {0: "DEMO", 1: "CONTEST", 2: "REAL"}.get(ai.trade_mode, str(ai.trade_mode))
        item("account logged in", True, f"login {ai.login}, server {ai.server}, company {ai.company}")
        item(f"broker is {expect}", expect.lower() in (ai.company + ai.server).lower(), f"company '{ai.company}'")
        item("account is DEMO (trade_mode from terminal)", ai.trade_mode == mt5.ACCOUNT_TRADE_MODE_DEMO, mode)
        item("account details readable", True, f"currency {ai.currency}, balance {ai.balance}, equity {ai.equity}, "
                                               f"leverage 1:{ai.leverage}")
        sym = "XAUUSD"
        si = mt5.symbol_info(sym)
        if si is None:                                          # some brokers add a suffix (e.g. GOLD, XAUUSD.)
            cands = [n for n in ("GOLD", "XAUUSD.", "XAUUSDm", "XAUUSD#") if mt5.symbol_info(n) is not None]
            item("XAUUSD symbol available", False, f"not found; alternatives present: {cands}")
            return res
        mt5.symbol_select(sym, True)
        si = mt5.symbol_info(sym)
        item("XAUUSD symbol available", True, si.description)
        spec = {k: getattr(si, k) for k in ("digits", "point", "trade_contract_size", "volume_min", "volume_max",
                                            "volume_step", "trade_tick_size", "trade_tick_value", "trade_stops_level",
                                            "trade_freeze_level", "trade_mode", "swap_long", "swap_short",
                                            "swap_mode", "swap_rollover3days", "currency_profit", "spread",
                                            "spread_float")}
        res["spec"] = spec
        item("XAUUSD trade_mode allows trading (4 = full)", si.trade_mode == 4, f"trade_mode {si.trade_mode}")
        t1 = mt5.symbol_info_tick(sym)
        time.sleep(5)
        t2 = mt5.symbol_info_tick(sym)
        ok_q = t1 is not None and t1.bid > 0 and t1.ask > t1.bid
        item("bid / ask valid", ok_q, f"bid {t1.bid} ask {t1.ask} spread ${t1.ask - t1.bid:.2f}" if t1 else "no tick")
        age = time.time() - t2.time if t2 else 1e9
        moving = t2 is not None and (t2.time_msc != t1.time_msc or age < 120)
        item("live market data updating", moving, f"last tick age ~{age:.0f} s (server-time offset ignored)"
                                                   f"; ticks changed: {t2.time_msc != t1.time_msc if t2 else None}")
    finally:
        mt5.shutdown()
    res["is_expected_broker_terminal"] = is_broker
    return res


def to_md(r: dict, expect: str) -> str:
    L = [f"# {expect} MT5 DEMO readiness report (read-only)", "",
         f"Checked {r['checked_utc']} on terminal `{r['terminal']}`. No order / position / history function was called;",
         "DEMO execution stays DISABLED; LIVE_TRADING = false; no password was read or stored.", "",
         "| Check | Result | Detail |", "|---|---|---|"]
    L += [f"| {i['check']} | {i['result']} | {i['detail']} |" for i in r["items"]]
    if r.get("spec"):
        L += ["", "## XAUUSD specification (as reported by the terminal)", "", "| Field | Value |", "|---|---|"]
        L += [f"| {k} | {v} |" for k, v in r["spec"].items()]
    return "\n".join(L) + "\n"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--terminal")
    ap.add_argument("--expect-broker", default="XM")
    ap.add_argument("--report")
    a = ap.parse_args()
    term = a.terminal or next((x for x in running_terminals() + installed_terminals()
                               if a.expect_broker.lower() in x.lower()), None)
    if term is None:
        r = {"checked_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "terminal": "(none found)",
             "items": [{"check": f"{a.expect_broker} MT5 Desktop installed", "result": "FAIL",
                        "detail": f"installed terminals: {installed_terminals()}"},
                       {"check": f"{a.expect_broker} MT5 Desktop running", "result": "FAIL",
                        "detail": f"running: {running_terminals()}"}]}
        try:
            import MetaTrader5 as mt5
            r["items"].append({"check": "Python MetaTrader5 package", "result": "PASS", "detail": f"version {mt5.__version__}"})
        except ImportError as e:
            r["items"].append({"check": "Python MetaTrader5 package", "result": "FAIL", "detail": str(e)})
    else:
        r = check(term, a.expect_broker)
    if a.report:
        Path(a.report).write_text(to_md(r, a.expect_broker), encoding="utf-8")
    print(json.dumps(r, indent=1, default=str))
    sys.exit(0 if all(i["result"] == "PASS" for i in r["items"]) else 1)
