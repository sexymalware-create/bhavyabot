import os
import time
import random
import string
import threading
import html
import re
import telebot
from telebot.types import InlineKeyboardMarkup, InlineKeyboardButton
from telebot.apihelper import ApiTelegramException

from database import (
    setup_db, get_user, update_user, add_referral,
    redeem_code, is_banned, ban_user, unban_user,
    get_all_users, create_code, give_all_credits,
    is_query_locked, add_lock, remove_lock, log_search,
    get_user_history, get_locked_list, add_credits_to_user,
    get_all_users_detail, update_user_info, get_today_search_count
)
from api import perform_lookup

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  CONFIG
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
BOT_TOKEN = os.getenv("BOT_TOKEN")
if not BOT_TOKEN:
    raise ValueError("BOT_TOKEN not set!")

OWNER_IDS = [
    int(x.strip()) for x in os.getenv("OWNER_ID", "0").split(",")
    if x.strip().isdigit()
]
ADMIN_USERNAME    = os.getenv("ADMIN_USERNAME", "dissector007bot")
REQUIRED_CHANNELS = [
    ch.strip() for ch in
    os.getenv("REQUIRED_CHANNELS", "@MindRupture,@laceraOsint").split(",")
]

DAILY_LIMIT      = 4
COOLDOWN_SECONDS = 5

# ── Luxury dividers & symbols ──
DIV  = "─" * 26
SDIV = "·  ·  ·  ·  ·  ·  ·  ·  ·  ·  ·  ·"

WATERMARK = (
    "\n\n"
    f"<i>{DIV}</i>\n"
    "✦ <b>ʟᴀᴄᴇʀᴀ ᴏsɪɴᴛ</b>  ᴘʀᴇᴍɪᴜᴍ ɪɴᴛᴇʟʟɪɢᴇɴᴄᴇ\n"
    "⚡ <a href='https://t.me/NeuroLacera'>@NeuroLacera</a>  ·  "
    "<a href='https://t.me/LaceraOsintBot'>@LaceraOsintBot</a>"
)

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  STATE
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
BOT_SHUTDOWN   = False
USER_COOLDOWN: dict = {}
cash_reports:  dict = {}
BOT_START_TIME = time.time()

setup_db()
bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")

# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  ACCESS CONTROL
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def is_joined(uid: int) -> bool:
    if uid in OWNER_IDS:
        return True
    for ch in REQUIRED_CHANNELS:
        try:
            m = bot.get_chat_member(ch, uid)
            if m.status in ("left", "kicked", "restricted"):
                return False
        except Exception:
            continue
    return True


def check_access(uid: int) -> str:
    """Returns: OK | BANNED | JOIN_REQ"""
    if is_banned(uid):
        return "BANNED"
    if uid in OWNER_IDS:
        return "OK"
    if not is_joined(uid):
        return "JOIN_REQ"
    return "OK"


def gate(message) -> bool:
    """Full access gate for command handlers. Returns True if allowed."""
    uid = message.from_user.id
    if BOT_SHUTDOWN and uid not in OWNER_IDS:
        safe_reply_to(message,
            f"🔴  <b>sʏsᴛᴇᴍ ᴏғғʟɪɴᴇ</b>\n"
            f"<i>{DIV}</i>\n"
            "ᴍᴀɪɴᴛᴇɴᴀɴᴄᴇ ɪɴ ᴘʀᴏɢʀᴇss.\n"
            "📢  ᴜᴘᴅᴀᴛᴇs: @MindRupture"
        )
        return False
    status = check_access(uid)
    if status == "BANNED":
        safe_reply_to(message,
            "🚫  <b>ᴀᴄᴄᴇss ʀᴇᴠᴏᴋᴇᴅ</b>\n"
            "<i>ʏᴏᴜʀ ᴀᴄᴄᴏᴜɴᴛ ʜᴀs ʙᴇᴇɴ sᴜsᴘᴇɴᴅᴇᴅ.</i>"
        )
        return False
    if status == "JOIN_REQ":
        bot.send_message(message.chat.id,
            "🔒  <b>ᴀᴄᴄᴇss ʀᴇsᴛʀɪᴄᴛᴇᴅ</b>\n"
            f"<i>{DIV}</i>\n"
            "ᴊᴏɪɴ ᴏᴜʀ ᴄʜᴀɴɴᴇʟs ᴛᴏ ᴜɴʟᴏᴄᴋ ᴀᴄᴄᴇss.",
            reply_markup=mk_join()
        )
        return False
    return True


def alert_admins(err: str, cmd: str, uid: int, username):
    for aid in OWNER_IDS:
        try:
            bot.send_message(aid,
                "🔴  <b>ᴇʀʀᴏʀ ᴀʟᴇʀᴛ</b>\n"
                f"<i>{DIV}</i>\n"
                f"⌨️  ᴄᴍᴅ  ›  <code>/{cmd}</code>\n"
                f"👤  ᴜsᴇʀ  ›  @{html.escape(str(username or 'N/A'))} "
                f"<code>({uid})</code>\n"
                f"💬  ᴇʀʀ   ›  <code>{html.escape(str(err)[:300])}</code>"
            )
        except Exception:
            pass


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  MARKUP BUILDERS
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def mk_join() -> InlineKeyboardMarkup:
    mu = InlineKeyboardMarkup()
    for ch in REQUIRED_CHANNELS:
        mu.add(InlineKeyboardButton(
            f"✦  ᴊᴏɪɴ {ch}",
            url=f"https://t.me/{ch.replace('@', '')}"
        ))
    mu.add(InlineKeyboardButton("☑️  ɪ'ᴠᴇ ᴊᴏɪɴᴇᴅ  —  ᴠᴇʀɪғʏ", callback_data="check_join"))
    return mu


def mk_buy() -> InlineKeyboardMarkup:
    mu = InlineKeyboardMarkup(row_width=2)
    mu.add(
        InlineKeyboardButton("💎  ʙᴜʏ ᴄʀᴇᴅɪᴛs", url=f"https://t.me/{ADMIN_USERNAME}"),
        InlineKeyboardButton("✦  ʀᴇғᴇʀ & ᴇᴀʀɴ", callback_data="refer_now")
    )
    return mu


def mk_search_done(qid: str, cur_p: int, total: int) -> InlineKeyboardMarkup:
    mu = InlineKeyboardMarkup(row_width=3)
    if total > 1:
        prev_p = (cur_p - 1) % total
        next_p = (cur_p + 1) % total
        mu.add(
            InlineKeyboardButton("‹", callback_data=f"pg_{qid}_{prev_p}"),
            InlineKeyboardButton(f"◈  {cur_p+1} / {total}", callback_data="none"),
            InlineKeyboardButton("›", callback_data=f"pg_{qid}_{next_p}")
        )
    mu.add(
        InlineKeyboardButton("📋  ᴄᴏᴘʏ ᴄᴏᴅᴇ", callback_data=f"copy_{qid}_{cur_p}"),
    )
    mu.add(
        InlineKeyboardButton("↺  ɴᴇᴡ sᴇᴀʀᴄʜ", callback_data="new_search"),
        InlineKeyboardButton("◉  ᴘʀᴏғɪʟᴇ", callback_data="my_profile")
    )
    return mu


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  UTILITIES
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def auto_delete(cid: int, mid: int, delay: int = 120):
    time.sleep(delay)
    try:
        bot.delete_message(cid, mid)
    except Exception:
        pass


