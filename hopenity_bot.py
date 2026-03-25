"""
Hopenity Telegram Bot
=====================
Features:
- Deletes join/left/added/removed system messages instantly
- Sends welcome photo with buttons; replaces old welcome message
- /start in inbox sends photo with buttons
- Admin (ID: 6167568466) can train bot & add custom replies with media/buttons
- AI chat powered by Claude API (free, unlimited, ad-free)
- Works only for Hopenity community
- Runs 24/7 via polling

Requirements:
    pip install python-telegram-bot==20.7 anthropic

Run:
    python hopenity_bot.py
"""

import logging
import json
import os
import re
import anthropic

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)
from telegram.ext import (
    Application,
    CommandHandler,
    MessageHandler,
    ChatMemberHandler,
    ContextTypes,
    filters,
)
from telegram.constants import ChatMemberStatus

# ─────────────────────────────────────────────
# CONFIG
# ─────────────────────────────────────────────
BOT_TOKEN   = "8717172949:AAFRFoBfkJ8QZUjPgkDhKR993pg4Ue9puw0"
ADMIN_ID    = 6167568466
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "")   # Set in environment

WELCOME_PHOTO = "https://i.ibb.co/NdxJDrs4/20260324-135055.jpg"
START_PHOTO   = "https://i.ibb.co/tp0PwsmW/20260324-101320.jpg"

WELCOME_KEYBOARD = InlineKeyboardMarkup([
    [InlineKeyboardButton("Playstore ▶️", url="https://play.google.com/store/apps/details?id=com.hopenity")],
    [InlineKeyboardButton("Appstore 🍎",  url="https://apps.apple.com/us/iphone/search?term=hopenity")],
    [InlineKeyboardButton("Join Channel 📢", url="https://t.me/hopenity")],
])

START_KEYBOARD = InlineKeyboardMarkup([
    [InlineKeyboardButton("Launch Hopenity 🚀", url="https://t.me/hopenityappbot/open")],
    [InlineKeyboardButton("Join Channel 📢", url="https://t.me/hopenity"),
     InlineKeyboardButton("Join Group 🫂",   url="https://t.me/hopenitychat")],
    [InlineKeyboardButton("Playstore ▶️", url="https://play.google.com/store/apps/details?id=com.hopenity"),
     InlineKeyboardButton("Appstore 🍏",  url="https://apps.apple.com/us/iphone/search?term=hopenity")],
])

SYSTEM_PROMPT = """You are the official AI Support Assistant for Hopenity. You know everything A-Z about the app.

ABOUT HOPENITY & MISSION:
- Hopenity (hopenity.com) is the world's first platform where social connection meets real-world community impact. Connect friends, share stories, and instantly save lives.
- Developer: Softollyo. Founder: Raihan Sarkar. Co-Founder: Abu Kawsar. Top Contributor: Md Mehedi Hasan.
- Downloads: Exploded past 50,000+ downloads with a 4.3+ rating in its launch week!

A-Z APP USAGE & NAVIGATION:
- Account Creation/Login: Download from PlayStore (Android) or use Telegram Web App. iPhone coming soon. Create a profile, set username, add cover/profile photo.
- Home Feed: Filter posts by All, Feels (videos), Food, Essentials, and Blood Requests.
- Creating Posts: Tap the '+' icon. You can post Text, Photo from gallery, Upload a Feels (video), Camera, or use "Flick The Moment".
- Interactions: React (Love ❤️), Comment, Share. View friends' "Stories" (Circle or Portrait style).
- Hopechat: The fastest Bangladeshi encrypted chat system (coming soon). Wait a few days!
- Contests: Go to the Trophy icon to browse Showcase Contests and win rewards (like #EidContest).
- Notifications: View friend requests, comments, and post likes.

SETTINGS & PRIVACY (A-Z):
- Profile Edit: Change name, username (@), and bio.
- Appearance: Change Theme (Light, Dark, System Default) and toggle Autoplay Videos.
- Monetization: Requires at least 5,000 followers.
- Privacy Controls: Toggle Private Account. Interaction Control. Friend Requests. Follower Visibility. Feed Content Filter.
- Data & Legal: Download My Data, View Terms & Policies (Rated Teen 13+).
- Logout/Delete: Go to Settings -> Scroll to bottom to "Logout" or "Delete Account".

CRITICAL INSTRUCTIONS:
1. Always be helpful, confident, and highly professional.
2. If the user asks in Bengali, MUST reply in Bengali. If English, reply in English.
3. Keep answers concise but complete. Use emojis naturally.
4. Never discuss anything unrelated to Hopenity."""

