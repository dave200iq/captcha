"""
Telegram captcha bot.
User must solve a captcha within 30 seconds, then receives links (valid for 60 seconds).
Multiple captcha types: math, reverse word, first letters, emoji count, riddle, number sequence, buttons.
"""

import asyncio
import random
import logging
import time
from datetime import datetime, timezone, timedelta
from typing import Any

from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, LinkPreviewOptions
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    CallbackQueryHandler,
    ContextTypes,
    filters,
)

import config

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# user_id -> {type, question, answer, created_at, attempts}
pending_captcha: dict[int, dict[str, Any]] = {}

MAX_CAPTCHA_ATTEMPTS = 3
CAPTCHA_TIMEOUT = getattr(config, "CAPTCHA_TIMEOUT_SECONDS", 30)


def _is_captcha_expired(created_at: float) -> bool:
    return (time.time() - created_at) > CAPTCHA_TIMEOUT


def _normalize_answer(data: dict[str, Any], user_input: str) -> Any:
    """Normalize user answer for comparison with data['answer']."""
    raw = user_input.strip().replace(" ", "").lower()
    answer = data["answer"]
    if isinstance(answer, int):
        try:
            return int(raw)
        except ValueError:
            return None
    return raw


def _check_answer(data: dict[str, Any], normalized: Any) -> bool:
    correct = data["answer"]
    if isinstance(correct, int):
        return normalized is not None and normalized == correct
    return normalized == correct.lower()


# --- Captcha generators (each returns dict: type, question, answer, use_buttons) ---

def _captcha_math() -> dict[str, Any]:
    a = random.randint(1, 15)
    b = random.randint(1, 15)
    op = random.choice(["+", "-", "*"])
    if op == "+":
        result = a + b
        text = f"{a} + {b}"
    elif op == "-":
        a, b = max(a, b), min(a, b)
        result = a - b
        text = f"{a} − {b}"
    else:
        a, b = min(a, 5), min(b, 5)
        result = a * b
        text = f"{a} × {b}"
    return {"type": "math", "question": f"What is **{text}**?", "answer": result, "use_buttons": False}


def _captcha_reverse_word() -> dict[str, Any]:
    words = [("hello", "olleh"), ("world", "dlrow"), ("code", "edoc"), ("bot", "tob"), ("cat", "tac"), ("dog", "god")]
    word, reversed_word = random.choice(words)
    return {
        "type": "reverse",
        "question": f"Type the word **{word}** backwards (lowercase, no spaces).",
        "answer": reversed_word,
        "use_buttons": False,
    }


def _captcha_first_letters() -> dict[str, Any]:
    phrases = [
        ("Big Red Dog", "brd"),
        ("Hello World Wide", "hww"),
        ("United States America", "usa"),
        ("Good Morning Everyone", "gme"),
    ]
    phrase, letters = random.choice(phrases)
    return {
        "type": "letters",
        "question": f"Type the first letter of each word (one word, lowercase): **{phrase}**",
        "answer": letters,
        "use_buttons": False,
    }


def _captcha_emoji_count() -> dict[str, Any]:
    emojis = ["❤️", "⭐", "🔥", "👍", "🐱"]
    em = random.choice(emojis)
    n = random.randint(2, 5)
    return {
        "type": "emoji",
        "question": f"How many {em} emojis? Reply with a number.\n\n{em * n}",
        "answer": n,
        "use_buttons": False,
    }


def _captcha_riddle() -> dict[str, Any]:
    riddles = [
        ("How many legs does a spider have?", 8),
        ("How many days in a week?", 7),
        ("How many hours in a day?", 24),
        ("How many letters in 'hello'?", 5),
        ("How many sides does a square have?", 4),
    ]
    q, a = random.choice(riddles)
    return {"type": "riddle", "question": f"**{q}** (reply with a number)", "answer": a, "use_buttons": False}


def _captcha_missing_number() -> dict[str, Any]:
    step = random.choice([2, 3, 5])
    start = random.randint(1, 5)
    seq = [start, start + step, start + 2 * step]
    answer = start + 3 * step
    text = ", ".join(str(x) for x in seq)
    return {
        "type": "missing",
        "question": f"Continue the sequence (next number): **{text}, ?**",
        "answer": answer,
        "use_buttons": False,
    }


def _captcha_order() -> dict[str, Any]:
    nums = [random.randint(1, 9) for _ in range(3)]
    sorted_nums = sorted(nums)
    answer_str = "".join(str(x) for x in sorted_nums)
    text = ", ".join(str(x) for x in nums)
    return {
        "type": "order",
        "question": f"Sort in ascending order (digits in a row, no spaces): **{text}**",
        "answer": answer_str,
        "use_buttons": False,
    }


