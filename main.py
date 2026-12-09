#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Florin CPM2 — Group Bot v2
Бот для Telegram-группы сообщества Car Parking Multiplayer 2
Без токенов/переносов — только реальные функции для чата
"""

import os, re, time, random, sqlite3, threading, html, json, copy
from datetime import datetime, timedelta
from dotenv import load_dotenv
import telebot
from telebot import types

load_dotenv()

BOT_TOKEN   = os.getenv("GROUP_BOT_TOKEN", "")
OWNER_ID    = int(os.getenv("OWNER_ID", "0"))
ADMIN_IDS   = [int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip().isdigit()]
LOG_CHAT_ID = os.getenv("LOG_CHAT_ID", "non")

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")

# ═══════════════════════════════════════════════════════════
# БАЗА ДАННЫХ
# ═══════════════════════════════════════════════════════════
DB_PATH = "florin_cpm2.db"
_db_lock = threading.Lock()

def db():
    c = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=15)
    c.row_factory = sqlite3.Row
    return c

def db_init():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            user_id     INTEGER PRIMARY KEY,
            username    TEXT DEFAULT '',
            first_name  TEXT DEFAULT '',
            messages    INTEGER DEFAULT 0,
            warns       INTEGER DEFAULT 0,
            rep         INTEGER DEFAULT 0,
            coins       INTEGER DEFAULT 0,
            xp          INTEGER DEFAULT 0,
            level       INTEGER DEFAULT 1,
            avatar      TEXT DEFAULT '🚗',
            badge       TEXT DEFAULT '',
            bio         TEXT DEFAULT '',
            joined_at   TEXT DEFAULT (datetime('now')),
            last_seen   TEXT DEFAULT (datetime('now')),
            last_daily  INTEGER DEFAULT 0,
            daily_streak INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS warns (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER, admin_id INTEGER,
            reason TEXT, created_at TEXT DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS mutes (
            user_id INTEGER PRIMARY KEY,
            until INTEGER, reason TEXT
        );
        CREATE TABLE IF NOT EXISTS bans (
            user_id INTEGER PRIMARY KEY,
            reason TEXT, banned_at TEXT DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS titles (
            user_id INTEGER, title TEXT,
            PRIMARY KEY (user_id, title)
        );
        CREATE TABLE IF NOT EXISTS garage (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER, car_name TEXT,
            car_class TEXT, hp INTEGER, description TEXT,
            added_at TEXT DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS tournaments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER, name TEXT, type TEXT,
            prize TEXT, status TEXT DEFAULT 'open',
            winner_id INTEGER DEFAULT NULL,
            created_by INTEGER,
            created_at TEXT DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS tournament_entries (
            tournament_id INTEGER, user_id INTEGER,
            car TEXT DEFAULT '',
            PRIMARY KEY (tournament_id, user_id)
        );
        CREATE TABLE IF NOT EXISTS giveaways (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER, message_id INTEGER,
            prize TEXT, end_time INTEGER,
            winner_id INTEGER DEFAULT NULL,
            created_by INTEGER, active INTEGER DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS giveaway_entries (
            giveaway_id INTEGER, user_id INTEGER,
            PRIMARY KEY (giveaway_id, user_id)
        );
        CREATE TABLE IF NOT EXISTS rep_cooldown (
            from_id INTEGER, to_id INTEGER, given_at INTEGER,
            PRIMARY KEY (from_id, to_id)
        );
        CREATE TABLE IF NOT EXISTS settings (
            chat_id INTEGER PRIMARY KEY,
            welcome_en INTEGER DEFAULT 1,
            antispam_en INTEGER DEFAULT 1,
            antimat_en INTEGER DEFAULT 0,
            antilink_en INTEGER DEFAULT 0,
            levelup_en INTEGER DEFAULT 1,
            captcha_en INTEGER DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS news (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT, body TEXT, source TEXT,
            added_at TEXT DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS chats (
            chat_id INTEGER PRIMARY KEY, title TEXT DEFAULT '', type TEXT DEFAULT '',
            active INTEGER DEFAULT 1, added_at TEXT DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT);
        CREATE TABLE IF NOT EXISTS advent (
            user_id INTEGER, year INTEGER, day INTEGER, PRIMARY KEY (user_id, year, day)
        );
        CREATE TABLE IF NOT EXISTS snowballs (
            user_id INTEGER PRIMARY KEY, thrown INTEGER DEFAULT 0,
            hits INTEGER DEFAULT 0, got INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS reminders (
            id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER,
            fire_at INTEGER, text TEXT, sent INTEGER DEFAULT 0
        );
        """)
        try: c.execute("PRAGMA journal_mode=WAL")
        except Exception: pass
        cols = [r[1] for r in c.execute("PRAGMA table_info(settings)").fetchall()]
        if "captcha_en" not in cols:
            c.execute("ALTER TABLE settings ADD COLUMN captcha_en INTEGER DEFAULT 1")
db_init()
with db() as _c:
    _done = _c.execute("SELECT value FROM kv WHERE key='filters_off_v1'").fetchone()
    if not _done:
        _c.execute("UPDATE settings SET antimat_en=0, antilink_en=0")
        _c.execute("INSERT INTO kv(key,value) VALUES('filters_off_v1','1')")

# ═══════════════════════════════════════════════════════════
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ═══════════════════════════════════════════════════════════
def is_admin(uid): return uid == OWNER_ID or uid in ADMIN_IDS
def is_chat_admin(cid, uid):
    if is_admin(uid): return True
    try: return bot.get_chat_member(cid, uid).status in ("administrator","creator")
    except: return False

def get_user(uid):
    with db() as c: return c.execute("SELECT * FROM users WHERE user_id=?", (uid,)).fetchone()

def ensure_user(user):
    with db() as c:
        c.execute("INSERT OR IGNORE INTO users (user_id,username,first_name) VALUES (?,?,?)",
                  (user.id, user.username or "", user.first_name or ""))
        c.execute("UPDATE users SET username=?,first_name=?,last_seen=datetime('now') WHERE user_id=?",
                  (user.username or "", user.first_name or "", user.id))

def uname(user, mention=True):
    name = html.escape(user.first_name or user.username or str(user.id))
    return f'<a href="tg://user?id={user.id}">{name}</a>' if mention else name

def uname_id(uid, name, mention=True):
    name = html.escape(str(name))
    return f'<a href="tg://user?id={uid}">{name}</a>' if mention else name

def log(text):
    if LOG_CHAT_ID and LOG_CHAT_ID != "non":
        try: bot.send_message(LOG_CHAT_ID, f"📋 {text}", parse_mode="HTML")
        except: pass

SETTING_LABELS = [
    ("welcome_en", "👋 Приветствие"), ("captcha_en", "🛡 Капча новичков"),
    ("antispam_en", "🚫 Антиспам"), ("antimat_en", "🤬 Антимат"),
    ("antilink_en", "🔗 Антиссылки"), ("levelup_en", "📈 Уведомления уровня"),
]
SETTING_KEYS = {k for k, _ in SETTING_LABELS}

def get_setting(cid, key):
    if key not in SETTING_KEYS: raise ValueError(f"unknown setting {key}")
    with db() as c:
        row = c.execute(f"SELECT {key} FROM settings WHERE chat_id=?", (cid,)).fetchone()
        if not row:
            c.execute("INSERT OR IGNORE INTO settings(chat_id,antimat_en,antilink_en) VALUES(?,0,0)", (cid,))
            return 0 if key in ("antimat_en", "antilink_en") else 1
        return row[0]

# ═══════════════════════════════════════════════════════════
# ❄️ ЗИМНЯЯ ТЕМА + ОБЩИЕ ПОМОЩНИКИ
# ═══════════════════════════════════════════════════════════
def kv_get(key, default=None):
    with db() as c:
        r = c.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
    return r[0] if r else default

def kv_set(key, value):
    with db() as c:
        c.execute("INSERT INTO kv(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                  (key, str(value)))

WINTER_MODES = ["auto", "on", "off"]
WINTER_LABEL = {"auto": "авто (дек–фев)", "on": "всегда включена", "off": "выключена"}
WINTER_SHORT = {"auto": "авто", "on": "вкл", "off": "выкл"}
_winter_cache = {"t": 0.0, "v": False}

def winter_mode():
    m = kv_get("winter", "on")
    return m if m in WINTER_MODES else "on"

def winter_on():
    now = time.time()
    if now - _winter_cache["t"] > 30:
        mode = winter_mode()
        v = True if mode == "on" else False if mode == "off" else datetime.now().month in (12, 1, 2)
        _winter_cache.update(t=now, v=v)
    return _winter_cache["v"]

def set_winter_mode(mode):
    kv_set("winter", mode)
    _winter_cache["t"] = 0.0

_SEP_RE = re.compile(r"━{6,}")
WINTER_SEP = "❄️──────────────❄️"
_WINTER_SUBS = [
    ("🚗 <b>Florin CPM2 Bot — Все команды</b>", "🎄 <b>Florin CPM2 Bot — Все команды</b> ❄️"),
    ("📋 <b>Правила / Rules</b>", "🎄 <b>Правила / Rules</b>"),
    ("🎁 <b>Ежедневный бонус!</b>", "🎅 <b>Подарок от Деда Мороза!</b>"),
    ("🎁 <b>РОЗЫГРЫШ</b>", "🎄 <b>НОВОГОДНИЙ РОЗЫГРЫШ</b>"),
    ("<b>ТУРНИР</b>", "<b>ЗИМНИЙ ТУРНИР</b> ❄️"),
    ("🛒 <b>Магазин</b>", "🎁 <b>Новогодний магазин</b>"),
    ("🎊 <b>Розыгрыш завершён!</b>", "🎆 <b>Розыгрыш завершён!</b>"),
]

def winterize(text):
    """Добавляет аккуратные зимние акценты ко всем исходящим сообщениям."""
    if not isinstance(text, str) or not winter_on():
        return text
    for old, new in _WINTER_SUBS:
        if old in text:
            text = text.replace(old, new)
    text = _SEP_RE.sub(WINTER_SEP, text)
    # Снежный акцент на первой строке — не меняет HTML-разметку и команды.
    if text and not text.lstrip().startswith(("❄️", "⛄", "🎄", "🎅", "☃️")):
        text = "❄️ " + text
    # Для многострочных карточек добавляем лёгкую зимнюю нижнюю границу.
    if "\n" in text and len(text) < 3900 and not text.rstrip().endswith(("❄️", "⛄")):
        text = text.rstrip() + "\n❄️────────────❄️"
    return text

def winterize_markup(markup):
    """Добавляет снежинки к обычным и inline-кнопкам, сохраняя callback_data."""
    if not winter_on() or markup is None:
        return markup
    try:
        # ReplyKeyboardMarkup
        for row in getattr(markup, "keyboard", []) or []:
            for button in row:
                label = getattr(button, "text", None)
                if isinstance(label, str) and not label.startswith("❄️ "):
                    button.text = "❄️ " + label
        # InlineKeyboardMarkup — большинство меню бота используют именно его.
        for row in getattr(markup, "inline_keyboard", []) or []:
            for button in row:
                label = getattr(button, "text", None)
                if isinstance(label, str) and not label.startswith("❄️ "):
                    button.text = "❄️ " + label
    except Exception as e:
        print("winterize_markup:", e)
    return markup

_orig_send_message = bot.send_message
def _send_message_w(chat_id, text, *a, **kw):
    if "reply_markup" in kw:
        kw["reply_markup"] = winterize_markup(copy.deepcopy(kw["reply_markup"]))
    return _orig_send_message(chat_id, winterize(text), *a, **kw)
bot.send_message = _send_message_w

_orig_edit_text = bot.edit_message_text
def _edit_text_w(text, *a, **kw):
    if "reply_markup" in kw:
        kw["reply_markup"] = winterize_markup(copy.deepcopy(kw["reply_markup"]))
    return _orig_edit_text(winterize(text), *a, **kw)
bot.edit_message_text = _edit_text_w

_orig_edit_markup = bot.edit_message_reply_markup
def _edit_markup_w(*a, **kw):
    if "reply_markup" in kw:
        kw["reply_markup"] = winterize_markup(copy.deepcopy(kw["reply_markup"]))
    return _orig_edit_markup(*a, **kw)
bot.edit_message_reply_markup = _edit_markup_w

_orig_send_photo = bot.send_photo
def _send_photo_w(chat_id, photo, caption=None, *a, **kw):
    return _orig_send_photo(chat_id, photo, winterize(caption), *a, **kw)
bot.send_photo = _send_photo_w

_orig_edit_caption = bot.edit_message_caption
def _edit_caption_w(caption, *a, **kw):
    return _orig_edit_caption(winterize(caption), *a, **kw)
bot.edit_message_caption = _edit_caption_w

WINTER_WELCOME = [
    "❄️ {u} прикатил к нам по сугробам! Добро пожаловать в <b>Florin CPM2</b>!\n🎄 Правила — /rules",
    "⛄ Новый гонщик — {u}! Заснеженные трассы уже ждут. Добавь тачку: /addcar 🛷",
    "🎅 {u} заглянул в наш зимний гараж! Забери подарок — /advent 🎁",
]

def name_of(uid):
    u = get_user(uid)
    return html.escape((u["first_name"] or u["username"] or str(uid)) if u else str(uid))

def mention_id(uid):
    return f"<a href='tg://user?id={uid}'>{name_of(uid)}</a>"

_known_chats = set()
def register_chat(chat):
    if chat.type not in ("group", "supergroup") or chat.id in _known_chats: return
    _known_chats.add(chat.id)
    try:
        with db() as c:
            c.execute("INSERT INTO chats(chat_id,title,type) VALUES(?,?,?) "
                      "ON CONFLICT(chat_id) DO UPDATE SET title=excluded.title,type=excluded.type,active=1",
                      (chat.id, chat.title or "", chat.type))
    except Exception as e:
        print("register_chat:", e)

@bot.my_chat_member_handler()
def on_my_chat_member(upd):
    chat = upd.chat
    if chat.type not in ("group", "supergroup"): return
    if upd.new_chat_member.status in ("left", "kicked"):
        _known_chats.discard(chat.id)
        with db() as c: c.execute("UPDATE chats SET active=0 WHERE chat_id=?", (chat.id,))
    else:
        _known_chats.discard(chat.id)
        register_chat(chat)

# ═══════════════════════════════════════════════════════════
# УРОВНИ / XP
# ═══════════════════════════════════════════════════════════
def xp_for_level(lvl): return lvl * lvl * 100

def add_xp(uid, xp, chat_id=None):
    notice = None
    with db() as c:
        c.execute("UPDATE users SET xp=xp+?, messages=messages+1 WHERE user_id=?", (xp, uid))
        u = c.execute("SELECT xp,level,first_name FROM users WHERE user_id=?", (uid,)).fetchone()
        if not u: return
        new_lvl = 1
        while xp_for_level(new_lvl+1) <= u["xp"]: new_lvl += 1
        if new_lvl > u["level"]:
            bonus = new_lvl * 50
            c.execute("UPDATE users SET level=?, coins=coins+? WHERE user_id=?", (new_lvl, bonus, uid))
            notice = (new_lvl, bonus, html.escape(u["first_name"] or str(uid)))
    if notice and chat_id and get_setting(chat_id, "levelup_en"):
        try:
            bot.send_message(chat_id,
                f"🎉 <a href='tg://user?id={uid}'>{notice[2]}</a> достиг <b>{notice[0]} уровня</b>! +{notice[1]}🪙")
        except: pass

LEVEL_TITLES = {1:"🔰 Новичок",5:"🥉 Участник",10:"🥈 Гонщик",
                20:"🥇 Ветеран",30:"🏅 Мастер",50:"🏆 Легенда",100:"👑 Король"}

def get_level_title(lvl):
    t = "🔰 Новичок"
    for threshold, title in sorted(LEVEL_TITLES.items()):
        if lvl >= threshold: t = title
    return t

# ═══════════════════════════════════════════════════════════
# АНТИСПАМ / АНТИМАТ
# ═══════════════════════════════════════════════════════════
MAT = re.compile(
    r"(?i)\b(б[лл]я[дт]|ху[йя]|пизд|еба|ёба|мудак|пидор|шлюх|с[уy]ка|залуп|манда|ёб|еб[аоуи]|"
    r"пи[зс]д|бл[яaа][тд]|ху[еёеeйя]|cук[аи]|д[рp]оч|ёбан|пиздец|хуйня)\w*\b", re.U)
FLOOD = {}
FLOOD_LIMIT, FLOOD_SEC = 5, 5

def check_flood(uid):
    now = time.time()
    times = [t for t in FLOOD.get(uid, []) if now-t < FLOOD_SEC]
    times.append(now); FLOOD[uid] = times
    return len(times) >= FLOOD_LIMIT

SUBSCRIPTION_CHANNEL = "@florin_cpm2"


def is_subscribed(uid):
    try:
        member = bot.get_chat_member(SUBSCRIPTION_CHANNEL, uid)
        return member.status in ("member", "administrator", "creator")
    except Exception as e:
        print("subscription check:", e)
        return False


def require_subscription(cid, user):
    try:
        bot.restrict_chat_member(cid, user.id, permissions=types.ChatPermissions(can_send_messages=False))
    except Exception as e:
        print("subscription restrict:", e)
        return False
    kb = types.InlineKeyboardMarkup()
    kb.row(types.InlineKeyboardButton("📢 Подписаться на группу", url="https://t.me/florin_cpm2"))
    kb.row(types.InlineKeyboardButton("✅ Проверить подписку", callback_data=f"subcheck_{cid}_{user.id}"))
    try:
        bot.send_message(cid, f"🔒 {uname(user)}, чтобы писать в группе, подпишитесь на @florin_cpm2 и нажмите «Проверить подписку».", reply_markup=kb)
    except Exception as e:
        print("subscription prompt:", e)
    return True


@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("subcheck_"))
def cb_subscription_check(call):
    try:
        payload = call.data[len("subcheck_"):]
        scid, suid = payload.rsplit("_", 1)
        cid, uid = int(scid), int(suid)
    except Exception:
        return bot.answer_callback_query(call.id, "Ошибка проверки.")
    if call.from_user.id != uid:
        return bot.answer_callback_query(call.id, "Эта кнопка не для вас.", show_alert=True)
    if not is_subscribed(uid):
        return bot.answer_callback_query(call.id, "Вы ещё не подписались на @florin_cpm2.", show_alert=True)
    try:
        # Если включена капча, сначала оставляем пользователя ограниченным и запускаем её.
        if get_setting(cid, "captcha_en") and start_captcha(cid, call.from_user):
            bot.answer_callback_query(call.id, "Подписка подтверждена. Пройдите капчу в группе.")
        else:
            _unrestrict(cid, uid)
            bot.answer_callback_query(call.id, "Подписка подтверждена! Теперь можно писать.")
            send_welcome(cid, call.from_user)
    except Exception as e:
        print("subscription unlock:", e)
        bot.answer_callback_query(call.id, "Не удалось снять ограничение. Обратитесь к администратору.", show_alert=True)

@bot.message_handler(content_types=["new_chat_members"])
def welcome_new(message):
    register_chat(message.chat)
    cid = message.chat.id
    for user in message.new_chat_members:
        if user.is_bot: continue
        ensure_user(user)
        log(f"Новый участник: {uname(user, False)} (id={user.id})")
        if not is_chat_admin(cid, user.id) and not is_subscribed(user.id):
            require_subscription(cid, user)
            continue
        if get_setting(cid, "captcha_en") and not is_chat_admin(cid, user.id) and start_captcha(cid, user):
            continue
        send_welcome(cid, user)

@bot.message_handler(
    func=lambda m: m.chat.type in ("group","supergroup") and not (m.text and m.text.startswith("/")),
    content_types=["text","photo","sticker","video"])