def cache_cleanup():
    while True:
        time.sleep(300)
        now  = time.time()
        dead = [k for k, v in list(cash_reports.items()) if isinstance(v, dict) and now - v.get("ts", now) > 600]
        for k in dead:
            cash_reports.pop(k, None)
        if dead:
            print(f"[CACHE] cleared {len(dead)} expired")


threading.Thread(target=cache_cleanup, daemon=True).start()


def fmt_uptime(sec: float) -> str:
    sec = int(sec)
    d, r = divmod(sec, 86400)
    h, r = divmod(r, 3600)
    m, s = divmod(r, 60)
    parts = []
    if d: parts.append(f"{d}d")
    if h: parts.append(f"{h}h")
    if m: parts.append(f"{m}m")
    parts.append(f"{s}s")
    return " ".join(parts)


def fmt_reset(ts: int) -> str:
    left = ts - int(time.time())
    if left <= 0:
        return "ʀᴇsᴇᴛᴛɪɴɢ ɴᴏᴡ..."
    h, r = divmod(left, 3600)
    m, s = divmod(r, 60)
    return f"{h}h {m}m {s}s"


def fmt_bar(used: int, total: int) -> str:
    """Luxury progress bar using elegant unicode blocks."""
    used   = max(0, min(used, total))
    filled = "█" * used
    empty  = "░" * (total - used)
    pct    = int((used / total) * 100) if total else 0
    return f"[{filled}{empty}]  {pct}%"


def is_admin(uid: int) -> bool:
    return uid in OWNER_IDS


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  SAFE TELEGRAM WRAPPERS
#  Fixes: 400 (message to reply not found),
#         400 (query too old), 429 (rate limit),
#         502/timeout (bad gateway / read timeout)
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

def safe_reply_to(message, text, **kwargs):
    """Reply to a message safely. Falls back to send_message if original was deleted."""
    try:
        return bot.reply_to(message, text, **kwargs)
    except ApiTelegramException as e:
        if "message to be replied not found" in str(e) or e.error_code == 400:
            try:
                return bot.send_message(message.chat.id, text, **kwargs)
            except Exception:
                pass
        elif e.error_code == 429:
            retry_after = 5
            try:
                retry_after = int(str(e).split("retry after ")[-1])
            except Exception:
                pass
            time.sleep(retry_after)
            try:
                return bot.reply_to(message, text, **kwargs)
            except Exception:
                pass
        elif e.error_code in (502, 503, 504):
            time.sleep(3)
            try:
                return bot.send_message(message.chat.id, text, **kwargs)
            except Exception:
                pass
    except Exception:
        pass
    return None


def safe_send_message(chat_id, text, **kwargs):
    """Send message with retry on rate limit / gateway errors."""
    for attempt in range(3):
        try:
            return bot.send_message(chat_id, text, **kwargs)
        except ApiTelegramException as e:
            if e.error_code == 429:
                retry_after = 5
                try:
                    retry_after = int(str(e).split("retry after ")[-1])
                except Exception:
                    pass
                time.sleep(retry_after)
            elif e.error_code in (502, 503, 504):
                time.sleep(3 * (attempt + 1))
            else:
                return None
        except Exception:
            time.sleep(2)
    return None


def safe_answer_callback(call_id, text=None, show_alert=False):
    """Answer a callback query safely — ignores 'query too old' errors."""
    try:
        bot.answer_callback_query(call_id, text, show_alert=show_alert)
    except ApiTelegramException as e:
        if "query is too old" in str(e) or "query ID is invalid" in str(e):
            pass  # Silently ignore expired callbacks
        elif e.error_code == 429:
            time.sleep(5)
            try:
                bot.answer_callback_query(call_id, text, show_alert=show_alert)
            except Exception:
                pass
    except Exception:
        pass


def normalize_phone(raw: str) -> str:
    """
    Normalize phone to 10-digit string.
    Accepts: +919876543210 / 919876543210 / 9876543210
    Returns 10-digit string or empty string on failure.
    """
    raw = raw.replace(" ", "").replace("-", "")
    if raw.startswith("+91"):
        digits = raw[3:]
    elif raw.startswith("91") and len(raw) == 12:
        digits = raw[2:]
    else:
        digits = raw
    if digits.isdigit() and len(digits) == 10:
        return digits
    return ""


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  USER COMMANDS
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

@bot.message_handler(commands=["start"])
def cmd_start(message):
    if not gate(message):
        return

    uid        = message.from_user.id
    username   = message.from_user.username or None
    first_name = message.from_user.first_name or None
    get_user(uid)
    update_user_info(uid, username, first_name)

    args = message.text.split()
    if len(args) > 1 and args[1].isdigit():
        ref_id = int(args[1])
        if ref_id != uid and add_referral(uid, ref_id):
            try:
                bot.send_message(ref_id,
                    "🎁  <b>ʀᴇғᴇʀʀᴀʟ ʙᴏɴᴜs</b>\n"
                    f"<i>{DIV}</i>\n"
                    "ᴀ ɴᴇᴡ ᴏᴘᴇʀᴀᴛɪᴠᴇ ᴊᴏɪɴᴇᴅ ᴠɪᴀ ʏᴏᴜʀ ʟɪɴᴋ.\n"
                    "✦  <b>+2 ᴄʀᴇᴅɪᴛs</b> ᴄʀᴇᴅɪᴛᴇᴅ ᴛᴏ ʏᴏᴜʀ ᴀᴄᴄᴏᴜɴᴛ."
                )
            except Exception:
                pass

    name = html.escape(message.from_user.first_name or "Operative")
    bot.send_message(message.chat.id,
        "✦  <b>ʟᴀᴄᴇʀᴀ ᴏsɪɴᴛ</b>  —  ᴅᴇᴇᴘ ɪɴᴛᴇʟʟɪɢᴇɴᴄᴇ\n"
        f"<i>{DIV}</i>\n\n"
        f"ᴡᴇʟᴄᴏᴍᴇ, <b>{name}</b>.\n"
        "ᴍᴜʟᴛɪ-ʟᴀʏᴇʀ ᴅᴀᴛᴀ ɪɴᴛᴇʟʟɪɢᴇɴᴄᴇ ᴀᴛ ʏᴏᴜʀ ᴄᴏᴍᴍᴀɴᴅ.\n\n"
        "◈  <b>sᴇᴀʀᴄʜ ᴍᴏᴅᴇs</b>\n"
        f"<i>{DIV}</i>\n"
        "  📞  /number   <code>+91XXXXXXXXXX</code>\n"
        "  📧  /email    <code>user@mail.com</code>\n"
        "  🪪  /aadhar   <code>XXXXXXXXXXXX</code>\n"
        "  💳  /pan      <code>ABCDE1234F</code>\n"
        "  🚗  /vehicle  <code>MH12AB1234</code>\n"
        "  🌐  /ip       <code>1.2.3.4</code>\n\n"
        "◈  <b>ᴀᴄᴄᴏᴜɴᴛ</b>\n"
        f"<i>{DIV}</i>\n"
        "  📊  /profile  ·  ✦  /refer  ·  🎫  /redeem\n\n"
        f"<i>⚡  <a href='https://t.me/NeuroLacera'>@NeuroLacera</a>  ·  "
        f"<a href='https://t.me/LaceraOsintBot'>@LaceraOsintBot</a></i>"
    )


