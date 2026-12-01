#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Florin CPM2 — Group Bot v2
Бот для Telegram-группы сообщества Car Parking Multiplayer 2
Без токенов/переносов — только реальные функции для чата
"""

import os, re, time, random, sqlite3, threading, html, json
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
    c = sqlite3.connect(DB_PATH, check_same_thread=False)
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
            antimat_en INTEGER DEFAULT 1,
            antilink_en INTEGER DEFAULT 1,
            levelup_en INTEGER DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS news (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT, body TEXT, source TEXT,
            added_at TEXT DEFAULT (datetime('now'))
        );
        """)
db_init()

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

def get_setting(cid, key):
    with db() as c:
        row = c.execute(f"SELECT {key} FROM settings WHERE chat_id=?", (cid,)).fetchone()
        if not row:
            c.execute("INSERT OR IGNORE INTO settings(chat_id) VALUES(?)", (cid,))
            return 1
        return row[0]

# ═══════════════════════════════════════════════════════════
# УРОВНИ / XP
# ═══════════════════════════════════════════════════════════
def xp_for_level(lvl): return lvl * lvl * 100

def add_xp(uid, xp, chat_id=None):
    with db() as c:
        c.execute("UPDATE users SET xp=xp+?, messages=messages+1 WHERE user_id=?", (xp, uid))
        u = c.execute("SELECT xp,level FROM users WHERE user_id=?", (uid,)).fetchone()
        if not u: return
        new_lvl = 1
        while xp_for_level(new_lvl+1) <= u["xp"]: new_lvl += 1
        if new_lvl > u["level"]:
            c.execute("UPDATE users SET level=? WHERE user_id=?", (new_lvl, uid))
            bonus = new_lvl * 50
            c.execute("UPDATE users SET coins=coins+? WHERE user_id=?", (bonus, uid))
            if chat_id and get_setting(chat_id, "levelup_en"):
                try:
                    bot.send_message(chat_id,
                        f"🎉 <a href='tg://user?id={uid}'>{uid}</a> достиг <b>{new_lvl} уровня</b>! +{bonus}🪙")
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

@bot.message_handler(content_types=["new_chat_members"])
def welcome_new(message):
    if not get_setting(message.chat.id, "welcome_en"): return
    for user in message.new_chat_members:
        if user.is_bot: continue
        ensure_user(user)
        texts = [
            f"👋 Добро пожаловать в <b>Florin CPM2</b>, {uname(user)}!\n🚗 Правила в /rules. Удачи на трассах!",
            f"🏁 {uname(user)} заглянул в наш гараж! Добро пожаловать!\n🔧 Прочитай /rules и зарегистрируй свою машину /addcar",
            f"🎉 Новый гонщик, {uname(user)}! Добавь свою тачку командой /addcar 🚗",
        ]
        kb = types.InlineKeyboardMarkup(row_width=2)
        kb.row(
            types.InlineKeyboardButton("📋 Правила", callback_data="show_rules"),
            types.InlineKeyboardButton("🚗 Мой профиль", callback_data=f"show_me_{user.id}"),
        )
        bot.send_message(message.chat.id, random.choice(texts), reply_markup=kb)
        log(f"Новый участник: {uname(user, False)} (id={user.id})")

@bot.message_handler(
    func=lambda m: m.chat.type in ("group","supergroup") and not (m.text and m.text.startswith("/")),
    content_types=["text","photo","sticker","video"])
def main_handler(message):
    if not message.from_user or message.from_user.is_bot: return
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
                    types.ChatPermissions(can_send_messages=False),
                    until_date=int(time.time())+60)
                bot.send_message(cid, f"⏱ {uname(user)}, флуд! Мут 1 минута.")
            except: pass
            return
    add_xp(user.id, random.randint(1,3), cid)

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
        try: bot.ban_chat_member(m.chat.id, uid); text += "\n🔨 3 варна — <b>бан!</b>"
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
            types.ChatPermissions(can_send_messages=False), until_date=until)
    except Exception as e: return bot.reply_to(m, f"❌ {e}")
    with db() as c: c.execute("INSERT OR REPLACE INTO mutes VALUES(?,?,?)", (uid, until, reason))
    bot.reply_to(m, f"🔇 {uname_id(uid,fname)} замучен на {minutes} мин.\nПричина: {html.escape(reason)}")
    log(f"MUTE {minutes}м → {fname}")

