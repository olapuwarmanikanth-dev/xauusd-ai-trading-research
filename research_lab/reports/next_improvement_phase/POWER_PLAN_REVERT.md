# Temporary Windows power plan change (operator-approved 2026-12-08)

- Before: Balanced  381b4222-f694-41f0-9685-ff5bb260df2e (active), the only plan.
- Now:    High performance 9f7e6cd2-d820-43dd-ac9f-facb16bf4c22 (created with powercfg -duplicatescheme, AC min CPU 100 %).
- Balanced plan itself was NOT modified.
- REVERT when the NEXT phase is complete (operator: "complete ainaka as it is cheseyandi"):
    powercfg /setactive 381b4222-f694-41f0-9685-ff5bb260df2e
    powercfg /delete 9f7e6cd2-d820-43dd-ac9f-facb16bf4c22

- REVERTED 2026-12-09: Balanced plan active again; High performance plan deleted. Scheduled task XAU_NEXT_Research_Queue DISABLED (not deleted).
