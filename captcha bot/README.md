# Telegram captcha bot

The bot asks the user to solve a captcha (e.g. math, reverse word, emoji count). After passing it, the bot sends links and states that they are **valid for 60 seconds**.

## Setup

1. Install dependencies:

```bash
pip install -r requirements.txt
```

2. Create a bot in Telegram via [@BotFather](https://t.me/BotFather) and get the token.

3. Copy `config.example.py` to `config.py`, then set:
   - **BOT_TOKEN** — token from BotFather;
   - **TELEGRAM_INVITE_CHAT_IDS** — list of group/channel IDs to create **temporary invite links** (one per user, 60 s, single-use). Bot must be admin with “Invite Users”. Leave `[]` to use static **LINKS** instead.
   - **LINKS** — static URLs (used only if `TELEGRAM_INVITE_CHAT_IDS` is empty).
   - **LINKS_VALID_SECONDS** — link validity and countdown length (default 60).

**How to get a chat ID** (for groups/channels): add [@userinfobot](https://t.me/userinfobot) or [@getidsbot](https://t.me/getidsbot) to the group, or use the value from the group link (e.g. `t.me/c/1234567890/1` → chat id is `-1001234567890`).

## Run

```bash
python bot.py
```

## How it works

- User sends `/start` → bot sends a captcha (e.g. "What is 7 + 5?", or "Type 'hello' backwards", etc.).
- User has **30 seconds** to answer. Wrong answer uses one of 3 attempts; then a new captcha is shown.
- After a correct answer, the bot sends the links. The message shows a **live countdown** (🕐 60 → 59 → … → 0) and then “Links expired.” If you set **TELEGRAM_INVITE_CHAT_IDS**, the bot creates real temporary invite links for those chats (expire in 60 s, one-time use).

Captcha types: math, reverse word, first letters, emoji count, riddle, number sequence, sort digits, or button choice.