def _captcha_button() -> dict[str, Any]:
    a = random.randint(1, 10)
    b = random.randint(1, 10)
    result = a + b
    return {
        "type": "button",
        "question": f"Select the correct answer: **{a} + {b} = ?**",
        "answer": result,
        "use_buttons": True,
    }


CAPTCHA_GENERATORS = [
    _captcha_math,
    _captcha_reverse_word,
    _captcha_first_letters,
    _captcha_emoji_count,
    _captcha_riddle,
    _captcha_missing_number,
    _captcha_order,
    _captcha_button,
]


def generate_captcha() -> dict[str, Any]:
    """Return a random captcha (type, question, answer, use_buttons)."""
    return random.choice(CAPTCHA_GENERATORS)()


LINKS_VALID_SECONDS = getattr(config, "LINKS_VALID_SECONDS", 60)
TELEGRAM_INVITE_CHAT_IDS = getattr(config, "TELEGRAM_INVITE_CHAT_IDS", None) or []
LINK_LABELS = ["CHAT", "CHANNEL", "SERVICE"]  # labels for the 3 temporary invite links
ARTICLE_LINK = getattr(config, "ARTICLE_LINK", None) or ""


def _format_links_message(labeled_links: list[tuple[str, str]], seconds_left: int | None) -> str:
    """Build the links message with hyperlinks. labeled_links = [(label, url), ...]. seconds_left=None means expired."""
    links_text = "\n".join(f"[{label}]({url})" for label, url in labeled_links) if labeled_links else "No links."
    if seconds_left is not None:
        return (
            "✅ Captcha passed!\n\n"
            f"🕐 Links valid for **{seconds_left}** seconds — click before they expire:\n\n"
            f"{links_text}"
        )
    return (
        "✅ Captcha passed!\n\n"
        "🕐 Links expired.\n\n"
        f"{links_text}"
    )


async def _get_labeled_links(context: ContextTypes.DEFAULT_TYPE) -> list[tuple[str, str]]:
    """Return list of (label, url): 3 temporary invite links (CHAT, CHANNEL, SERVICE) + ARTICLE."""
    out: list[tuple[str, str]] = []
    if TELEGRAM_INVITE_CHAT_IDS:
        expire = datetime.now(timezone.utc) + timedelta(seconds=LINKS_VALID_SECONDS)
        for i, chat_id in enumerate(TELEGRAM_INVITE_CHAT_IDS):
            label = LINK_LABELS[i] if i < len(LINK_LABELS) else str(chat_id)
            try:
                link = await context.bot.create_chat_invite_link(
                    chat_id=chat_id,
                    expire_date=expire,
                    member_limit=1,
                )
                out.append((label, link.invite_link))
            except Exception as e:
                logger.warning("Failed to create invite link for %s: %s", chat_id, e)
    if ARTICLE_LINK:
        out.append(("ARTICLE", ARTICLE_LINK))
    return out if out else [("—", "No links configured.")]


LINKS_TIMER_STEP = 3  # Same as captcha: update every 3 sec to avoid Telegram edit limit


async def _countdown_edit(
    context: ContextTypes.DEFAULT_TYPE,
    chat_id: int,
    message_id: int,
    labeled_links: list[tuple[str, str]],
) -> None:
    """Edit the links message every LINKS_TIMER_STEP seconds to show countdown, then delete it."""
    for sec in range(LINKS_VALID_SECONDS - LINKS_TIMER_STEP, 0, -LINKS_TIMER_STEP):
        await asyncio.sleep(LINKS_TIMER_STEP)
        try:
            await context.bot.edit_message_text(
                chat_id=chat_id,
                message_id=message_id,
                text=_format_links_message(labeled_links, sec),
                parse_mode="Markdown",
                link_preview_options=LinkPreviewOptions(is_disabled=True),
            )
        except Exception:
            break
    remaining = LINKS_VALID_SECONDS % LINKS_TIMER_STEP
    if remaining == 0:
        remaining = LINKS_TIMER_STEP
    await asyncio.sleep(remaining)
    try:
        await context.bot.delete_message(chat_id=chat_id, message_id=message_id)
    except Exception:
        pass


async def send_links(update: Update, context: ContextTypes.DEFAULT_TYPE, chat_id: int) -> None:
    labeled_links = await _get_labeled_links(context)
    msg = _format_links_message(labeled_links, LINKS_VALID_SECONDS)
    sent = await context.bot.send_message(
        chat_id=chat_id,
        text=msg,
        parse_mode="Markdown",
        link_preview_options=LinkPreviewOptions(is_disabled=True),
    )
    asyncio.create_task(_countdown_edit(context, chat_id, sent.message_id, labeled_links))