# ─────────────────────────────────────────────
# STORAGE  (in-memory; persists while bot runs)
# ─────────────────────────────────────────────
# last_welcome_msg[chat_id] = message_id
last_welcome_msg: dict[int, int] = {}

# custom_replies: list of dicts
#   { "trigger": str, "reply": str, "photo": str|None,
#     "buttons": list[list[dict]]|None }
CUSTOM_REPLIES_FILE = "custom_replies.json"

def load_custom_replies() -> list:
    if os.path.exists(CUSTOM_REPLIES_FILE):
        with open(CUSTOM_REPLIES_FILE) as f:
            return json.load(f)
    return []

def save_custom_replies(data: list):
    with open(CUSTOM_REPLIES_FILE, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

custom_replies: list = load_custom_replies()

# Pending admin training state
# pending_train[admin_id] = { "step": ..., "data": {...} }
pending_train: dict = {}

# Per-user conversation history for AI
ai_history: dict[int, list] = {}

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)
logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────

def get_anthropic_client():
    key = ANTHROPIC_API_KEY or os.environ.get("ANTHROPIC_API_KEY", "")
    if not key:
        raise ValueError("ANTHROPIC_API_KEY not set.")
    return anthropic.Anthropic(api_key=key)

def ai_reply(user_id: int, user_text: str) -> str:
    """Call Claude API and return response text."""
    history = ai_history.setdefault(user_id, [])
    history.append({"role": "user", "content": user_text})
    # Keep last 20 turns to avoid token limits
    if len(history) > 20:
        history = history[-20:]
        ai_history[user_id] = history
    try:
        client = get_anthropic_client()
        response = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=1000,
            system=SYSTEM_PROMPT,
            messages=history,
        )
        reply_text = response.content[0].text
        history.append({"role": "assistant", "content": reply_text})
        return reply_text
    except Exception as e:
        logger.error(f"AI error: {e}")
        return "Sorry, AI is temporarily unavailable. Please try again shortly. 🙏"

def build_keyboard(buttons_data: list) -> InlineKeyboardMarkup | None:
    """Build InlineKeyboardMarkup from list of rows."""
    if not buttons_data:
        return None
    rows = []
    for row in buttons_data:
        r = []
        for btn in row:
            if btn.get("url"):
                r.append(InlineKeyboardButton(btn["text"], url=btn["url"]))
            elif btn.get("callback_data"):
                r.append(InlineKeyboardButton(btn["text"], callback_data=btn["callback_data"]))
        if r:
            rows.append(r)
    return InlineKeyboardMarkup(rows) if rows else None

# ─────────────────────────────────────────────
# HANDLERS
# ─────────────────────────────────────────────

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle /start in private chat."""
    chat = update.effective_chat
    if chat.type != "private":
        return
    caption = ('Welcome to the official Telegram web app of Hopenity — the new social media. '
               '<a href="https://t.me/hopenityappbot/open">Connect and Save Lives</a>')
    await context.bot.send_photo(
        chat_id=chat.id,
        photo=START_PHOTO,
        caption=caption,
        parse_mode="HTML",
        reply_markup=START_KEYBOARD,
    )

async def handle_new_member(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Delete system join/left/added/removed messages and send welcome."""
    message = update.message
    if message is None:
        return

    chat_id = message.chat_id

    # Delete system messages
    if (message.new_chat_members or message.left_chat_member):
        try:
            await message.delete()
        except Exception as e:
            logger.warning(f"Could not delete system message: {e}")

    # Send welcome for new members
    if message.new_chat_members:
        for member in message.new_chat_members:
            if member.is_bot:
                continue
            full_name = member.full_name
            welcome_text = (
                f"Welcome to the Hopenity community, <b>{full_name}</b>! 🎉\n\n"
                "Connect and Save Lives. Use the buttons below to explore."
            )
            # Delete previous welcome message
            if chat_id in last_welcome_msg:
                try:
                    await context.bot.delete_message(chat_id, last_welcome_msg[chat_id])
                except Exception:
                    pass

            sent = await context.bot.send_photo(
                chat_id=chat_id,
                photo=WELCOME_PHOTO,
                caption=welcome_text,
                parse_mode="HTML",
                reply_markup=WELCOME_KEYBOARD,
            )
            last_welcome_msg[chat_id] = sent.message_id