@bot.message_handler(commands=["help"])
def cmd_help(message):
    if not gate(message):
        return

    uid    = message.from_user.id
    is_own = uid in OWNER_IDS

    text = (
        "📖  <b>ᴄᴏᴍᴍᴀɴᴅ ʀᴇғᴇʀᴇɴᴄᴇ</b>\n"
        f"<i>{DIV}</i>\n\n"
        "◈  <b>sᴇᴀʀᴄʜ</b>\n"
        "  📞  /number   <code>+91XXXXXXXXXX</code>\n"
        "  📧  /email    <code>address</code>\n"
        "  🪪  /aadhar   <code>12-digit</code>\n"
        "  💳  /pan      <code>ABCDE1234F</code>\n"
        "  🚗  /vehicle  <code>plate</code>\n"
        "  🌐  /ip       <code>address</code>\n\n"
        "◈  <b>ᴀᴄᴄᴏᴜɴᴛ</b>\n"
        "  📊  /profile  —  sᴛᴀᴛs & ᴄʀᴇᴅɪᴛs\n"
        "  ✦   /refer    —  ᴇᴀʀɴ 2 ᴄʀᴇᴅɪᴛs ᴘᴇʀ ɪɴᴠɪᴛᴇ\n"
        "  🎫  /redeem   —  ᴄʟᴀɪᴍ ᴘʀᴏᴍᴏ ᴄᴏᴅᴇ\n\n"
        "◈  <b>ʜᴏᴡ ɪᴛ ᴡᴏʀᴋs</b>\n"
        f"  ·  {DAILY_LIMIT} ғʀᴇᴇ sᴇᴀʀᴄʜᴇs ᴘᴇʀ ᴅᴀʏ\n"
        "  ·  ᴀғᴛᴇʀ ᴛʜᴀᴛ: 1 ᴄʀᴇᴅɪᴛ ᴘᴇʀ sᴇᴀʀᴄʜ\n"
        "  ·  ʀᴇsᴜʟᴛs ᴀᴜᴛᴏ-ᴅᴇʟᴇᴛᴇ ɪɴ 2 ᴍɪɴ"
    )

    if is_own:
        text += (
            f"\n\n<i>{DIV}</i>\n"
            "👑  <b>ᴀᴅᴍɪɴ ᴘᴀɴᴇʟ</b>\n"
            "  /ownerbot  /stats  /ping  /broadcast\n"
            "  /makecode  /giveall  /addcredits\n"
            "  /userlist  /userinfo  /detail\n"
            "  /ban  /unban  /lock  /unlock\n"
            "  /listlocked  /shutdown"
        )

    bot.send_message(message.chat.id, text)


@bot.message_handler(commands=["profile"])
def cmd_profile(message):
    if not gate(message):
        return

    uid = message.from_user.id
    u   = get_user(uid)
    if not u:
        return safe_reply_to(message, "❌  ᴇʀʀᴏʀ ʟᴏᴀᴅɪɴɢ ᴘʀᴏғɪʟᴇ.")

    credits    = u[1]
    daily_used = u[2]
    daily_reset= u[3]
    refer_count= u[5]

    remaining    = max(0, DAILY_LIMIT - daily_used)
    bar          = fmt_bar(daily_used, DAILY_LIMIT)
    reset_in     = fmt_reset(daily_reset)
    status       = "🟢  ᴀᴄᴛɪᴠᴇ"

    bot.send_message(message.chat.id,
        "◉  <b>ᴏᴘᴇʀᴀᴛɪᴠᴇ ᴘʀᴏғɪʟᴇ</b>\n"
        f"<i>{DIV}</i>\n"
        f"🆔  ɪᴅ         <code>{uid}</code>\n"
        f"📡  sᴛᴀᴛᴜs    {status}\n"
        f"💎  ᴄʀᴇᴅɪᴛs   <code>{credits}</code>\n\n"
        "◈  <b>ᴅᴀɪʟʏ ᴜsᴀɢᴇ</b>\n"
        f"  {bar}\n"
        f"  🆓  ʀᴇᴍᴀɪɴɪɴɢ  ›  <code>{remaining} / {DAILY_LIMIT}</code>\n"
        f"  ⏱️  ʀᴇsᴇᴛ ɪɴ    ›  <code>{reset_in}</code>\n\n"
        f"<i>{DIV}</i>\n"
        f"✦  ʀᴇғᴇʀʀᴀʟs   <code>{refer_count}</code>\n"
        "<i>ᴜsᴇ /refer ᴛᴏ ᴇᴀʀɴ ᴍᴏʀᴇ ᴄʀᴇᴅɪᴛs</i>",
        reply_markup=mk_buy()
    )


@bot.message_handler(commands=["refer"])
def cmd_refer(message):
    if not gate(message):
        return

    uid   = message.from_user.id
    u     = get_user(uid)
    count = u[5] if u else 0
    link  = f"https://t.me/{bot.get_me().username}?start={uid}"

    bot.send_message(message.chat.id,
        "✦  <b>ʀᴇғᴇʀʀᴀʟ ᴘʀᴏɢʀᴀᴍ</b>\n"
        f"<i>{DIV}</i>\n"
        "ɪɴᴠɪᴛᴇ ᴏᴘᴇʀᴀᴛɪᴠᴇs & ᴇᴀʀɴ ᴄʀᴇᴅɪᴛs ᴀᴜᴛᴏᴍᴀᴛɪᴄᴀʟʟʏ.\n\n"
        "🎁  ʀᴇᴡᴀʀᴅ  ›  <b>+2 ᴄʀᴇᴅɪᴛs</b> ᴘᴇʀ ɴᴇᴡ ᴜsᴇʀ\n\n"
        "🔗  <b>ʏᴏᴜʀ ʟɪɴᴋ</b>\n"
        f"<code>{link}</code>\n\n"
        f"<i>{DIV}</i>\n"
        f"👥  ᴛᴏᴛᴀʟ ʀᴇғᴇʀʀᴀʟs  ›  <code>{count}</code>"
    )


@bot.message_handler(commands=["redeem"])
def cmd_redeem(message):
    if not gate(message):
        return

    args = message.text.split()
    if len(args) < 2:
        return safe_reply_to(message,
            "🎫  <b>ᴜsᴀɢᴇ</b>\n"
            "<code>/redeem YOUR-CODE</code>"
        )

    result = redeem_code(message.from_user.id, args[1].strip().upper())

    if result is None:
        safe_reply_to(message, "❌  <b>ɪɴᴠᴀʟɪᴅ ᴄᴏᴅᴇ.</b>")
    elif result == -1:
        safe_reply_to(message, "⚠️  <b>ᴄᴏᴅᴇ ᴀʟʀᴇᴀᴅʏ ᴜsᴇᴅ.</b>")
    elif result == -2:
        safe_reply_to(message, "⏳  <b>ᴄᴏᴅᴇ ᴇxᴘɪʀᴇ ʜᴏ ɢᴀʏᴀ.</b>")
    else:
        safe_reply_to(message,
            "✅  <b>ʀᴇᴅᴇᴇᴍᴇᴅ sᴜᴄᴄᴇssғᴜʟʟʏ</b>\n"
            f"<i>{DIV}</i>\n"
            f"💎  <b>+{result} ᴄʀᴇᴅɪᴛs</b> ᴀᴅᴅᴇᴅ ᴛᴏ ʏᴏᴜʀ ᴀᴄᴄᴏᴜɴᴛ."
        )


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  SEARCH SYSTEM
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