@bot.message_handler(commands=["unmute"])
def cmd_unmute(m):
    if not is_chat_admin(m.chat.id, m.from_user.id): return bot.reply_to(m, "⛔ Только администраторы.")
    uid, fname, _ = _target(m)
    if not uid: return bot.reply_to(m, "↩️ Ответьте на сообщение участника.")
    try:
        bot.restrict_chat_member(m.chat.id, uid,
            types.ChatPermissions(can_send_messages=True, can_send_media_messages=True,
                can_send_other_messages=True, can_add_web_page_previews=True))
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
AVATARS = ["🚗","🏎","🚙","🚕","🛻","🏍","🚓","🚑","🛺","🚌","🚐","🚒"]
BADGES  = {
    "racer":  "🏎 Гонщик",    "tuner": "🔧 Тюнер",
    "drifter":"💨 Дрифтер",   "king":  "👑 Король трассы",
    "legend": "🌟 Легенда",   "vip":   "💎 VIP",
    "rookie": "🔰 Новичок",   "police":"🚔 Коп",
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
    titles_str = " ".join(titles) if titles else "—"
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
        f"🏆 Титулы: {' '.join(titles) if titles else '—'}"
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
                text += f"{i}. <a href='tg://user?id={e['user_id']}'>{e['user_id']}</a>\n"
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
                f"🥇 Победитель: <a href='tg://user?id={winner_id}'>Участник #{winner_id}</a>\nПоздравляем!")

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
    end_time=int(time.time())+minutes*60
    kb=types.InlineKeyboardMarkup()
    kb.row(types.InlineKeyboardButton("🎉 Участвовать",callback_data="gw_0"))
    msg=bot.send_message(m.chat.id,
        f"🎁 <b>РОЗЫГРЫШ</b>\n━━━━━━━━━━━━━━━━\n"
        f"🏆 Приз: <b>{html.escape(prize)}</b>\n⏱ {minutes} мин.\n👥 Участников: 0",reply_markup=kb)
    with db() as c:
        cur = c.execute("INSERT INTO giveaways(chat_id,message_id,prize,end_time,created_by) VALUES(?,?,?,?,?)",
                  (m.chat.id,msg.message_id,prize,end_time,m.from_user.id))
        gid=cur.lastrowid
    kb2=types.InlineKeyboardMarkup()
    kb2.row(types.InlineKeyboardButton("🎉 Участвовать",callback_data=f"gw_{gid}"))
    bot.edit_message_reply_markup(m.chat.id,msg.message_id,reply_markup=kb2)
    def end_gw():
        time.sleep(minutes*60)
        with db() as c:
            gw=c.execute("SELECT * FROM giveaways WHERE id=?",(gid,)).fetchone()
            if not gw or not gw["active"]: return
            entries=c.execute("SELECT user_id FROM giveaway_entries WHERE giveaway_id=?",(gid,)).fetchall()
            c.execute("UPDATE giveaways SET active=0 WHERE id=?",(gid,))
            if not entries:
                try: bot.send_message(m.chat.id,f"🎁 Розыгрыш завершён — никто не участвовал."); return
                except: return
            winner_id=random.choice(entries)["user_id"]
            c.execute("UPDATE giveaways SET winner_id=? WHERE id=?",(winner_id,gid))
        try:
            bot.send_message(m.chat.id,
                f"🎊 <b>Розыгрыш завершён!</b>\n🏆 Приз: {html.escape(prize)}\n"
                f"🥇 Победитель: <a href='tg://user?id={winner_id}'>{winner_id}</a>\nПоздравляем!")
        except: pass
    threading.Thread(target=end_gw,daemon=True).start()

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
_custom_rules = {}