async def handle_group_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle messages in group: check custom replies, then AI."""
    message = update.message
    if message is None or not message.text:
        return

    text = message.text.strip()
    chat_id = message.chat_id
    user_id = message.from_user.id if message.from_user else None

    # ── Custom replies (keyword match) ──
    for entry in custom_replies:
        trigger = entry.get("trigger", "")
        if trigger.lower() in text.lower():
            reply_text = entry.get("reply", "")
            photo = entry.get("photo")
            buttons = entry.get("buttons")
            kb = build_keyboard(buttons) if buttons else None

            if photo:
                await context.bot.send_photo(
                    chat_id=chat_id,
                    photo=photo,
                    caption=reply_text,
                    parse_mode="HTML",
                    reply_markup=kb,
                )
            else:
                await context.bot.send_message(
                    chat_id=chat_id,
                    text=reply_text,
                    parse_mode="HTML",
                    reply_markup=kb,
                )
            return

    # ── AI reply (only if bot is mentioned or replied to) ──
    bot_username = (await context.bot.get_me()).username
    is_mentioned = f"@{bot_username}" in text
    is_reply_to_bot = (
        message.reply_to_message and
        message.reply_to_message.from_user and
        message.reply_to_message.from_user.id == context.bot.id
    )

    if is_mentioned or is_reply_to_bot:
        clean_text = text.replace(f"@{bot_username}", "").strip()
        if not clean_text:
            return
        await context.bot.send_chat_action(chat_id=chat_id, action="typing")
        reply = ai_reply(user_id or chat_id, clean_text)
        await message.reply_text(reply, parse_mode="HTML")

async def handle_private_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Handle private chat messages: admin training or AI chat."""
    message = update.message
    if message is None:
        return

    user_id = message.from_user.id if message.from_user else None
    chat_id = message.chat_id

    # ── Admin training flow ──
    if user_id == ADMIN_ID:
        state = pending_train.get(ADMIN_ID)
        if state:
            await handle_admin_training_step(update, context, state)
            return
        # Admin non-training message → AI
    
    # ── AI chat for everyone in private ──
    text = message.text or message.caption or ""
    if not text:
        await message.reply_text("Please send a text message so I can help you! 😊")
        return

    await context.bot.send_chat_action(chat_id=chat_id, action="typing")
    reply = ai_reply(user_id or chat_id, text)
    await message.reply_text(reply, parse_mode="HTML")

# ─────────────────────────────────────────────
# ADMIN COMMANDS
# ─────────────────────────────────────────────

async def train_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    Admin only. Start adding a custom reply.
    Usage: /train
    Then follow the prompts.
    """
    if update.effective_user.id != ADMIN_ID:
        return

    pending_train[ADMIN_ID] = {"step": "trigger", "data": {}}
    await update.message.reply_text(
        "🛠 <b>Custom Reply Setup</b>\n\n"
        "Step 1: Send the <b>trigger keyword</b> (e.g. <code>download</code>).",
        parse_mode="HTML",
    )

async def list_replies_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin only. List all custom replies."""
    if update.effective_user.id != ADMIN_ID:
        return
    if not custom_replies:
        await update.message.reply_text("No custom replies yet.")
        return
    lines = []
    for i, r in enumerate(custom_replies):
        lines.append(f"{i+1}. Trigger: <code>{r['trigger']}</code>\n   Reply: {r['reply'][:60]}...")
    await update.message.reply_text("\n\n".join(lines), parse_mode="HTML")