WELCOME_TEXT = (
    "Hello, stranger, welcome to PSYLOCYBA.\n\n"
    "Please, solve CAPTCHA to get access to the community."
)


def _captcha_message_text(seconds_left: int, data: dict[str, Any], plain: bool = False) -> str:
    """Build captcha message with countdown. plain=True = no Markdown (safe for repeated edits)."""
    q = data["question"].replace("**", "") if plain else data["question"]
    if plain:
        return f"🕐 {seconds_left} seconds left\n\n🔐 {q}"
    return f"🕐 **{seconds_left}** seconds left\n\n🔐 {q}"


def _captcha_keyboard(data: dict[str, Any]) -> InlineKeyboardMarkup | None:
    """Build inline keyboard for button-type captcha, or None."""
    if not data.get("use_buttons"):
        return None
    correct = data["answer"]
    wrong = [x for x in range(max(0, correct - 3), correct + 4) if x != correct]
    wrong = random.sample(wrong, min(3, len(wrong)))
    buttons = [InlineKeyboardButton(str(correct), callback_data=f"cap_{correct}")]
    for w in wrong:
        buttons.append(InlineKeyboardButton(str(w), callback_data=f"cap_{w}"))
    random.shuffle(buttons)
    return InlineKeyboardMarkup.from_row(buttons)


# Telegram limits how many times a message can be edited. Update every N seconds to stay under limit.
CAPTCHA_TIMER_STEP = 3


async def _captcha_countdown_edit(
    context: ContextTypes.DEFAULT_TYPE,
    chat_id: int,
    message_id: int,
    user_id: int,
    data: dict[str, Any],
    keyboard: InlineKeyboardMarkup | None,
) -> None:
    """Edit captcha message every CAPTCHA_TIMER_STEP seconds; when time's up send new message and delete old one."""
    time_up_msg = "🕐 Time's up. Send /start for a new captcha."
    # Show countdown: 30, 27, 24, ... 3 (fewer edits = no Telegram limit)
    for sec in range(CAPTCHA_TIMEOUT - CAPTCHA_TIMER_STEP, 0, -CAPTCHA_TIMER_STEP):
        if user_id not in pending_captcha:
            return
        if _is_captcha_expired(pending_captcha[user_id]["created_at"]):
            return
        await asyncio.sleep(CAPTCHA_TIMER_STEP)
        reply_markup = keyboard if sec > 10 else None
        try:
            await context.bot.edit_message_text(
                chat_id=chat_id,
                message_id=message_id,
                text=_captcha_message_text(sec, data, plain=True),
                reply_markup=reply_markup,
            )
        except Exception as e:
            logger.warning("Captcha countdown edit failed at %s sec: %s", sec, e)
            break
    # Wait remaining time so total is exactly CAPTCHA_TIMEOUT, then send "Time's up"
    remaining = CAPTCHA_TIMEOUT % CAPTCHA_TIMER_STEP
    if remaining == 0:
        remaining = CAPTCHA_TIMER_STEP
    await asyncio.sleep(remaining)
    if user_id not in pending_captcha:
        return
    try:
        await context.bot.send_message(chat_id=chat_id, text=time_up_msg)
    except Exception as e:
        logger.warning("Could not send time's up message: %s", e)
    try:
        await context.bot.delete_message(chat_id=chat_id, message_id=message_id)
    except Exception:
        pass
    if user_id in pending_captcha:
        del pending_captcha[user_id]


