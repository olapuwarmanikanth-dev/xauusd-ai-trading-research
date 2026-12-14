"""Operator alerts (2026-12-09, audit must-have 4): local file always, Telegram only via env variables."""
import json

from xr import alerts


def _ev(root, n, kind="opened"):
    for i in range(n):
        alerts.emit(root, kind, {"strategy": "ichimoku H4", "side": -1, "fill": 3750.0 + i, "stop": 3800,
                                 "target": 3600, "lots": 0.05}, "INFO", mode="paper")


def _old(root, n, hours=5):
    import datetime as dt
    f = root / "logs" / "notifications.jsonl"
    f.parent.mkdir(parents=True, exist_ok=True)
    ts = (dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=hours)).isoformat(timespec="seconds")
    with open(f, "a", encoding="utf-8") as h:
        for i in range(n):
            h.write(json.dumps({"ts_utc": ts, "mode": "paper", "kind": "opened", "severity": "INFO",
                                "strategy": "old", "side": 1}) + chr(10))


def test_first_run_skips_old_history_then_forwards_new_lines(tmp_path, monkeypatch):
    # RESEARCH 2026-12-10: old history (> 1 h) is not flooded; see test_first_run_delivers_fresh_lines for the fix
    monkeypatch.setenv("XAU_TG_BOT_TOKEN", "x")
    monkeypatch.setenv("XAU_TG_CHAT_ID", "1")
    _old(tmp_path, 3)
    sent = []
    assert alerts.deliver(tmp_path, lambda m: sent.append(m) or True)["new"] == 0          # old history
    _ev(tmp_path, 2)
    r = alerts.deliver(tmp_path, lambda m: sent.append(m) or True)
    assert r["new"] == 2 and r["sent"] == 2 and "PAPER OPENED ichimoku H4 SELL" in sent[0]
    assert alerts.deliver(tmp_path, lambda m: sent.append(m) or True)["new"] == 0          # nothing twice
    md = (tmp_path / "logs" / "ALERTS.md").read_text(encoding="utf-8")
    assert md.count("PAPER OPENED") == 2


def test_offline_keeps_alerts_pending_and_retries_without_md_duplicates(tmp_path, monkeypatch):
    monkeypatch.setenv("XAU_TG_BOT_TOKEN", "x")
    monkeypatch.setenv("XAU_TG_CHAT_ID", "1")
    alerts.deliver(tmp_path)                                     # initialise
    _ev(tmp_path, 2)
    r = alerts.deliver(tmp_path, lambda m: False)
    assert r["sent"] == 0 and r["pending"] == 2
    got = []
    r = alerts.deliver(tmp_path, lambda m: got.append(m) or True)
    assert r["sent"] == 2 and len(got) == 2
    assert (tmp_path / "logs" / "ALERTS.md").read_text(encoding="utf-8").count("PAPER OPENED") == 2


def test_without_env_variables_nothing_is_sent_but_file_is_written(tmp_path, monkeypatch):
    monkeypatch.delenv("XAU_TG_BOT_TOKEN", raising=False)
    monkeypatch.delenv("XAU_TG_CHAT_ID", raising=False)
    alerts.deliver(tmp_path)
    _ev(tmp_path, 1, kind="emergency_flatten")
    called = []
    r = alerts.deliver(tmp_path, lambda m: called.append(m) or True)
    assert r["telegram"] is False and called == [] and r["new"] == 1
    assert "emergency_flatten" in (tmp_path / "logs" / "ALERTS.md").read_text(encoding="utf-8")


def test_doctor_messages_are_deduplicated(tmp_path):
    assert alerts.emit_dedup(tmp_path, "bug", "data file damaged X", "CRITICAL")
    assert not alerts.emit_dedup(tmp_path, "bug", "data file damaged X", "CRITICAL")
    assert alerts.emit_dedup(tmp_path, "bug", "another problem", "CRITICAL")
    lines = (tmp_path / "logs" / "notifications.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(x)["text"] for x in lines] == ["data file damaged X", "another problem"]


def test_backlog_is_summarised(tmp_path, monkeypatch):
    monkeypatch.setenv("XAU_TG_BOT_TOKEN", "x")
    monkeypatch.setenv("XAU_TG_CHAT_ID", "1")
    alerts.deliver(tmp_path)
    _ev(tmp_path, 30)
    got = []
    alerts.deliver(tmp_path, lambda m: got.append(m) or True)
    assert len(got) == alerts.MAX_BATCH and "30 alerts" in got[0]


def test_token_never_written_to_disk(tmp_path, monkeypatch):
    monkeypatch.setenv("XAU_TG_BOT_TOKEN", "SECRET123")
    monkeypatch.setenv("XAU_TG_CHAT_ID", "1")
    alerts.deliver(tmp_path)
    _ev(tmp_path, 1)
    alerts.deliver(tmp_path, lambda m: False)
    for f in (tmp_path / "logs").iterdir():
        assert "SECRET123" not in f.read_text(encoding="utf-8")


def test_first_run_delivers_fresh_lines(tmp_path, monkeypatch):
    """RESEARCH 2026-12-10 first-run defect: a line written just before the first delivery must not be swallowed."""
    monkeypatch.setenv("XAU_TG_BOT_TOKEN", "x")
    monkeypatch.setenv("XAU_TG_CHAT_ID", "1")
    _old(tmp_path, 2)
    alerts.emit(tmp_path, "trader_started", {"pid": 1}, "INFO")
    sent = []
    r = alerts.deliver(tmp_path, lambda m: sent.append(m) or True)
    assert r["new"] == 1 and len(sent) == 1 and "trader_started" in sent[0]