@bot.message_handler(commands=["number", "email", "vehicle", "aadhar", "pan", "ip"])
def cmd_lookup(message):
    if not gate(message):
        return

    raw_cmd = message.text.split()[0][1:]
    cmd     = raw_cmd.split("@")[0].lower()
    args    = message.text.split(maxsplit=1)

    MODE_EMOJI = {
        "number": "📞", "email": "📧", "aadhar": "🪪",
        "pan": "💳", "vehicle": "🚗", "ip": "🌐"
    }
    emoji = MODE_EMOJI.get(cmd, "🔍")

    if len(args) < 2:
        sent = safe_reply_to(message,
            f"{emoji}  <b>ᴇɴᴛᴇʀ {cmd.upper()} ᴛᴏ sᴇᴀʀᴄʜ</b>"
        )
        if sent:
            bot.register_next_step_handler(sent, lambda m, c=cmd: do_search(m, c))
    else:
        do_search(message, cmd, args[1].strip())


def do_search(message, mode: str, query: str = None):
    uid = message.from_user.id

    # Shutdown check
    if BOT_SHUTDOWN and uid not in OWNER_IDS:
        return safe_reply_to(message,
            "🔴  <b>sʏsᴛᴇᴍ ᴏғғʟɪɴᴇ</b>  —  ᴍᴀɪɴᴛᴇɴᴀɴᴄᴇ ɪɴ ᴘʀᴏɢʀᴇss."
        )

    # Full access check
    access = check_access(uid)
    if access == "BANNED":
        return safe_reply_to(message,
            "🚫  <b>ᴀᴄᴄᴇss ʀᴇᴠᴏᴋᴇᴅ.</b>"
        )
    if access == "JOIN_REQ":
        return bot.send_message(message.chat.id,
            "🔒  <b>ᴀᴄᴄᴇss ʀᴇsᴛʀɪᴄᴛᴇᴅ</b>\n"
            f"<i>{DIV}</i>\n"
            "ᴊᴏɪɴ ᴏᴜʀ ᴄʜᴀɴɴᴇʟs ᴛᴏ ᴜɴʟᴏᴄᴋ ᴀᴄᴄᴇss.",
            reply_markup=mk_join()
        )

    # Keep user info fresh
    try:
        update_user_info(uid,
            message.from_user.username or None,
            message.from_user.first_name or None
        )
    except Exception:
        pass

    raw_q = (query or message.text or "").strip()

    # If user typed a new command while waiting — redirect
    if raw_q.startswith("/"):
        safe_reply_to(message, "↩️  <b>ᴄᴀɴᴄᴇʟʟᴇᴅ.</b>  ᴘʀᴏᴄᴇssɪɴɢ ɴᴇᴡ ᴄᴏᴍᴍᴀɴᴅ...")
        return bot.process_new_messages([message])

    if not raw_q:
        return safe_reply_to(message, "❌  ᴇᴍᴘᴛʏ ǫᴜᴇʀʏ.")

    # Cooldown (owners bypass)
    if uid not in OWNER_IDS:
        now  = time.time()
        last = USER_COOLDOWN.get(uid, 0)
        if now - last < COOLDOWN_SECONDS:
            left = int(COOLDOWN_SECONDS - (now - last)) + 1
            return safe_reply_to(message,
                f"⏳  <b>ᴄᴏᴏʟᴅᴏᴡɴ</b>  ›  <code>{left}s</code> ʀᴇᴍᴀɪɴɪɴɢ."
            )
        USER_COOLDOWN[uid] = now

    # Phone validation
    if mode == "number":
        digits = normalize_phone(raw_q)
        if not digits:
            return safe_reply_to(message,
                "❌  <b>ɪɴᴠᴀʟɪᴅ ɴᴜᴍʙᴇʀ</b>\n\n"
                "ᴀᴄᴄᴇᴘᴛᴇᴅ ғᴏʀᴍᴀᴛs:\n"
                "  <code>+919876543210</code>\n"
                "  <code>919876543210</code>\n"
                "  <code>9876543210</code>"
            )
        q = digits
    else:
        q = raw_q

    # Credit check
    user = get_user(uid)
    if not user:
        return safe_reply_to(message, "❌  ᴇʀʀᴏʀ ʟᴏᴀᴅɪɴɢ ᴜsᴇʀ ᴅᴀᴛᴀ.")

    credits    = user[1]
    daily_used = user[2]

    if daily_used >= DAILY_LIMIT and credits <= 0:
        return safe_reply_to(message,
            "⚠️  <b>ʟɪᴍɪᴛ ᴇxʜᴀᴜsᴛᴇᴅ</b>\n"
            f"<i>{DIV}</i>\n"
            f"ᴅᴀɪʟʏ ʟɪᴍɪᴛ: <code>{DAILY_LIMIT}</code>  ·  ᴄʀᴇᴅɪᴛs: <code>0</code>\n\n"
            "ʙᴜʏ ᴄʀᴇᴅɪᴛs ᴏʀ ʀᴇғᴇʀ ᴜsᴇʀs ᴛᴏ ᴄᴏɴᴛɪɴᴜᴇ.",
            reply_markup=mk_buy()
        )

    # Stealth lock
    if is_query_locked(q):
        time.sleep(random.uniform(2.5, 4.5))
        return bot.send_message(message.chat.id, "🔍  <b>ɴᴏ ʀᴇᴄᴏʀᴅs ғᴏᴜɴᴅ.</b>")

    # Searching indicator
    wait = bot.send_message(message.chat.id,
        "⟳  <b>sᴄᴀɴɴɪɴɢ ᴅᴀᴛᴀʙᴀsᴇs...</b>\n"
        f"<i>ǫᴜᴇʀʏ  ›  <code>{html.escape(q)}</code></i>"
    )

    try:
        results = perform_lookup(q, mode)

        try:
            bot.delete_message(message.chat.id, wait.message_id)
        except Exception:
            pass

        if not results or not isinstance(results, list):
            return bot.send_message(message.chat.id, "🔍  <b>ɴᴏ ʀᴇᴄᴏʀᴅs ғᴏᴜɴᴅ.</b>")

        first   = results[0]
        is_real = not any(first.lstrip().startswith(p) for p in (
            "🔍", "❌", "⚠️", "⏱️", "🌐",
            "<b>ɴᴏ", "<b>ᴀᴘɪ", "<b>ɪɴᴠᴀʟɪᴅ",
            "<b>sᴇʀᴠᴇʀ", "<b>ɴᴇᴛᴡᴏʀᴋ", "<b>ʀᴇQ"
        ))

        if is_real:
            if daily_used < DAILY_LIMIT:
                update_user(uid, "daily_used", daily_used + 1)
            else:
                update_user(uid, "credits", credits - 1)
            log_search(uid, q, mode)

        qid = "".join(random.choices(string.ascii_letters + string.digits, k=8))
        cash_reports[qid] = {"pages": results, "ts": time.time()}
        markup = mk_search_done(qid, 0, len(results))

        try:
            sent = bot.send_message(
                message.chat.id,
                results[0] + WATERMARK,
                reply_markup=markup,
                disable_web_page_preview=True
            )
            threading.Thread(
                target=auto_delete,
                args=(message.chat.id, sent.message_id, 120),
                daemon=True
            ).start()
        except ApiTelegramException:
            plain = re.sub(r'<[^>]+>', '', results[0])
            bot.send_message(
                message.chat.id,
                plain + "\n\n⚡ @LaceraOsintBot",
                reply_markup=markup
            )

    except Exception as e:
        try:
            bot.delete_message(message.chat.id, wait.message_id)
        except Exception:
            pass
        # User ko friendly message
        bot.send_message(message.chat.id,
            "⚠️  <b>ᴋᴜᴄʜ ᴇʀʀᴏʀ ᴀᴀ ɢᴀʏᴀ</b>\n"
            f"<i>{DIV}</i>\n"
            "ᴛʜᴏᴅɪ ᴅᴇʀ ʙᴀᴀᴅ ᴅᴏʙᴀʀᴀ ᴛʀʏ ᴋᴀʀᴇɴ. 🙏"
        )
        # Admin ko error details
        alert_admins(str(e), mode, uid, message.from_user.username)


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  ADMIN COMMANDS
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