def main_handler(message):
    if not message.from_user or message.from_user.is_bot: return
    register_chat(message.chat)
    user = message.from_user
    cid = message.chat.id
    ensure_user(user)
    text = message.text or message.caption or ""

    # Игра «угадай число»: проверяем раньше модерации, чтобы цифры-ответы не попадали под фильтры
    if cid in _guess_games and text.strip().isdigit():
        handle_guess_answer(message, text.strip())
        return

    is_adm = is_chat_admin(cid, user.id)

    if not is_adm:
        if get_setting(cid, "antimat_en") and MAT.search(text):
            try:
                bot.delete_message(cid, message.message_id)
                bot.send_message(cid, f"🚫 {uname(user)}, мат запрещён!")
            except: pass
            return
        if get_setting(cid, "antilink_en") and re.search(r"(https?://|t\.me/[^\s]+bot)", text, re.I):
            try:
                bot.delete_message(cid, message.message_id)
                bot.send_message(cid, f"🔗 {uname(user)}, ссылки запрещены!")
            except: pass
            return
        if get_setting(cid, "antispam_en") and check_flood(user.id):
            try:
                bot.delete_message(cid, message.message_id)
                bot.restrict_chat_member(cid, user.id,
                    permissions=types.ChatPermissions(can_send_messages=False),
                    until_date=int(time.time())+60)
                bot.send_message(cid, f"⏱ {uname(user)}, флуд! Мут 1 минута.")
            except: pass
            return
    add_xp(user.id, random.randint(1,3) if cooldown(user.id, "xp", 20) == 0 else 0, cid)

# ═══════════════════════════════════════════════════════════
# МОДЕРАЦИЯ
# ═══════════════════════════════════════════════════════════
def _target(msg):
    if msg.reply_to_message and msg.reply_to_message.from_user:
        u = msg.reply_to_message.from_user
        ensure_user(u)  # на случай если цель ранее писала только команды и не попала в БД
        rest = ((msg.text or "").split(None, 1)[1:] or [""])[0]  # всё после /команды
        tokens = rest.split(None, 1)
        # /mute и /warn иногда начинаются с числа (минуты) — не включаем его в причину
        if tokens and tokens[0].isdigit():
            reason = tokens[1] if len(tokens) > 1 else "Нарушение правил"
        else:
            reason = rest if rest else "Нарушение правил"
        return u.id, u.first_name or str(u.id), reason
    return None, None, None

@bot.message_handler(commands=["warn"])
def cmd_warn(m):
    if not is_chat_admin(m.chat.id, m.from_user.id): return bot.reply_to(m, "⛔ Только администраторы.")
    uid, fname, reason = _target(m)
    if not uid: return bot.reply_to(m, "↩️ Ответьте на сообщение нарушителя.")
    with db() as c:
        c.execute("UPDATE users SET warns=warns+1 WHERE user_id=?", (uid,))
        c.execute("INSERT INTO warns(user_id,admin_id,reason) VALUES(?,?,?)", (uid, m.from_user.id, reason))
        w = c.execute("SELECT warns FROM users WHERE user_id=?", (uid,)).fetchone()["warns"]
    text = f"⚠️ {uname_id(uid,fname)} — предупреждение {w}/3\nПричина: {html.escape(reason)}"
    if w >= 3:
        try:
            bot.ban_chat_member(m.chat.id, uid); text += "\n🔨 3 варна — <b>бан!</b>"
            with db() as c: c.execute("UPDATE users SET warns=0 WHERE user_id=?", (uid,))
        except: pass
    bot.reply_to(m, text)
    log(f"WARN #{w} → {fname} от {uname(m.from_user,False)}: {reason}")

@bot.message_handler(commands=["unwarn"])
def cmd_unwarn(m):
    if not is_chat_admin(m.chat.id, m.from_user.id): return bot.reply_to(m, "⛔ Только администраторы.")
    uid, fname, _ = _target(m)
    if not uid: return bot.reply_to(m, "↩️ Ответьте на сообщение участника.")
    with db() as c:
        c.execute("UPDATE users SET warns=MAX(0,warns-1) WHERE user_id=?", (uid,))
        w = c.execute("SELECT warns FROM users WHERE user_id=?", (uid,)).fetchone()
    bot.reply_to(m, f"✅ Снято предупреждение с {uname_id(uid,fname)}. Осталось: {w['warns'] if w else 0}")

@bot.message_handler(commands=["warns"])
def cmd_warns(m):
    uid, fname, _ = _target(m)
    if not uid: uid, fname = m.from_user.id, m.from_user.first_name
    with db() as c:
        u = c.execute("SELECT warns FROM users WHERE user_id=?", (uid,)).fetchone()
        ws = c.execute("SELECT reason,created_at FROM warns WHERE user_id=? ORDER BY id DESC LIMIT 5", (uid,)).fetchall()
    w = u["warns"] if u else 0
    text = f"📋 Предупреждения {uname_id(uid,fname)}: {w}/3\n"
    for i, row in enumerate(ws, 1): text += f"{i}. {row['reason']} — {row['created_at'][:10]}\n"
    bot.reply_to(m, text)

@bot.message_handler(commands=["mute"])
def cmd_mute(m):
    if not is_chat_admin(m.chat.id, m.from_user.id): return bot.reply_to(m, "⛔ Только администраторы.")
    uid, fname, reason = _target(m)
    if not uid: return bot.reply_to(m, "↩️ Ответьте на сообщение участника.")
    parts = (m.text or "").split(None, 3)
    minutes = int(parts[1]) if len(parts) >= 2 and parts[1].isdigit() else 10
    until = int(time.time()) + minutes * 60
    try:
        bot.restrict_chat_member(m.chat.id, uid,
            permissions=types.ChatPermissions(can_send_messages=False), until_date=until)
    except Exception as e: return bot.reply_to(m, f"❌ {e}")
    with db() as c: c.execute("INSERT OR REPLACE INTO mutes VALUES(?,?,?)", (uid, until, reason))
    bot.reply_to(m, f"🔇 {uname_id(uid,fname)} замучен на {minutes} мин.\nПричина: {html.escape(reason)}")
    log(f"MUTE {minutes}м → {fname}")

@bot.message_handler(commands=["unmute"])
def cmd_unmute(m):
    if not is_chat_admin(m.chat.id, m.from_user.id): return bot.reply_to(m, "⛔ Только администраторы.")
    uid, fname, _ = _target(m)
    if not uid: return bot.reply_to(m, "↩️ Ответьте на сообщение участника.")
    try: _unrestrict(m.chat.id, uid)
    except Exception as e: return bot.reply_to(m, f"❌ {e}")
    with db() as c: c.execute("DELETE FROM mutes WHERE user_id=?", (uid,))
    bot.reply_to(m, f"🔊 {uname_id(uid,fname)} размучен.")

@bot.message_handler(commands=["ban"])
def cmd_ban(m):
    if not is_chat_admin(m.chat.id, m.from_user.id): return bot.reply_to(m, "⛔ Только администраторы.")
    uid, fname, reason = _target(m)
    if not uid: return bot.reply_to(m, "↩️ Ответьте на сообщение участника.")
    try: bot.ban_chat_member(m.chat.id, uid)
    except Exception as e: return bot.reply_to(m, f"❌ {e}")
    with db() as c: c.execute("INSERT OR REPLACE INTO bans VALUES(?,?,datetime('now'))", (uid, reason))
    bot.reply_to(m, f"🔨 {uname_id(uid,fname)} забанен.\nПричина: {html.escape(reason)}")
    log(f"BAN → {fname} (id={uid}): {reason}")

@bot.message_handler(commands=["unban"])
def cmd_unban(m):
    if not is_chat_admin(m.chat.id, m.from_user.id): return bot.reply_to(m, "⛔ Только администраторы.")
    uid, fname, _ = _target(m)
    if not uid: return bot.reply_to(m, "↩️ Ответьте на сообщение участника.")
    try: bot.unban_chat_member(m.chat.id, uid, only_if_banned=True)
    except Exception as e: return bot.reply_to(m, f"❌ {e}")
    with db() as c: c.execute("DELETE FROM bans WHERE user_id=?", (uid,))
    bot.reply_to(m, f"✅ {uname_id(uid,fname)} разбанен.")

@bot.message_handler(commands=["kick"])
def cmd_kick(m):
    if not is_chat_admin(m.chat.id, m.from_user.id): return bot.reply_to(m, "⛔ Только администраторы.")
    uid, fname, reason = _target(m)
    if not uid: return bot.reply_to(m, "↩️ Ответьте на сообщение участника.")
    try: bot.ban_chat_member(m.chat.id, uid); time.sleep(0.3); bot.unban_chat_member(m.chat.id, uid)
    except Exception as e: return bot.reply_to(m, f"❌ {e}")
    bot.reply_to(m, f"👢 {uname_id(uid,fname)} выгнан.\nПричина: {html.escape(reason)}")

@bot.message_handler(commands=["purge","очистить"])
def cmd_purge(m):
    if not is_chat_admin(m.chat.id, m.from_user.id): return bot.reply_to(m, "⛔ Только администраторы.")
    if not m.reply_to_message: return bot.reply_to(m, "↩️ Ответьте на первое сообщение для удаления.")
    deleted = 0
    for mid in range(m.reply_to_message.message_id, m.message_id+1):
        try: bot.delete_message(m.chat.id, mid); deleted += 1
        except: pass
    nm = bot.send_message(m.chat.id, f"🗑 Удалено: {deleted} сообщений")
    time.sleep(3)
    try: bot.delete_message(m.chat.id, nm.message_id)
    except: pass

# ═══════════════════════════════════════════════════════════
# ПРОФИЛЬ / СТАТИСТИКА
# ═══════════════════════════════════════════════════════════
AVATARS = ["🚗","🏎","🚙","🚕","🛻","🏍","🚓","🚑","🛺","🚌","🚐","🚒",
           "⛄","🎅","🛷","⛷","🏂","🦌","🎄","❄️"]
BADGES  = {
    "racer":  "🏎 Гонщик",    "tuner": "🔧 Тюнер",
    "drifter":"💨 Дрифтер",   "king":  "👑 Король трассы",
    "legend": "🌟 Легенда",   "vip":   "💎 VIP",
    "rookie": "🔰 Новичок",   "police":"🚔 Коп",
    "santa":  "🎅 Санта",     "frost": "❄️ Ледяной гонщик",
}

def _profile_text_kb(user):
    ensure_user(user)
    u = get_user(user.id)
    with db() as c:
        cars_count = c.execute("SELECT COUNT(*) FROM garage WHERE user_id=?", (user.id,)).fetchone()[0]
        titles = [r[0] for r in c.execute("SELECT title FROM titles WHERE user_id=?", (user.id,)).fetchall()]
    next_lvl_xp = xp_for_level(u["level"]+1)
    progress = int((u["xp"] / next_lvl_xp) * 10) if next_lvl_xp else 10
    bar = "█" * progress + "░" * (10-progress)
    lvl_title = get_level_title(u["level"])
    badge_str = BADGES.get(u["badge"], "") or ""
    titles_str = " ".join(SHOP.get(t, (t,))[0] for t in titles) if titles else "—"
    text = (
        f"{u['avatar']} <b>Профиль</b> {uname(user)}\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"🏅 Уровень: <b>{u['level']}</b> {lvl_title} {badge_str}\n"
        f"📊 XP: <b>{u['xp']}</b> / {next_lvl_xp}\n"
        f"[{bar}]\n"
        f"💬 Сообщений: <b>{u['messages']}</b>\n"
        f"⭐ Репутация: <b>{u['rep']}</b>\n"
        f"🪙 Монеты: <b>{u['coins']}</b>\n"
        f"🔥 Серия входов: <b>{u['daily_streak']}</b> дней\n"
        f"🚗 Машин в гараже: <b>{cars_count}</b>\n"
        f"⚠️ Варны: <b>{u['warns']}/3</b>\n"
        f"🏆 Титулы: {titles_str}\n"
        f"📅 В группе с: {u['joined_at'][:10]}"
    )
    kb = types.InlineKeyboardMarkup(row_width=3)
    kb.row(
        types.InlineKeyboardButton("🚗 Гараж", callback_data=f"garage_{user.id}"),
        types.InlineKeyboardButton("🎨 Аватар", callback_data=f"setavatar_{user.id}"),
        types.InlineKeyboardButton("📝 Био", callback_data=f"setbio_{user.id}"),
    )
    return text, kb

@bot.message_handler(commands=["me","профиль","profile"])
def cmd_me(m):
    text, kb = _profile_text_kb(m.from_user)
    bot.reply_to(m, text, reply_markup=kb)

@bot.message_handler(commands=["info","кто","who"])
def cmd_info(m):
    target = m.reply_to_message.from_user if m.reply_to_message else m.from_user
    ensure_user(target)
    u = get_user(target.id)
    with db() as c:
        cars = c.execute("SELECT COUNT(*) FROM garage WHERE user_id=?", (target.id,)).fetchone()[0]
        titles = [r[0] for r in c.execute("SELECT title FROM titles WHERE user_id=?", (target.id,)).fetchall()]
    lvl_title = get_level_title(u["level"] if u else 1)
    text = (
        f"ℹ️ <b>Участник</b>\n"
        f"━━━━━━━━━━━━━━━━\n"
        f"👤 {uname(target)}\n"
        f"🆔 ID: <code>{target.id}</code>\n"
        f"📛 @{target.username or '—'}\n"
        f"🏅 Уровень: <b>{u['level'] if u else 1}</b> {lvl_title}\n"
        f"💬 Сообщений: <b>{u['messages'] if u else 0}</b>\n"
        f"⭐ Репутация: <b>{u['rep'] if u else 0}</b>\n"
        f"🪙 Монеты: <b>{u['coins'] if u else 0}</b>\n"
        f"🚗 Машин: <b>{cars}</b>\n"
        f"⚠️ Варны: <b>{u['warns'] if u else 0}/3</b>\n"
        f"🏆 Титулы: {' '.join(SHOP.get(t, (t,))[0] for t in titles) if titles else '—'}"
    )
    bot.reply_to(m, text)

@bot.message_handler(commands=["top","топ"])
def cmd_top(m):
    with db() as c:
        rows = c.execute("SELECT user_id,first_name,messages,level,rep FROM users ORDER BY messages DESC LIMIT 10").fetchall()
    medals = ["🥇","🥈","🥉"]+["4️⃣","5️⃣","6️⃣","7️⃣","8️⃣","9️⃣","🔟"]
    text = "🏆 <b>Топ-10 активности</b>\n━━━━━━━━━━━━━━━━\n"
    for i, r in enumerate(rows):
        name = html.escape(r["first_name"] or str(r["user_id"]))
        text += f"{medals[i]} <a href='tg://user?id={r['user_id']}'>{name}</a> — {r['messages']} сообщ. | Lvl {r['level']} | ⭐{r['rep']}\n"
    bot.reply_to(m, text)

@bot.message_handler(commands=["toplevel","топуровень"])
def cmd_toplevel(m):
    with db() as c:
        rows = c.execute("SELECT user_id,first_name,level,xp FROM users ORDER BY level DESC, xp DESC LIMIT 10").fetchall()
    medals = ["🥇","🥈","🥉"]+["4️⃣","5️⃣","6️⃣","7️⃣","8️⃣","9️⃣","🔟"]
    text = "📊 <b>Топ-10 по уровню</b>\n━━━━━━━━━━━━━━━━\n"
    for i, r in enumerate(rows):
        name = html.escape(r["first_name"] or str(r["user_id"]))
        text += f"{medals[i]} <a href='tg://user?id={r['user_id']}'>{name}</a> — Уровень <b>{r['level']}</b> | XP: {r['xp']}\n"
    bot.reply_to(m, text)

@bot.message_handler(commands=["toprep","топреп"])
def cmd_toprep(m):
    with db() as c:
        rows = c.execute("SELECT user_id,first_name,rep FROM users ORDER BY rep DESC LIMIT 10").fetchall()
    medals = ["🥇","🥈","🥉"]+["4️⃣","5️⃣","6️⃣","7️⃣","8️⃣","9️⃣","🔟"]
    text = "⭐ <b>Топ репутации</b>\n━━━━━━━━━━━━━━━━\n"
    for i, r in enumerate(rows):
        name = html.escape(r["first_name"] or str(r["user_id"]))
        text += f"{medals[i]} <a href='tg://user?id={r['user_id']}'>{name}</a> — ⭐{r['rep']}\n"
    bot.reply_to(m, text)

# ═══════════════════════════════════════════════════════════
# КАСТОМИЗАЦИЯ ПРОФИЛЯ
# ═══════════════════════════════════════════════════════════
def _send_avatar_picker(chat_id, user, reply_to_id=None):
    ensure_user(user)
    u = get_user(user.id)
    cost = 50
    if not u or u["coins"] < cost:
        bot.send_message(chat_id, f"🪙 Нужно {cost} монет для смены аватара. У вас: {u['coins'] if u else 0}",
                          reply_to_message_id=reply_to_id)
        return
    kb = types.InlineKeyboardMarkup(row_width=6)
    btns = [types.InlineKeyboardButton(a, callback_data=f"av_{user.id}_{a}") for a in AVATARS]
    for i in range(0, len(btns), 6): kb.row(*btns[i:i+6])
    bot.send_message(chat_id, f"🎨 Выберите аватар (стоимость: {cost}🪙):", reply_markup=kb, reply_to_message_id=reply_to_id)

@bot.message_handler(commands=["setavatar","аватар"])
def cmd_setavatar(m):
    _send_avatar_picker(m.chat.id, m.from_user, m.message_id)

@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("av_"))
def cb_avatar(call):
    parts = call.data.split("_", 2)
    uid, avatar = int(parts[1]), parts[2]
    if call.from_user.id != uid:
        return bot.answer_callback_query(call.id, "❌ Это не ваш профиль!")
    u = get_user(uid)
    if not u or u["coins"] < 50:
        return bot.answer_callback_query(call.id, "🪙 Недостаточно монет!")
    with db() as c:
        c.execute("UPDATE users SET avatar=?,coins=coins-50 WHERE user_id=?", (avatar, uid))
    bot.answer_callback_query(call.id, f"✅ Аватар изменён на {avatar}!")
    try: bot.edit_message_text(f"✅ Аватар изменён на {avatar}!", call.message.chat.id, call.message.message_id)
    except: pass

@bot.message_handler(commands=["setbio","bio","биография"])
def cmd_setbio(m):
    parts = (m.text or "").split(None, 1)
    if len(parts) < 2:
        return bot.reply_to(m, "Формат: /setbio [текст до 100 символов]")
    bio = parts[1][:100]
    ensure_user(m.from_user)
    with db() as c:
        c.execute("UPDATE users SET bio=? WHERE user_id=?", (bio, m.from_user.id))
    bot.reply_to(m, f"✅ Биография обновлена:\n<i>{html.escape(bio)}</i>")

@bot.message_handler(commands=["setbadge","значок"])
def cmd_setbadge(m):
    ensure_user(m.from_user)
    u = get_user(m.from_user.id)
    kb = types.InlineKeyboardMarkup(row_width=2)
    for key, name in BADGES.items():
        cost = 200
        kb.row(types.InlineKeyboardButton(f"{name} — {cost}🪙", callback_data=f"badge_{m.from_user.id}_{key}"))
    bot.reply_to(m, f"🏷 <b>Значки профиля</b>\nМонет у вас: {u['coins'] if u else 0}🪙", reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("badge_"))
def cb_badge(call):
    parts = call.data.split("_", 2)
    uid, key = int(parts[1]), parts[2]
    if call.from_user.id != uid:
        return bot.answer_callback_query(call.id, "❌ Это не ваш профиль!")
    cost = 200
    u = get_user(uid)
    if not u or u["coins"] < cost:
        return bot.answer_callback_query(call.id, f"🪙 Нужно {cost} монет!")
    name = BADGES.get(key, key)
    with db() as c:
        c.execute("UPDATE users SET badge=?,coins=coins-? WHERE user_id=?", (key, cost, uid))
    bot.answer_callback_query(call.id, f"✅ Значок {name} установлен!")

# ═══════════════════════════════════════════════════════════
# ГАРАЖ CPM2
# ═══════════════════════════════════════════════════════════
CAR_CLASSES = ["D","C","B","A","S","S+","X"]