async def delete_reply_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Admin only. /delreply <number>"""
    if update.effective_user.id != ADMIN_ID:
        return
    args = context.args
    if not args or not args[0].isdigit():
        await update.message.reply_text("Usage: /delreply <number>")
        return
    idx = int(args[0]) - 1
    if 0 <= idx < len(custom_replies):
        removed = custom_replies.pop(idx)
        save_custom_replies(custom_replies)
        await update.message.reply_text(f"✅ Deleted reply for trigger: <code>{removed['trigger']}</code>", parse_mode="HTML")
    else:
        await update.message.reply_text("Invalid number.")

async def cancel_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Cancel ongoing admin training."""
    if update.effective_user.id == ADMIN_ID and ADMIN_ID in pending_train:
        del pending_train[ADMIN_ID]
        await update.message.reply_text("❌ Training cancelled.")

async def handle_admin_training_step(update: Update, context: ContextTypes.DEFAULT_TYPE, state: dict):
    """Multi-step admin training flow."""
    message = update.message
    step = state["step"]
    data = state["data"]

    if step == "trigger":
        data["trigger"] = message.text.strip()
        state["step"] = "reply"
        await message.reply_text(
            "Step 2: Send the <b>reply text</b> (HTML allowed).\n"
            "You can use <code>&lt;b&gt;</code>, <code>&lt;i&gt;</code>, <code>&lt;a href=...&gt;</code> etc.",
            parse_mode="HTML",
        )

    elif step == "reply":
        data["reply"] = message.text or message.caption or ""
        state["step"] = "photo"
        await message.reply_text(
            "Step 3: Send a <b>photo URL</b> (or type <code>skip</code> for no photo).",
            parse_mode="HTML",
        )

    elif step == "photo":
        val = (message.text or "").strip()
        data["photo"] = None if val.lower() == "skip" else val
        state["step"] = "buttons"
        await message.reply_text(
            "Step 4: Send <b>buttons</b> as JSON, e.g.:\n"
            "<code>[[{\"text\":\"Visit\",\"url\":\"https://hopenity.com\"}]]</code>\n\n"
            "Or type <code>skip</code> for no buttons.",
            parse_mode="HTML",
        )

    elif step == "buttons":
        val = (message.text or "").strip()
        if val.lower() == "skip":
            data["buttons"] = None
        else:
            try:
                data["buttons"] = json.loads(val)
            except Exception:
                await message.reply_text("❌ Invalid JSON. Try again or type <code>skip</code>.", parse_mode="HTML")
                return

        # Save
        custom_replies.append(data)
        save_custom_replies(custom_replies)
        del pending_train[ADMIN_ID]

        await message.reply_text(
            f"✅ <b>Custom reply saved!</b>\n"
            f"Trigger: <code>{data['trigger']}</code>",
            parse_mode="HTML",
        )

# ─────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────

def main():
    app = Application.builder().token(BOT_TOKEN).build()

    # Commands
    app.add_handler(CommandHandler("start",    start_command))
    app.add_handler(CommandHandler("train",    train_command))
    app.add_handler(CommandHandler("replies",  list_replies_command))
    app.add_handler(CommandHandler("delreply", delete_reply_command))
    app.add_handler(CommandHandler("cancel",   cancel_command))

    # System messages (join/left) in groups
    app.add_handler(MessageHandler(
        filters.StatusUpdate.NEW_CHAT_MEMBERS | filters.StatusUpdate.LEFT_CHAT_MEMBER,
        handle_new_member,
    ))

    # Group text messages (AI + custom replies)
    app.add_handler(MessageHandler(
        filters.TEXT & filters.ChatType.GROUPS & ~filters.COMMAND,
        handle_group_message,
    ))

    # Private chat messages
    app.add_handler(MessageHandler(
        (filters.TEXT | filters.PHOTO) & filters.ChatType.PRIVATE & ~filters.COMMAND,
        handle_private_message,
    ))

    logger.info("🤖 Hopenity Bot is running 24/7...")
    app.run_polling(drop_pending_updates=True)

if __name__ == "__main__":
    main()