@bot.message_handler(commands=["userlist"])
def cmd_userlist(message):
    if not is_admin(message.from_user.id):
        return

    users = get_all_users_detail()
    if not users:
        return safe_reply_to(message, "📭  ɴᴏ ᴜsᴇʀs ʏᴇᴛ.")

    total  = len(users)
    banned = sum(1 for u in users if u[4] == 1)
    active = total - banned

    chunk_size = 25
    chunks = [users[i:i+chunk_size] for i in range(0, total, chunk_size)]

    for idx, chunk in enumerate(chunks):
        lines = []
        for u in chunk:
            row_uid, row_uname, row_fname, row_credits, row_banned, row_refs = u
            name_part  = html.escape(str(row_fname or "N/A"))
            uname_part = ("@" + html.escape(str(row_uname))) if row_uname else "\u2014"
            icon       = "🚫" if row_banned else "🟢"
            entry = (
                icon + "  <code>" + str(row_uid) + "</code>  " + uname_part + "\n"
                + "     👤  " + name_part + "\n"
                + "     💎  <code>" + str(row_credits) + "</code>  "
                + "✦  <code>" + str(row_refs) + " refs</code>"
            )
            lines.append(entry)

        if idx == 0:
            header = (
                "👥  <b>ᴜsᴇʀ ʟɪsᴛ</b>\n"
                f"<i>{DIV}</i>\n"
                "ᴛᴏᴛᴀʟ  ›  <code>" + str(total) + "</code>  "
                "🟢  <code>" + str(active) + "</code>  "
                "🚫  <code>" + str(banned) + "</code>\n"
                f"<i>{DIV}</i>\n\n"
            )
        else:
            header = ""

        page_lbl = (
            "\n\n<i>ᴘᴀɢᴇ  " + str(idx + 1) + " / " + str(len(chunks)) + "</i>"
        ) if len(chunks) > 1 else ""

        try:
            bot.send_message(
                message.chat.id,
                header + "\n\n".join(lines) + page_lbl,
                parse_mode="HTML"
            )
        except Exception:
            pass


@bot.message_handler(commands=["ownerbot"])
def cmd_ownerbot(message):
    if not is_admin(message.from_user.id):
        return
    safe_reply_to(message,
        "👑  <b>ᴀᴅᴍɪɴ ᴄᴏɴᴛʀᴏʟ ᴘᴀɴᴇʟ</b>\n"
        f"<i>{DIV}</i>\n"
        "  📊  /stats           —  sʏsᴛᴇᴍ ᴏᴠᴇʀᴠɪᴇᴡ\n"
        "  🏓  /ping            —  ʟᴀᴛᴇɴᴄʏ & ᴜᴘᴛɪᴍᴇ\n"
        "  📢  /broadcast       —  ᴍᴀss ᴍᴇssᴀɢᴇ\n"
        f"<i>{DIV}</i>\n"
        "  🎫  /makecode [ᴀᴍᴛ]  —  ɢᴇɴᴇʀᴀᴛᴇ ᴄᴏᴅᴇ\n"
        "  🎁  /giveall [ᴀᴍᴛ]   —  ᴄʀᴇᴅɪᴛs ᴛᴏ ᴀʟʟ\n"
        "  💰  /addcredits [ᴜɪᴅ] [ᴀᴍᴛ]\n"
        f"<i>{DIV}</i>\n"
        "  👥  /userlist         —  ᴀʟʟ ᴜsᴇʀs\n"
        "  👤  /userinfo [ᴜɪᴅ]   —  ᴘʀᴏғɪʟᴇ\n"
        "  🕵️  /detail [ᴜɪᴅ]     —  sᴇᴀʀᴄʜ ʜɪsᴛᴏʀʏ\n"
        "  🚫  /ban [ᴜɪᴅ]        —  ʙᴀɴ ᴜsᴇʀ\n"
        "  ✅  /unban [ᴜɪᴅ]      —  ᴜɴʙᴀɴ ᴜsᴇʀ\n"
        f"<i>{DIV}</i>\n"
        "  🔒  /lock [ǫ]         —  ʟᴏᴄᴋ ǫᴜᴇʀʏ\n"
        "  🔓  /unlock [ǫ]       —  ᴜɴʟᴏᴄᴋ ǫᴜᴇʀʏ\n"
        "  📋  /listlocked       —  ᴀʟʟ ʟᴏᴄᴋᴇᴅ\n"
        "  🛑  /shutdown [on/off]"
    )


@bot.message_handler(commands=["ping"])
def cmd_ping(message):
    if not is_admin(message.from_user.id):
        return
    t0  = time.time()
    msg = safe_reply_to(message, "⟳  ᴘɪɴɢɪɴɢ...")
    if not msg:
        return
    lat = round((time.time() - t0) * 1000, 1)
    up  = fmt_uptime(time.time() - BOT_START_TIME)
    try:
        bot.edit_message_text(
            "🏓  <b>ᴘᴏɴɢ</b>\n"
            f"<i>{DIV}</i>\n"
            f"⚡  ʟᴀᴛᴇɴᴄʏ  ›  <code>{lat} ms</code>\n"
            f"⏱️  ᴜᴘᴛɪᴍᴇ   ›  <code>{up}</code>\n"
            f"💾  ᴄᴀᴄʜᴇ    ›  <code>{len(cash_reports)} ᴇɴᴛʀɪᴇs</code>",
            message.chat.id, msg.message_id
        )
    except Exception:
        pass


@bot.message_handler(commands=["stats"])
def cmd_stats(message):
    if not is_admin(message.from_user.id):
        return
    users        = get_all_users_detail()
    total        = len(users)
    banned       = sum(1 for u in users if u[4] == 1)
    locked       = len(get_locked_list())
    up           = fmt_uptime(time.time() - BOT_START_TIME)
    today_searches = get_today_search_count()
    safe_reply_to(message,
        "📊  <b>sʏsᴛᴇᴍ sᴛᴀᴛɪsᴛɪᴄs</b>\n"
        f"<i>{DIV}</i>\n"
        f"👥  ᴛᴏᴛᴀʟ ᴜsᴇʀs       ›  <code>{total}</code>\n"
        f"🚫  ʙᴀɴɴᴇᴅ ᴜsᴇʀs      ›  <code>{banned}</code>\n"
        f"🔒  ʟᴏᴄᴋᴇᴅ ǫᴜᴇʀɪᴇs   ›  <code>{locked}</code>\n"
        f"🔍  ᴀᴀᴊ ᴋɪ sᴇᴀʀᴄʜᴇs  ›  <code>{today_searches}</code>\n"
        f"💾  ᴄᴀᴄʜᴇ ᴇɴᴛʀɪᴇs    ›  <code>{len(cash_reports)}</code>\n"
        f"⏱️  ᴜᴘᴛɪᴍᴇ            ›  <code>{up}</code>"
    )