@bot.message_handler(commands=["addcar","добавитьмашину"])
def cmd_addcar(m):
    text = (m.text or "").split(None, 1)
    if len(text) < 2:
        return bot.reply_to(m,
            "🚗 Формат: /addcar [название] | [класс] | [hp] | [описание]\n"
            f"Классы: {', '.join(CAR_CLASSES)}\n"
            "Пример: /addcar BMW M5 | S | 600 | Любимая тачка")
    parts = [p.strip() for p in text[1].split("|")]
    name = parts[0] if parts and parts[0] else ""
    if not name:
        return bot.reply_to(m, "🚗 Укажите название машины.")
    car_class = parts[1].upper() if len(parts) >= 2 and parts[1] else ""
    if car_class not in CAR_CLASSES:
        return bot.reply_to(m, f"❌ Неверный класс. Доступны: {', '.join(CAR_CLASSES)}")
    hp = int(parts[2]) if len(parts) >= 3 and parts[2].isdigit() else 0
    desc = parts[3] if len(parts) >= 4 else ""
    ensure_user(m.from_user)
    with db() as c:
        count = c.execute("SELECT COUNT(*) FROM garage WHERE user_id=?", (m.from_user.id,)).fetchone()[0]
        if count >= 10:
            return bot.reply_to(m, "🚗 В гараже максимум 10 машин! Удалите старую командой /removecar")
        c.execute("INSERT INTO garage(user_id,car_name,car_class,hp,description) VALUES(?,?,?,?,?)",
                  (m.from_user.id, name, car_class, hp, desc))
    bot.reply_to(m, f"✅ Машина добавлена в гараж!\n🚗 {name} | Класс {car_class} | {hp}hp\n📝 {desc}")

def _send_garage(chat_id, target, reply_to_id=None):
    ensure_user(target)
    with db() as c:
        cars = c.execute("SELECT * FROM garage WHERE user_id=? ORDER BY car_class", (target.id,)).fetchall()
    if not cars:
        bot.send_message(chat_id, f"🚗 Гараж {uname(target)} пуст.\nДобавьте машину: /addcar", reply_to_message_id=reply_to_id)
        return
    text = f"🏎 <b>Гараж</b> {uname(target)} ({len(cars)} машин)\n━━━━━━━━━━━━━━━━\n"
    for i, car in enumerate(cars, 1):
        hp_str = f" | {car['hp']}hp" if car["hp"] else ""
        desc_str = f"\n   📝 {html.escape(car['description'])}" if car["description"] else ""
        text += f"{i}. 🚗 <b>{html.escape(car['car_name'])}</b> [Класс {car['car_class']}{hp_str}]{desc_str}\n"
    bot.send_message(chat_id, text, reply_to_message_id=reply_to_id)

@bot.message_handler(commands=["garage","гараж"])
def cmd_garage(m):
    target = m.reply_to_message.from_user if m.reply_to_message else m.from_user
    _send_garage(m.chat.id, target, m.message_id)

@bot.message_handler(commands=["removecar","удалитьмашину"])
def cmd_removecar(m):
    parts = (m.text or "").split(None, 1)
    if len(parts) < 2 or not parts[1].isdigit():
        return bot.reply_to(m, "Формат: /removecar [номер]\nСмотрите /garage для номеров.")
    idx = int(parts[1]) - 1
    with db() as c:
        cars = c.execute("SELECT * FROM garage WHERE user_id=? ORDER BY car_class", (m.from_user.id,)).fetchall()
        if idx < 0 or idx >= len(cars):
            return bot.reply_to(m, "❌ Неверный номер.")
        c.execute("DELETE FROM garage WHERE id=?", (cars[idx]["id"],))
    bot.reply_to(m, f"🗑 Машина <b>{html.escape(cars[idx]['car_name'])}</b> удалена из гаража.")

# ═══════════════════════════════════════════════════════════
# ТУРНИРЫ
# ═══════════════════════════════════════════════════════════
TOURNAMENT_TYPES = {"drag":"🏁 Дрэг","drift":"💨 Дрифт","circuit":"🔄 Трек","rally":"🌲 Ралли","parking":"🅿️ Парковка"}

@bot.message_handler(commands=["tournament","турнир","createtournament"])
def cmd_tournament(m):
    if not is_chat_admin(m.chat.id, m.from_user.id): return bot.reply_to(m, "⛔ Только администраторы.")
    text = (m.text or "").split(None, 1)
    if len(text) < 2:
        types_str = " | ".join(f"{k}={v}" for k,v in TOURNAMENT_TYPES.items())
        return bot.reply_to(m,
            f"Формат: /tournament [тип] | [название] | [приз]\n"
            f"Типы: {types_str}\n"
            "Пример: /tournament drag | Летний чемпионат | 500🪙")
    parts = [p.strip() for p in text[1].split("|")]
    ttype = parts[0].lower() if parts and parts[0] else ""
    if ttype not in TOURNAMENT_TYPES:
        return bot.reply_to(m, f"❌ Неверный тип. Доступны: {', '.join(TOURNAMENT_TYPES)}")
    name = parts[1] if len(parts) >= 2 and parts[1] else "Турнир"
    prize = parts[2] if len(parts) >= 3 and parts[2] else "Слава победителя"
    with db() as c:
        cur = c.execute("INSERT INTO tournaments(chat_id,name,type,prize,created_by) VALUES(?,?,?,?,?)",
                  (m.chat.id, name, ttype, prize, m.from_user.id))
        tid = cur.lastrowid
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.row(
        types.InlineKeyboardButton("🏎 Участвовать", callback_data=f"tourn_join_{tid}"),
        types.InlineKeyboardButton("👥 Участники", callback_data=f"tourn_list_{tid}"),
    )
    kb.row(types.InlineKeyboardButton("🏆 Завершить и выбрать победителя", callback_data=f"tourn_end_{tid}"))
    icon = TOURNAMENT_TYPES[ttype]
    bot.reply_to(m, (
        f"🏆 <b>ТУРНИР</b> {icon}\n"
        f"━━━━━━━━━━━━━━━━\n"
        f"📌 Название: <b>{html.escape(name)}</b>\n"
        f"🎯 Тип: {icon}\n"
        f"🎁 Приз: <b>{html.escape(prize)}</b>\n"
        f"📋 Статус: <b>Регистрация открыта</b>\n\n"
        f"Нажмите «Участвовать» чтобы зарегистрироваться!"
    ), reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("tourn_"))
def cb_tournament(call):
    parts = call.data.split("_")
    action, tid = parts[1], int(parts[2])
    with db() as c:
        t = c.execute("SELECT * FROM tournaments WHERE id=?", (tid,)).fetchone()
        if not t: return bot.answer_callback_query(call.id, "❌ Турнир не найден.")
        if action == "join":
            if t["status"] != "open":
                return bot.answer_callback_query(call.id, "❌ Регистрация закрыта.")
            exists = c.execute("SELECT 1 FROM tournament_entries WHERE tournament_id=? AND user_id=?",
                               (tid, call.from_user.id)).fetchone()
            if exists: return bot.answer_callback_query(call.id, "✅ Вы уже зарегистрированы!")
            ensure_user(call.from_user)
            c.execute("INSERT INTO tournament_entries VALUES(?,?,?)", (tid, call.from_user.id, ""))
            count = c.execute("SELECT COUNT(*) FROM tournament_entries WHERE tournament_id=?", (tid,)).fetchone()[0]
            bot.answer_callback_query(call.id, f"✅ Вы зарегистрированы! Участников: {count}")
            bot.send_message(call.message.chat.id, f"🏎 {uname(call.from_user)} записался в турнир <b>{html.escape(t['name'])}</b>! (Участников: {count})")
        elif action == "list":
            entries = c.execute("SELECT user_id FROM tournament_entries WHERE tournament_id=?", (tid,)).fetchall()
            if not entries: return bot.answer_callback_query(call.id, "👥 Пока никто не записался.")
            text = f"👥 <b>Участники турнира {html.escape(t['name'])}</b>\n"
            for i, e in enumerate(entries, 1):
                text += f"{i}. {mention_id(e['user_id'])}\n"
            bot.answer_callback_query(call.id)
            bot.send_message(call.message.chat.id, text)
        elif action == "end":
            if not is_chat_admin(call.message.chat.id, call.from_user.id):
                return bot.answer_callback_query(call.id, "⛔ Только администраторы.")
            entries = c.execute("SELECT user_id FROM tournament_entries WHERE tournament_id=?", (tid,)).fetchall()
            if not entries: return bot.answer_callback_query(call.id, "❌ Нет участников!")
            winner_id = random.choice(entries)["user_id"]
            c.execute("UPDATE tournaments SET status='finished',winner_id=? WHERE id=?", (winner_id, tid))
            # Награда победителю монетами
            try:
                prize_coins = int("".join(filter(str.isdigit, t["prize"] or ""))) or 0
                if prize_coins: c.execute("UPDATE users SET coins=coins+? WHERE user_id=?", (prize_coins, winner_id))
            except: pass
            bot.answer_callback_query(call.id, "🏆 Победитель определён!")
            bot.send_message(call.message.chat.id,
                f"🏆 <b>Турнир {html.escape(t['name'])} завершён!</b>\n"
                f"🎁 Приз: {html.escape(t['prize'])}\n"
                f"🥇 Победитель: {mention_id(winner_id)}\nПоздравляем!")

# ═══════════════════════════════════════════════════════════
# РЕПУТАЦИЯ
# ═══════════════════════════════════════════════════════════
@bot.message_handler(commands=["rep","реп","+rep"])
def cmd_rep(m):
    if not m.reply_to_message: return bot.reply_to(m, "↩️ Ответьте на сообщение участника.")
    target = m.reply_to_message.from_user
    if target.id == m.from_user.id: return bot.reply_to(m, "😅 Себе репутацию не дашь!")
    if target.is_bot: return bot.reply_to(m, "🤖 Ботам репутация не нужна.")
    now = int(time.time())
    with db() as c:
        cd = c.execute("SELECT given_at FROM rep_cooldown WHERE from_id=? AND to_id=?",
                       (m.from_user.id, target.id)).fetchone()
        if cd and now - cd["given_at"] < 86400:
            left = 86400 - (now - cd["given_at"])
            h, mm = divmod(left//60, 60)
            return bot.reply_to(m, f"⏳ Следующий +реп через {h}ч {mm}м.")
        c.execute("INSERT OR REPLACE INTO rep_cooldown VALUES(?,?,?)", (m.from_user.id, target.id, now))
        c.execute("UPDATE users SET rep=rep+1 WHERE user_id=?", (target.id,))
        u = c.execute("SELECT rep FROM users WHERE user_id=?", (target.id,)).fetchone()
    bot.reply_to(m, f"⭐ {uname(m.from_user)} дал +1 реп {uname(target)}! Теперь: {u['rep'] if u else 1}")

# ═══════════════════════════════════════════════════════════
# МОНЕТЫ
# ═══════════════════════════════════════════════════════════
@bot.message_handler(commands=["coins","монеты"])
def cmd_coins(m):
    ensure_user(m.from_user)
    u = get_user(m.from_user.id)
    bot.reply_to(m, f"🪙 У вас <b>{u['coins'] if u else 0}</b> монет.")

@bot.message_handler(commands=["daily","ежедневно","бонус"])
def cmd_daily(m):
    uid = m.from_user.id; now = int(time.time())
    ensure_user(m.from_user)
    u = get_user(uid)
    if u and now - u["last_daily"] < 86400:
        left = 86400 - (now - u["last_daily"])
        h, mm = divmod(left//60, 60)
        return bot.reply_to(m, f"⏳ Следующий бонус через {h}ч {mm}м.")
    streak = (u["daily_streak"] + 1) if u and now - u["last_daily"] < 172800 else 1
    bonus = random.randint(20, 100) + min(streak * 5, 100)
    with db() as c:
        c.execute("UPDATE users SET coins=coins+?,last_daily=?,daily_streak=? WHERE user_id=?",
                  (bonus, now, streak, uid))
        total = c.execute("SELECT coins FROM users WHERE user_id=?", (uid,)).fetchone()["coins"]
    fire = "🔥" * min(streak, 7)
    bot.reply_to(m, (
        f"🎁 <b>Ежедневный бонус!</b>\n"
        f"🔥 Серия: <b>{streak}</b> дней {fire}\n"
        f"💰 Получено: <b>+{bonus}</b> монет\n"
        f"🪙 Итого: <b>{total}</b>"
    ))

@bot.message_handler(commands=["send","перевод"])
def cmd_send(m):
    if not m.reply_to_message: return bot.reply_to(m, "↩️ Ответьте на сообщение участника.\nПример: /send 100")
    parts = (m.text or "").split()
    if len(parts) < 2 or not parts[1].isdigit(): return bot.reply_to(m, "Укажите сумму: /send 100")
    amount = int(parts[1])
    target = m.reply_to_message.from_user
    if target.id == m.from_user.id: return bot.reply_to(m, "Себе не переведёшь 😄")
    if target.is_bot: return bot.reply_to(m, "Ботам монеты не нужны.")
    ensure_user(m.from_user); ensure_user(target)
    u = get_user(m.from_user.id)
    if not u or u["coins"] < amount:
        return bot.reply_to(m, f"🪙 Недостаточно монет! У вас: {u['coins'] if u else 0}")
    with db() as c:
        c.execute("UPDATE users SET coins=coins-? WHERE user_id=?", (amount, m.from_user.id))
        c.execute("UPDATE users SET coins=coins+? WHERE user_id=?", (amount, target.id))
    bot.reply_to(m, f"✅ {uname(m.from_user)} → {uname(target)}: <b>{amount}🪙</b>")

@bot.message_handler(commands=["givecoins"])
def cmd_givecoins(m):
    if not is_admin(m.from_user.id): return bot.reply_to(m, "⛔ Только владелец.")
    uid, fname, _ = _target(m)
    if not uid: return bot.reply_to(m, "↩️ Ответьте на сообщение участника.")
    parts = (m.text or "").split()
    amount = int(parts[1]) if len(parts) >= 2 and parts[1].lstrip("-").isdigit() else 100
    with db() as c:
        c.execute("UPDATE users SET coins=coins+? WHERE user_id=?", (amount, uid))
        total = c.execute("SELECT coins FROM users WHERE user_id=?", (uid,)).fetchone()["coins"]
    bot.reply_to(m, f"🪙 {uname_id(uid,fname)}: {'+' if amount>=0 else ''}{amount} монет. Итого: {total}")

# ═══════════════════════════════════════════════════════════
# МАГАЗИН
# ═══════════════════════════════════════════════════════════
SHOP = {
    "vip":    ("💎 VIP",           500,  "VIP значок в профиле"),
    "racer":  ("🏎 Гонщик",        300,  "Значок профессионального гонщика"),
    "drifter":("💨 Дрифтер",       350,  "Значок мастера дрифта"),
    "tuner":  ("🔧 Тюнер",         200,  "Значок тюнера CPM2"),
    "legend": ("🌟 Легенда",        1000, "Элитный статус легенды"),
    "police": ("🚔 Коп",           400,  "Значок полицейского CPM2"),
    "xp2":    ("⚡ XP x2 (1 час)", 300,  "Двойной XP на 1 час (в разработке)"),
    "santa":  ("🎅 Санта",         250,  "❄️ Зимний значок Деда Мороза"),
    "frost":  ("❄️ Ледяной гонщик", 350,  "❄️ Для тех, кто не боится гололёда"),
    "snowking":("⛄ Снежный король", 600,  "❄️ Титул победителя снежных боёв"),
}

@bot.message_handler(commands=["shop","магазин"])
def cmd_shop(m):
    ensure_user(m.from_user)
    u = get_user(m.from_user.id)
    coins = u["coins"] if u else 0
    with db() as c:
        owned = [r[0] for r in c.execute("SELECT title FROM titles WHERE user_id=?", (m.from_user.id,)).fetchall()]
    text = f"🛒 <b>Магазин</b>\n🪙 У вас: {coins} монет\n━━━━━━━━━━━━━━━━\n"
    kb = types.InlineKeyboardMarkup(row_width=1)
    for key, (name, price, desc) in SHOP.items():
        status = "✅ Куплено" if key in owned else f"{price}🪙"
        text += f"{name} — {status}\n📝 {desc}\n\n"
        if key not in owned:
            kb.row(types.InlineKeyboardButton(f"{name} — {price}🪙", callback_data=f"buy_{m.from_user.id}_{key}"))
    bot.reply_to(m, text, reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("buy_"))
def cb_buy(call):
    parts = call.data.split("_", 2)
    uid, key = int(parts[1]), parts[2]
    if call.from_user.id != uid:
        return bot.answer_callback_query(call.id, "❌ Это не ваш магазин!")
    if key not in SHOP: return bot.answer_callback_query(call.id, "❌ Товар не найден.")
    name, price, _ = SHOP[key]
    with db() as c:
        exists = c.execute("SELECT 1 FROM titles WHERE user_id=? AND title=?", (uid, key)).fetchone()
        if exists: return bot.answer_callback_query(call.id, "✅ Уже куплено!")
        u = c.execute("SELECT coins FROM users WHERE user_id=?", (uid,)).fetchone()
        if not u or u["coins"] < price:
            return bot.answer_callback_query(call.id, f"🪙 Нужно {price} монет!")
        c.execute("UPDATE users SET coins=coins-? WHERE user_id=?", (price, uid))
        c.execute("INSERT OR IGNORE INTO titles VALUES(?,?)", (uid, key))
    bot.answer_callback_query(call.id, f"✅ Куплено: {name}!")
    bot.send_message(call.message.chat.id, f"🛒 {uname(call.from_user)} купил(а) <b>{name}</b> за {price}🪙!")

# ═══════════════════════════════════════════════════════════
# НОВОСТИ CPM2
# ═══════════════════════════════════════════════════════════
CPM2_NEWS = [
    ("CPM2 вышел в Steam Early Access", "8 октября 2026 года Car Parking Multiplayer 2 вышел в Early Access на Steam. Игра бесплатная, разработчик — OGames.", "Steam"),
    ("Кросс-платформа PC и мобилка", "CPM2 поддерживает полную кросс-платформу между ПК и мобильными устройствами через Google Firebase.", "OGames"),
    ("Пик игроков в Steam", "11 октября 2026 года был достигнут рекорд — 14 530 игроков онлайн одновременно в Steam.", "SteamDB"),
    ("Поддержка Linux", "CPM2 официально поддерживает Windows и Linux в Steam версии.", "Steam"),
    ("Движок Unity", "Игра создана на движке Unity с поддержкой полного геймпада и руля на ПК.", "OGames"),
    ("Discord сообщество", "Официальный Discord CPM2: discord.gg/cpmtwo", "OGames"),
    ("Планы Early Access", "Разработчики обещают 1-2 года поддержки: UI, кастомные кнопки, баг-фиксы.", "OGames"),
]

_last_news_index = [0]

@bot.message_handler(commands=["news","новости"])
def cmd_news(m):
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.row(
        types.InlineKeyboardButton("◀️ Пред.", callback_data="news_prev"),
        types.InlineKeyboardButton("▶️ След.", callback_data="news_next"),
    )
    idx = _last_news_index[0]
    title, body, source = CPM2_NEWS[idx]
    text = (
        f"📰 <b>Новости CPM2</b> [{idx+1}/{len(CPM2_NEWS)}]\n"
        f"━━━━━━━━━━━━━━━━\n"
        f"<b>{html.escape(title)}</b>\n\n"
        f"{html.escape(body)}\n\n"
        f"📌 Источник: {source}"
    )
    bot.reply_to(m, text, reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data in ("news_prev","news_next"))
def cb_news(call):
    if call.data == "news_next":
        _last_news_index[0] = (_last_news_index[0] + 1) % len(CPM2_NEWS)
    else:
        _last_news_index[0] = (_last_news_index[0] - 1) % len(CPM2_NEWS)
    idx = _last_news_index[0]
    title, body, source = CPM2_NEWS[idx]
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.row(
        types.InlineKeyboardButton("◀️ Пред.", callback_data="news_prev"),
        types.InlineKeyboardButton("▶️ След.", callback_data="news_next"),
    )
    text = (
        f"📰 <b>Новости CPM2</b> [{idx+1}/{len(CPM2_NEWS)}]\n"
        f"━━━━━━━━━━━━━━━━\n"
        f"<b>{html.escape(title)}</b>\n\n"
        f"{html.escape(body)}\n\n"
        f"📌 Источник: {source}"
    )
    try: bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=kb)
    except: pass
    bot.answer_callback_query(call.id)

# ═══════════════════════════════════════════════════════════
# ИГРЫ — КОСТИ / СЛОТЫ / ДУЭЛЬ / МОНЕТКА / ЧИСЛО
# ═══════════════════════════════════════════════════════════
_cooldowns = {}
def cooldown(uid, key, secs):
    now = time.time()
    last = _cooldowns.get(f"{key}_{uid}", 0)
    if now - last < secs: return int(secs - (now-last))
    _cooldowns[f"{key}_{uid}"] = now; return 0

@bot.message_handler(commands=["dice","кости"])
def cmd_dice(m):
    cd = cooldown(m.from_user.id, "dice", 30)
    if cd: return bot.reply_to(m, f"⏳ Подождите {cd} сек.")
    parts = (m.text or "").split(); bet = 0
    if len(parts) >= 2 and parts[1].isdigit(): bet = min(int(parts[1]), 500)
    ensure_user(m.from_user)
    u = get_user(m.from_user.id)
    if bet > 0 and (not u or u["coins"] < bet):
        return bot.reply_to(m, f"🪙 Недостаточно монет! Есть: {u['coins'] if u else 0}")
    p, b = random.randint(1,6), random.randint(1,6)
    dice_faces = ["⚀","⚁","⚂","⚃","⚄","⚅"]
    text = f"🎲 Вы: <b>{p}</b> {dice_faces[p-1]} | Бот: <b>{b}</b> {dice_faces[b-1]}\n"
    if bet > 0:
        with db() as c:
            if p > b: c.execute("UPDATE users SET coins=coins+? WHERE user_id=?", (bet, m.from_user.id)); text += f"🏆 +{bet}🪙"
            elif p < b: c.execute("UPDATE users SET coins=coins-? WHERE user_id=?", (bet, m.from_user.id)); text += f"💸 -{bet}🪙"
            else: text += "🤝 Ничья!"
    else: text += "🏆 Победа!" if p > b else ("💸 Проигрыш." if p < b else "🤝 Ничья!")
    bot.reply_to(m, text)

SLOT_ICONS = ["🍒","🍋","🍊","🍇","⭐","💎","🚗","🏁"]
SLOT_MULT  = {"🍒":2,"🍋":2,"🍊":3,"🍇":3,"⭐":5,"💎":10,"🚗":7,"🏁":15}

@bot.message_handler(commands=["slot","слот"])
def cmd_slot(m):
    cd = cooldown(m.from_user.id, "slot", 20)
    if cd: return bot.reply_to(m, f"⏳ Подождите {cd} сек.")
    parts = (m.text or "").split(); bet = 10
    if len(parts) >= 2 and parts[1].isdigit(): bet = min(max(int(parts[1]),1),1000)
    ensure_user(m.from_user)
    u = get_user(m.from_user.id)
    if not u or u["coins"] < bet: return bot.reply_to(m, f"🪙 Нужно {bet} монет! Есть: {u['coins'] if u else 0}")
    s = [random.choice(SLOT_ICONS) for _ in range(3)]
    text = f"🎰 [ {s[0]} | {s[1]} | {s[2]} ]\n"
    with db() as c:
        if s[0]==s[1]==s[2]:
            mult = SLOT_MULT.get(s[0],2); win = bet*mult
            c.execute("UPDATE users SET coins=coins+? WHERE user_id=?", (win-bet, m.from_user.id))
            text += f"🎊 <b>ДЖЕКПОТ x{mult}!</b> +{win}🪙"
        elif len(set(s)) < 3:
            text += f"✨ Два одинаковых! Ставка возвращена {bet}🪙"
        else:
            c.execute("UPDATE users SET coins=coins-? WHERE user_id=?", (bet, m.from_user.id))
            text += f"😔 Не повезло. -{bet}🪙"
    bot.reply_to(m, text)

@bot.message_handler(commands=["flip","монетка"])
def cmd_flip(m):
    cd = cooldown(m.from_user.id, "flip", 10)
    if cd: return bot.reply_to(m, f"⏳ {cd} сек.")
    parts = (m.text or "").split()
    side, bet = None, 0
    for p in parts[1:]:
        if p.lower() in ("орёл","eagle","heads"): side="heads"
        elif p.lower() in ("решка","tails"): side="tails"
        elif p.isdigit(): bet = min(int(p),500)
    result = random.choice(["heads","tails"])
    emoji = "🦅 Орёл!" if result=="heads" else "🔄 Решка!"
    if bet>0 and side:
        ensure_user(m.from_user); u = get_user(m.from_user.id)
        if not u or u["coins"]<bet: return bot.reply_to(m, "🪙 Недостаточно монет!")
        with db() as c:
            if result==side: c.execute("UPDATE users SET coins=coins+? WHERE user_id=?", (bet,m.from_user.id)); bot.reply_to(m, f"🪙 {emoji} +{bet}🪙")
            else: c.execute("UPDATE users SET coins=coins-? WHERE user_id=?", (bet,m.from_user.id)); bot.reply_to(m, f"🪙 {emoji} -{bet}🪙")
    else: bot.reply_to(m, f"🪙 {emoji}")

_guess_games = {}
@bot.message_handler(commands=["guess","угадай"])
def cmd_guess(m):
    _guess_games[m.chat.id] = {"n":random.randint(1,100),"tries":0}
    bot.reply_to(m, "🎲 Загадал число от <b>1 до 100</b>! Угадайте!")

_duels = {}
@bot.message_handler(commands=["duel","дуэль"])
def cmd_duel(m):
    if not m.reply_to_message: return bot.reply_to(m, "↩️ Ответьте на сообщение участника.\nПример: /duel 50")
    target = m.reply_to_message.from_user
    if target.id==m.from_user.id or target.is_bot: return bot.reply_to(m, "❌ Невозможная дуэль.")
    parts=(m.text or "").split(); bet=50
    if len(parts)>=2 and parts[1].isdigit(): bet=min(int(parts[1]),500)
    ensure_user(m.from_user); ensure_user(target)
    for uid in (m.from_user.id, target.id):
        u=get_user(uid)
        if not u or u["coins"]<bet: return bot.reply_to(m, f"🪙 У одного из участников недостаточно монет ({bet}).")
    _duels[m.chat.id]={"c":m.from_user.id,"cn":m.from_user.first_name,"t":target.id,"tn":target.first_name,"bet":bet,"exp":time.time()+60}
    kb=types.InlineKeyboardMarkup(row_width=2)
    kb.row(
        types.InlineKeyboardButton("✅ Принять",callback_data=f"duel_a_{m.chat.id}"),
        types.InlineKeyboardButton("❌ Отказать",callback_data=f"duel_d_{m.chat.id}"),
    )
    bot.reply_to(m, f"⚔️ {uname(m.from_user)} вызывает {uname(target)} на дуэль!\n🪙 Ставка: {bet}", reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("duel_"))
def cb_duel(call):
    p=call.data.split("_"); action,cid=p[1],int(p[2])
    d=_duels.get(cid)
    if not d or time.time()>d["exp"]: _duels.pop(cid,None); return bot.answer_callback_query(call.id,"⏰ Время вышло.")
    if call.from_user.id!=d["t"]: return bot.answer_callback_query(call.id,"⚔️ Не ваша дуэль!")
    if action=="d":
        _duels.pop(cid,None); bot.answer_callback_query(call.id,"❌")
        return bot.send_message(cid, f"❌ {uname(call.from_user)} отказался от дуэли.")
    _duels.pop(cid,None); bot.answer_callback_query(call.id,"⚔️ Принято!")
    r1,r2=random.randint(1,100),random.randint(1,100)
    bet=d["bet"]
    if r1==r2:
        bot.send_message(cid, f"🤝 Ничья! ({r1}={r2}) Монеты возвращены.")
    else:
        win_id=d["c"] if r1>r2 else d["t"]
        los_id=d["t"] if r1>r2 else d["c"]
        wname=d["cn"] if r1>r2 else d["tn"]
        with db() as c:
            c.execute("UPDATE users SET coins=coins+? WHERE user_id=?",(bet,win_id))
            c.execute("UPDATE users SET coins=coins-? WHERE user_id=?",(bet,los_id))
        bot.send_message(cid, f"⚔️ {d['cn']}: {r1} vs {d['tn']}: {r2}\n🏆 Победитель: {uname_id(win_id,wname)} +{bet}🪙")

# ═══════════════════════════════════════════════════════════
# РОЗЫГРЫШИ
# ═══════════════════════════════════════════════════════════
@bot.message_handler(commands=["giveaway","розыгрыш"])
def cmd_giveaway(m):
    if not is_chat_admin(m.chat.id, m.from_user.id): return bot.reply_to(m, "⛔ Только администраторы.")
    parts=(m.text or "").split(None,2)
    minutes=int(parts[1]) if len(parts)>=2 and parts[1].isdigit() else 60
    prize=parts[2] if len(parts)>=3 else "Приз от администрации"
    start_giveaway(m.chat.id, max(1, minutes), prize, m.from_user.id)

@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("gw_"))
def cb_giveaway(call):
    gid=int(call.data[3:])
    if gid==0: return bot.answer_callback_query(call.id,"⏳")
    with db() as c:
        gw=c.execute("SELECT * FROM giveaways WHERE id=?",(gid,)).fetchone()
        if not gw or not gw["active"]: return bot.answer_callback_query(call.id,"❌ Розыгрыш завершён.")
        ex=c.execute("SELECT 1 FROM giveaway_entries WHERE giveaway_id=? AND user_id=?",(gid,call.from_user.id)).fetchone()
        if ex: return bot.answer_callback_query(call.id,"✅ Вы уже участвуете!")
        ensure_user(call.from_user)
        c.execute("INSERT INTO giveaway_entries VALUES(?,?)",(gid,call.from_user.id))
        cnt=c.execute("SELECT COUNT(*) FROM giveaway_entries WHERE giveaway_id=?",(gid,)).fetchone()[0]
    left=max(0,gw["end_time"]-int(time.time()))//60
    kb=types.InlineKeyboardMarkup()
    kb.row(types.InlineKeyboardButton("🎉 Участвовать",callback_data=f"gw_{gid}"))
    try: bot.edit_message_text(
        f"🎁 <b>РОЗЫГРЫШ</b>\n━━━━━━━━━━━━━━━━\n"
        f"🏆 Приз: <b>{html.escape(gw['prize'])}</b>\n⏱ ~{left} мин.\n👥 Участников: {cnt}",
        gw["chat_id"],gw["message_id"],reply_markup=kb)
    except: pass
    bot.answer_callback_query(call.id,"🎉 Вы участвуете!")

