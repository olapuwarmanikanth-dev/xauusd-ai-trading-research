"""Operator alerts (2026-12-09, audit must-have 4).

Every event goes to logs/notifications.jsonl (the trader already writes opened / closed / emergency / health /
snapshot events there; the Doctor now adds restarts, repairs, bugs and critical risk events).
deliver() forwards NEW lines to:
  1. logs/ALERTS.md            - always (human-readable, newest last)
  2. Telegram                  - ONLY when the operator sets the environment variables XAU_TG_BOT_TOKEN and
                                  XAU_TG_CHAT_ID (never stored in code, config or logs; the token is never printed).
Offline / send failure -> the line stays pending and is retried on the next call (nothing is lost).
Never raises: an alert problem must never stop trading or the Doctor."""

import json
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

ICON = {"CRITICAL": "🔴", "ERROR": "🔴", "WARNING": "🟠", "INFO": "🟢"}
DEDUP_HOURS = 6          # the same Doctor message is sent at most once per 6 h
MAX_BATCH = 20           # a larger backlog is summarised in one message
FIRST_RUN_LOOKBACK_H = 1  # RESEARCH 2026-12-10: first run delivers lines from the last hour (was: swallowed them)


def _files(root):
    lg = Path(root) / "logs"
    return lg / "notifications.jsonl", lg / "alerts_state.json", lg / "ALERTS.md", lg / "alerts.lock"


def append_line(f, obj: dict) -> None:
    """RESEARCH 2026-12-10: one JSON line appended under an exclusive lock (logs/notifications.lock).
    Windows emulates O_APPEND as seek-to-end + write, so two unlocked writers (trader thread, Doctor process) can
    overwrite each other's line - the lab lost 2-3 of 200 concurrent lines. If the lock cannot be taken within ~10 s
    the line is still written unlocked (losing an alert is worse than a rare overlap). Raises on I/O errors."""
    f = Path(f)
    f.parent.mkdir(parents=True, exist_ok=True)
    data = (json.dumps(obj, default=str) + "\n").encode("utf-8")
    lk = None
    try:
        import msvcrt
        lk = open(f.with_suffix(".lock"), "a+b")
        lk.seek(0)
        msvcrt.locking(lk.fileno(), msvcrt.LK_LOCK, 1)
    except Exception:  # noqa: BLE001 - no lock available -> write anyway
        if lk:
            lk.close()
        lk = None
    try:
        with open(f, "ab") as h:
            h.write(data)
    finally:
        if lk:
            try:
                import msvcrt
                lk.seek(0)
                msvcrt.locking(lk.fileno(), msvcrt.LK_UNLCK, 1)
            finally:
                lk.close()


def emit(root, kind: str, payload: dict, severity: str = "WARNING", mode: str = "system") -> None:
    try:
        append_line(_files(root)[0], {"ts_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"), "mode": mode,
                                      "kind": kind, "severity": severity, **payload})
    except Exception:  # noqa: BLE001
        pass


def emit_dedup(root, kind: str, text: str, severity: str = "WARNING") -> bool:
    """Doctor events: emitted only if the same kind+text was not emitted in the last DEDUP_HOURS."""
    try:
        st_f = Path(root) / "logs" / "alerts_seen.json"       # separate from the delivery offset (no race)
        st = json.loads(st_f.read_text(encoding="utf-8")) if st_f.exists() else {}
        seen = st.setdefault("seen", {})
        key, nowt = f"{kind}|{text}"[:300], time.time()
        if nowt - seen.get(key, 0) < DEDUP_HOURS * 3600:
            return False
        seen[key] = nowt
        st["seen"] = {k: v for k, v in seen.items() if nowt - v < 7 * 86400}
        _save(st_f, st)
        emit(root, kind, {"text": text}, severity)
        return True
    except Exception:  # noqa: BLE001
        return False