@bot.message_handler(commands=["broadcast"])
def cmd_broadcast(message):
    if not is_admin(message.from_user.id):
        return
    if not message.reply_to_message:
        return safe_reply_to(message, "📢  ʀᴇᴘʟʏ ᴛᴏ ᴀ ᴍᴇssᴀɢᴇ ᴛᴏ ʙʀᴏᴀᴅᴄᴀsᴛ.")

    users = get_all_users()
    total = len(users)

    # Preview message + confirm button
    mu = InlineKeyboardMarkup()
    mu.add(
        InlineKeyboardButton("✅  ʜᴀᴀɴ, sᴇɴᴅ ᴋᴀʀᴏ", callback_data=f"bc_confirm_{message.chat.id}_{message.reply_to_message.message_id}"),
        InlineKeyboardButton("❌  ᴄᴀɴᴄᴇʟ", callback_data="bc_cancel")
    )
    safe_reply_to(message,
        "📢  <b>ʙʀᴏᴀᴅᴄᴀsᴛ ᴘʀᴇᴠɪᴇᴡ</b>\n"
        f"<i>{DIV}</i>\n"
        f"👥  ᴛᴏᴛᴀʟ ᴜsᴇʀs  ›  <code>{total}</code>\n\n"
        "ᴜᴘᴀʀ ᴡᴀʟᴀ ᴍᴇssᴀɢᴇ ʙʜᴇᴊᴀ ᴊᴀʏᴇɢᴀ. ᴄᴏɴғɪʀᴍ ᴋᴀʀᴏ?",
        reply_markup=mu
    )


@bot.message_handler(commands=["makecode"])
def cmd_makecode(message):
    if not is_admin(message.from_user.id):
        return
    parts = message.text.split()
    if len(parts) < 2 or not parts[1].isdigit():
        return safe_reply_to(message, "❌  /makecode [ᴀᴍᴛ] (optional: [ʜᴏᴜʀs])\n<i>Example: /makecode 10 24  ← 24 ghante mein expire</i>")
    amt    = int(parts[1])
    hours  = int(parts[2]) if len(parts) >= 3 and parts[2].isdigit() else None
    expiry = int(time.time()) + hours * 3600 if hours else None
    code   = "NX-" + "".join(random.choices(string.ascii_uppercase + string.digits, k=8))
    if create_code(code, amt, expiry):
        expiry_text = f"⏳  ᴇxᴘɪʀʏ   ›  <code>{hours} ʜᴏᴜʀs</code>" if hours else "⏳  ᴇxᴘɪʀʏ   ›  <code>ɴᴇᴠᴇʀ</code>"
        safe_reply_to(message,
            "🎫  <b>ᴄᴏᴅᴇ ɢᴇɴᴇʀᴀᴛᴇᴅ</b>\n"
            f"<i>{DIV}</i>\n"
            f"🔑  ᴄᴏᴅᴇ   ›  <code>{code}</code>\n"
            f"💎  ᴠᴀʟᴜᴇ  ›  <code>{amt} ᴄʀᴇᴅɪᴛs</code>\n"
            f"{expiry_text}"
        )
    else:
        safe_reply_to(message, "❌  ғᴀɪʟᴇᴅ.")


@bot.message_handler(commands=["giveall"])
def cmd_giveall(message):
    if not is_admin(message.from_user.id):
        return
    parts = message.text.split()
    if len(parts) < 2 or not parts[1].isdigit():
        return safe_reply_to(message, "❌  /giveall [ᴀᴍᴛ]")
    amt = int(parts[1])
    mu  = InlineKeyboardMarkup()
    mu.add(
        InlineKeyboardButton(f"✅  ʜᴀᴀɴ, +{amt} sᴀʙᴋᴏ ᴅᴏ", callback_data=f"giveall_confirm_{amt}"),
        InlineKeyboardButton("❌  ᴄᴀɴᴄᴇʟ", callback_data="admin_cancel")
    )
    safe_reply_to(message,
        f"⚠️  <b>ᴄᴏɴғɪʀᴍ ɢɪᴠᴇᴀʟʟ</b>\n"
        f"<i>{DIV}</i>\n"
        f"sᴀʙ ᴜsᴇʀs ᴋᴏ <code>+{amt} ᴄʀᴇᴅɪᴛs</code> ᴅᴇɴᴇ ʜᴀɪɴ?",
        reply_markup=mu
    )


@bot.message_handler(commands=["addcredits"])
def cmd_addcredits(message):
    if not is_admin(message.from_user.id):
        return
    parts = message.text.split()
    if len(parts) < 3 or not parts[1].isdigit() or not parts[2].isdigit():
        return safe_reply_to(message, "❌  /addcredits [ᴜɪᴅ] [ᴀᴍᴛ]")
    target  = int(parts[1])
    amt     = int(parts[2])
    new_bal = add_credits_to_user(target, amt)
    if new_bal is not False and new_bal is not None:
        safe_reply_to(message,
            "✅  <b>ᴄʀᴇᴅɪᴛs ᴀᴅᴅᴇᴅ</b>\n"
            f"<i>{DIV}</i>\n"
            f"👤  ᴜsᴇʀ     ›  <code>{target}</code>\n"
            f"💰  ᴀᴅᴅᴇᴅ    ›  <code>+{amt}</code>\n"
            f"💎  ʙᴀʟᴀɴᴄᴇ  ›  <code>{new_bal}</code>"
        )
    else:
        safe_reply_to(message, "❌  ᴇʀʀᴏʀ.")


@bot.message_handler(commands=["userinfo"])
def cmd_userinfo(message):
    if not is_admin(message.from_user.id):
        return
    parts = message.text.split()
    if len(parts) < 2 or not parts[1].isdigit():
        return safe_reply_to(message, "❌  /userinfo [ᴜɪᴅ]")

    u = get_user(int(parts[1]))
    if not u:
        return safe_reply_to(message, "❌  ᴜsᴇʀ ɴᴏᴛ ғᴏᴜɴᴅ.")

    uid, credits, daily_used, daily_reset, banned, refer_count = u
    status   = "🚫  ʙᴀɴɴᴇᴅ" if banned else "🟢  ᴀᴄᴛɪᴠᴇ"
    reset_in = fmt_reset(daily_reset)
    bar      = fmt_bar(daily_used, DAILY_LIMIT)

    safe_reply_to(message,
        "👤  <b>ᴜsᴇʀ ɪɴғᴏ</b>\n"
        f"<i>{DIV}</i>\n"
        f"🆔  ɪᴅ          ›  <code>{uid}</code>\n"
        f"📡  sᴛᴀᴛᴜs     ›  {status}\n"
        f"💎  ᴄʀᴇᴅɪᴛs    ›  <code>{credits}</code>\n"
        f"📊  ᴅᴀɪʟʏ       ›  {bar}\n"
        f"⏱️  ʀᴇsᴇᴛ ɪɴ   ›  <code>{reset_in}</code>\n"
        f"✦   ʀᴇғᴇʀʀᴀʟs  ›  <code>{refer_count}</code>"
    )


@bot.message_handler(commands=["detail"])
def cmd_detail(message):
    if not is_admin(message.from_user.id):
        return
    parts = message.text.split()
    if len(parts) < 2 or not parts[1].isdigit():
        return safe_reply_to(message, "❌  /detail [ᴜɪᴅ]")

    target = int(parts[1])
    logs   = get_user_history(target, limit=30)
    if not logs:
        return safe_reply_to(message, f"📭  ɴᴏ ʜɪsᴛᴏʀʏ ғᴏʀ <code>{target}</code>.")

    text = (
        f"🕵️  <b>sᴇᴀʀᴄʜ ʜɪsᴛᴏʀʏ</b>  ›  <code>{target}</code>\n"
        f"<i>{DIV}</i>\n\n"
    )
    for i, (query, mode, ts) in enumerate(logs, 1):
        ts_str = ts.strftime("%d/%m/%y %H:%M") if ts else "?"
        text  += f"<code>{i:02d}</code>  {mode.upper()}  <code>{html.escape(str(query))}</code>  <i>{ts_str}</i>\n"
    text += f"\n<i>ᴛᴏᴛᴀʟ  ›  {len(logs)} ʟᴏɢs</i>"
    safe_reply_to(message, text)