# ═══════════════════════════════════════════════════════════
# ПРАВИЛА / НАСТРОЙКИ / ПРОЧЕЕ
# ═══════════════════════════════════════════════════════════

@bot.message_handler(commands=["rules","правила"])
def cmd_rules(m):
    cid=m.chat.id
    text=kv_get(f"rules_{cid}", '❄️ <b>ПРАВИЛА ГРУППЫ FLORIN CPM2</b> ❄️\n━━━━━━━━━━━━━━━━━━━━\n1. 🤝 <b>Уважение.</b> Общайтесь спокойно. Запрещены оскорбления, травля, угрозы и провокации.\n2. 🚫 <b>Без мата и токсичности.</b> Не устраивайте ссоры и не переходите на личности.\n3. 📵 <b>Без спама.</b> Не флудите, не отправляйте повторяющиеся сообщения и бессмысленные цепочки.\n4. 🔗 <b>Без рекламы.</b> Ссылки, самореклама, приглашения в другие чаты и продвижение проектов — только с разрешения администрации.\n5. 🚗 <b>Тема группы — Car Parking Multiplayer 2.</b> Обсуждайте игру, машины, тюнинг, обновления, обмен опытом и игровые события.\n6. ⚠️ <b>Честная игра и сделки.</b> Запрещены обман, мошенничество, выдача себя за другого игрока и намеренное введение участников в заблуждение.\n7. 🔒 <b>Безопасность.</b> Не публикуйте чужие личные данные, номера телефонов, пароли и приватную переписку без согласия.\n8. 🖼️ <b>Контент.</b> Запрещены материалы 18+, шокирующий контент и файлы/ссылки, способные навредить участникам.\n9. 👮 <b>Администрация.</b> Выполняйте законные требования модераторов. Спорные ситуации решайте спокойно, через личное обращение к администрации.\n10. 🎮 <b>Честные игровые обсуждения.</b> Не выдавайте слухи за официальные новости; отмечайте непроверенную информацию.\n━━━━━━━━━━━━━━━━━━━━\n⚖️ <b>Наказания:</b> предупреждение, временное ограничение общения или удаление из группы — в зависимости от нарушения.\n🔨 <b>3 предупреждения = бан.</b> За серьёзные нарушения администрация может выдать бан сразу.\n\n🎄 Спасибо, что помогаете сохранять Florin CPM2 дружной и уютной зимней командой! ❄️')
    kb=types.InlineKeyboardMarkup()
    kb.row(types.InlineKeyboardButton("✅ Прочитал(а)",callback_data="rules_ok"))
    bot.reply_to(m,text,reply_markup=kb)

@bot.message_handler(commands=["setrules"])
def cmd_setrules(m):
    if not is_chat_admin(m.chat.id,m.from_user.id): return bot.reply_to(m,"⛔ Только администраторы.")
    parts=(m.text or "").split(None,1)
    if len(parts)<2: return bot.reply_to(m,"Формат: /setrules [текст]")
    kv_set(f"rules_{m.chat.id}", f"📋 <b>Правила</b>\n━━━━━━━━━━━━━━━━\n{html.escape(parts[1])}")
    bot.reply_to(m,"✅ Правила обновлены!")

@bot.message_handler(commands=["poll","опрос"])
def cmd_poll(m):
    if not is_chat_admin(m.chat.id,m.from_user.id): return bot.reply_to(m,"⛔ Только администраторы.")
    text=(m.text or "").split(None,1)
    if len(text)<2: return bot.reply_to(m,"Формат: /poll Вопрос | Вариант1 | Вариант2")
    parts=[p.strip() for p in text[1].split("|")]
    if len(parts)<3: return bot.reply_to(m,"Нужен вопрос и минимум 2 варианта.")
    try: bot.send_poll(m.chat.id,parts[0],parts[1:][:10],is_anonymous=False)
    except Exception as e: bot.reply_to(m,f"❌ {e}")

@bot.message_handler(commands=["remind","напомни"])
def cmd_remind(m):
    if not is_chat_admin(m.chat.id,m.from_user.id): return bot.reply_to(m,"⛔ Только администраторы.")
    parts=(m.text or "").split(None,2)
    if len(parts)<3 or not parts[1].isdigit(): return bot.reply_to(m,"Формат: /remind [мин] [текст]")
    minutes,text_r,cid=int(parts[1]),parts[2],m.chat.id
    with db() as c: c.execute("INSERT INTO reminders(chat_id,fire_at,text) VALUES(?,?,?)", (cid,int(time.time())+minutes*60,text_r))
    bot.reply_to(m,f"⏰ Напоминание через {minutes} мин.")

@bot.callback_query_handler(func=lambda c: c.data in ("rules_ok","show_rules"))
def cb_rules_ok(call):
    if call.data=="show_rules":
        bot.answer_callback_query(call.id)
        cmd_rules(call.message)
    else: bot.answer_callback_query(call.id,"✅ Добро пожаловать!")

@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("show_me_"))
def cb_show_me(call):
    bot.answer_callback_query(call.id)
    text, kb = _profile_text_kb(call.from_user)
    bot.send_message(call.message.chat.id, text, reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("setavatar_"))
def cb_setavatar_btn(call):
    bot.answer_callback_query(call.id)
    _send_avatar_picker(call.message.chat.id, call.from_user)

@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("setbio_"))
def cb_setbio_btn(call):
    bot.answer_callback_query(call.id,"Используйте /setbio [текст]")

@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("garage_"))
def cb_garage_btn(call):
    bot.answer_callback_query(call.id)
    _send_garage(call.message.chat.id, call.from_user)

# ═══════════════════════════════════════════════════════════
# ЛОГИКА ЦИФР (угадай число) — вызывается из main_handler
# ═══════════════════════════════════════════════════════════
def handle_guess_answer(m, text):
    g=_guess_games[m.chat.id]; g["tries"]+=1; n=int(text)
    if n==g["n"]:
        del _guess_games[m.chat.id]
        with db() as c: c.execute("UPDATE users SET coins=coins+50 WHERE user_id=?",(m.from_user.id,))
        bot.reply_to(m,f"🎉 {uname(m.from_user)} угадал(а) за {g['tries']} попыток! +50🪙")
    elif n<g["n"]: bot.reply_to(m,"⬆️ Больше!")
    else: bot.reply_to(m,"⬇️ Меньше!")

# ═══════════════════════════════════════════════════════════
# 🛡 КАПЧА НОВИЧКОВ
# ═══════════════════════════════════════════════════════════
CAPTCHA_SEC = 120
_captcha = {}   # (cid, uid) -> message_id

def _unrestrict(cid, uid):
    """Возвращает участнику права по умолчанию для этого чата."""
    perms = None
    try: perms = bot.get_chat(cid).permissions
    except Exception: pass
    if perms is None:
        perms = types.ChatPermissions(can_send_messages=True, can_send_media_messages=True,
                                      can_send_polls=True, can_send_other_messages=True,
                                      can_add_web_page_previews=True)
    bot.restrict_chat_member(cid, uid, permissions=perms)

def send_welcome(cid, user):
    if not get_setting(cid, "welcome_en"): return
    texts = [
        f"👋 Добро пожаловать в <b>Florin CPM2</b>, {uname(user)}!\n🚗 Правила в /rules. Удачи на трассах!",
        f"🏁 {uname(user)} заглянул в наш гараж! Добро пожаловать!\n🔧 Прочитай /rules и зарегистрируй свою машину /addcar",
        f"🎉 Новый гонщик, {uname(user)}! Добавь свою тачку командой /addcar 🚗",
    ]
    if winter_on():
        texts = [t.format(u=uname(user)) for t in WINTER_WELCOME]
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.row(
        types.InlineKeyboardButton("📋 Правила", callback_data="show_rules"),
        types.InlineKeyboardButton("🚗 Мой профиль", callback_data=f"show_me_{user.id}"),
    )
    try: bot.send_message(cid, random.choice(texts), reply_markup=kb)
    except Exception as e: print("welcome:", e)

def start_captcha(cid, user):
    try:
        bot.restrict_chat_member(cid, user.id, permissions=types.ChatPermissions(can_send_messages=False))
    except Exception:
        return False   # у бота нет прав — капчу пропускаем
    kb = types.InlineKeyboardMarkup()
    kb.row(types.InlineKeyboardButton("❄️ Я не бот — войти", callback_data=f"cap_{cid}_{user.id}"))
    try:
        msg = bot.send_message(cid, f"🛡 {uname(user)}, нажмите кнопку в течение {CAPTCHA_SEC} сек., "
                                    f"иначе придётся покинуть чат.", reply_markup=kb)
    except Exception:
        try: _unrestrict(cid, user.id)
        except Exception: pass
        return False
    _captcha[(cid, user.id)] = msg.message_id
    t = threading.Timer(CAPTCHA_SEC, _captcha_expire, (cid, user.id)); t.daemon = True; t.start()
    return True

def _captcha_expire(cid, uid):
    mid = _captcha.pop((cid, uid), None)
    if mid is None: return
    try: bot.ban_chat_member(cid, uid); time.sleep(0.3); bot.unban_chat_member(cid, uid, only_if_banned=True)
    except Exception as e: print("captcha kick:", e)
    try: bot.delete_message(cid, mid)
    except Exception: pass

@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("cap_"))
def cb_captcha(call):
    try: _, scid, suid = call.data.split("_"); cid, uid = int(scid), int(suid)
    except Exception: return bot.answer_callback_query(call.id)
    if call.from_user.id != uid:
        return bot.answer_callback_query(call.id, "❄️ Эта кнопка не для вас.", show_alert=True)
    _captcha.pop((cid, uid), None)
    try: _unrestrict(cid, uid)
    except Exception as e: print("captcha unrestrict:", e)
    bot.answer_callback_query(call.id, "✅ Добро пожаловать!")
    try: bot.delete_message(cid, call.message.message_id)
    except Exception: pass
    send_welcome(cid, call.from_user)