def _first_recent_offset(nf, hours) -> int:
    """Byte offset of the first complete line whose ts_utc is within the last `hours` (file end if none)."""
    cut = datetime.now(timezone.utc).timestamp() - hours * 3600
    pos = 0
    with open(nf, "rb") as h:
        for b in h:
            if not b.endswith(b"\n"):
                break
            try:
                ts = datetime.fromisoformat(json.loads(b.decode("utf-8"))["ts_utc"]).timestamp()
            except Exception:  # noqa: BLE001 - an unreadable line is delivered (it may be the important one)
                return pos
            if ts >= cut:
                return pos
            pos += len(b)
    return pos


def _save(path, obj):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(json.dumps(obj), encoding="utf-8")
    os.replace(tmp, path)


# operator 2026-12-13: Telegram carries ONLY trade messages (V7 style) + the few problems that stop trading. Every
# other line (started / stopped, Doctor, data fallback, ...) still goes to logs/ALERTS.md, never to Telegram.
TELEGRAM_KINDS = {"opened", "closed", "old_signal", "personal_opened", "personal_closed",
                  "demo_guard_refused", "demo_guard_ok", "risk_halt", "risk_halt_cleared", "emergency_flatten"}
SIDE = {1: "BUY", -1: "SELL"}
WHY = {"SL": "SL hit", "TP": "TP hit", "stop_out": "broker stop-out", "EXPIRE": "max hold time - closed at market",
       "day_end": "day end close", "EMERGENCY_STOP": "emergency stop"}


def telegram_wanted(e: dict) -> bool:
    # operator 2026-12-14: only the best strategy's calls (DEMO) - PAPER trade lines stay in ALERTS.md only
    if e.get("kind") in ("opened", "closed", "old_signal") and e.get("mode") != "demo":
        return False
    if e.get("kind") == "personal_error":
        return e.get("severity") == "CRITICAL"
    return e.get("kind") in TELEGRAM_KINDS


def _ist(ts) -> str:
    try:
        t = pd.Timestamp(ts)
        t = t.tz_localize("UTC") if t.tzinfo is None else t
        return (t.tz_convert("Asia/Kolkata")).strftime("%d %b %Y, %I:%M %p IST")
    except Exception:  # noqa: BLE001
        return str(ts)[:16]


def _mt5(ts) -> str:
    """The same instant as the MT5 chart shows it (MetaQuotes-Demo server clock = EET with EU DST)."""
    try:
        t = pd.Timestamp(ts)
        t = t.tz_localize("UTC") if t.tzinfo is None else t
        return "MT5 chart time: " + t.tz_convert("Europe/Athens").strftime("%Y.%m.%d %H:%M")
    except Exception:  # noqa: BLE001
        return ""


def _day_end_ist(ts) -> str:
    """[PERSONAL SETUP] day-end close = 22:55 server (EET / EU DST) of that broker day, shown in IST (DST-safe)."""
    try:
        t = pd.Timestamp(ts)
        t = t.tz_localize("UTC") if t.tzinfo is None else t
        srv = t.tz_convert("Europe/Athens")
        end = pd.Timestamp(f"{srv.date()} 22:55").tz_localize("Europe/Athens")
        return end.tz_convert("Asia/Kolkata").strftime("%I:%M %p IST")
    except Exception:  # noqa: BLE001
        return "broker day end"


def _tag(e: dict) -> str:
    acct = "DEMO" if e.get("mode") == "demo" else "PAPER"
    st = str(e.get("strategy") or "")
    name = st.replace("sr_break_retest H4", "SR-RETEST + ESP H4").replace("ema_stack_pullback", "ESP") if st else "XAU"
    return f"{'🟢' if acct == 'DEMO' else '🟠'} {name} ({acct})"


def _usd(v) -> str:
    try:
        v = float(v)
        return f"{'+' if v > 0 else '-' if v < 0 else ''}${abs(v):.2f}"
    except (TypeError, ValueError):
        return "-"