@bot.message_handler(commands=["ban"])
def cmd_ban(message):
    if not is_admin(message.from_user.id):
        return
    parts = message.text.split()
    if len(parts) < 2 or not parts[1].isdigit():
        return safe_reply_to(message, "❌  /ban [ᴜɪᴅ]")
    target = parts[1]
    mu = InlineKeyboardMarkup()
    mu.add(
        InlineKeyboardButton("🚫  ʜᴀᴀɴ, ʙᴀɴ ᴋᴀʀᴏ", callback_data=f"ban_confirm_{target}"),
        InlineKeyboardButton("❌  ᴄᴀɴᴄᴇʟ", callback_data="admin_cancel")
    )
    safe_reply_to(message,
        f"⚠️  <b>ᴄᴏɴғɪʀᴍ ʙᴀɴ</b>\n"
        f"<i>{DIV}</i>\n"
        f"ᴜsᴇʀ <code>{target}</code> ᴋᴏ ʙᴀɴ ᴋᴀʀɴᴀ ʜᴀɪ?",
        reply_markup=mu
    )


@bot.message_handler(commands=["unban"])
def cmd_unban(message):
    if not is_admin(message.from_user.id):
        return
    parts = message.text.split()
    if len(parts) < 2 or not parts[1].isdigit():
        return safe_reply_to(message, "❌  /unban [ᴜɪᴅ]")
    unban_user(int(parts[1]))
    safe_reply_to(message, f"✅  <code>{parts[1]}</code>  ʜᴀs ʙᴇᴇɴ ᴜɴʙᴀɴɴᴇᴅ.")


@bot.message_handler(commands=["lock"])
def cmd_lock(message):
    if not is_admin(message.from_user.id):
        return
    args = message.text.split(maxsplit=1)
    if len(args) < 2:
        return safe_reply_to(message, "❌  /lock [ǫᴜᴇʀʏ]")

    raw = args[1].strip()
    normalized = normalize_phone(raw)
    q = normalized if normalized else raw

    add_lock(q)
    safe_reply_to(message, f"🔒  ʟᴏᴄᴋᴇᴅ  ›  <code>{html.escape(q)}</code>")


@bot.message_handler(commands=["unlock"])
def cmd_unlock(message):
    if not is_admin(message.from_user.id):
        return
    args = message.text.split(maxsplit=1)
    if len(args) < 2:
        return safe_reply_to(message, "❌  /unlock [ǫᴜᴇʀʏ]")

    raw = args[1].strip()
    normalized = normalize_phone(raw)
    q = normalized if normalized else raw

    if remove_lock(q):
        safe_reply_to(message, f"🔓  ᴜɴʟᴏᴄᴋᴇᴅ  ›  <code>{html.escape(q)}</code>")
    else:
        safe_reply_to(message, "⚠️  ɴᴏᴛ ғᴏᴜɴᴅ ɪɴ ʟᴏᴄᴋ ʟɪsᴛ.")


@bot.message_handler(commands=["listlocked"])
def cmd_listlocked(message):
    if not is_admin(message.from_user.id):
        return
    locked = get_locked_list()
    if not locked:
        return safe_reply_to(message, "📭  ɴᴏ ʟᴏᴄᴋᴇᴅ ǫᴜᴇʀɪᴇs.")

    text = f"🔒  <b>ʟᴏᴄᴋᴇᴅ ǫᴜᴇʀɪᴇs  ›  {len(locked)}</b>\n<i>{DIV}</i>\n\n"
    for i, q in enumerate(locked, 1):
        text += f"<code>{i:02d}</code>  <code>{html.escape(q)}</code>\n"
        if len(text) > 3500:
            text += "\n<i>...ᴀɴᴅ ᴍᴏʀᴇ</i>"
            break
    safe_reply_to(message, text)


@bot.message_handler(commands=["shutdown"])
def cmd_shutdown(message):
    if not is_admin(message.from_user.id):
        return
    global BOT_SHUTDOWN
    parts = message.text.split()
    if len(parts) < 2:
        return safe_reply_to(message, "❌  /shutdown [on/off]")
    if parts[1].lower() == "on":
        BOT_SHUTDOWN = True
        safe_reply_to(message,
            "🛑  <b>sʏsᴛᴇᴍ sʜᴜᴛᴅᴏᴡɴ ᴀᴄᴛɪᴠᴀᴛᴇᴅ.</b>\n"
            "<i>ᴜsᴇʀs ᴄᴀɴɴᴏᴛ ᴀᴄᴄᴇss ᴛʜᴇ ʙᴏᴛ.</i>"
        )
    else:
        BOT_SHUTDOWN = False
        safe_reply_to(message,
            "✅  <b>sʏsᴛᴇᴍ ᴏɴʟɪɴᴇ.</b>\n"
            "<i>ʙᴏᴛ ɪs ʙᴀᴄᴋ ᴏɴʟɪɴᴇ.</i>"
        )


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  CALLBACKS
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━

