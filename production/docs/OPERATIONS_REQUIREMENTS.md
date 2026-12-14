# Operations requirements for unattended running (2026-12-10, documentation only; nothing changed)

**Current machine (verified):**
- Windows 10, i5, 8 GB RAM.
- Sleep: never (AC and DC standby timeout 0).
- `XAU_AI_PaperTrader` starts **at logon** (`pythonw main.py papertrade`). `XAU_AI_Doctor` and `XAU_NEXT_Shadow_Forward` are scheduled.

## What the software already handles (tested)

| Capability | Status |
|---|---|
| Restart recovery | PASS. The trader restores the broker and positions from the DB, replays missed M1 bars, gives each position its true SL / TP, and never decides twice on the same bar. |
| Duplicate orders | PASS. Client-id uniqueness plus reconcile-before-trade. |
| Single instance | PASS. Lock file. |
| Data gap while a position is open | PASS. New entries are blocked until the operator resolves the gap. |
| Interrupted writes | PASS. Atomic writes with a `.prev` fallback. |
| Internal corruption | Research fix only (see the reliability lab). |
| Loop errors | PASS. The loop continues; after 20 errors in a row it exits and the Doctor restarts it. |

## What the hardware and OS must provide (NOT in software)

| Requirement | Why | Status |
|---|---|---|
| **UPS** (≥ 15 min, plus auto-shutdown via USB) | The 2026-12-08 power cut left six zero-filled parquet files. A UPS turns a power cut into a clean shutdown. | Not present (to the operator's knowledge) |
| **Auto-start after power loss** | The trader runs only after someone logs on. Options: BIOS "restore on AC power loss" + Windows auto-logon, or change the task to "at startup" (needs operator approval: a production task change). | NOT DONE |
| **Stable internet** | The feed and MT5 need it. Outages are handled: entries are blocked on a gap, and SL / TP are applied at the true bar on replay. | External |
| **MT5 terminal running and logged in** | It is the data source. A disconnect means feed errors and no new decisions. | External |
| **Off-machine backup** | Backups are currently on the same disk. A disk failure would lose both the data and the backups. | NOT DONE (needs an operator choice: USB disk or free cloud folder) |
| **Windows updates** | Forced reboots stop the trader until logon. Set active hours and pause updates during trading weeks. | Operator |
| **VPS (optional, later)** | 24/5 uptime without a home PC. It costs money, so it needs an operator decision. It is only worth it at the DEMO / LIVE stage. | Not needed for PAPER |

**Rule.** If any of these fails, the agent must WAIT, never guess. Software can only make a power or internet failure safe; it cannot make it harmless.