def format_line(e: dict) -> str:
    sev, kind, ts = e.get("severity", "INFO"), e.get("kind", "?"), e.get("ts_utc", "")
    acct = "DEMO" if e.get("mode") == "demo" else "PAPER"         # 2026-12-10: DEMO account trades say DEMO
    side = SIDE.get(e.get("side"), e.get("side"))
    lines = None
    if kind == "opened":
        lines = [f"{_tag(e)} NEW TRADE - XAUUSD {side} (unproven, not advice)",
                 f"Entry: {e.get('fill')}", f"SL: {e.get('stop')}",
                 f"TP: {e.get('target') if e.get('target') is not None else 'none'}",
                 f"Lot: {e.get('lots')}",
                 f"Exit by: {_ist(e['expire'])} if SL / TP not hit" if e.get("expire") else "",
                 f"Time: {_ist(ts)}", _mt5(ts)]
    elif kind == "closed":
        lines = [f"{_tag(e)} TRADE CLOSED - XAUUSD {side}",
                 f"Reason: {WHY.get(e.get('reason'), e.get('reason') or '-')}",
                 f"Entry {e.get('entry')} -> Exit {e.get('exit')}" if e.get("entry") is not None else f"Exit {e.get('exit')}",
                 f"P/L: {_usd(e.get('pnl_usd'))}" + (f" (R {e.get('r')})" if e.get("r") is not None else ""),
                 f"Held: {e.get('holding_h')} h" if e.get("holding_h") is not None else "",
                 f"Closed: {_ist(ts)}", _mt5(ts)]
    elif kind == "old_signal":                                    # operator 2026-12-13, old project's OLD SIGNAL
        lines = [f"{_tag(e)} OLD SIGNAL (missed while system was off) - XAUUSD {side}",
                 f"Signal: {_ist(e.get('signal_close'))}",
                 f"Entry would have been ~{e.get('entry')}, SL {e.get('stop')}, TP {e.get('target')}",
                 f"Now: {e.get('now')}" if e.get("now") is not None else "",
                 "INFO ONLY - not a trade; do NOT enter now."]
    elif kind == "personal_opened":                               # operator 2026-12-13 [PERSONAL SETUP]
        lines = [f"🔵 [PERSONAL SETUP] NEW TRADE - XAUUSD {side} ({acct}, unproven, not advice)",
                 f"Entry: {e.get('fill')}", f"SL: {e.get('stop')} (day open)",
                 f"Trigger: {e.get('trigger')} (day open {e.get('level')} {'+' if e.get('side') == 1 else '-'} 10)",
                 f"TP: none - closes at day end ({_day_end_ist(ts)}) if SL is not hit",
                 f"Lot: {e.get('lots')}", f"Time: {_ist(ts)}", _mt5(ts)]
    elif kind == "personal_closed":
        pnl = e.get("pnl_usd")
        lines = [f"🔵 [PERSONAL SETUP] TRADE CLOSED - XAUUSD {side} ({acct})",
                 f"Reason: {WHY.get(e.get('reason'), e.get('reason') or '-')}",
                 f"Entry {e.get('entry')} -> Exit {e.get('exit')}",
                 f"P/L: {_usd(pnl)}" if isinstance(pnl, (int, float)) else "",
                 f"Closed: {_ist(ts)}", _mt5(ts)]
    elif kind == "personal_error":
        lines = [f"{ICON.get(sev, '⚪')} {e.get('text') or '[PERSONAL SETUP] problem'}", f"Time: {_ist(ts)}"]
    if lines is not None:
        return "\n".join(x for x in lines if x)[:900]
    rest = {k: v for k, v in e.items() if k not in ("ts_utc", "mode", "kind", "severity")}
    body = ("DEMO " if acct == "DEMO" else "") + f"{kind}: " + (rest.get("text") or json.dumps(rest, default=str))
    return f"{ICON.get(sev, '⚪')} XAU {sev} {ts[:16]}Z {body}"[:900]