@bot.callback_query_handler(func=lambda call: True)
def handle_cb(call):
    uid = call.from_user.id

    if call.data == "check_join":
        if is_joined(uid):
            safe_answer_callback(call.id, "✅  ᴀᴄᴄᴇss ɢʀᴀɴᴛᴇᴅ!")
            try:
                bot.edit_message_text(
                    "✅  <b>ᴀᴄᴄᴇss ɢʀᴀɴᴛᴇᴅ!</b>\n"
                    f"<i>{DIV}</i>\n"
                    "ʏᴏᴜ ᴄᴀɴ ɴᴏᴡ ᴜsᴇ ᴀʟʟ ᴄᴏᴍᴍᴀɴᴅs.\n"
                    "ᴛʏᴘᴇ /start ᴛᴏ ʙᴇɢɪɴ.",
                    call.message.chat.id, call.message.message_id
                )
            except Exception:
                pass
        else:
            safe_answer_callback(call.id,
                "❌  ᴘʟᴇᴀsᴇ ᴊᴏɪɴ ᴀʟʟ ᴄʜᴀɴɴᴇʟs ғɪʀsᴛ!",
                show_alert=True
            )

    elif call.data == "refer_now":
        u     = get_user(uid)
        count = u[5] if u else 0
        link  = f"https://t.me/{bot.get_me().username}?start={uid}"
        bot.send_message(call.message.chat.id,
            "✦  <b>ʀᴇғᴇʀʀᴀʟ ʟɪɴᴋ</b>\n"
            f"<i>{DIV}</i>\n"
            f"<code>{link}</code>\n\n"
            f"👥  ᴛᴏᴛᴀʟ  ›  <code>{count}</code>  ·  "
            "🎁  <b>+2 ᴄʀᴇᴅɪᴛs</b> ᴘᴇʀ ɪɴᴠɪᴛᴇ"
        )
        safe_answer_callback(call.id)

    elif call.data == "new_search":
        safe_answer_callback(call.id)
        bot.send_message(call.message.chat.id,
            "🔍  <b>ɴᴇᴡ sᴇᴀʀᴄʜ</b>\n"
            f"<i>{DIV}</i>\n"
            "ᴄʜᴏᴏsᴇ ᴀ ᴄᴏᴍᴍᴀɴᴅ:\n"
            "📞 /number  📧 /email  🪪 /aadhar\n"
            "💳 /pan  🚗 /vehicle  🌐 /ip"
        )

    elif call.data == "my_profile":
        safe_answer_callback(call.id)
        u = get_user(uid)
        if u:
            credits    = u[1]
            daily_used = u[2]
            daily_reset= u[3]
            refer_count= u[5]
            remaining  = max(0, DAILY_LIMIT - daily_used)
            bar        = fmt_bar(daily_used, DAILY_LIMIT)
            bot.send_message(call.message.chat.id,
                "◉  <b>ᴏᴘᴇʀᴀᴛɪᴠᴇ ᴘʀᴏғɪʟᴇ</b>\n"
                f"<i>{DIV}</i>\n"
                f"💎  ᴄʀᴇᴅɪᴛs   ›  <code>{credits}</code>\n"
                f"📊  {bar}\n"
                f"🆓  ʀᴇᴍᴀɪɴɪɴɢ  ›  <code>{remaining}</code>\n"
                f"⏱️  ʀᴇsᴇᴛ      ›  <code>{fmt_reset(daily_reset)}</code>\n"
                f"✦   ʀᴇғᴇʀʀᴀʟs  ›  <code>{refer_count}</code>",
                reply_markup=mk_buy()
            )

    elif call.data.startswith("pg_"):
        parts = call.data.split("_", 2)  # maxsplit=2: ["pg", qid, page]
        if len(parts) != 3:
            return safe_answer_callback(call.id)

        _, qid, p_str = parts

        if qid not in cash_reports:
            return safe_answer_callback(
                call.id, "⚠️  sᴇssɪᴏɴ ᴇxᴘɪʀᴇᴅ. sᴇᴀʀᴄʜ ᴀɢᴀɪɴ.", show_alert=True
            )

        try:
            p = int(p_str)
        except ValueError:
            return safe_answer_callback(call.id)

        entry   = cash_reports[qid]
        results = entry["pages"] if isinstance(entry, dict) else entry
        total   = len(results)
        p       = p % total
        markup  = mk_search_done(qid, p, total)

        try:
            bot.edit_message_text(
                results[p] + WATERMARK,
                call.message.chat.id,
                call.message.message_id,
                reply_markup=markup,
                disable_web_page_preview=True
            )
        except Exception:
            pass
        safe_answer_callback(call.id)

    elif call.data == "none":
        safe_answer_callback(call.id)

    elif call.data.startswith("copy_"):
        parts = call.data.split("_", 2)  # maxsplit=2: ["copy", qid, page]
        if len(parts) != 3:
            return safe_answer_callback(call.id)
        _, qid, p_str = parts
        if qid not in cash_reports:
            return safe_answer_callback(call.id, "⚠️  sᴇssɪᴏɴ ᴇxᴘɪʀᴇᴅ.", show_alert=True)
        try:
            p       = int(p_str)
            entry   = cash_reports[qid]
            results = entry["pages"] if isinstance(entry, dict) else entry
            plain   = results[p % len(results)]
            # Remove all HTML tags properly
            plain = re.sub(r'<[^>]+>', '', plain)
            bot.send_message(call.message.chat.id,
                f"📋  <b>ᴄᴏᴘʏ ᴋᴀʀᴇɴ:</b>\n\n<code>{html.escape(plain.strip())}</code>"
            )
            safe_answer_callback(call.id, "✅  ᴄᴏᴘɪᴇᴅ!")
        except Exception:
            safe_answer_callback(call.id)

    elif call.data.startswith("ban_confirm_"):
        if not is_admin(call.from_user.id):
            return safe_answer_callback(call.id)
        target = int(call.data.replace("ban_confirm_", "", 1))
        ban_user(target)
        try:
            bot.edit_message_text(
                f"🚫  <code>{target}</code>  ʙᴀɴ ʜᴏ ɢᴀʏᴀ.",
                call.message.chat.id, call.message.message_id
            )
        except Exception:
            pass
        safe_answer_callback(call.id, "✅  ʙᴀɴ ᴅᴏɴᴇ")

    elif call.data.startswith("giveall_confirm_"):
        if not is_admin(call.from_user.id):
            return safe_answer_callback(call.id)
        amt = int(call.data.replace("giveall_confirm_", "", 1))
        if give_all_credits(amt):
            try:
                bot.edit_message_text(
                    f"🎁  <b>ᴅᴏɴᴇ!</b>  sᴀʙᴋᴏ <code>+{amt} ᴄʀᴇᴅɪᴛs</code> ᴍɪʟ ɢᴀʏᴇ.",
                    call.message.chat.id, call.message.message_id
                )
            except Exception:
                pass
        safe_answer_callback(call.id)

    elif call.data.startswith("bc_confirm_"):
        if not is_admin(call.from_user.id):
            return safe_answer_callback(call.id)
        # format: bc_confirm_{chat_id}_{msg_id}
        # Use rsplit to handle negative chat_ids like -100xxxxxxxx
        remainder = call.data[len("bc_confirm_"):]
        src_chat_str, orig_mid_str = remainder.rsplit("_", 1)
        src_chat = int(src_chat_str)
        orig_mid = int(orig_mid_str)
        users    = get_all_users()
        s = f = 0
        try:
            bot.edit_message_text(
                "📡  <b>ʙʀᴏᴀᴅᴄᴀsᴛɪɴɢ...</b>",
                call.message.chat.id, call.message.message_id
            )
        except Exception:
            pass
        for u in users:
            try:
                bot.copy_message(u[0], src_chat, orig_mid)
                s += 1
                time.sleep(0.05)
            except Exception:
                f += 1
        try:
            bot.edit_message_text(
                "✅  <b>ʙʀᴏᴀᴅᴄᴀsᴛ ᴄᴏᴍᴘʟᴇᴛᴇ</b>\n"
                f"<i>{DIV}</i>\n"
                f"📤  sᴇɴᴛ    ›  <code>{s}</code>\n"
                f"❌  ғᴀɪʟᴇᴅ  ›  <code>{f}</code>",
                call.message.chat.id, call.message.message_id
            )
        except Exception:
            pass
        safe_answer_callback(call.id)

    elif call.data == "bc_cancel" or call.data == "admin_cancel":
        if not is_admin(call.from_user.id):
            return safe_answer_callback(call.id)
        try:
            bot.edit_message_text(
                "❌  <b>ᴄᴀɴᴄᴇʟ ʜᴏ ɢᴀʏᴀ.</b>",
                call.message.chat.id, call.message.message_id
            )
        except Exception:
            pass
        safe_answer_callback(call.id)

    else:
        safe_answer_callback(call.id)


# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
#  LAUNCH
# ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
if __name__ == "__main__":
    print("🚀 LaceraOsint starting...")
    while True:
        try:
            bot.infinity_polling(skip_pending=True, timeout=60, long_polling_timeout=30)
        except ApiTelegramException as e:
            if e.error_code == 409:
                print(f"[POLL] crash: {e}")
                print("[POLL] 409 Conflict: another instance detected. Waiting 15s...")
                time.sleep(15)
            elif e.error_code == 429:
                retry_after = 10
                try:
                    retry_after = int(str(e).split("retry after ")[-1])
                except Exception:
                    pass
                print(f"[POLL] 429 rate limit. Retrying after {retry_after}s...")
                time.sleep(retry_after)
            else:
                print(f"[POLL] crash: {e}")
                time.sleep(5)
        except Exception as e:
            print(f"[POLL] crash: {e}")
            time.sleep(5)