# ═══════════════════════════════════════════════════════════
# 🚨 ЖАЛОБЫ / ОБЪЯВЛЕНИЯ / ЗАКРЕП / ЗАКРЫТИЕ ЧАТА
# ═══════════════════════════════════════════════════════════
def msg_link(chat, mid):
    if getattr(chat, "username", None): return f"https://t.me/{chat.username}/{mid}"
    if str(chat.id).startswith("-100"): return f"https://t.me/c/{str(chat.id)[4:]}/{mid}"
    return None

@bot.message_handler(commands=["report", "репорт", "жалоба"])
def cmd_report(m):
    if m.chat.type not in ("group", "supergroup"): return
    if not m.reply_to_message or not m.reply_to_message.from_user:
        return bot.reply_to(m, "↩️ Ответьте командой /report на сообщение нарушителя.")
    target = m.reply_to_message.from_user
    if target.is_bot or target.id == m.from_user.id:
        return bot.reply_to(m, "🤔 На это сообщение жаловаться нельзя.")
    cd = cooldown(m.from_user.id, "report", 60)
    if cd: return bot.reply_to(m, f"⏳ Следующая жалоба через {cd} сек.")
    parts = (m.text or "").split(None, 1)
    reason = html.escape(parts[1]) if len(parts) > 1 else "не указана"
    link = msg_link(m.chat, m.reply_to_message.message_id)
    pings = ""
    try:
        admins = [a.user for a in bot.get_chat_administrators(m.chat.id) if not a.user.is_bot][:5]
        pings = " ".join(f"<a href='tg://user?id={a.id}'>👮</a>" for a in admins)
    except Exception: pass
    text = (f"🚨 <b>Жалоба</b>\n👤 От: {uname(m.from_user)}\n🎯 На: {uname(target)}\n📝 Причина: {reason}\n"
            + (f"🔗 <a href='{link}'>Перейти к сообщению</a>\n" if link else "") + pings)
    bot.send_message(m.chat.id, text, reply_to_message_id=m.reply_to_message.message_id)
    log(f"REPORT от {uname(m.from_user, False)} на {uname(target, False)}: {reason}")
    try: bot.delete_message(m.chat.id, m.message_id)
    except Exception: pass

@bot.message_handler(commands=["announce", "объявление"])
def cmd_announce(m):
    if not is_chat_admin(m.chat.id, m.from_user.id): return bot.reply_to(m, "⛔ Только администраторы.")
    parts = (m.text or "").split(None, 1)
    if len(parts) < 2: return bot.reply_to(m, "Формат: /announce [текст]")
    sent = bot.send_message(m.chat.id, f"📢 <b>Объявление</b>\n━━━━━━━━━━━━━━━━\n{html.escape(parts[1])}")
    try: bot.pin_chat_message(m.chat.id, sent.message_id, disable_notification=False)
    except Exception: pass

@bot.message_handler(commands=["pin", "закрепить"])
def cmd_pin(m):
    if not is_chat_admin(m.chat.id, m.from_user.id): return bot.reply_to(m, "⛔ Только администраторы.")
    if not m.reply_to_message: return bot.reply_to(m, "↩️ Ответьте на сообщение, которое нужно закрепить.")
    try: bot.pin_chat_message(m.chat.id, m.reply_to_message.message_id)
    except Exception as e: bot.reply_to(m, f"❌ {e}")

@bot.message_handler(commands=["unpin", "открепить"])
def cmd_unpin(m):
    if not is_chat_admin(m.chat.id, m.from_user.id): return bot.reply_to(m, "⛔ Только администраторы.")
    try:
        if m.reply_to_message: bot.unpin_chat_message(m.chat.id, m.reply_to_message.message_id)
        else: bot.unpin_chat_message(m.chat.id)
    except Exception as e: bot.reply_to(m, f"❌ {e}")

def lock_chat(cid):
    try:
        cur = bot.get_chat(cid).permissions
        if cur and cur.can_send_messages: kv_set(f"lockperms_{cid}", cur.to_json())
    except Exception: pass
    bot.set_chat_permissions(cid, types.ChatPermissions(can_send_messages=False))

def unlock_chat(cid):
    perms = None
    raw = kv_get(f"lockperms_{cid}")
    if raw:
        try: perms = types.ChatPermissions.de_json(raw)
        except Exception: perms = None
    if perms is None:
        perms = types.ChatPermissions(can_send_messages=True, can_send_media_messages=True,
                                      can_send_polls=True, can_send_other_messages=True,
                                      can_add_web_page_previews=True)
    bot.set_chat_permissions(cid, perms)

@bot.message_handler(commands=["lock", "закрыть"])
def cmd_lock(m):
    if not is_chat_admin(m.chat.id, m.from_user.id): return bot.reply_to(m, "⛔ Только администраторы.")
    try: lock_chat(m.chat.id); bot.reply_to(m, "🔒 Чат закрыт. Писать могут только админы. Открыть: /unlock")
    except Exception as e: bot.reply_to(m, f"❌ {e}")

@bot.message_handler(commands=["unlock", "открыть"])
def cmd_unlock(m):
    if not is_chat_admin(m.chat.id, m.from_user.id): return bot.reply_to(m, "⛔ Только администраторы.")
    try: unlock_chat(m.chat.id); bot.reply_to(m, "🔓 Чат снова открыт!")
    except Exception as e: bot.reply_to(m, f"❌ {e}")

# ═══════════════════════════════════════════════════════════
# 🎄 ЗИМНИЕ ИВЕНТЫ: НОВЫЙ ГОД / АДВЕНТ / СНЕЖКИ
# ═══════════════════════════════════════════════════════════
@bot.message_handler(commands=["newyear", "нг", "новыйгод"])
def cmd_newyear(m):
    now = datetime.now()
    if now.month == 1 and now.day == 1:
        return bot.reply_to(m, "🎆🎄 <b>С НОВЫМ ГОДОМ!</b> 🎄🎆\nПусть трассы будут свободны, а тюнинг — быстрым! 🏎")
    d = datetime(now.year + 1, 1, 1) - now
    hours, rem = divmod(d.seconds, 3600)
    bot.reply_to(m, (f"🎄 <b>До Нового года</b>\n━━━━━━━━━━━━━━━━\n"
                     f"⏳ <b>{d.days}</b> дн. <b>{hours}</b> ч. <b>{rem // 60}</b> мин.\n\n"
                     f"🎁 Не забывайте открывать подарки: /advent"))

@bot.message_handler(commands=["advent", "адвент", "календарь"])
def cmd_advent(m):
    now = datetime.now()
    if now.month != 12:
        return bot.reply_to(m, "🎄 Новогодний календарь работает с 1 по 31 декабря. Возвращайтесь в декабре!")
    day, year, uid = now.day, now.year, m.from_user.id
    ensure_user(m.from_user)
    with db() as c:
        done = c.execute("SELECT 1 FROM advent WHERE user_id=? AND year=? AND day=?", (uid, year, day)).fetchone()
        opened = c.execute("SELECT COUNT(*) FROM advent WHERE user_id=? AND year=?", (uid, year)).fetchone()[0]
    if done:
        return bot.reply_to(m, f"🎁 Окошко <b>{day} декабря</b> уже открыто ({opened}/31). Завтра ждёт новое!")
    reward = random.randint(30, 80) + day * 3
    special = ""
    if day in (24, 25): reward += 300; special = "\n🎅 <b>Рождественский бонус +300!</b>"
    if day == 31: reward += 500; special = "\n🎆 <b>Новогодний бонус +500!</b>"
    with db() as c:
        c.execute("INSERT OR IGNORE INTO advent(user_id,year,day) VALUES(?,?,?)", (uid, year, day))
        c.execute("UPDATE users SET coins=coins+? WHERE user_id=?", (reward, uid))
        total = c.execute("SELECT coins FROM users WHERE user_id=?", (uid,)).fetchone()["coins"]
    bar = "🎁" * min(opened + 1, 10) + "▫️" * max(0, 10 - (opened + 1))
    bot.reply_to(m, (f"🎄 <b>Адвент-календарь · {day} декабря</b>\n━━━━━━━━━━━━━━━━\n"
                     f"🎁 Вы открыли окошко и нашли <b>{reward}🪙</b>!{special}\n"
                     f"{bar}\n📅 Открыто: <b>{opened + 1}/31</b> · 🪙 Итого: <b>{total}</b>"))

SNOW_HIT = ["❄️ {a} метко запустил снежок в {b}! Прямо в шапку! ⛄",
            "🧊 {a} закинул снежок за шиворот {b}! Брр!",
            "☃️ Снежок от {a} разлетелся о капюшон {b}!"]
SNOW_MISS = ["💨 {a} кинул снежок, но {b} ловко увернулся!",
             "🌨 Снежок {a} улетел в сугроб — {b} даже не заметил.",
             "🦌 Снежок {a} попал в проходящего оленя. {b} цел и невредим."]

@bot.message_handler(commands=["snowball", "снежок"])
def cmd_snowball(m):
    if not winter_on(): return bot.reply_to(m, "☀️ Снег растаял — снежки только зимой!")
    if not m.reply_to_message or not m.reply_to_message.from_user:
        return bot.reply_to(m, "❄️ Ответьте командой на сообщение того, в кого кидаем снежок!")
    t = m.reply_to_message.from_user
    if t.is_bot: return bot.reply_to(m, "🤖 Боты в снежки не играют.")
    if t.id == m.from_user.id: return bot.reply_to(m, "😅 Кидать снежок в себя — странная затея.")
    cd = cooldown(m.from_user.id, "snow", 25)
    if cd: return bot.reply_to(m, f"⏳ Лепим новый снежок… {cd} сек.")
    ensure_user(m.from_user); ensure_user(t)
    hit = random.random() < 0.65
    crit = hit and random.random() < 0.15
    gain = 10 if crit else (3 if hit else 0)
    with db() as c:
        c.execute("INSERT INTO snowballs(user_id,thrown,hits) VALUES(?,1,?) "
                  "ON CONFLICT(user_id) DO UPDATE SET thrown=thrown+1, hits=hits+?",
                  (m.from_user.id, int(hit), int(hit)))
        if hit:
            c.execute("INSERT INTO snowballs(user_id,got) VALUES(?,1) "
                      "ON CONFLICT(user_id) DO UPDATE SET got=got+1", (t.id,))
            c.execute("UPDATE users SET coins=coins+? WHERE user_id=?", (gain, m.from_user.id))
    tpl = random.choice(SNOW_HIT if hit else SNOW_MISS)
    text = tpl.format(a=uname(m.from_user), b=uname(t))
    if crit: text += f"\n💥 <b>Критический бросок!</b> +{gain}🪙"
    elif hit: text += f"\n+{gain}🪙"
    bot.reply_to(m, text)

@bot.message_handler(commands=["snowtop", "топснежков"])
def cmd_snowtop(m):
    with db() as c:
        rows = c.execute("SELECT s.user_id,s.hits,s.thrown,s.got,u.first_name FROM snowballs s "
                         "LEFT JOIN users u ON u.user_id=s.user_id WHERE s.hits>0 ORDER BY s.hits DESC LIMIT 10").fetchall()
    if not rows: return bot.reply_to(m, "❄️ Пока никто не кидал снежки. Начните: /snowball (ответом)")
    medals = ["🥇", "🥈", "🥉"] + ["▫️"] * 7
    text = "⛄ <b>Снежная битва · Топ-10</b>\n━━━━━━━━━━━━━━━━\n"
    for i, r in enumerate(rows):
        acc = int(r["hits"] / r["thrown"] * 100) if r["thrown"] else 0
        text += f"{medals[i]} {uname_id(r['user_id'], r['first_name'] or r['user_id'])} — {r['hits']} попаданий ({acc}%)\n"
    bot.reply_to(m, text)

# ═══════════════════════════════════════════════════════════
# ⏱ ФОН: РОЗЫГРЫШИ И НАПОМИНАНИЯ (переживают перезапуск)
# ═══════════════════════════════════════════════════════════
def start_giveaway(chat_id, minutes, prize, created_by):
    end_time = int(time.time()) + minutes * 60
    with db() as c:
        cur = c.execute("INSERT INTO giveaways(chat_id,message_id,prize,end_time,created_by) VALUES(?,?,?,?,?)",
                        (chat_id, 0, prize, end_time, created_by))
        gid = cur.lastrowid
    kb = types.InlineKeyboardMarkup()
    kb.row(types.InlineKeyboardButton("🎉 Участвовать", callback_data=f"gw_{gid}"))
    msg = bot.send_message(chat_id,
        f"🎁 <b>РОЗЫГРЫШ</b>\n━━━━━━━━━━━━━━━━\n🏆 Приз: <b>{html.escape(prize)}</b>\n"
        f"⏱ {minutes} мин.\n👥 Участников: 0", reply_markup=kb)
    with db() as c: c.execute("UPDATE giveaways SET message_id=? WHERE id=?", (msg.message_id, gid))
    return gid

def finish_giveaway(gid):
    with db() as c:
        gw = c.execute("SELECT * FROM giveaways WHERE id=?", (gid,)).fetchone()
        if not gw or not gw["active"]: return False
        c.execute("UPDATE giveaways SET active=0 WHERE id=?", (gid,))
        entries = c.execute("SELECT user_id FROM giveaway_entries WHERE giveaway_id=?", (gid,)).fetchall()
        winner = random.choice(entries)["user_id"] if entries else None
        if winner:
            c.execute("UPDATE giveaways SET winner_id=? WHERE id=?", (winner, gid))
            mt = re.search(r"(\d+)\s*🪙", gw["prize"] or "")
            if mt: c.execute("UPDATE users SET coins=coins+? WHERE user_id=?", (int(mt.group(1)), winner))
    try: bot.edit_message_reply_markup(gw["chat_id"], gw["message_id"], reply_markup=None)
    except Exception: pass
    try:
        if not winner:
            bot.send_message(gw["chat_id"], "🎁 Розыгрыш завершён — никто не участвовал.")
        else:
            bot.send_message(gw["chat_id"],
                f"🎊 <b>Розыгрыш завершён!</b>\n🏆 Приз: {html.escape(gw['prize'] or '')}\n"
                f"🥇 Победитель: {mention_id(winner)}\nПоздравляем!")
    except Exception as e: print("giveaway msg:", e)
    return True

def finish_tournament(tid):
    """Завершает турнир, выбирает победителя случайно. Возвращает текст для всплывающего ответа."""
    with db() as c:
        t = c.execute("SELECT * FROM tournaments WHERE id=?", (tid,)).fetchone()
        if not t: return "❌ Турнир не найден."
        if t["status"] != "open": return "ℹ️ Турнир уже завершён."
        entries = c.execute("SELECT user_id FROM tournament_entries WHERE tournament_id=?", (tid,)).fetchall()
        if not entries: return "❌ Нет участников!"
        winner = random.choice(entries)["user_id"]
        c.execute("UPDATE tournaments SET status='finished',winner_id=? WHERE id=?", (winner, tid))
        mt = re.search(r"(\d+)", t["prize"] or "")
        if mt and "🪙" in (t["prize"] or ""):
            c.execute("UPDATE users SET coins=coins+? WHERE user_id=?", (int(mt.group(1)), winner))
    try:
        bot.send_message(t["chat_id"],
            f"🏆 <b>Турнир {html.escape(t['name'])} завершён!</b>\n🎁 Приз: {html.escape(t['prize'] or '')}\n"
            f"🥇 Победитель: {mention_id(winner)}\nПоздравляем!")
    except Exception as e: print("tournament msg:", e)
    return "🏆 Победитель определён!"

def _background_worker():
    while True:
        try:
            now = int(time.time())
            with db() as c:
                gws = [r[0] for r in c.execute("SELECT id FROM giveaways WHERE active=1 AND end_time<=?", (now,)).fetchall()]
                rems = c.execute("SELECT id,chat_id,text FROM reminders WHERE sent=0 AND fire_at<=?", (now,)).fetchall()
            for gid in gws: finish_giveaway(gid)
            for r in rems:
                with db() as c: c.execute("UPDATE reminders SET sent=1 WHERE id=?", (r["id"],))
                try: bot.send_message(r["chat_id"], f"🔔 <b>Напоминание!</b>\n{html.escape(r['text'])}")
                except Exception as e: print("reminder:", e)
        except Exception as e:
            print("worker:", e)
        time.sleep(15)

# ═══════════════════════════════════════════════════════════
# 🛠 АДМИН-ПАНЕЛЬ  (в группе: /admin · в личке с ботом: /admin)
# ═══════════════════════════════════════════════════════════
BTN = types.InlineKeyboardButton
_adm_state = {}   # uid -> {"mode": "find"|"bc"|"bcok"|"cm", ...}

def _chat_title(cid):
    try: return html.escape(bot.get_chat(cid).title or str(cid))
    except Exception: return str(cid)

def _auth_cid(call, data_cid):
    """Возвращает id чата, которым можно управлять из этого сообщения, или None."""
    uid = call.from_user.id
    if call.message.chat.type == "private":
        return data_cid if (is_admin(uid) and data_cid) else None
    cid = call.message.chat.id
    if data_cid != cid: return None
    return cid if is_chat_admin(cid, uid) else None

def _edit(call, text, kb=None):
    try: bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=kb)
    except Exception as e:
        if "not modified" not in str(e): print("edit:", e)

# ───────────── настройки (общая клавиатура) ─────────────
def settings_kb(cid, back):
    kb = types.InlineKeyboardMarkup(row_width=1)
    for key, label in SETTING_LABELS:
        mark = "✅" if get_setting(cid, key) else "❌"
        kb.row(BTN(f"{mark} {label}", callback_data=f"stg_{key}_{cid}"))
    kb.row(BTN("◀️ Назад", callback_data=back))
    return kb

def _settings_back(call, cid):
    return f"ap:{cid}:main"

@bot.message_handler(commands=["settings", "настройки"])
def cmd_settings(m):
    if m.chat.type == "private": return bot.reply_to(m, "⚙️ Настройки чата — в админ-панели: /admin → «Чаты».")
    if not is_chat_admin(m.chat.id, m.from_user.id): return bot.reply_to(m, "⛔ Только администраторы.")
    bot.reply_to(m, "⚙️ <b>Настройки бота</b>", reply_markup=settings_kb(m.chat.id, f"ap:{m.chat.id}:main"))

@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("stg_"))
def cb_settings(call):
    parts = call.data.split("_")
    try: key, data_cid = "_".join(parts[1:-1]), int(parts[-1])
    except Exception: return bot.answer_callback_query(call.id)
    cid = _auth_cid(call, data_cid)
    if cid is None or key not in SETTING_KEYS:
        return bot.answer_callback_query(call.id, "⛔ Нет доступа", show_alert=True)
    with db() as c:
        c.execute("INSERT OR IGNORE INTO settings(chat_id,antimat_en,antilink_en) VALUES(?,0,0)", (cid,))
        cur = c.execute(f"SELECT {key} FROM settings WHERE chat_id=?", (cid,)).fetchone()[0]
        c.execute(f"UPDATE settings SET {key}=? WHERE chat_id=?", (1 - cur, cid))
    try: bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id,
                                       reply_markup=settings_kb(cid, _settings_back(call, cid)))
    except Exception: pass
    bot.answer_callback_query(call.id, "✅ Изменено")

# ───────────── разделы панели чата ─────────────
def _kb_main(cid, private):
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(BTN("📊 Статистика", callback_data=f"ap:{cid}:stats"),
           BTN("⚙️ Настройки", callback_data=f"ap:{cid}:set"),
           BTN("🛡 Модерация", callback_data=f"ap:{cid}:mod"),
           BTN("🎉 Ивенты", callback_data=f"ap:{cid}:ev"),
           BTN("🧰 Инструменты", callback_data=f"ap:{cid}:tools"),
           BTN(f"❄️ Тема: {WINTER_SHORT[winter_mode()]}", callback_data=f"ap:{cid}:winter"))
    if private: kb.row(BTN("◀️ К списку чатов", callback_data="ag:chats"))
    else: kb.row(BTN("✖️ Закрыть", callback_data=f"ap:{cid}:close"))
    return kb

def _back_kb(cid):
    kb = types.InlineKeyboardMarkup(); kb.row(BTN("◀️ Назад", callback_data=f"ap:{cid}:main")); return kb