def _telegram(text: str) -> bool:
    tok, chat = os.environ.get("XAU_TG_BOT_TOKEN"), os.environ.get("XAU_TG_CHAT_ID")
    if not (tok and chat):
        return True                                   # channel not configured -> nothing to send
    data = urllib.parse.urlencode({"chat_id": chat, "text": text}).encode()
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{tok}/sendMessage", data=data, timeout=8) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001 - offline / blocked: retry later; never log the URL (it holds the token)
        return False


def telegram_configured() -> bool:
    return bool(os.environ.get("XAU_TG_BOT_TOKEN") and os.environ.get("XAU_TG_CHAT_ID"))


def deliver(root, sender=None) -> dict:
    """Forward lines added since the last call. -> {'new': n, 'sent': n, 'pending': n, 'telegram': bool}."""
    sender = sender or _telegram
    nf, st_f, md, lock = _files(root)
    out = {"new": 0, "sent": 0, "pending": 0, "telegram": telegram_configured()}
    try:
        lock.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.close(fd)
        except FileExistsError:
            if time.time() - lock.stat().st_mtime < 120:
                return {**out, "skipped": "another delivery running"}
            lock.unlink(missing_ok=True)
            return deliver(root, sender)
        try:
            st = json.loads(st_f.read_text(encoding="utf-8")) if st_f.exists() else {}
            if not nf.exists():                      # nothing written yet: everything later is new
                if st.get("offset") is None:
                    st["offset"] = st["md_offset"] = 0
                    _save(st_f, st)
                return out
            size = nf.stat().st_size
            off = st.get("offset")
            if off is None or off > size:
                # RESEARCH 2026-12-10 (first-run defect): the old code jumped to the END of the file, so an alert
                # written just before the first delivery (e.g. the startup / crash alert itself) was never delivered.
                # Now: first run -> start at the first line of the last FIRST_RUN_LOOKBACK_H hours (old history is
                # still not flooded); file shrank (rotated / replaced) -> start at 0 and record it.
                if off is not None and off > size:
                    st["rotated_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
                    off = 0
                else:
                    off = _first_recent_offset(nf, FIRST_RUN_LOOKBACK_H)
                st["offset"] = st["md_offset"] = off
                _save(st_f, st)
            with open(nf, "rb") as h:
                h.seek(off)
                chunk = h.read()
            lines = chunk.split(b"\n")
            complete = lines[:-1]                     # a half-written last line waits for the next call
            events = []
            for b in complete:
                try:
                    events.append(json.loads(b.decode("utf-8")))
                except Exception:  # noqa: BLE001
                    events.append({"kind": "unreadable_line", "severity": "WARNING"})
            out["new"] = len(events)
            texts = [format_line(e) for e in events]
            tg = [format_line(e) for e in events if telegram_wanted(e)]      # operator 2026-12-13: trades only
            end = off + sum(len(b) + 1 for b in complete)
            md_off, pos, md_new = st.get("md_offset", off), off, []
            for b, t in zip(complete, texts):             # ALERTS.md gets each line once, even across retries
                if pos >= md_off:
                    md_new.append(t)
                pos += len(b) + 1
            if md_new:
                md.parent.mkdir(parents=True, exist_ok=True)
                with open(md, "a", encoding="utf-8") as h:
                    h.write("\n".join(f"- {t}" for t in md_new) + "\n")
            st["md_offset"] = max(md_off, end)
            _save(st_f, st)
            msgs = tg if len(tg) <= MAX_BATCH else \
                [f"XAU {len(tg)} messages (backlog); last {MAX_BATCH - 1} follow"] + tg[-(MAX_BATCH - 1):]
            if out["telegram"]:
                for i, m in enumerate(msgs):
                    if not sender(m):
                        out["pending"] = len(msgs) - i
                        break
                    out["sent"] += 1
            if out["pending"]:                        # keep everything for the retry (ALERTS.md may repeat it)
                return out
            st["offset"] = end
            st["last_delivery_utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
            _save(st_f, st)
            return out
        finally:
            lock.unlink(missing_ok=True)
    except Exception as e:  # noqa: BLE001
        return {**out, "error": type(e).__name__}
