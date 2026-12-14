# Boot auto-start plan (2026-12-10; PLAN ONLY, nothing changed; needs separate operator approval)

**Problem.** `XAU_AI_PaperTrader` starts **at logon**. After a power cut or a forced Windows Update reboot, nothing runs until someone logs on. The MT5 terminal (the data source) also needs a logged-on desktop session.

## Recommended option: auto-logon + existing logon task (least change)

1. **BIOS:** set "Restore on AC Power Loss" = Power On. The PC then boots by itself when power returns. This is a manual step in the BIOS menu.
2. **Windows auto-logon** for user `<USER>`:
   - use Microsoft's **Sysinternals Autologon** tool, which stores the password encrypted (LSA secret);
   - **never** put the password in plain text, a script or the registry.
   - The operator does this personally; Claude never handles the password.
3. **MT5 terminal:** add it to Startup (shell:startup shortcut, `/portable` if used) so it logs into the demo-data account at logon.
4. **Unchanged:** the existing tasks are already logon / scheduled: PaperTrader at logon, Doctor every 30 min, Shadow every 4 h.
5. **Lock screen:** after auto-logon, lock the session with Win+L. Tasks keep running while the screen is locked.

**Safety checks after the first unattended reboot test:**
- `python main.py paper status` shows a new pid, `open` equal to the DB open orders, and decisions WAIT;
- `logs/ALERTS.md` shows `trader_started` (previous_exit UNCLEAN after a power cut, which is expected);
- the Doctor data check is clean.

## Alternative: task "At startup" + "Run whether user is logged on or not"

- No auto-logon is needed.
- **But:**
  - MT5 cannot run without a desktop session, so the feed fails. The trader would only WAIT on feed errors.
  - It needs the account password stored in Task Scheduler.

Not recommended while MT5 is the data source.

## Not covered by software

UPS (for clean shutdown), internet uptime and an off-machine backup. See `OPERATIONS_REQUIREMENTS.md`.