def panel_main(cid, private=False):
    text = (f"🛠 <b>Админ-панель</b>\n━━━━━━━━━━━━━━━━\n💬 {_chat_title(cid)}\n"
            f"❄️ Зимняя тема: <b>{WINTER_LABEL[winter_mode()]}</b>\n\nВыберите раздел:")
    return text, _kb_main(cid, private)

def panel_stats(cid):
    now = int(time.time())
    try: members = bot.get_chat_member_count(cid)
    except Exception: members = "—"
    with db() as c:
        tot = c.execute("SELECT COUNT(*), COALESCE(SUM(messages),0), COALESCE(SUM(coins),0) FROM users").fetchone()
        new7 = c.execute("SELECT COUNT(*) FROM users WHERE joined_at >= datetime('now','-7 days')").fetchone()[0]
        warned = c.execute("SELECT COUNT(*) FROM users WHERE warns>0").fetchone()[0]
        mutes = c.execute("SELECT COUNT(*) FROM mutes WHERE until>?", (now,)).fetchone()[0]
        bans = c.execute("SELECT COUNT(*) FROM bans").fetchone()[0]
        t_open = c.execute("SELECT COUNT(*) FROM tournaments WHERE chat_id=? AND status='open'", (cid,)).fetchone()[0]
        gws = c.execute("SELECT COUNT(*) FROM giveaways WHERE chat_id=? AND active=1", (cid,)).fetchone()[0]
        cars = c.execute("SELECT COUNT(*) FROM garage").fetchone()[0]
        top = c.execute("SELECT user_id,first_name,messages FROM users ORDER BY messages DESC LIMIT 3").fetchall()
    medals = ["🥇", "🥈", "🥉"]
    top_s = "\n".join(f"{medals[i]} {html.escape(r['first_name'] or str(r['user_id']))} — {r['messages']}" for i, r in enumerate(top)) or "—"
    text = (f"📊 <b>Статистика</b> · {_chat_title(cid)}\n━━━━━━━━━━━━━━━━\n"
            f"👥 Участников в чате: <b>{members}</b>\n🧾 В базе: <b>{tot[0]}</b> (+{new7} за 7 дней)\n"
            f"💬 Всего сообщений: <b>{tot[1]}</b>\n🪙 Монет в обороте: <b>{tot[2]}</b>\n🚗 Машин в гаражах: <b>{cars}</b>\n"
            f"⚠️ С варнами: <b>{warned}</b> · 🔇 Активных мутов: <b>{mutes}</b> · 🔨 Банов: <b>{bans}</b>\n"
            f"🏆 Открытых турниров: <b>{t_open}</b> · 🎁 Розыгрышей: <b>{gws}</b>\n\n<b>Самые активные</b>\n{top_s}")
    return text, _back_kb(cid)

def panel_mod(cid):
    now = int(time.time())
    with db() as c:
        mutes = c.execute("SELECT user_id,until FROM mutes WHERE until>? ORDER BY until LIMIT 5", (now,)).fetchall()
        bans = c.execute("SELECT user_id,reason FROM bans ORDER BY rowid DESC LIMIT 5").fetchall()
        warned = c.execute("SELECT user_id,first_name,warns FROM users WHERE warns>0 ORDER BY warns DESC LIMIT 5").fetchall()
    text = "🛡 <b>Модерация</b>\n━━━━━━━━━━━━━━━━\n"
    kb = types.InlineKeyboardMarkup(row_width=1)
    text += "<b>⚠️ Предупреждения</b>\n" + ("".join(f"• {html.escape(r['first_name'] or str(r['user_id']))} — {r['warns']}/3\n" for r in warned) or "—\n")
    text += "\n<b>🔇 Активные муты</b>\n" + ("".join(f"• {name_of(r['user_id'])} (ещё {max(1, (r['until']-now)//60)} мин.)\n" for r in mutes) or "—\n")
    for r in mutes: kb.row(BTN(f"🔊 Размутить: {name_of(r['user_id'])[:20]}", callback_data=f"ap:{cid}:um:{r['user_id']}"))
    text += "\n<b>🔨 Последние баны</b>\n" + ("".join(f"• {name_of(r['user_id'])} — {html.escape(r['reason'] or '—')}\n" for r in bans) or "—\n")
    for r in bans: kb.row(BTN(f"✅ Разбанить: {name_of(r['user_id'])[:20]}", callback_data=f"ap:{cid}:ub:{r['user_id']}"))
    text += "\nКоманды: /warn /mute /ban /kick /purge (ответом на сообщение)"
    kb.row(BTN("◀️ Назад", callback_data=f"ap:{cid}:main"))
    return text, kb

def panel_events(cid):
    with db() as c:
        ts = c.execute("SELECT id,name,type FROM tournaments WHERE chat_id=? AND status='open' ORDER BY id DESC LIMIT 5", (cid,)).fetchall()
        gws = c.execute("SELECT id,prize,end_time FROM giveaways WHERE chat_id=? AND active=1 ORDER BY id DESC LIMIT 5", (cid,)).fetchall()
    now = int(time.time())
    text = "🎉 <b>Ивенты</b>\n━━━━━━━━━━━━━━━━\n"
    text += "<b>🏆 Открытые турниры</b>\n" + ("".join(f"• {html.escape(t['name'])} ({TOURNAMENT_TYPES.get(t['type'], t['type'])})\n" for t in ts) or "—\n")
    text += "\n<b>🎁 Активные розыгрыши</b>\n" + ("".join(f"• {html.escape(g['prize'] or '')} — ещё {max(0,(g['end_time']-now)//60)} мин.\n" for g in gws) or "—\n")
    text += "\n<b>Быстрый розыгрыш монет:</b>"
    kb = types.InlineKeyboardMarkup(row_width=3)
    kb.add(BTN("🎁 30м · 100🪙", callback_data=f"ap:{cid}:gw:30:100"),
           BTN("🎁 1ч · 250🪙", callback_data=f"ap:{cid}:gw:60:250"),
           BTN("🎁 24ч · 500🪙", callback_data=f"ap:{cid}:gw:1440:500"))
    if winter_on(): kb.row(BTN("🎄 Новогодний · 1000🪙 · 12ч", callback_data=f"ap:{cid}:gw:720:1000"))
    for t in ts: kb.row(BTN(f"🏆 Завершить: {t['name'][:22]}", callback_data=f"ap:{cid}:te:{t['id']}"))
    for g in gws: kb.row(BTN(f"⏹ Завершить розыгрыш #{g['id']}", callback_data=f"ap:{cid}:ge:{g['id']}"))
    kb.row(BTN("◀️ Назад", callback_data=f"ap:{cid}:main"))
    text += "\nТурнир: /tournament [тип] | [название] | [приз]"
    return text, kb

def panel_tools(cid, private):
    text = ("🧰 <b>Инструменты</b>\n━━━━━━━━━━━━━━━━\n"
            "🔒 <b>Закрыть чат</b> — писать смогут только админы\n"
            "🔓 <b>Открыть чат</b> — вернуть прежние права\n"
            "📣 <b>Объявление</b> — " + ("напишите текст боту, он отправит в чат" if private else "команда /announce [текст] (с закрепом)") + "\n"
            "📌 /pin · /unpin — ответом на сообщение\n🚨 /report — жалобы от участников")
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(BTN("🔒 Закрыть чат", callback_data=f"ap:{cid}:lock"), BTN("🔓 Открыть чат", callback_data=f"ap:{cid}:unlock"))
    if private: kb.row(BTN("📣 Отправить объявление", callback_data=f"ap:{cid}:say"))
    kb.row(BTN("◀️ Назад", callback_data=f"ap:{cid}:main"))
    return text, kb

@bot.message_handler(commands=["admin", "panel", "админ", "панель"])
def cmd_admin(m):
    if m.chat.type == "private":
        if not is_admin(m.from_user.id): return bot.reply_to(m, "⛔ Панель доступна только владельцу и админам бота.")
        text, kb = global_main()
        return bot.send_message(m.chat.id, text, reply_markup=kb)
    if not is_chat_admin(m.chat.id, m.from_user.id): return bot.reply_to(m, "⛔ Только администраторы.")
    register_chat(m.chat)
    text, kb = panel_main(m.chat.id)
    bot.send_message(m.chat.id, text, reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("ap:"))
def cb_panel(call):
    p = call.data.split(":")
    try: data_cid, action = int(p[1]), p[2]
    except Exception: return bot.answer_callback_query(call.id)
    args = p[3:]
    cid = _auth_cid(call, data_cid)
    if cid is None: return bot.answer_callback_query(call.id, "⛔ Нет доступа", show_alert=True)
    private = call.message.chat.type == "private"
    note = None
    try:
        if action == "close":
            try: bot.delete_message(call.message.chat.id, call.message.message_id)
            except Exception: pass
            return bot.answer_callback_query(call.id)
        if action == "winter":
            nxt = WINTER_MODES[(WINTER_MODES.index(winter_mode()) + 1) % 3]
            set_winter_mode(nxt); note = f"❄️ Тема: {WINTER_LABEL[nxt]}"; action = "main"
        elif action == "um":
            _unrestrict(cid, int(args[0]))
            with db() as c: c.execute("DELETE FROM mutes WHERE user_id=?", (int(args[0]),))
            note = "🔊 Размучен"; action = "mod"
        elif action == "ub":
            bot.unban_chat_member(cid, int(args[0]), only_if_banned=True)
            with db() as c: c.execute("DELETE FROM bans WHERE user_id=?", (int(args[0]),))
            note = "✅ Разбанен"; action = "mod"
        elif action == "gw":
            start_giveaway(cid, int(args[0]), f"{int(args[1])}🪙", call.from_user.id)
            note = "🎁 Розыгрыш запущен"; action = "ev"
        elif action == "te":
            note = finish_tournament(int(args[0])); action = "ev"
        elif action == "ge":
            note = "⏹ Розыгрыш завершён" if finish_giveaway(int(args[0])) else "ℹ️ Уже завершён"; action = "ev"
        elif action == "lock":
            lock_chat(cid); note = "🔒 Чат закрыт"; action = "tools"
        elif action == "unlock":
            unlock_chat(cid); note = "🔓 Чат открыт"; action = "tools"
        elif action == "say":
            _adm_state[call.from_user.id] = {"mode": "cm", "cid": cid}
            kb = types.InlineKeyboardMarkup(); kb.row(BTN("✖️ Отмена", callback_data=f"ap:{cid}:tools"))
            _edit(call, f"📣 Пришлите текст объявления для чата <b>{_chat_title(cid)}</b> одним сообщением.", kb)
            return bot.answer_callback_query(call.id)
    except Exception as e:
        note = f"❌ {str(e)[:150]}"
    _adm_state.pop(call.from_user.id, None)
    if action == "stats": text, kb = panel_stats(cid)
    elif action == "set": text, kb = "⚙️ <b>Настройки чата</b>\n" + _chat_title(cid), settings_kb(cid, f"ap:{cid}:main")
    elif action == "mod": text, kb = panel_mod(cid)
    elif action == "ev": text, kb = panel_events(cid)
    elif action == "tools": text, kb = panel_tools(cid, private)
    else: text, kb = panel_main(cid, private)
    _edit(call, text, kb)
    bot.answer_callback_query(call.id, note or "")

# ───────────── глобальная панель (личка с ботом) ─────────────
def global_main():
    with db() as c:
        chats = c.execute("SELECT COUNT(*) FROM chats WHERE active=1").fetchone()[0]
        users = c.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    text = (f"🛠 <b>Админ-панель Florin CPM2</b>\n━━━━━━━━━━━━━━━━\n"
            f"💬 Чатов: <b>{chats}</b> · 👥 В базе: <b>{users}</b>\n"
            f"❄️ Зимняя тема: <b>{WINTER_LABEL[winter_mode()]}</b>")
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(BTN("💬 Чаты", callback_data="ag:chats"), BTN("📊 Статистика", callback_data="ag:stats"),
           BTN("👤 Найти участника", callback_data="ag:find"), BTN("📢 Рассылка", callback_data="ag:bc"),
           BTN(f"❄️ Тема: {WINTER_SHORT[winter_mode()]}", callback_data="ag:winter"), BTN("💾 Бэкап БД", callback_data="ag:backup"))
    kb.row(BTN("✖️ Закрыть", callback_data="ag:close"))
    return text, kb

def _g_back():
    kb = types.InlineKeyboardMarkup(); kb.row(BTN("◀️ В меню", callback_data="ag:main")); return kb

def _make_backup():
    tmp = f"/tmp/florin_{int(time.time())}.db"
    src = sqlite3.connect(DB_PATH); dst = sqlite3.connect(tmp)
    with dst: src.backup(dst)
    src.close(); dst.close()
    return tmp

@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("ag:"))
def cb_global(call):
    if call.message.chat.type != "private" or not is_admin(call.from_user.id):
        return bot.answer_callback_query(call.id, "⛔ Нет доступа", show_alert=True)
    action = call.data.split(":")[1]
    uid = call.from_user.id
    if action == "close":
        _adm_state.pop(uid, None)
        try: bot.delete_message(call.message.chat.id, call.message.message_id)
        except Exception: pass
        return bot.answer_callback_query(call.id)
    if action in ("main", "cancel"):
        _adm_state.pop(uid, None)
        text, kb = global_main(); _edit(call, text, kb); return bot.answer_callback_query(call.id)
    if action == "winter":
        set_winter_mode(WINTER_MODES[(WINTER_MODES.index(winter_mode()) + 1) % 3])
        text, kb = global_main(); _edit(call, text, kb)
        return bot.answer_callback_query(call.id, f"❄️ Тема: {WINTER_LABEL[winter_mode()]}")
    if action == "chats":
        with db() as c: rows = c.execute("SELECT chat_id,title FROM chats WHERE active=1 ORDER BY title LIMIT 30").fetchall()
        kb = types.InlineKeyboardMarkup(row_width=1)
        for r in rows: kb.row(BTN(f"💬 {(r['title'] or str(r['chat_id']))[:40]}", callback_data=f"ap:{r['chat_id']}:main"))
        kb.row(BTN("◀️ В меню", callback_data="ag:main"))
        text = "💬 <b>Чаты бота</b>\nВыберите чат для управления:" if rows else \
               "💬 Бот пока не видел ни одной группы.\nДобавьте бота в чат и напишите там любое сообщение."
        _edit(call, text, kb); return bot.answer_callback_query(call.id)
    if action == "stats":
        with db() as c:
            u = c.execute("SELECT COUNT(*), COALESCE(SUM(messages),0), COALESCE(SUM(coins),0), COALESCE(SUM(rep),0) FROM users").fetchone()
            cars = c.execute("SELECT COUNT(*) FROM garage").fetchone()[0]
            tn = c.execute("SELECT COUNT(*) FROM tournaments").fetchone()[0]
            gw = c.execute("SELECT COUNT(*) FROM giveaways").fetchone()[0]
            ch = c.execute("SELECT COUNT(*) FROM chats WHERE active=1").fetchone()[0]
            top = c.execute("SELECT user_id,first_name,coins FROM users ORDER BY coins DESC LIMIT 3").fetchall()
        rich = "\n".join(f"💰 {html.escape(r['first_name'] or str(r['user_id']))} — {r['coins']}🪙" for r in top) or "—"
        text = (f"📊 <b>Глобальная статистика</b>\n━━━━━━━━━━━━━━━━\n💬 Чатов: <b>{ch}</b>\n👥 Пользователей: <b>{u[0]}</b>\n"
                f"✉️ Сообщений: <b>{u[1]}</b>\n🪙 Монет: <b>{u[2]}</b>\n⭐ Репутации: <b>{u[3]}</b>\n🚗 Машин: <b>{cars}</b>\n"
                f"🏆 Турниров: <b>{tn}</b> · 🎁 Розыгрышей: <b>{gw}</b>\n\n<b>Богачи</b>\n{rich}")
        _edit(call, text, _g_back()); return bot.answer_callback_query(call.id)
    if action == "find":
        _adm_state[uid] = {"mode": "find"}
        _edit(call, "👤 Пришлите <b>ID</b> или <b>@username</b> участника.", _cancel_kb()); return bot.answer_callback_query(call.id)
    if action == "bc":
        _adm_state[uid] = {"mode": "bc"}
        _edit(call, "📢 Пришлите текст рассылки. Он уйдёт во все чаты бота (предпросмотр будет).", _cancel_kb())
        return bot.answer_callback_query(call.id)
    if action == "bcgo":
        st = _adm_state.pop(uid, None)
        if not st or st.get("mode") != "bcok": return bot.answer_callback_query(call.id, "Нет текста для рассылки.")
        with db() as c: ids = [r[0] for r in c.execute("SELECT chat_id FROM chats WHERE active=1").fetchall()]
        ok = fail = 0
        for cid in ids:
            try: bot.send_message(cid, f"📢 <b>Объявление</b>\n━━━━━━━━━━━━━━━━\n{html.escape(st['text'])}"); ok += 1
            except Exception: fail += 1
            time.sleep(0.05)
        _edit(call, f"📢 Рассылка завершена: ✅ {ok} · ❌ {fail}", _g_back()); return bot.answer_callback_query(call.id)
    if action == "backup":
        if not (OWNER_ID and uid == OWNER_ID): return bot.answer_callback_query(call.id, "⛔ Только владелец.", show_alert=True)
        bot.answer_callback_query(call.id, "💾 Готовлю копию…")
        tmp = None
        try:
            tmp = _make_backup()
            with open(tmp, "rb") as f:
                bot.send_document(call.message.chat.id, f, visible_file_name=f"florin_cpm2_{datetime.now():%Y%m%d_%H%M}.db",
                                  caption="💾 Резервная копия базы")
        except Exception as e: bot.send_message(call.message.chat.id, f"❌ Не удалось: {html.escape(str(e))}")
        finally:
            if tmp and os.path.exists(tmp): os.remove(tmp)
        return
    bot.answer_callback_query(call.id)

def _cancel_kb():
    kb = types.InlineKeyboardMarkup(); kb.row(BTN("✖️ Отмена", callback_data="ag:cancel")); return kb

# ───────────── карточка участника ─────────────
def user_card(uid):
    u = get_user(uid)
    if not u: return None, None
    with db() as c: cars = c.execute("SELECT COUNT(*) FROM garage WHERE user_id=?", (uid,)).fetchone()[0]
    text = (f"👤 <b>{html.escape(u['first_name'] or '—')}</b> · <a href='tg://user?id={uid}'>профиль</a>\n━━━━━━━━━━━━━━━━\n"
            f"🆔 <code>{uid}</code> · @{u['username'] or '—'}\n🏅 Уровень: <b>{u['level']}</b> · XP: {u['xp']}\n"
            f"💬 Сообщений: <b>{u['messages']}</b> · ⭐ Реп: <b>{u['rep']}</b>\n🪙 Монет: <b>{u['coins']}</b> · 🚗 Машин: <b>{cars}</b>\n"
            f"⚠️ Варны: <b>{u['warns']}/3</b>\n📅 В базе с: {u['joined_at'][:10]} · был: {u['last_seen'][:16]}")
    kb = types.InlineKeyboardMarkup(row_width=3)
    kb.add(BTN("+100🪙", callback_data=f"au:coin:{uid}:100"), BTN("+500🪙", callback_data=f"au:coin:{uid}:500"),
           BTN("−100🪙", callback_data=f"au:coin:{uid}:-100"),
           BTN("+1 реп", callback_data=f"au:rep:{uid}:1"), BTN("−1 реп", callback_data=f"au:rep:{uid}:-1"),
           BTN("⚠️ +варн", callback_data=f"au:warn:{uid}:1"))
    kb.row(BTN("♻️ Сбросить варны", callback_data=f"au:rwarn:{uid}:0"))
    kb.row(BTN("🔨 Бан везде", callback_data=f"au:ban:{uid}:0"), BTN("✅ Разбан везде", callback_data=f"au:unban:{uid}:0"))
    kb.row(BTN("◀️ В меню", callback_data="ag:main"))
    return text, kb

