# Telegram alert setup (operator does every step; Claude never sees the token)

The code reads ONLY two Windows user environment variables: `XAU_TG_BOT_TOKEN` and `XAU_TG_CHAT_ID`. Nothing is stored in code, config or logs, and the token is never printed. Delivery failures are retried, and ALERTS.md is always written.

## 1. Create the bot (phone)

1. In Telegram, open **@BotFather** and send `/newbot`. Give it a name, e.g. "XAU Paper Alerts", and a username ending in `bot`.
2. BotFather replies with a **token** like `123456789:AA...`. Keep it private.
3. Open your new bot and send it any message, e.g. "hi". The bot cannot message you until you do this.

## 2. Find your chat ID (PC browser)

Open `https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates` (put your token in place of `<YOUR_TOKEN>`). In the reply, find `"chat":{"id":123456789,...}`. That number is your chat ID.

## 3. Set the two variables (your own PowerShell window, not Claude)

```powershell
[Environment]::SetEnvironmentVariable("XAU_TG_BOT_TOKEN", "<YOUR_TOKEN>", "User")
[Environment]::SetEnvironmentVariable("XAU_TG_CHAT_ID", "<YOUR_CHAT_ID>", "User")
```

## 4. Send ONE test message yourself (open a NEW PowerShell window so it sees the variables)

```powershell
cd <HOME>/XAUUSD_AI_RESEARCH
python -c "from xr import alerts; print('configured', alerts.telegram_configured()); print('sent', alerts._telegram('XAU PAPER alert test - delivery check'))"
```

Expected output: `configured True` and `sent True`, and the message arrives on your phone. The command prints only True or False, never the token.

## 5. After that

- **Who sends alerts:** the Doctor (a new process every 30 min) picks up the variables automatically and forwards pending alerts.
- **The running trader** sees them only after its next approved restart. Until then, its alerts reach your phone through the Doctor run, up to 30 min later.
- **Tell Claude "set, test OK" (or the error).** Alerts are then recorded as VERIFIED with the date.
- **To stop alerts:** delete both variables (same command with `$null` as the value).