@bot.message_handler(commands=["rules","правила"])
def cmd_rules(m):
    cid=m.chat.id
    text=_custom_rules.get(cid,
        "📋 <b>Правила / Rules</b>\n━━━━━━━━━━━━━━━━\n"
        "1. 🤝 Уважайте друг друга\n2. 🚫 Без мата\n"
        "3. 📵 Без спама и флуда\n4. 🔗 Без рекламы\n"
        "5. 🚗 Только тематика CPM2\n6. 👮 Слушайтесь администраторов\n\n"
        "⚠️ 3 предупреждения = бан")
    kb=types.InlineKeyboardMarkup()
    kb.row(types.InlineKeyboardButton("✅ Прочитал(а)",callback_data="rules_ok"))
    bot.reply_to(m,text,reply_markup=kb)

@bot.message_handler(commands=["setrules"])
def cmd_setrules(m):
    if not is_chat_admin(m.chat.id,m.from_user.id): return bot.reply_to(m,"⛔ Только администраторы.")
    parts=(m.text or "").split(None,1)
    if len(parts)<2: return bot.reply_to(m,"Формат: /setrules [текст]")
    _custom_rules[m.chat.id]=f"📋 <b>Правила</b>\n━━━━━━━━━━━━━━━━\n{html.escape(parts[1])}"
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
    bot.reply_to(m,f"⏰ Напоминание через {minutes} мин.")
    def go(): time.sleep(minutes*60); bot.send_message(cid,f"🔔 <b>Напоминание!</b>\n{html.escape(text_r)}")
    threading.Thread(target=go,daemon=True).start()

@bot.message_handler(commands=["settings","настройки"])
def cmd_settings(m):
    if not is_admin(m.from_user.id): return bot.reply_to(m,"⛔ Только владелец.")
    cid=m.chat.id
    def gs(k): return "✅" if get_setting(cid,k) else "❌"
    kb=types.InlineKeyboardMarkup(row_width=1)
    for key,label in [("welcome_en","Приветствие"),("antispam_en","Антиспам"),("antimat_en","Антимат"),("antilink_en","Антиссылки"),("levelup_en","Уведомления уровня")]:
        kb.row(types.InlineKeyboardButton(f"{gs(key)} {label}",callback_data=f"stg_{key}_{cid}"))
    bot.reply_to(m,"⚙️ <b>Настройки бота</b>",reply_markup=kb)

@bot.callback_query_handler(func=lambda c: c.data and c.data.startswith("stg_"))
def cb_settings(call):
    if not is_admin(call.from_user.id): return bot.answer_callback_query(call.id,"⛔")
    parts=call.data.split("_"); key,cid="_".join(parts[1:-1]),int(parts[-1])
    with db() as c:
        c.execute("INSERT OR IGNORE INTO settings(chat_id) VALUES(?)",(cid,))
        cur=c.execute(f"SELECT {key} FROM settings WHERE chat_id=?",(cid,)).fetchone()[0]
        c.execute(f"UPDATE settings SET {key}=? WHERE chat_id=?",(1-cur,cid))
    def gs(k): return "✅" if get_setting(cid,k) else "❌"
    kb=types.InlineKeyboardMarkup(row_width=1)
    for k,label in [("welcome_en","Приветствие"),("antispam_en","Антиспам"),("antimat_en","Антимат"),("antilink_en","Антиссылки"),("levelup_en","Уведомления уровня")]:
        kb.row(types.InlineKeyboardButton(f"{gs(k)} {label}",callback_data=f"stg_{k}_{cid}"))
    try: bot.edit_message_reply_markup(call.message.chat.id,call.message.message_id,reply_markup=kb)
    except: pass
    bot.answer_callback_query(call.id,"✅ Изменено")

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
        "<b>📋 Прочее</b>\n"
        "/rules — правила чата\n\n"
        "<b>🛡 Модерация</b> (только админы)\n"
        "/warn /unwarn /warns /mute /unmute\n"
        "/ban /unban /kick /purge\n"
        "/poll /remind /setrules\n"
        "/settings — настройки бота\n\n"
        "🪙 За каждое сообщение +XP и монеты"
    )
    bot.reply_to(m,text)

# ═══════════════════════════════════════════════════════════
# ЗАПУСК
# ═══════════════════════════════════════════════════════════
if __name__ == "__main__":
    print("🚗 Florin CPM2 Group Bot v2 запущен")
    bot.infinity_polling(skip_pending=True, timeout=30)