@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("au:"))
def cb_user_action(call):
    if call.message.chat.type != "private" or not is_admin(call.from_user.id):
        return bot.answer_callback_query(call.id, "⛔ Нет доступа", show_alert=True)
    try: _, act, suid, arg = call.data.split(":"); uid = int(suid); n = int(arg)
    except Exception: return bot.answer_callback_query(call.id)
    note = "✅"
    with db() as c:
        if act == "coin": c.execute("UPDATE users SET coins=MAX(0,coins+?) WHERE user_id=?", (n, uid))
        elif act == "rep": c.execute("UPDATE users SET rep=rep+? WHERE user_id=?", (n, uid))
        elif act == "warn":
            c.execute("UPDATE users SET warns=warns+1 WHERE user_id=?", (uid,))
            c.execute("INSERT INTO warns(user_id,admin_id,reason) VALUES(?,?,?)", (uid, call.from_user.id, "Через админ-панель"))
        elif act == "rwarn": c.execute("UPDATE users SET warns=0 WHERE user_id=?", (uid,))
        chats = [r[0] for r in c.execute("SELECT chat_id FROM chats WHERE active=1").fetchall()] if act in ("ban", "unban") else []
    if act in ("ban", "unban"):
        if is_admin(uid): return bot.answer_callback_query(call.id, "⛔ Нельзя банить админов бота.", show_alert=True)
        done = 0
        for cid in chats:
            try:
                if act == "ban": bot.ban_chat_member(cid, uid)
                else: bot.unban_chat_member(cid, uid, only_if_banned=True)
                done += 1
            except Exception: pass
        with db() as c:
            if act == "ban": c.execute("INSERT OR REPLACE INTO bans(user_id,reason) VALUES(?,?)", (uid, "Через админ-панель"))
            else: c.execute("DELETE FROM bans WHERE user_id=?", (uid,))
        note = f"{'🔨 Забанен' if act == 'ban' else '✅ Разбанен'} в чатах: {done}/{len(chats)}"
    log(f"PANEL {act} → {uid} ({n}) by {call.from_user.id}")
    text, kb = user_card(uid)
    if text: _edit(call, text, kb)
    bot.answer_callback_query(call.id, note)

# ───────────── ввод текста в личке (поиск / рассылка / объявление) ─────────────
@bot.message_handler(commands=["cancel", "отмена"])
def cmd_cancel(m):
    if _adm_state.pop(m.from_user.id, None): bot.reply_to(m, "✖️ Отменено.")

@bot.message_handler(content_types=["text"],
    func=lambda m: m.chat.type == "private" and m.from_user.id in _adm_state and not (m.text or "").startswith("/"))
def adm_state_input(m):
    uid = m.from_user.id
    if not is_admin(uid): _adm_state.pop(uid, None); return
    st = _adm_state[uid]; text = (m.text or "").strip()
    if st["mode"] == "find":
        _adm_state.pop(uid, None)
        with db() as c:
            if text.lstrip("-").isdigit(): r = c.execute("SELECT user_id FROM users WHERE user_id=?", (int(text),)).fetchone()
            else: r = c.execute("SELECT user_id FROM users WHERE lower(username)=lower(?)", (text.lstrip("@"),)).fetchone()
        if not r: return bot.reply_to(m, "❌ Участник не найден в базе.", reply_markup=_g_back())
        t, kb = user_card(r[0]); bot.send_message(m.chat.id, t, reply_markup=kb)
    elif st["mode"] == "bc":
        _adm_state[uid] = {"mode": "bcok", "text": text}
        kb = types.InlineKeyboardMarkup()
        kb.row(BTN("✅ Отправить во все чаты", callback_data="ag:bcgo"), BTN("✖️ Отмена", callback_data="ag:cancel"))
        bot.send_message(m.chat.id, f"📢 <b>Предпросмотр</b>\n━━━━━━━━━━━━━━━━\n{html.escape(text)}", reply_markup=kb)
    elif st["mode"] == "cm":
        _adm_state.pop(uid, None)
        try:
            bot.send_message(st["cid"], f"📢 <b>Объявление</b>\n━━━━━━━━━━━━━━━━\n{html.escape(text)}")
            bot.reply_to(m, "✅ Отправлено.", reply_markup=_back_kb(st["cid"]))
        except Exception as e: bot.reply_to(m, f"❌ {html.escape(str(e))}")