async def _send_captcha_message(
    chat_id: int, user_id: int, context: ContextTypes.DEFAULT_TYPE, data: dict[str, Any]
) -> None:
    """Send the captcha question to the chat (used after welcome button and on retry)."""
    msg = _captcha_message_text(CAPTCHA_TIMEOUT, data)
    keyboard = _captcha_keyboard(data)
    if keyboard:
        sent = await context.bot.send_message(chat_id, msg, parse_mode="Markdown", reply_markup=keyboard)
    else:
        sent = await context.bot.send_message(chat_id, msg, parse_mode="Markdown")
    asyncio.create_task(_captcha_countdown_edit(context, chat_id, sent.message_id, user_id, data, keyboard))


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Send welcome message and button to start captcha. Only in private chat."""
    if update.effective_chat and update.effective_chat.type != "private":
        return
    keyboard = InlineKeyboardMarkup.from_row([
        InlineKeyboardButton("Solve CAPTCHA", callback_data="start_captcha"),
    ])
    await update.message.reply_text(WELCOME_TEXT, reply_markup=keyboard)


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Check text reply to captcha. Only in private chat."""
    if update.effective_chat and update.effective_chat.type != "private":
        return
    user_id = update.effective_user.id if update.effective_user else 0
    text = (update.message.text or "").strip()

    if user_id not in pending_captcha:
        await update.message.reply_text("Send /start first to get a captcha.")
        return

    data = pending_captcha[user_id]
    if data.get("use_buttons"):
        await update.message.reply_text("This captcha uses buttons — tap the button below the message.")
        return

    if _is_captcha_expired(data["created_at"]):
        del pending_captcha[user_id]
        await update.message.reply_text(
            f"⏱ Time's up ({CAPTCHA_TIMEOUT} sec). Send /start for a new captcha."
        )
        return

    data["attempts"] += 1
    normalized = _normalize_answer(data, text)
    if normalized is None and isinstance(data["answer"], int):
        await update.message.reply_text("Answer must be a number. Try again.")
        return

    if not _check_answer(data, normalized):
        remaining = MAX_CAPTCHA_ATTEMPTS - data["attempts"]
        if remaining <= 0:
            del pending_captcha[user_id]
            new_data = generate_captcha()
            new_data["created_at"] = time.time()
            new_data["attempts"] = 0
            pending_captcha[user_id] = new_data
            await update.message.reply_text(f"❌ No attempts left. New captcha ({CAPTCHA_TIMEOUT} sec):")
            await _send_captcha_message(update.effective_chat.id, user_id, context, new_data)
            return
        await update.message.reply_text(f"❌ Wrong. Attempts left: {remaining}.")
        return

    del pending_captcha[user_id]
    await send_links(update, context, update.effective_chat.id)


async def handle_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle inline button presses: start_captcha or captcha answer (cap_*). Only in private chat."""
    query = update.callback_query
    if update.effective_chat and update.effective_chat.type != "private":
        await query.answer()
        return
    await query.answer()
    user_id = update.effective_user.id if update.effective_user else 0
    chat_id = query.message.chat_id if query.message else 0

    if query.data == "start_captcha":
        data = generate_captcha()
        data["created_at"] = time.time()
        data["attempts"] = 0
        pending_captcha[user_id] = data
        await _send_captcha_message(chat_id, user_id, context, data)
        return

    if not query.data or not query.data.startswith("cap_"):
        return

    try:
        value = int(query.data.split("_")[1])
    except (IndexError, ValueError):
        return

    if user_id not in pending_captcha:
        await query.edit_message_text(text="Captcha no longer valid. Send /start.")
        return

    data = pending_captcha[user_id]
    if not data.get("use_buttons"):
        return

    if _is_captcha_expired(data["created_at"]):
        del pending_captcha[user_id]
        await query.edit_message_text(
            text=f"⏱ Time's up ({CAPTCHA_TIMEOUT} sec). Send /start for a new captcha."
        )
        return

    if value != data["answer"]:
        data["attempts"] = data.get("attempts", 0) + 1
        remaining = MAX_CAPTCHA_ATTEMPTS - data["attempts"]
        if remaining <= 0:
            del pending_captcha[user_id]
            new_data = generate_captcha()
            new_data["created_at"] = time.time()
            new_data["attempts"] = 0
            pending_captcha[user_id] = new_data
            await query.edit_message_text(text="❌ No attempts left. New captcha:")
            await _send_captcha_message(chat_id, user_id, context, new_data)
            return
        await query.edit_message_text(text=f"❌ Wrong. Attempts left: {remaining}.")
        return

    chat_id = update.effective_chat.id if update.effective_chat else 0
    del pending_captcha[user_id]
    await query.edit_message_text(text="✅ Correct! Links sent below.")
    await send_links(update, context, chat_id)


async def chatid(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Reply with current chat ID. Only in private chat (use @userinfobot in group to get group ID)."""
    if update.effective_chat and update.effective_chat.type != "private":
        return
    chat = update.effective_chat
    if not chat:
        return
    await update.message.reply_text(
        f"🆔 This chat ID: `{chat.id}`\n\n"
        "Copy it to config.py → TELEGRAM_INVITE_CHAT_IDS (e.g. " + str(chat.id) + ")",
        parse_mode="Markdown",
    )


async def post_init(app: Application) -> None:
    await app.bot.set_my_commands([("start", "Start and get captcha")])
    logger.info("Bot started.")


def main() -> None:
    if not config.BOT_TOKEN or config.BOT_TOKEN == "YOUR_BOT_TOKEN":
        print("Set BOT_TOKEN in config.py (get token from @BotFather)")
        return

    app = (
        Application.builder()
        .token(config.BOT_TOKEN)
        .post_init(post_init)
        .build()
    )
    private = filters.ChatType.PRIVATE
    app.add_handler(CommandHandler("start", start, filters=private))
    app.add_handler(CommandHandler("chatid", chatid, filters=private))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND & private, handle_message))
    app.add_handler(CallbackQueryHandler(handle_button))

    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