# ═══════════════════════════════════════════════════════════
# 🏎 CPM2: КАТАЛОГ / БИЛДЫ / РЕКОРДЫ / ПОИСК НАПАРНИКОВ
# ═══════════════════════════════════════════════════════════
def _init_cpm_tables():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS catalog (
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, name_l TEXT UNIQUE,
            car_class TEXT DEFAULT '', hp TEXT DEFAULT '', acc TEXT DEFAULT '',
            top_speed TEXT DEFAULT '', price TEXT DEFAULT '', notes TEXT DEFAULT '',
            added_by INTEGER, game_id INTEGER
        );
        CREATE TABLE IF NOT EXISTS builds (
            id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, car TEXT, car_l TEXT,
            mode TEXT, body TEXT, likes INTEGER DEFAULT 0, created_at TEXT DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS build_likes (
            build_id INTEGER, user_id INTEGER, PRIMARY KEY (build_id, user_id)
        );
        CREATE TABLE IF NOT EXISTS records (
            id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER, user_id INTEGER,
            mode TEXT, car TEXT, value REAL, photo TEXT,
            status TEXT DEFAULT 'pending', created_at TEXT DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS lfg (
            id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER, message_id INTEGER,
            author_id INTEGER, title TEXT, room TEXT, descr TEXT, created_at INTEGER
        );
        CREATE TABLE IF NOT EXISTS lfg_members (
            lfg_id INTEGER, user_id INTEGER, PRIMARY KEY (lfg_id, user_id)
        );
        """)
_init_cpm_tables()
with db() as _c:
    if "game_id" not in [r[1] for r in _c.execute("PRAGMA table_info(catalog)").fetchall()]:
        _c.execute("ALTER TABLE catalog ADD COLUMN game_id INTEGER")

CATALOG_SEED = {
    1: "BMW 135I", 2: "VW scirocco", 3: "BMW M5 2015", 4: "OLD GWAGON", 5: "Chevy camaro", 6: "subaru brz",
    7: "lexus lfa", 8: "infinity g36", 9: "subie stinkeye", 10: "Ferrari f12", 11: "r34 skyline", 12: "Evo 10",
    13: "ek9", 14: "gtr r35", 15: "audi rs4", 17: "merc c63", 18: "lambo huracan", 19: "merc amg gtr",
    20: "audi tt", 21: "jeep Wrangler", 22: "BMW m6", 23: "Hyundai Veloster", 24: "Porsche panamera",
    25: "Bugatti Veyron", 28: "Porsche Cayenne", 29: "Honda Fn2", 30: "BMW M5 99's", 31: "BMW M5 05's",
    32: "Koenigsegg Agera", 35: "Ford mustang shelby gt500", 37: "Ford transit", 39: "Dodge Charger 70's",
    40: "Corvette c7", 41: "McLaren P1", 42: "Lambo Aventador", 43: "Lexuc is300", 44: "Lambo Veneno",
    45: "BMW M5 97's", 47: "S2000", 48: "RX8", 49: "Mk4 supra", 51: "old Ferrari", 53: "hakosuka gtr r31",
    54: "BMW M5 80'S", 55: "Hummer H1", 56: "BMW M3 e93", 57: "Cadillac CTS V", 58: "Ferrari 458",
    59: "Smart fourtwo", 60: "Cadillac Escalade", 61: "Mercedes E series or idk", 62: "Dodge Charger",
    65: "Lambo Gallardo", 66: "Chrysler 300c", 70: "Scania Truck", 74: "Peugeot 308", 76: "BMW Z4",
    77: "Mini Cooper", 81: "Subaru Hawkeye", 82: "Evo 8", 85: "Ford Ranger", 86: "BMW X5",
    87: "Mercedes C series or idk", 88: "Iconic Bmw M3", 89: "Hudson Hornet", 99: "LADA",
    100: "idk car russian car", 101: "Ford Trailer", 102: "another russian car", 103: "BMW M4 f82",
    104: "BMW M5 F90", 105: "Dodge Challenger", 106: "Old Mercedes e series or idk", 107: "Audi R8 V10 old",
    108: "Audi quattro", 109: "Porsche 911 991", 110: "Range Rover SVR", 111: "New nsx",
    112: "Mercedes e or c class idk", 113: "Golf r mk7", 114: "Mercedes e or s class idk",
    115: "Audi R8 V10 plus New", 116: "Mustang 5.0", 117: "Audi s7", 118: "BMW X6", 119: "Hummer Military",
    120: "Toyota Camry", 121: "Toyota lc200", 123: "Mercedes gle", 124: "rolls Royce wraith", 125: "Lambo Urus",
    126: "Gmc Sierra", 127: "BMW M2", 128: "Nissan S15", 129: "Rx7", 130: "Ford Gt", 131: "Nissan 240sx",
    132: "another Russian car", 133: "Myvi Perodua m600", 134: "toyota chaser", 135: "audi rs6",
    136: "Mercedes e or c or s class", 137: "Honda fd2", 138: "BMW i8", 139: "Ford crown Victoria",
    140: "Toyota Ae86", 141: "Dodge Viper", 142: "Mercedes c63", 143: "Mercedes g63 new", 145: "Nissan 350z",
    146: "another Russian car", 147: "Honda fk8", 148: "Fastback mustang", 149: "oldies car", 150: "supra mk5",
    151: "toyota velfire", 152: "another russian car", 153: "BMW M4 G82", 154: "Toyota Hilux", 155: "old f1",
    156: "r32 gtr", 157: "golf r mk5 or 4", 158: "mazda mx5", 159: "Lambo SVJ", 160: "Old Dodge Challenger",
    161: "jeep Cherokee", 162: "McLaren 720s", 163: "Mercedes convertible", 164: "Dune buggy", 165: "new f1",
    166: "Corvette c8", 167: "Dodge Ram", 168: "Bentley Continental", 169: "Ford Explorer",
    170: "Kenworth T680 (USA фура)", 171: "CNHTC SIONTRUK C7H", 172: "Rolls-Royce Cullinan",
    173: "Mercedes CLS AMG E63", 175: "Mercedes W210 (лупарь)", 176: "CHEVROLET C10 SILVERADO 1983",
    177: "Silvia S13", 178: "Bugatti Chiron", 179: "Chevrolet Caprice", 180: "Ford F-100 Pickup",
    181: "Ford Mustang I 1964", 182: "Ford F-350 Пикап Кена Блока", 183: "Ford Mustang Кена Блока",
    184: "Mitsubishi Eclipse", 185: "Chevrolet Impala 1967", 186: "Astro Van", 187: "Mazda Miata",
    188: "Porsche Gt3rs", 189: "Ford Raptor", 190: "Peugeot", 191: "Bus 1", 192: "Ram Trx", 193: "M3 Touring",
    194: "Mercedes Slr", 195: "Bus 2", 196: "dodge old charger", 197: "VW microbus", 198: "Koenigsegg Jesko",
    199: "Corvette C6", 200: "Dodge Durango", 201: "Mercedes Clk gtr", 202: "Pagani Zonda", 204: "Mercede Van",
    205: "Porsche rwb", 206: "Alfa Romeo Giulia", 207: "Porsche Le mans", 208: "Ford Bronco",
    209: "Lexus is300 2009", 210: "Corvette C5", 211: "Audi Rs7", 212: "6x6 Mercedes g63", 213: "Nissan R33",
    214: "Toyota Chaser mk2", 215: "Chevy Tahoe", 216: "McLaren Senna", 217: "BMW X7", 218: "Toyota Crown",
    219: "VW Passat", 220: "Fairlady Z", 221: "Old nsx", 222: "Porsche 918", 223: "DMC delorean",
    224: "Subaru Raptor eye", 225: "Honda Delsol", 226: "Fiat van", 227: "Amg One", 228: "Audi Rs2",
    229: "Ferrari F40", 230: "Land Rover", 231: "Toyota lc250 old", 232: "Kia Stinger", 233: "BMW i7",
    234: "Newer Austin Martin", 235: "Newer Mustang", 236: "RV", 237: "Semi Truck", 238: "Newer BMW M5",
    239: "New Escalade", 240: "Ford focus", 241: "La Ferrari", 242: "Newer Camaro", 243: "Jeep gladiator",
    244: "Newer Land Rover", 245: "Toyota GR Yaris", 248: "Newer Russian Car", 249: "New Maybach",
    250: "Porsche Carrera GT", 252: "newer bmw", 257: "M2", 258: "Mercedes W124 (новый)", 259: "Toyota Fortunar",
    260: "Nissan 400Z", 261: "Silverado", 262: "Toyota Celica", 263: "Ford Model 1", 264: "Camry 80",
    266: "Maserati MC20", 267: "Alfa Romeo (новая)", 268: "Fiat 500", 269: "GTO Mitsubishi", 270: "Lotus",
    271: "Dodge Charger", 272: "Toyota Supra 2", 273: "Dodge RAM 2", 274: "Can-Am Maverick X3 Turbo R",
    275: "UAZ Hunter", 276: "Polaris RZR Pro XP", 277: "Lancia 037 Rally", 278: "NISSAN S14",
    281: "BMW 635 CSi", 285: "Volkswagen Beetle",
}

def _seed_catalog():
    """Один раз заливает названия машин из игры (характеристики пустые — их вносят админы)."""
    if kv_get("catalog_seed_v1") == "1": return
    with db() as c:
        for gid, name in CATALOG_SEED.items():
            name = name.strip()
            if c.execute("SELECT 1 FROM catalog WHERE name_l=?", (name.lower(),)).fetchone():
                name = f"{name} (№{gid})"
            c.execute("INSERT OR IGNORE INTO catalog(name,name_l,game_id,added_by) VALUES(?,?,?,0)",
                      (name[:60], name.lower()[:60], gid))
    kv_set("catalog_seed_v1", "1")
_seed_catalog()

# режим: (название, единица, «меньше — лучше»)
CPM_MODES = {
    "drag":    ("🏁 Дрэг 402 м", "сек", True),
    "circuit": ("🔄 Круг",       "сек", True),
    "drift":   ("💨 Дрифт",      "очк", False),
    "speed":   ("🚀 Макс. скорость", "км/ч", False),
}
BUILD_MODES = {**{k: v[0] for k, v in CPM_MODES.items()},
               "street": "🌃 Стрит", "offroad": "🌲 Бездорожье"}

def _parts(m, n):
    """Делит текст команды по | и возвращает ровно n частей (пустые — '')."""
    raw = (m.text or "").split(None, 1)
    parts = [p.strip() for p in (raw[1] if len(raw) > 1 else "").split("|")]
    return (parts + [""] * n)[:n]

def _num(s):
    try: return float((s or "").replace(",", ".").strip().split()[0])
    except Exception: return None

def _can_edit_catalog(m): return is_chat_admin(m.chat.id, m.from_user.id)

# ───────────── каталог машин ─────────────
@bot.message_handler(commands=["catadd", "добавитьавто"])
def cmd_catadd(m):
    if not _can_edit_catalog(m): return bot.reply_to(m, "⛔ Только администраторы.")
    name, cls, hp, acc, top, price, notes = _parts(m, 7)
    if not name:
        return bot.reply_to(m, "Формат:\n/catadd Название | класс | л.с. | 0–100 (сек) | макс. км/ч | цена | заметка\n"
                               "Нужно только название, остальное можно пропустить.")
    clean = lambda v: "" if v in ("-", "—") else v[:60]
    with db() as c:
        c.execute("INSERT INTO catalog(name,name_l,car_class,hp,acc,top_speed,price,notes,added_by) VALUES(?,?,?,?,?,?,?,?,?) "
                  "ON CONFLICT(name_l) DO UPDATE SET name=excluded.name, car_class=excluded.car_class, hp=excluded.hp, "
                  "acc=excluded.acc, top_speed=excluded.top_speed, price=excluded.price, notes=excluded.notes",
                  (name[:60], name.lower()[:60], clean(cls), clean(hp), clean(acc), clean(top), clean(price), clean(notes), m.from_user.id))
    bot.reply_to(m, f"✅ <b>{html.escape(name)}</b> сохранена в каталоге.")

@bot.message_handler(commands=["catdel", "удалитьавто"])
def cmd_catdel(m):
    if not _can_edit_catalog(m): return bot.reply_to(m, "⛔ Только администраторы.")
    raw = (m.text or "").split(None, 1)
    if len(raw) < 2: return bot.reply_to(m, "Формат: /catdel [название]")
    with db() as c: n = c.execute("DELETE FROM catalog WHERE name_l=?", (raw[1].strip().lower(),)).rowcount
    bot.reply_to(m, "🗑 Удалено." if n else "❌ Такой машины нет в каталоге.")

def _find_cars(q):
    with db() as c:
        if q.strip().isdigit():
            byid = c.execute("SELECT * FROM catalog WHERE game_id=?", (int(q),)).fetchall()
            if byid: return byid
        exact = c.execute("SELECT * FROM catalog WHERE name_l=?", (q.lower(),)).fetchall()
        if exact: return exact
        return c.execute("SELECT * FROM catalog WHERE name_l LIKE ? ORDER BY name_l LIMIT 8", (f"%{q.lower()}%",)).fetchall()

def _car_card(r):
    rows = [("🆔 Номер в игре", r["game_id"] and f"№{r['game_id']}"), ("🏷 Класс", r["car_class"]), ("🐎 Мощность", r["hp"] and f"{r['hp']} л.с."),
            ("⏱ 0–100", r["acc"] and f"{r['acc']} сек"), ("🚀 Макс. скорость", r["top_speed"] and f"{r['top_speed']} км/ч"),
            ("💰 Цена", r["price"]), ("📝 Заметка", r["notes"])]
    body = "\n".join(f"{k}: <b>{html.escape(str(v))}</b>" for k, v in rows if v)
    with db() as c: nb = c.execute("SELECT COUNT(*) FROM builds WHERE car_l=?", (r["name_l"],)).fetchone()[0]
    return f"🚗 <b>{html.escape(r['name'])}</b>\n━━━━━━━━━━━━━━━━\n{body or 'Характеристики пока не заполнены.'}\n\n🔧 Билдов: {nb} — /builds {html.escape(r['name'])}"

@bot.message_handler(commands=["car", "авто", "машина"])
def cmd_car(m):
    raw = (m.text or "").split(None, 1)
    if len(raw) < 2: return bot.reply_to(m, "Формат: /car [название]\nСписок машин: /cars")
    found = _find_cars(raw[1].strip())
    if not found: return bot.reply_to(m, "❌ Не нашёл такую машину. Список: /cars\nАдмины могут добавить: /catadd")
    if len(found) == 1: return bot.reply_to(m, _car_card(found[0]))
    bot.reply_to(m, "🔎 Найдено несколько:\n" + "\n".join(f"• {html.escape(r['name'])}" for r in found) + "\n\nУточните название.")

CARS_PAGE = 40

def _cars_page(page):
    with db() as c:
        total = c.execute("SELECT COUNT(*) FROM catalog").fetchone()[0]
        rows = c.execute("SELECT name,car_class,game_id FROM catalog ORDER BY game_id IS NULL, game_id, name_l LIMIT ? OFFSET ?",
                         (CARS_PAGE, page * CARS_PAGE)).fetchall()
    pages = max(1, (total + CARS_PAGE - 1) // CARS_PAGE)
    if not rows: return None, None
    lines = [f"{('№' + str(r['game_id'])) if r['game_id'] else '•'} {html.escape(r['name'])}"
             + (f" · {html.escape(r['car_class'])}" if r["car_class"] else "") for r in rows]
    text = (f"🚗 <b>Каталог CPM2</b> · стр. {page + 1}/{pages} · всего {total}\n━━━━━━━━━━━━━━━━\n"
            + "\n".join(lines) + "\n\nПодробнее: /car [название или номер]")
    kb = types.InlineKeyboardMarkup()
    row = []
    if page > 0: row.append(types.InlineKeyboardButton("◀️", callback_data=f"cp_{page - 1}"))
    if page + 1 < pages: row.append(types.InlineKeyboardButton("▶️", callback_data=f"cp_{page + 1}"))
    if row: kb.row(*row)
    return text, kb

@bot.message_handler(commands=["cars", "каталог"])
def cmd_cars(m):
    raw = (m.text or "").split()
    page = max(0, int(raw[1]) - 1) if len(raw) > 1 and raw[1].isdigit() else 0
    text, kb = _cars_page(page)
    if not text: return bot.reply_to(m, "📭 Каталог пока пуст. Админы добавляют машины командой /catadd.")
    bot.reply_to(m, text, reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("cp_"))
def cb_cars_page(call):
    text, kb = _cars_page(int(call.data[3:]))
    if text:
        try: bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=kb)
        except Exception: pass
    bot.answer_callback_query(call.id)

@bot.message_handler(commands=["compare", "сравнить"])
def cmd_compare(m):
    a, b = _parts(m, 2)
    if not a or not b: return bot.reply_to(m, "Формат: /compare Машина1 | Машина2")
    fa, fb = _find_cars(a), _find_cars(b)
    if not fa or not fb: return bot.reply_to(m, "❌ Одной из машин нет в каталоге (/cars).")
    ra, rb = fa[0], fb[0]
    def line(label, key, unit, better):
        x, y = _num(ra[key]), _num(rb[key])
        if x is None and y is None: return ""
        mark = lambda v, o: "" if v is None or o is None or v == o else (" ✅" if (v < o) == better else "")
        fx = f"{ra[key]}{unit}" if ra[key] else "—"; fy = f"{rb[key]}{unit}" if rb[key] else "—"
        return f"{label}: {fx}{mark(x, y)}  |  {fy}{mark(y, x)}\n"
    text = (f"⚖️ <b>{html.escape(ra['name'])}</b>  vs  <b>{html.escape(rb['name'])}</b>\n━━━━━━━━━━━━━━━━\n"
            + line("🐎 л.с.", "hp", "", False) + line("⏱ 0–100", "acc", " с", True)
            + line("🚀 Макс.", "top_speed", " км/ч", False) + line("💰 Цена", "price", "", True))
    bot.reply_to(m, text if text.count("\n") > 2 else text + "Недостаточно данных для сравнения.")

# ───────────── билды (тюнинг) ─────────────
@bot.message_handler(commands=["build", "билд"])
def cmd_build(m):
    car, mode, body = _parts(m, 3)
    mode = mode.lower()
    if not car or mode not in BUILD_MODES or not body:
        modes = ", ".join(BUILD_MODES)
        return bot.reply_to(m, f"Формат: /build Машина | режим | настройки\nРежимы: {modes}\n"
                               "Пример: /build BMW M5 | drift | Мотор Stage 3, турбо, развал -3°, давление 28")
    cd = cooldown(m.from_user.id, "build", 30)
    if cd: return bot.reply_to(m, f"⏳ Следующий билд через {cd} сек.")
    ensure_user(m.from_user)
    with db() as c:
        cur = c.execute("INSERT INTO builds(user_id,car,car_l,mode,body) VALUES(?,?,?,?,?)",
                        (m.from_user.id, car[:60], car.lower()[:60], mode, body[:700]))
    bot.reply_to(m, f"🔧 Билд <b>#{cur.lastrowid}</b> сохранён: {html.escape(car)} · {BUILD_MODES[mode]}\n"
                    f"Его найдут по /builds {html.escape(car)}")

def _build_line(r):
    return (f"<b>#{r['id']}</b> {html.escape(r['car'])} · {BUILD_MODES.get(r['mode'], r['mode'])} · 👍 {r['likes']}\n"
            f"👤 {name_of(r['user_id'])}\n🔧 {html.escape(r['body'])}\n")

@bot.message_handler(commands=["builds", "билды"])
def cmd_builds(m):
    raw = (m.text or "").split(None, 1)
    q = raw[1].strip().lower() if len(raw) > 1 else ""
    with db() as c:
        if q in BUILD_MODES:
            rows = c.execute("SELECT * FROM builds WHERE mode=? ORDER BY likes DESC, id DESC LIMIT 5", (q,)).fetchall()
        elif q:
            rows = c.execute("SELECT * FROM builds WHERE car_l LIKE ? ORDER BY likes DESC, id DESC LIMIT 5", (f"%{q}%",)).fetchall()
        else:
            rows = c.execute("SELECT * FROM builds ORDER BY likes DESC, id DESC LIMIT 5").fetchall()
    if not rows: return bot.reply_to(m, "📭 Билдов не найдено. Поделитесь своим: /build")
    kb = types.InlineKeyboardMarkup(row_width=5)
    kb.add(*[types.InlineKeyboardButton(f"👍 #{r['id']}", callback_data=f"bl_{r['id']}") for r in rows])
    title = f"🔧 <b>Билды</b>{' · ' + html.escape(q) if q else ' · топ'}\n━━━━━━━━━━━━━━━━\n"
    bot.reply_to(m, title + "\n".join(_build_line(r) for r in rows), reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("bl_"))
def cb_build_like(call):
    bid = int(call.data[3:])
    with db() as c:
        b = c.execute("SELECT user_id,likes FROM builds WHERE id=?", (bid,)).fetchone()
        if not b: return bot.answer_callback_query(call.id, "❌ Билд удалён.")
        if b["user_id"] == call.from_user.id: return bot.answer_callback_query(call.id, "😅 Свой билд лайкать нельзя.")
        had = c.execute("SELECT 1 FROM build_likes WHERE build_id=? AND user_id=?", (bid, call.from_user.id)).fetchone()
        if had:
            c.execute("DELETE FROM build_likes WHERE build_id=? AND user_id=?", (bid, call.from_user.id))
            c.execute("UPDATE builds SET likes=likes-1 WHERE id=?", (bid,)); msg = "👎 Лайк убран"
        else:
            c.execute("INSERT INTO build_likes VALUES(?,?)", (bid, call.from_user.id))
            c.execute("UPDATE builds SET likes=likes+1 WHERE id=?", (bid,))
            c.execute("UPDATE users SET coins=coins+1 WHERE user_id=?", (b["user_id"],)); msg = "👍 Лайк засчитан!"
    bot.answer_callback_query(call.id, msg)

@bot.message_handler(commands=["mybuilds", "моибилды"])
def cmd_mybuilds(m):
    with db() as c: rows = c.execute("SELECT * FROM builds WHERE user_id=? ORDER BY id DESC LIMIT 5", (m.from_user.id,)).fetchall()
    if not rows: return bot.reply_to(m, "У вас пока нет билдов: /build")
    bot.reply_to(m, "🔧 <b>Ваши билды</b>\n━━━━━━━━━━━━━━━━\n" + "\n".join(_build_line(r) for r in rows) + "\nУдалить: /delbuild [номер]")

@bot.message_handler(commands=["delbuild"])
def cmd_delbuild(m):
    raw = (m.text or "").split()
    if len(raw) < 2 or not raw[1].isdigit(): return bot.reply_to(m, "Формат: /delbuild [номер]")
    with db() as c:
        b = c.execute("SELECT user_id FROM builds WHERE id=?", (int(raw[1]),)).fetchone()
        if not b: return bot.reply_to(m, "❌ Билд не найден.")
        if b["user_id"] != m.from_user.id and not is_chat_admin(m.chat.id, m.from_user.id):
            return bot.reply_to(m, "⛔ Это не ваш билд.")
        c.execute("DELETE FROM builds WHERE id=?", (int(raw[1]),)); c.execute("DELETE FROM build_likes WHERE build_id=?", (int(raw[1]),))
    bot.reply_to(m, "🗑 Билд удалён.")

# ───────────── рекорды (со скрином и проверкой админом) ─────────────
RECORD_REWARD = 50

def _fmt_val(mode, v):
    unit = CPM_MODES[mode][1]
    return f"{v:g} {unit}"

@bot.message_handler(commands=["record", "рекорд"])
def cmd_record(m):
    mode_s, car, val_s = _parts(m, 3)
    mode = mode_s.lower()
    val = _num(val_s)
    photo = m.reply_to_message.photo[-1].file_id if (m.reply_to_message and m.reply_to_message.photo) else None
    if mode not in CPM_MODES or not car or val is None or val <= 0 or not photo:
        modes = ", ".join(f"{k} ({v[1]})" for k, v in CPM_MODES.items())
        return bot.reply_to(m, f"Формат: отправьте скриншот, затем ответьте на него:\n/record режим | машина | результат\n"
                               f"Режимы: {modes}\nПример: /record drag | Nissan GT-R | 9.8")
    cd = cooldown(m.from_user.id, "record", 60)
    if cd: return bot.reply_to(m, f"⏳ Следующая заявка через {cd} сек.")
    ensure_user(m.from_user)
    with db() as c:
        cur = c.execute("INSERT INTO records(chat_id,user_id,mode,car,value,photo) VALUES(?,?,?,?,?,?)",
                        (m.chat.id, m.from_user.id, mode, car[:60], val, photo))
        rid = cur.lastrowid
    kb = types.InlineKeyboardMarkup()
    kb.row(types.InlineKeyboardButton("✅ Подтвердить", callback_data=f"rc_ok_{rid}"),
           types.InlineKeyboardButton("❌ Отклонить", callback_data=f"rc_no_{rid}"))
    bot.send_photo(m.chat.id, photo, caption=(f"🏁 <b>Заявка на рекорд #{rid}</b>\n👤 {uname(m.from_user)}\n"
        f"{CPM_MODES[mode][0]} · {html.escape(car)}\n⏱ Результат: <b>{_fmt_val(mode, val)}</b>\n\nЖдёт проверки админа."),
        reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("rc_"))
def cb_record(call):
    _, act, srid = call.data.split("_"); rid = int(srid)
    if not is_chat_admin(call.message.chat.id, call.from_user.id):
        return bot.answer_callback_query(call.id, "⛔ Только администраторы.", show_alert=True)
    with db() as c:
        r = c.execute("SELECT * FROM records WHERE id=?", (rid,)).fetchone()
        if not r or r["status"] != "pending": return bot.answer_callback_query(call.id, "ℹ️ Заявка уже обработана.")
        status = "approved" if act == "ok" else "rejected"
        c.execute("UPDATE records SET status=? WHERE id=?", (status, rid))
        best_before = None
        if status == "approved":
            order = "MIN" if CPM_MODES[r["mode"]][2] else "MAX"
            best_before = c.execute(f"SELECT {order}(value) FROM records WHERE mode=? AND status='approved' AND id!=?",
                                    (r["mode"], rid)).fetchone()[0]
            c.execute("UPDATE users SET coins=coins+? WHERE user_id=?", (RECORD_REWARD, r["user_id"]))
    low = CPM_MODES[r["mode"]][2]
    is_wr = status == "approved" and (best_before is None or (r["value"] < best_before if low else r["value"] > best_before))
    verdict = ("✅ <b>Подтверждено</b>" + (f" · +{RECORD_REWARD}🪙" if status == "approved" else "")) if status == "approved" else "❌ <b>Отклонено</b>"
    try: bot.edit_message_caption(
        f"🏁 <b>Рекорд #{rid}</b> · {mention_id(r['user_id'])}\n{CPM_MODES[r['mode']][0]} · {html.escape(r['car'])}\n"
        f"⏱ <b>{_fmt_val(r['mode'], r['value'])}</b>\n{verdict}",
        call.message.chat.id, call.message.message_id, reply_markup=None)
    except Exception as e: print("record edit:", e)
    if is_wr:
        bot.send_message(call.message.chat.id, f"🏆 <b>НОВЫЙ РЕКОРД ЧАТА!</b>\n{CPM_MODES[r['mode']][0]} · "
                         f"{mention_id(r['user_id'])} — <b>{_fmt_val(r['mode'], r['value'])}</b> на {html.escape(r['car'])}")
    bot.answer_callback_query(call.id, "Готово")

@bot.message_handler(commands=["records", "рекорды"])
def cmd_records(m):
    raw = (m.text or "").split(None, 1)
    mode = raw[1].strip().lower() if len(raw) > 1 else "drag"
    if mode not in CPM_MODES: return bot.reply_to(m, "Режимы: " + ", ".join(CPM_MODES) + "\nПример: /records drift")
    low = CPM_MODES[mode][2]
    with db() as c:
        rows = c.execute(f"SELECT user_id, car, {'MIN' if low else 'MAX'}(value) AS best FROM records "
                         f"WHERE mode=? AND status='approved' GROUP BY user_id ORDER BY best {'ASC' if low else 'DESC'} LIMIT 10", (mode,)).fetchall()
    if not rows: return bot.reply_to(m, f"📭 В режиме {CPM_MODES[mode][0]} пока нет подтверждённых рекордов.\nПодать: /record")
    medals = ["🥇", "🥈", "🥉"] + ["▫️"] * 7
    text = f"🏆 <b>Рекорды · {CPM_MODES[mode][0]}</b>\n━━━━━━━━━━━━━━━━\n"
    for i, r in enumerate(rows):
        text += f"{medals[i]} {mention_id(r['user_id'])} — <b>{_fmt_val(mode, r['best'])}</b> · {html.escape(r['car'])}\n"
    bot.reply_to(m, text)

# ───────────── поиск напарников ─────────────
LFG_TTL = 90 * 60
LFG_MAX = 10

def _lfg_text(lid):
    with db() as c:
        g = c.execute("SELECT * FROM lfg WHERE id=?", (lid,)).fetchone()
        mem = [r[0] for r in c.execute("SELECT user_id FROM lfg_members WHERE lfg_id=? ORDER BY rowid", (lid,)).fetchall()]
    if not g: return None, None
    left = max(0, g["created_at"] + LFG_TTL - int(time.time())) // 60
    text = (f"🙋 <b>Ищем напарников</b>\n━━━━━━━━━━━━━━━━\n🎮 {html.escape(g['title'])}\n"
            + (f"🔑 Комната: <code>{html.escape(g['room'])}</code>\n" if g["room"] else "")
            + (f"📝 {html.escape(g['descr'])}\n" if g["descr"] else "")
            + f"👥 Собрались ({len(mem)}/{LFG_MAX}): " + (", ".join(mention_id(u) for u in mem) or "—")
            + (f"\n⏳ Ещё {left} мин." if left else "\n⌛ Набор закрыт."))
    kb = None
    if left and len(mem) < LFG_MAX:
        kb = types.InlineKeyboardMarkup(); kb.row(types.InlineKeyboardButton("🙋 Я с вами!", callback_data=f"lj_{lid}"))
    return text, kb

@bot.message_handler(commands=["lfg", "ищу", "напарник"])
def cmd_lfg(m):
    title, room, descr = _parts(m, 3)
    if not title:
        return bot.reply_to(m, "Формат: /lfg что делаем | название/код комнаты | описание\n"
                               "Пример: /lfg Дрифт-тусовка | FlorinRoom | нужны 3 человека, свободный заезд")
    cd = cooldown(m.from_user.id, "lfg", 120)
    if cd: return bot.reply_to(m, f"⏳ Следующий набор через {cd} сек.")
    ensure_user(m.from_user)
    with db() as c:
        cur = c.execute("INSERT INTO lfg(chat_id,message_id,author_id,title,room,descr,created_at) VALUES(?,?,?,?,?,?,?)",
                        (m.chat.id, 0, m.from_user.id, title[:60], room[:40], descr[:200], int(time.time())))
        lid = cur.lastrowid
        c.execute("INSERT INTO lfg_members VALUES(?,?)", (lid, m.from_user.id))
    text, kb = _lfg_text(lid)
    msg = bot.send_message(m.chat.id, text, reply_markup=kb)
    with db() as c: c.execute("UPDATE lfg SET message_id=? WHERE id=?", (msg.message_id, lid))

@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("lj_"))
def cb_lfg_join(call):
    lid = int(call.data[3:])
    with db() as c:
        g = c.execute("SELECT * FROM lfg WHERE id=?", (lid,)).fetchone()
        if not g or g["created_at"] + LFG_TTL < int(time.time()): return bot.answer_callback_query(call.id, "⌛ Набор закрыт.")
        n = c.execute("SELECT COUNT(*) FROM lfg_members WHERE lfg_id=?", (lid,)).fetchone()[0]
        if c.execute("SELECT 1 FROM lfg_members WHERE lfg_id=? AND user_id=?", (lid, call.from_user.id)).fetchone():
            return bot.answer_callback_query(call.id, "✅ Вы уже в списке.")
        if n >= LFG_MAX: return bot.answer_callback_query(call.id, "😕 Мест нет.")
        ensure_user(call.from_user)
        c.execute("INSERT INTO lfg_members VALUES(?,?)", (lid, call.from_user.id))
    text, kb = _lfg_text(lid)
    try: bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=kb)
    except Exception as e: print("lfg edit:", e)
    bot.answer_callback_query(call.id, "🙋 Вы в списке!")

# ═══════════════════════════════════════════════════════════
# КОМАНДА ПОМОЩИ
# ═══════════════════════════════════════════════════════════
@bot.message_handler(commands=["help","помощь","start","команды"])
def cmd_help(m):
    text=(
        "🚗 <b>Florin CPM2 Bot — Все команды</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━━━━━\n"
        "<b>👤 Профиль</b>\n"
        "/me — мой профиль и уровень\n"
        "/info — инфо об участнике (ответом)\n"
        "/top — топ активности\n"
        "/toplevel — топ по уровню\n"
        "/toprep — топ репутации\n"
        "/setavatar — сменить аватар (50🪙)\n"
        "/setbadge — значок профиля (200🪙)\n"
        "/setbio — биография профиля\n\n"
        "<b>🚗 Гараж CPM2</b>\n"
        "/addcar [авто] | [класс] | [hp] | [описание]\n"
        "/garage — мой гараж\n"
        "/removecar [номер] — удалить машину\n\n"
        "<b>🏁 Турниры</b>\n"
        "/tournament [тип] | [название] | [приз]\n"
        "Типы: drag drift circuit rally parking\n\n"
        "<b>⭐ Репутация и монеты</b>\n"
        "/rep — +1 реп участнику (ответом)\n"
        "/coins — мои монеты\n"
        "/daily — ежедневный бонус\n"
        "/send [сумма] — перевод (ответом)\n"
        "/shop — магазин титулов\n\n"
        "<b>🎮 Игры</b>\n"
        "/guess — угадай число (+50🪙)\n"
        "/dice [ставка] — кости\n"
        "/slot [ставка] — слоты\n"
        "/flip [сторона] [ставка] — монетка\n"
        "/duel [ставка] — дуэль (ответом)\n\n"
        "<b>🎁 Розыгрыши</b>\n"
        "/giveaway [мин] [приз]\n\n"
        "<b>📰 CPM2</b>\n"
        "/news — новости CPM2\n\n"
        "<b>🏎 Машины и заезды</b>\n"
        "/car [название] — карточка машины\n"
        "/cars — каталог (с номерами из игры) · /compare A | B\n"
        "/build Авто | режим | настройки — поделиться билдом\n"
        "/builds [авто или режим] — билды (👍 лайки)\n"
        "/record режим | авто | результат — рекорд (ответом на скрин)\n"
        "/records [режим] — таблица рекордов\n"
        "/lfg — собрать компанию на заезд\n\n"
        "<b>🎄 Зима</b>\n"
        "/advent — подарок дня (декабрь)\n"
        "/snowball — снежок в участника (ответом)\n"
        "/snowtop — топ снежной битвы\n"
        "/newyear — сколько до Нового года\n\n"
        "<b>📋 Прочее</b>\n"
        "/rules — правила чата\n"
        "/report — пожаловаться на сообщение (ответом)\n\n"
        "<b>🛡 Модерация</b> (только админы)\n"
        "/warn /unwarn /warns /mute /unmute\n"
        "/ban /unban /kick /purge\n"
        "/poll /remind /setrules\n"
        "/announce /pin /unpin /lock /unlock\n"
        "/catadd /catdel — каталог машин\n"
        "/admin — админ-панель\n"
        "/settings — настройки бота\n\n"
        "🪙 За каждое сообщение +XP и монеты"
    )
    kb=None
    if m.chat.type=="private" and is_admin(m.from_user.id):
        kb=types.InlineKeyboardMarkup(); kb.row(types.InlineKeyboardButton("🛠 Админ-панель", callback_data="ag:main"))
    bot.reply_to(m,text,reply_markup=kb)

# ═══════════════════════════════════════════════════════════
# ЗАПУСК
# ═══════════════════════════════════════════════════════════
if __name__ == "__main__":
    print("🎄 Florin CPM2 Group Bot v3 запущен")
    threading.Thread(target=_background_worker, daemon=True).start()
    bot.infinity_polling(skip_pending=True, timeout=30)
