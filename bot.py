import asyncio
import base64
import hashlib
import hmac
import html
import json
import logging
import os
import random
import re
import secrets
import shutil
import sqlite3
import time
from contextlib import suppress
from datetime import date, timedelta
from math import asin, ceil, cos, radians, sin, sqrt
from urllib.parse import parse_qsl

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    BotCommand, BotCommandScopeChat,
    CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, KeyboardButton,
    BufferedInputFile, MenuButtonWebApp, Message, ReplyKeyboardMarkup, ReplyKeyboardRemove, WebAppInfo,
)
from aiohttp import web
from dotenv import load_dotenv

load_dotenv()
HERE = os.path.dirname(os.path.abspath(__file__))
TOKEN = os.getenv("BOT_TOKEN", "")
WEBAPP_URL = os.getenv("WEBAPP_URL", "")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
PORT = int(os.getenv("PORT", "8080"))
DATA_DIR = os.getenv("DATA_DIR", HERE)  # Render'da doimiy disk papkasi (masalan /var/data), kompyuterda — shu papka
os.makedirs(DATA_DIR, exist_ok=True)
HOST = "0.0.0.0" if os.getenv("RENDER") else "127.0.0.1"  # Render tashqaridan ulanishni 0.0.0.0 da kutadi
if os.getenv("WEBAPP_URL", "") in ("", "auto") and os.getenv("RENDER_EXTERNAL_URL"):
    WEBAPP_URL = os.environ["RENDER_EXTERNAL_URL"].rstrip("/") + "/"  # Render o'zi beradigan https manzil
CARD_NUMBER = re.sub(r"\D", "", os.getenv("CARD_NUMBER", ""))  # B4 kartasi raqami (.env)
CARD_HOLDER = os.getenv("CARD_HOLDER", "")  # karta egasining ismi (.env)
PAY_TTL = int(os.getenv("PAY_MINUTES", "30")) * 60  # to'lov muddati (daqiqa), o'tsa buyurtma bekor bo'ladi
LATE_AFTER = 5 * 60  # chek yuborilgach admin shuncha vaqt tasdiqlamasa, mijozga avto-javob ketadi
SMS_SECRET = os.getenv("SMS_SECRET", "")  # telefondagi SMS yo'naltirgich shu kalit bilan yuboradi
AUTO_APPROVE = os.getenv("AUTO_APPROVE", "") == "1"  # 1 bo'lsa, pul tushganda buyurtma o'zi tasdiqlanadi
TG_API_ID = int(os.getenv("TG_API_ID", "0") or 0)  # my.telegram.org dan (CardXabar kuzatuvi uchun)
TG_API_HASH = os.getenv("TG_API_HASH", "")
SHOP_ADDRESS = "Farg'ona viloyati, Yozyovon tumani, Al-Farg'oniy ko'chasi, 61"
SHOP_LAT, SHOP_LON = 40.658362, 71.742557
BASE_KM, BASE_FEE, KM_FEE = 5, 4000, 500  # 5 km gacha 4000 so'm, undan keyin har boshlangan km uchun +500
ARRIVE_M = 200  # "Yetkazildi" tugmasi uchun manzilgacha masofa (metr)
NEAR_M = 150  # kuryer shu masofaga yaqinlashsa, mijozga "yetib keldi" xabari ketadi
VEHICLES = {"car": "🚗 Mashina", "scooter": "🛵 Skuter"}

QUOTES = [
    "Non — xonadonning baraka kaliti.",
    "Issiq non hidi — eng yaxshi taklif.",
    "Qish sovuq bo'lsa, pitsa issiq bo'lsin.",
    "Yaxshi kun — yaxshi taomdan boshlanadi.",
    "Bir bo'lak pitsa — bir dunyo mamnuniyat.",
    "Dasturxon qancha to'kin bo'lsa, davra shuncha shirin bo'ladi.",
    "Choy — suhbatning yarmi, taom esa qolgan yarmi.",
    "Qorin to'q bo'lsa, qalb ham yengil bo'ladi.",
    "Pishloq cho'zilsa, kayfiyat ham cho'ziladi.",
    "Mazali taom — kichik bayram.",
    "Kimning dasturxoni keng, uning dili ham keng.",
    "Taom mazasi pazandaning mehridan.",
    "Qor yog'sa — issiq pitsa, yonida yaqinlar.",
    "Birga yeyilgan non uzoq eslanadi.",
    "Qishning eng yaxshi ko'rpasi — issiq taom.",
    "Ovqatdan oldin tashakkur, ovqatdan keyin shukr.",
    "Oz bo'lsa ham, mehr bilan pishgan taom to'yg'azadi.",
    "Kulgi — taomning eng yaxshi ziravori.",
    "Har bir dumaloq pitsa — kichik quyosh.",
    "Tashqarida qor bo'lsa ham, uyda iliqlik bo'lsin.",
    "Sovuq kunning eng yaxshi do'sti — issiq va mazali tushlik.",
    "Non sindirgan — do'st bo'lar.",
    "To'g'ri pishgan taom hamisha mazali.",
    "Baxt oddiy: iliq xona, issiq taom, yaqin odamlar.",
    "Mehmon — uyning barakasi.",
    "Yaxshi taom yaxshi kayfiyat tug'diradi.",
    "Eng shirin taom — kutilgan va mehr bilan olingan taom.",
    "Pishiriq pishsa uy isiydi, dil isisa qish ham yoz bo'ladi.",
    "Bugun o'zingizni erkalang — siz bunga loyiqsiz.",
    "Dunyoning eng yaxshi ta'mi — birga o'tirib yeyilgan taom.",
    "Qorning ostida ham mehr isitadi.",
    "Mazali ovqat — oilani yaqinlashtiradi.",
    "Issiq taom, iliq so'z — qishning eng yaxshi dorisi.",
    "Dasturxon boy bo'lsa, suhbat ham boy bo'ladi.",
    "Shoshmang: yaxshi taom ham, yaxshi kun ham asta pishadi.",
    "Qish uzun, lekin pitsa tezroq yetib keladi.",
    "Ko'ngil to'lsa, qorin ham to'yadi.",
    "Mehr bilan uzatilgan bir bo'lak non ham xazina.",
    "Taom — tilsiz mehr izhori.",
    "Kuchli shamolda ham issiq taom yo'lni topadi.",
]
_bag, _last_quote = [], None


def next_quote():
    """Har buyurtmaga boshqa iqtibos: ro'yxat aralashtiriladi va hammasi ishlatilmaguncha takrorlanmaydi."""
    global _bag, _last_quote
    if not _bag:
        _bag = QUOTES[:]
        random.shuffle(_bag)
        if _bag[-1] == _last_quote:
            _bag[0], _bag[-1] = _bag[-1], _bag[0]
    _last_quote = _bag.pop()
    return _last_quote

db = sqlite3.connect(os.path.join(DATA_DIR, "customers.db"))
db.row_factory = sqlite3.Row
db.executescript("""
CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY, name TEXT, phone TEXT);
CREATE TABLE IF NOT EXISTS menu (id INTEGER PRIMARY KEY AUTOINCREMENT, cat TEXT, name TEXT, v TEXT, img TEXT, hidden INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS couriers (id INTEGER PRIMARY KEY, name TEXT);
CREATE TABLE IF NOT EXISTS admins (id INTEGER PRIMARY KEY, name TEXT, added INTEGER);
CREATE TABLE IF NOT EXISTS invites (code TEXT PRIMARY KEY, kind TEXT, created INTEGER, used_by INTEGER);
CREATE TABLE IF NOT EXISTS settings (k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS zakaz (no INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, items TEXT, total INTEGER,
  type TEXT, comment TEXT, lat REAL, lon REAL, live INTEGER DEFAULT 0, courier INTEGER, done INTEGER DEFAULT 0,
  stars INTEGER, created INTEGER);
""")
if not db.execute("SELECT 1 FROM menu").fetchone():
    with open(os.path.join(HERE, "menu.json"), encoding="utf-8") as file:
        for m in json.load(file):
            db.execute("INSERT INTO menu (cat, name, v, img) VALUES (?, ?, ?, ?)",
                       (m["cat"], m["name"], json.dumps(m["v"]), m["img"]))
for table, column in (("zakaz", "address TEXT"), ("zakaz", "done_at INTEGER"), ("couriers", "ping INTEGER"),
                      ("zakaz", "sent INTEGER DEFAULT 0"), ("zakaz", "taken INTEGER DEFAULT 0"),
                      ("couriers", "phone TEXT"), ("couriers", "vehicle TEXT"), ("zakaz", "taken_at INTEGER"),
                      ("zakaz", "fee INTEGER DEFAULT 0"), ("zakaz", "approved INTEGER DEFAULT 0"),
                      ("zakaz", "pay TEXT"), ("zakaz", "paid INTEGER DEFAULT 0"),
                      ("zakaz", "receipt TEXT"), ("zakaz", "receipt_at INTEGER"),
                      ("zakaz", "proof TEXT"), ("zakaz", "proof_at INTEGER"), ("zakaz", "late_notice INTEGER DEFAULT 0"),
                      ("zakaz", "arrived INTEGER DEFAULT 0")):
    with suppress(sqlite3.OperationalError):
        db.execute(f"ALTER TABLE {table} ADD COLUMN {column}")
for column in ("lat REAL", "lon REAL", "live INTEGER DEFAULT 0", "seen INTEGER"):
    with suppress(sqlite3.OperationalError):
        db.execute(f"ALTER TABLE couriers ADD COLUMN {column}")
db.execute("UPDATE zakaz SET approved = 1 WHERE sent = 1 OR taken = 1 OR done = 1")  # eski buyurtmalar tasdiqlangan hisoblanadi
db.commit()


def run(sql, *args):
    cursor = db.execute(sql, args)
    db.commit()
    return cursor


def rows(sql, *args):
    return [dict(r) for r in db.execute(sql, args)]


def one(sql, *args):
    return db.execute(sql, args).fetchone()


def owner_id():
    """Bot egasi: .env dagi ADMIN_ID, bo'lmasa bot orqali /egasi bilan o'rnatilgan."""
    if ADMIN_ID:
        return ADMIN_ID
    row = one("SELECT v FROM settings WHERE k = 'owner'")
    return int(row["v"]) if row else 0


def admin_ids():
    ids = [r["id"] for r in db.execute("SELECT id FROM admins")]
    owner = owner_id()
    return ([owner] if owner else []) + [i for i in ids if i != owner]


def role_of(user_id):
    if user_id in admin_ids():
        return "admin"
    if one("SELECT 1 FROM couriers WHERE id = ?", user_id):
        return "courier"
    return "client"


def meters(lat1, lon1, lat2, lon2):
    a = sin(radians(lat2 - lat1) / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371000 * asin(sqrt(a))


def delivery_cost(lat, lon):
    """Pitsaxonadan 5 km gacha 4000 so'm, undan keyin har boshlangan km uchun +500. Masofa 0.1 km gacha yaxlitlanadi."""
    km = round(meters(SHOP_LAT, SHOP_LON, lat, lon) / 1000, 1)
    return km, BASE_FEE + max(0, ceil(km - BASE_KM)) * KM_FEE


def courier_phone(courier_id):
    row = one("SELECT c.phone AS p, u.phone AS q FROM couriers c LEFT JOIN users u ON u.id = c.id WHERE c.id = ?",
              courier_id)
    return (row["p"] or row["q"] or "-") if row else "-"


# ---------------- Telegram bot ----------------
dp = Dispatcher()


class Reg(StatesGroup):
    phone = State()
    name = State()


def app_button(text="🍕 Ilovani ochish", order=None):
    url = WEBAPP_URL + (f"?o={order}" if order else "")
    return InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(text=text, web_app=WebAppInfo(url=url))]])


def parse_phone(text):
    """Qo'lda yozilgan raqamni +998XXXXXXXXX ko'rinishiga keltiradi. Noto'g'ri bo'lsa None."""
    d = re.sub(r"\D", "", text or "")
    if len(d) == 9:
        d = "998" + d
    return "+" + d if len(d) == 12 and d.startswith("998") else None


async def ask_phone(message: Message, state: FSMContext):
    await state.set_state(Reg.phone)
    await message.answer("Ro'yxatdan o'tish uchun telefon raqamingizni yozib yuboring.\n"
                         "Masalan: +998901234567 yoki 901234567", reply_markup=ReplyKeyboardRemove())


@dp.message(Command("id"))
async def my_id(message: Message):
    await message.answer(f"Sizning ID: {message.from_user.id}")


@dp.message(CommandStart(), F.chat.type == "private")
async def start(message: Message, state: FSMContext, command: CommandObject, bot: Bot):
    if command.args and await use_invite(message, bot, command.args):
        await state.clear()
        return
    user = one("SELECT name FROM users WHERE id = ?", message.from_user.id)
    if user or role_of(message.from_user.id) != "client":
        await state.clear()
        await message.answer("Assalomu alaykum!", reply_markup=ReplyKeyboardRemove())
        await message.answer("Ilovani ochish uchun bosing:", reply_markup=app_button())
    else:
        await ask_phone(message, state)


@dp.message(Command("royxat"), F.chat.type == "private")
async def register_again(message: Message, state: FSMContext):
    await ask_phone(message, state)


@dp.message(Reg.phone, F.text, ~F.text.startswith("/"))
async def got_phone(message: Message, state: FSMContext):
    phone = parse_phone(message.text)
    if not phone:
        await message.answer("❌ Raqam noto'g'ri. Masalan: +998901234567 yoki 901234567")
        return
    await state.update_data(phone=phone)
    await state.set_state(Reg.name)
    await message.answer("✅ Raqam qabul qilindi. Ismingizni yozing:")


@dp.message(Reg.name, F.text, ~F.text.startswith("/"))
async def got_name(message: Message, state: FSMContext):
    data = await state.get_data()
    run("INSERT OR REPLACE INTO users VALUES (?, ?, ?)", message.from_user.id, message.text.strip()[:50], data["phone"])
    await state.clear()
    await message.answer("Rahmat! Endi buyurtma berishingiz mumkin.", reply_markup=app_button())


def save_location(user_id, loc):
    """Kuryer bo'lsa kuryer joyi, aks holda mijozning ochiq buyurtmasi yangilanadi."""
    live = int(bool(loc.live_period))
    if role_of(user_id) == "courier":
        run("UPDATE couriers SET lat = ?, lon = ?, live = ?, seen = ?, ping = ? WHERE id = ?",
            loc.latitude, loc.longitude, live, int(time.time()), int(time.time()), user_id)
        return "courier"
    changed = run("UPDATE zakaz SET lat = ?, lon = ?, live = ? WHERE user_id = ? AND done = 0",
                  loc.latitude, loc.longitude, live, user_id).rowcount
    return "client" if changed else None


@dp.message(F.location, F.chat.type == "private")
async def location(message: Message):
    kind = save_location(message.from_user.id, message.location)
    if not kind:
        await message.answer("Faol buyurtma yo'q.")
    elif not message.location.live_period:
        await message.answer("✅ Lokatsiya qabul qilindi. Kuzatish uchun jonli lokatsiya yuboring.")
    elif kind == "courier":
        await message.answer("✅ Admin sizni xaritada ko'rib turadi.")
    else:
        await message.answer("✅ Kuryer sizni xaritada ko'rib turadi.")


@dp.edited_message(F.location, F.chat.type == "private")
async def location_update(message: Message):
    save_location(message.from_user.id, message.location)


# ---------------- Bot ichidan admin boshqaruvi ----------------
INVITE_TTL = 24 * 3600  # taklif havolasi 24 soat amal qiladi va faqat 1 marta ishlaydi
CLAIM_CODE = f"{secrets.randbelow(900000) + 100000}"  # egasi yo'q bo'lsa, terminalda chiqadi


async def notify_admins(bot, text, button="📦 Buyurtmalar", order=None):
    for admin in admin_ids():
        await notify(bot, admin, text, button, order)


async def admin_menu_commands(bot, user_id):
    """Admin Telegram menyusida /admin buyrug'ini ko'radi."""
    with suppress(Exception):
        await bot.set_my_commands([BotCommand(command="admin", description="⚙️ Admin paneli"),
                                   BotCommand(command="start", description="🍕 Ilovani ochish")],
                                  scope=BotCommandScopeChat(chat_id=user_id))


def admin_panel(user_id):
    is_owner = user_id == owner_id()
    rows_ = [[InlineKeyboardButton(text="🛵 Kuryer taklif qilish", callback_data="adm:inv:courier")]]
    if is_owner:
        rows_.insert(0, [InlineKeyboardButton(text="👑 Admin taklif qilish", callback_data="adm:inv:admin")])
    rows_.append([InlineKeyboardButton(text="👥 Jamoa ro'yxati", callback_data="adm:list")])
    rows_.append([InlineKeyboardButton(text="📊 Bugungi hisobot", callback_data="adm:stat")])
    rows_.append([InlineKeyboardButton(text="🍕 Admin ilovasini ochish", web_app=WebAppInfo(url=WEBAPP_URL))])
    return InlineKeyboardMarkup(inline_keyboard=rows_)


@dp.message(Command("egasi"), F.chat.type == "private")
async def claim_owner(message: Message, command: CommandObject, bot: Bot):
    """Egasi hali yo'q bo'lsa: terminalda chiqqan kod bilan o'zini egasi qiladi."""
    if owner_id():
        await message.answer("Botning egasi allaqachon bor.")
        return
    if (command.args or "").strip() != CLAIM_CODE:
        await message.answer("❌ Kod noto'g'ri. Kodni bot ishlayotgan kompyuter terminalidan oling.")
        return
    run("INSERT OR REPLACE INTO settings (k, v) VALUES ('owner', ?)", str(message.from_user.id))
    run("DELETE FROM couriers WHERE id = ?", message.from_user.id)
    await admin_menu_commands(bot, message.from_user.id)
    await message.answer("👑 Tabriklaymiz! Endi siz botning egasisiz.", reply_markup=admin_panel(message.from_user.id))


@dp.message(Command("admin"), F.chat.type == "private")
async def admin_command(message: Message):
    if role_of(message.from_user.id) != "admin":
        await message.answer("Bu buyruq faqat adminlar uchun.")
        return
    await message.answer("⚙️ <b>Admin paneli</b>\nKerakli bo'limni tanlang:", parse_mode="HTML",
                         reply_markup=admin_panel(message.from_user.id))


async def use_invite(message: Message, bot: Bot, code: str):
    """t.me/bot?start=<kod> havolasi bosilganda: admin yoki kuryer qiladi."""
    row = one("SELECT * FROM invites WHERE code = ?", code)
    if not row:
        return False
    user = message.from_user
    if row["used_by"] or time.time() - row["created"] > INVITE_TTL:
        await message.answer("⌛ Bu taklif havolasi eskirgan yoki ishlatilgan. Admindan yangisini so'rang.")
        return True
    name = (user.full_name or "Xodim")[:50]
    if row["kind"] == "admin":
        if role_of(user.id) == "admin":
            await message.answer("Siz allaqachon adminsiz.")
            return True
        run("INSERT OR REPLACE INTO admins (id, name, added) VALUES (?, ?, ?)", user.id, name, int(time.time()))
        run("DELETE FROM couriers WHERE id = ?", user.id)
        title = "👑 admin"
        await admin_menu_commands(bot, user.id)
        await message.answer("👑 Xush kelibsiz! Endi siz <b>admin</b>siz.\n/admin — boshqaruv paneli.",
                             parse_mode="HTML", reply_markup=admin_panel(user.id))
    else:
        if role_of(user.id) == "admin":
            await message.answer("Siz admin bo'lganingiz uchun kuryer bo'la olmaysiz.")
            return True
        run("INSERT INTO couriers (id, name) VALUES (?, ?) ON CONFLICT(id) DO NOTHING", user.id, name)
        title = "🛵 kuryer"
        await message.answer("🛵 Xush kelibsiz! Endi siz <b>kuryer</b>siz.\n\n"
                             "Ilovani ochib, 👤 Profil bo'limida ism, telefon va transportni kiriting.",
                             parse_mode="HTML", reply_markup=app_button("🛵 Kuryer ilovasini ochish"))
    run("UPDATE invites SET used_by = ? WHERE code = ?", user.id, code)
    for admin in admin_ids():
        if admin != user.id:
            await notify(bot, admin, f"✅ {name} jamoaga qo'shildi: {title}", None)
    return True


@dp.callback_query(F.data.startswith("adm:"))
async def admin_buttons(call: CallbackQuery, bot: Bot):
    uid = call.from_user.id
    if role_of(uid) != "admin":
        await call.answer("Ruxsat yo'q", show_alert=True)
        return
    parts = call.data.split(":")
    is_owner = uid == owner_id()
    if parts[1] == "inv":
        kind = parts[2]
        if kind == "admin" and not is_owner:
            await call.answer("Admin taklifini faqat egasi yaratadi", show_alert=True)
            return
        code = ("a" if kind == "admin" else "k") + secrets.token_urlsafe(12)
        run("INSERT INTO invites (code, kind, created) VALUES (?, ?, ?)", code, kind, int(time.time()))
        link = f"https://t.me/{(await bot.me()).username}?start={code}"
        who = "ADMIN" if kind == "admin" else "KURYER"
        await call.message.answer(
            f"🔗 <b>{who} uchun taklif havolasi</b>\n\n{link}\n\n"
            "Shu havolani odamga yuboring. U bosib «Start» qilsa, avtomatik qo'shiladi.\n"
            "⏳ 24 soat amal qiladi · faqat 1 marta ishlaydi.", parse_mode="HTML", disable_web_page_preview=True)
    elif parts[1] == "list":
        text, buttons = ["👥 <b>Jamoa</b>\n"], []
        owner = owner_id()
        if owner:
            text.append(f"👑 Egasi: <code>{owner}</code>")
        for a in rows("SELECT id, name FROM admins WHERE id != ?", owner):
            text.append(f"🛡 {html.escape(a['name'] or '-')} · <code>{a['id']}</code>")
            if is_owner:
                buttons.append([InlineKeyboardButton(text=f"❌ Admin: {a['name']}", callback_data=f"adm:del:a:{a['id']}")])
        for c in rows("SELECT id, name, vehicle FROM couriers"):
            text.append(f"{'🚗' if c['vehicle'] == 'car' else '🛵'} {html.escape(c['name'] or '-')} · <code>{c['id']}</code>")
            buttons.append([InlineKeyboardButton(text=f"❌ Kuryer: {c['name']}", callback_data=f"adm:del:k:{c['id']}")])
        await call.message.answer("\n".join(text), parse_mode="HTML",
                                  reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons) if buttons else None)
    elif parts[1] == "del":
        kind, target = parts[2], int(parts[3])
        if kind == "a":
            if not is_owner:
                await call.answer("Faqat egasi o'chira oladi", show_alert=True)
                return
            run("DELETE FROM admins WHERE id = ?", target)
            with suppress(Exception):
                await bot.delete_my_commands(scope=BotCommandScopeChat(chat_id=target))
        else:
            run("UPDATE zakaz SET courier = NULL, taken = 0 WHERE courier = ? AND done = 0", target)
            run("DELETE FROM couriers WHERE id = ?", target)
        await notify(bot, target, "ℹ️ Siz jamoadan chiqarildingiz.", None)
        await call.message.edit_text(call.message.html_text + "\n\n✅ O'chirildi: <code>" + str(target) + "</code>",
                                     parse_mode="HTML")
    elif parts[1] == "stat":
        day = int(time.time()) - (lambda t: t.tm_hour * 3600 + t.tm_min * 60 + t.tm_sec)(time.localtime())
        s = one("SELECT COUNT(*) AS n, COALESCE(SUM(total), 0) AS t, SUM(CASE WHEN done = 1 THEN 1 ELSE 0 END) AS d FROM zakaz WHERE created >= ? AND done != 2 AND (COALESCE(pay, 'cash') = 'cash' OR paid = 1)", day)
        top = one("SELECT c.name, COUNT(*) AS n FROM zakaz z JOIN couriers c ON c.id = z.courier "
                  "WHERE z.done = 1 AND z.done_at >= ? GROUP BY z.courier ORDER BY n DESC LIMIT 1", day)
        await call.message.answer(
            f"📊 <b>Bugun</b>\n🧾 Buyurtmalar: {s['n']} ta\n✅ Yakunlangan: {s['d'] or 0} ta\n"
            f"💰 Tushum: {s['t']:,} so'm".replace(",", " ")
            + (f"\n🏆 Eng faol kuryer: {html.escape(top['name'] or '-')} ({top['n']} ta)" if top else ""),
            parse_mode="HTML")
    await call.answer()


@dp.callback_query(F.data.startswith("rate:"))
async def rate(call: CallbackQuery, bot: Bot):
    _, no, stars = call.data.split(":")
    if not 1 <= int(stars) <= 5:
        return
    if run("UPDATE zakaz SET stars = ? WHERE no = ? AND user_id = ? AND done = 1",
           int(stars), int(no), call.from_user.id).rowcount:
        await call.message.edit_text(f"Bahoyingiz: {'⭐' * int(stars)}\nRahmat!")
        with suppress(Exception):
            await notify_admins(bot, f"Buyurtma #{no} bahosi: {'⭐' * int(stars)}", None)
    await call.answer()


# ---------------- Buyurtma: karta o'tkazmasi, chek va admin tasdiqlashi ----------------
def fmt_sum(n):
    return f"{int(n):,}".replace(",", " ")


def fmt_card(number):
    return " ".join(number[k:k + 4] for k in range(0, len(number), 4))


AWAITING = ("SELECT no FROM zakaz WHERE user_id = ? AND pay = 'card' AND paid = 0 AND done = 0 AND approved = 0 "
            "ORDER BY no DESC LIMIT 1")


class Support(StatesGroup):
    msg = State()


class AdminReply(StatesGroup):
    msg = State()


def support_kb(no):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👨‍💼 Admin bilan bog'lanish", callback_data=f"sup:{no}")]])


def pay_ticket_kb(no):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ To'lov qildim", callback_data=f"paid:{no}")],
        [InlineKeyboardButton(text="👨‍💼 Admin bilan bog'lanish", callback_data=f"sup:{no}"),
         InlineKeyboardButton(text="❌ Bekor qilish", callback_data=f"cancel:{no}")]])


async def send_payment_info(bot, no):
    """Buyurtma berilishi bilan mijozga botda TO'LOV VARAQASI: summa, karta raqami, egasi, muddat va qoidalar."""
    o = order_list("z.no = ?", no)[0]
    deadline = time.strftime("%H:%M", time.localtime((o["created"] or int(time.time())) + PAY_TTL))
    fee = f"🚚 Dostavka: <b>{fmt_sum(o['fee'])} so'm</b>\n" if o["fee"] else ""
    holder = f"👤 <b>Karta egasi:</b> {html.escape(CARD_HOLDER)}\n" if CARD_HOLDER else ""
    text = (
        f"💳 <b>TO'LOV VARAQASI</b> <b>#{no}</b>\n"
        "🔥 <i>Buyurtmangizni tasdiqlash uchun to'lang</i>\n"
        "━━━━━━━━━━━━━━━\n"
        f"🍽 Taomlar: <b>{fmt_sum(o['total'] - (o['fee'] or 0))} so'm</b>\n{fee}"
        "━━━━━━━━━━━━━━━\n"
        f"🏦 <b>B4 Pizza Mario</b> kartasi:\n👉 <code>{CARD_NUMBER}</code>\n"
        "<i>(Nusxalash uchun raqam ustiga bosing)</i>\n\n"
        f"{holder}"
        f"💰 <b>O'tkaziladigan summa:</b> <b>{fmt_sum(o['total'])} so'm</b>\n"
        f"⏳ <b>Amal qilish vaqti:</b> {PAY_TTL // 60} daqiqa <i>(soat {deadline} gacha)</i>\n"
        "━━━━━━━━━━━━━━━\n"
        "<blockquote>❗ <b>DIQQAT! MUHIM QOIDA:</b>\n"
        f"• Kartaga aynan <b>{fmt_sum(o['total'])} so'm</b> o'tkazing\n"
        "• To'lovdan keyin <b>chekni (skrinshot)</b> shu chatga yuboring 📸\n"
        "• Admin pul tushganini tekshirib tasdiqlagach, buyurtmangiz qabul qilinadi</blockquote>"
    )
    with suppress(Exception):
        await bot.send_message(o["user_id"], text, parse_mode="HTML", reply_markup=pay_ticket_kb(no))


@dp.callback_query(F.data.startswith("paid:"))
async def paid_clicked(call: CallbackQuery):
    await call.message.answer("📸 Endi to'lov <b>chekini</b> (skrinshot) shu chatga yuboring.\n"
                              "Admin tekshirib tasdiqlagach, buyurtmangiz qabul qilinadi.", parse_mode="HTML")
    await call.answer()


@dp.callback_query(F.data.startswith("cancel:"))
async def cancel_order(call: CallbackQuery):
    no = int(call.data.split(":")[1])
    order = one("SELECT receipt FROM zakaz WHERE no = ? AND user_id = ? AND done = 0 AND approved = 0", no, call.from_user.id)
    if not order:
        await call.answer("Buyurtma topilmadi yoki allaqachon ko'rib chiqilgan", show_alert=True)
        return
    if order["receipt"]:
        await call.answer("Chek yuborilgan, admin ko'rib chiqmoqda. Bekor qilish uchun admin bilan bog'laning.", show_alert=True)
        return
    run("UPDATE zakaz SET done = 2 WHERE no = ?", no)
    with suppress(Exception):
        await call.message.edit_reply_markup(reply_markup=None)
    await call.message.answer(f"❌ Buyurtma #{no} bekor qilindi.")
    await call.answer()


@dp.callback_query(F.data.startswith("sup:"))
async def support_start(call: CallbackQuery, state: FSMContext):
    await state.set_state(Support.msg)
    await state.update_data(order=int(call.data.split(":")[1]))
    await call.message.answer("✍️ Xabaringizni yozing, adminga yetkazaman.\nBekor qilish: /bekor")
    await call.answer()


@dp.message(Support.msg, F.text, ~F.text.startswith("/"))
async def support_message(message: Message, state: FSMContext, bot: Bot):
    no = (await state.get_data()).get("order")
    await state.clear()
    user = one("SELECT name, phone FROM users WHERE id = ?", message.from_user.id)
    name = user["name"] if user else message.from_user.full_name
    phone = user["phone"] if user else "-"
    kb = InlineKeyboardMarkup(inline_keyboard=[[InlineKeyboardButton(
        text="↩️ Javob berish", callback_data=f"rep:{message.from_user.id}:{no}")]])
    sent = 0
    for admin in admin_ids():
        try:
            await bot.send_message(
                admin, f"💬 <b>Mijoz xabari</b> · buyurtma <b>#{no}</b>\n👤 {html.escape(name or '-')} · {html.escape(phone or '-')}\n"
                f"<blockquote>{html.escape(message.text[:1000])}</blockquote>", parse_mode="HTML", reply_markup=kb)
            sent += 1
        except Exception:
            pass
    await message.answer("✅ Xabaringiz adminga yuborildi. Javobni shu yerda olasiz." if sent
                         else "⚠️ Hozir adminga yetkazib bo'lmadi, birozdan keyin urinib ko'ring.", reply_markup=support_kb(no))


@dp.callback_query(F.data.startswith("rep:"))
async def admin_reply_start(call: CallbackQuery, state: FSMContext):
    if role_of(call.from_user.id) != "admin":
        await call.answer("Ruxsat yo'q", show_alert=True)
        return
    _, uid, no = call.data.split(":")
    await state.set_state(AdminReply.msg)
    await state.update_data(uid=int(uid), order=no)
    await call.message.answer(f"✍️ #{no} mijoziga javobingizni yozing (bekor qilish: /bekor)")
    await call.answer()


@dp.message(AdminReply.msg, F.text, ~F.text.startswith("/"))
async def admin_reply_send(message: Message, state: FSMContext, bot: Bot):
    data = await state.get_data()
    await state.clear()
    try:
        await bot.send_message(data["uid"], f"👨‍💼 <b>Admin:</b>\n{html.escape(message.text[:1000])}", parse_mode="HTML",
                               reply_markup=support_kb(data["order"]))
        await message.answer("✅ Javob yuborildi.")
    except Exception:
        await message.answer("⚠️ Mijozga yetkazib bo'lmadi.")


@dp.message(Command("bekor"))
async def cancel_state(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("Bekor qilindi.")


@dp.message(Command("tolov"), F.chat.type == "private")
async def pay_again(message: Message, bot: Bot):
    """To'lov ma'lumotini qayta yuboradi (oxirgi to'lanmagan buyurtma uchun)."""
    order = one(AWAITING, message.from_user.id)
    if not order:
        await message.answer("To'lov kutilayotgan buyurtma yo'q.")
        return
    await send_payment_info(bot, order["no"])


def receipt_kb(no):
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Tushdi", callback_data=f"ord:ok:{no}"),
         InlineKeyboardButton(text="❌ Tushmadi", callback_data=f"ord:no:{no}")],
        [InlineKeyboardButton(text="📦 Buyurtmalar", web_app=WebAppInfo(url=WEBAPP_URL + f"?o={no}"))]])


def receipt_caption(no):
    o = order_list("z.no = ?", no)[0]
    head = (f"💰 <b>PUL TUSHGAN</b> ✅ · Buyurtma <b>#{no}</b>\n<blockquote>📩 {html.escape(o['proof'])}</blockquote>\n"
            if o["proof"] else f"🧾 <b>TO'LOV CHEKI</b> · Buyurtma <b>#{no}</b>\n")
    return (head +
            f"💰 Summa: <b>{fmt_sum(o['total'])} so'm</b>\n"
            f"👤 {html.escape(o['name'] or '-')} · {html.escape(o['phone'] or '-')}\n"
            f"🍽 {html.escape(', '.join(o['items'])[:300])}\n\n"
            "Bank ilovangizda pul tushganini tekshiring 👇")


@dp.message(F.photo | F.document, F.chat.type == "private")
async def got_receipt(message: Message, bot: Bot):
    """Mijoz chek (rasm yoki fayl) yuboradi: adminlarga tasdiqlash tugmalari bilan boradi."""
    uid = message.from_user.id
    if role_of(uid) != "client":
        return
    order = one(AWAITING, uid)
    if not order:
        await message.answer("To'lov kutilayotgan buyurtma yo'q. Avval ilovada buyurtma bering 🍕",
                             reply_markup=app_button())
        return
    no = order["no"]
    file_id = message.photo[-1].file_id if message.photo else message.document.file_id
    run("UPDATE zakaz SET receipt = ?, receipt_at = ? WHERE no = ?", file_id, int(time.time()), no)
    caption = receipt_caption(no)
    for admin in admin_ids():
        with suppress(Exception):
            await bot.copy_message(admin, message.chat.id, message.message_id, caption=caption,
                                   parse_mode="HTML", reply_markup=receipt_kb(no))
    await message.answer(f"🧾 Chekingiz olindi (buyurtma #{no}).\n"
                         "⏳ Admin to'lovni tekshirmoqda. Tasdiqlangach buyurtmangiz qabul qilinadi va sizga xabar beramiz.",
                         reply_markup=support_kb(no))


# Ko'rib chiqilmagan buyurtma: karta bo'lsa chek yuborilgan (yoki to'langan), hali tasdiqlanmagan va yopilmagan
PENDING = "SELECT * FROM zakaz WHERE no = ? AND done = 0 AND approved = 0"


async def approve_order(bot, no):
    order = one(PENDING, no)
    if not order:
        raise ValueError("Buyurtma topilmadi yoki allaqachon ko'rib chiqilgan")
    run("UPDATE zakaz SET approved = 1, paid = CASE WHEN pay = 'card' THEN 1 ELSE paid END WHERE no = ?", no)
    ok = "✅ To'lov tasdiqlandi, buyurtmangiz qabul qilindi! " if order["pay"] == "card" else "✅ Buyurtmangiz qabul qilindi! "
    if order["type"] != "Yetkazib berish":
        await notify(bot, order["user_id"], f"{ok}(#{no})\nTayyorlanmoqda, pitsaxonadan olib ketishingiz mumkin.", None)
        return
    # Faqat tasdiqlangandan keyin kuryerlarga boradi
    run("UPDATE zakaz SET sent = 1, taken = 0, courier = NULL, arrived = 0 WHERE no = ?", no)
    await notify(bot, order["user_id"],
                 f"{ok}(#{no})\nKuryer qidirilmoqda, yo'lga chiqqach xabar beramiz.", "🛵 Kuzatuv", no)
    couriers = rows("SELECT id FROM couriers")
    if not couriers:
        await notify_admins(bot, "⚠️ Kuryer qo'shilmagan. /admin → 🛵 Kuryer taklif qilish", None)
        return
    msg = courier_text(order_list("z.no = ?", no)[0]) + "\n\n👇 Birinchi bo'lib «Zakazni olish» ni bosgan kuryer oladi."
    for c in couriers:
        await notify(bot, c["id"], msg, "📦 Buyurtmalar", no)


async def reject_order(bot, no):
    """Buyurtmani rad etadi (done = 2). Pul allaqachon tasdiqlangan bo'lsa True qaytaradi: pulni qo'lda qaytarish kerak."""
    order = one(PENDING, no)
    if not order:
        raise ValueError("Buyurtma topilmadi yoki allaqachon ko'rib chiqilgan")
    run("UPDATE zakaz SET done = 2 WHERE no = ?", no)
    if order["pay"] == "card" and not order["paid"]:
        text = (f"❌ Buyurtma #{no} bo'yicha to'lov tasdiqlanmadi, buyurtma bekor qilindi.\n"
                "Xato bo'lsa, admin bilan bog'laning.")
    else:
        text = f"❌ Kechirasiz, buyurtma #{no} qabul qilinmadi." + (" To'lagan pulingiz qaytariladi." if order["paid"] else "")
    await notify(bot, order["user_id"], text, None)
    return bool(order["paid"])


@dp.callback_query(F.data.startswith("ord:"))
async def order_buttons(call: CallbackQuery, bot: Bot):
    if role_of(call.from_user.id) != "admin":
        await call.answer("Ruxsat yo'q", show_alert=True)
        return
    _, action, no = call.data.split(":")
    try:
        if action == "ok":
            await approve_order(bot, int(no))
            label = "✅ To'lov tasdiqlandi, buyurtma kuryerga yuborildi"
        else:
            label = "❌ Rad etildi" + ("\n💰 Pul tasdiqlangan edi: uni mijozga qo'lda qaytaring"
                                      if await reject_order(bot, int(no)) else "")
    except ValueError as error:
        await call.answer(str(error), show_alert=True)
        return
    suffix = f"\n\n{label} · {call.from_user.full_name}"
    if call.message.text is not None:
        await call.message.edit_text(call.message.text + suffix, reply_markup=None)
    else:
        await call.message.edit_caption(caption=(call.message.caption or "") + suffix, reply_markup=None)
    await call.answer()


def amounts_in(text):
    """Matndagi barcha summalarni topadi: '85 000', '85,000.00', '85000' kabi shakllar."""
    out = set()
    for token in re.findall(r"\d[\d \u00a0.,]*", text):
        s_ = re.sub(r"[ \u00a0]", "", token).rstrip(".,")
        m = re.fullmatch(r"(\d[\d.,]*?)[.,](\d{1,2})", s_)
        if m:
            s_ = m.group(1)  # tiyin qismini tashlaymiz
        digits = re.sub(r"[.,]", "", s_)
        if digits.isdigit():
            out.add(int(digits))
    return out


@dp.message(F.text, ~F.text.startswith("/"), F.chat.type == "private")
async def card_notice(message: Message):
    """Admin CardXabar (yoki bank SMS) xabarini botga yuborsa: summasi bo'yicha kutilayotgan buyurtma topiladi."""
    if role_of(message.from_user.id) != "admin":
        return
    sums = amounts_in(message.text)
    forwarded = bool(getattr(message, "forward_origin", None) or getattr(message, "forward_date", None))
    waiting = [o for o in rows("SELECT no, total FROM zakaz WHERE pay = 'card' AND paid = 0 AND done = 0 "
                               "AND approved = 0 ORDER BY no DESC") if o["total"] in sums]
    if not waiting:
        if forwarded:
            await message.answer("🔎 Bu xabardagi summaga mos kutilayotgan buyurtma topilmadi.")
        return
    warn = "\n⚠️ Bir xil summali buyurtmalar bir nechta, ism va telefonni solishtiring." if len(waiting) > 1 else ""
    for w in waiting[:5]:
        o = order_list("z.no = ?", w["no"])[0]
        chek = "🧾 chek yuborilgan" if o["receipt"] else "chek hali yuborilmagan"
        await message.answer(
            f"💳 <b>To'lov xabari topildi</b>\n💰 <b>{fmt_sum(o['total'])} so'm</b> → buyurtma <b>#{o['no']}</b>\n"
            f"👤 {html.escape(o['name'] or '-')} · {html.escape(o['phone'] or '-')}\n{chek}{warn}\n\n"
            "Pul tushganini tasdiqlaysizmi?", parse_mode="HTML", reply_markup=receipt_kb(o["no"]))


# ---------------- Pul tushganini avtomatik aniqlash (karta SMS xabari) ----------------
CREDIT = re.compile(r"➕|popolnen|пополнен|kirim|tushum|tushdi|поступлен|зачислен|перевод на|o'tkazma|\+\s?\d", re.I)
DEBIT = re.compile(r"➖|pokupk|покупк|spisan|списан|chiqim|xarid|snyatie|снятие|sotib", re.I)


def mask_sms(text):
    """Isbot uchun SMS matni: qoldiq (balans) summasi yashiriladi."""
    t = re.sub(r"(qoldiq|balans|баланс|остаток|balance)\s*[:\-]?\s*[\d \u00a0.,]+", r"\1: *** ", text, flags=re.I)
    return re.sub(r"\s+", " ", t).strip()[:220]


async def send_with_receipt(bot, admin, receipt, text, kb):
    """Chek bo'lsa chek rasmi (yoki fayli) bilan, bo'lmasa oddiy xabar sifatida yuboradi."""
    if receipt:
        for send in (bot.send_photo, bot.send_document):
            try:
                await send(admin, receipt, caption=text, parse_mode="HTML", reply_markup=kb)
                return
            except Exception:
                continue
    with suppress(Exception):
        await bot.send_message(admin, text, parse_mode="HTML", reply_markup=kb)


async def handle_sms(bot, text):
    """Karta SMS xabari keldi: summasi bo'yicha kutilayotgan buyurtma topilsa, adminga isbot + chek + ma'lumot boradi."""
    if DEBIT.search(text) and not CREDIT.search(text):
        return  # chiqim (xarid) xabari
    sums = amounts_in(text)
    waiting = [w for w in rows("SELECT no, total FROM zakaz WHERE pay = 'card' AND paid = 0 AND done = 0 "
                               "AND approved = 0 AND proof IS NULL ORDER BY no DESC") if w["total"] in sums]
    if not waiting:
        logging.info("SMS: mos buyurtma topilmadi")  # begona xabarlar adminga yuborilmaydi
        return
    proof = mask_sms(text)
    if len(waiting) > 1:  # bir xil summa: to'g'ri buyurtmani admin tanlaydi
        lines = "\n".join(f"• #{w['no']}" for w in waiting[:5])
        await notify_admins(bot, f"💰 Pul tushdi: {fmt_sum(waiting[0]['total'])} so'm.\n"
                            f"Bir xil summali buyurtmalar bir nechta, qaysi biriniki ekanini o'zingiz tekshiring:\n{lines}\n\n"
                            f"📩 {proof}", "📦 Buyurtmalar")
        return
    no = waiting[0]["no"]
    if not run("UPDATE zakaz SET proof = ?, proof_at = ? WHERE no = ? AND proof IS NULL", proof, int(time.time()), no).rowcount:
        return
    o = order_list("z.no = ?", no)[0]
    where = f"🏠 {html.escape(o['address'][:80])}\n" if o["address"] else ""
    note = "🧾 Mijoz cheki yuqorida" if o["receipt"] else "🧾 Chek hali yuborilmagan"
    caption = (f"💰 <b>PUL TUSHDI</b> · Buyurtma <b>#{no}</b>\n"
               f"<blockquote>📩 {html.escape(proof)}</blockquote>\n"
               f"💵 <b>{fmt_sum(o['total'])} so'm</b>\n"
               f"👤 {html.escape(o['name'] or '-')} · {html.escape(o['phone'] or '-')}\n"
               f"🍽 {html.escape(', '.join(o['items'])[:150])}\n{where}{note}")
    auto = AUTO_APPROVE
    if auto:
        try:
            await approve_order(bot, no)
            caption += "\n\n✅ Avtomatik tasdiqlandi, buyurtma kuryerga yuborildi"
        except ValueError:
            auto = False
    else:
        await notify(bot, o["user_id"], "💰 To'lovingiz tushdi! Admin tasdiqlashi bilan buyurtmangiz yo'lga chiqadi.", None)
    for admin in admin_ids():
        await send_with_receipt(bot, admin, o["receipt"], caption, None if auto else receipt_kb(no))


if hasattr(dp, "business_message"):  # aiogram 3.7+ (Telegram Business: botga ulangan akkaunt xabarlari)
    @dp.business_message(F.text)
    async def business_notice(message: Message, bot: Bot):
        """Mario bot Telegram Business orqali akkauntga ulangan bo'lsa: CardXabarBot xabarlari shu yerga keladi."""
        user = message.from_user
        if user and user.is_bot and (user.username or "").lower() == "cardxabarbot":
            await handle_sms(bot, message.text)


async def start_cardxabar_watch(bot):
    """CardXabarBot xabarlarini o'qib, handle_sms ga uzatadi.
    Karta CardXabar'ga ulangan ALOHIDA Telegram akkaunt sessiyasi orqali ishlaydi (avval cardxabar_login.py)."""
    if not (TG_API_ID and TG_API_HASH):
        return None
    try:
        from telethon import TelegramClient, events
    except ImportError:
        print("⚠️ CardXabar kuzatuvi uchun o'rnating:  pip install telethon")
        return None
    client = TelegramClient(os.path.join(DATA_DIR, "cardxabar"), TG_API_ID, TG_API_HASH)
    await client.connect()
    if not await client.is_user_authorized():
        print("⚠️ CardXabar sessiyasi yo'q. Avval bir marta ishga tushiring:  python cardxabar_login.py")
        await client.disconnect()
        return None

    @client.on(events.NewMessage(incoming=True, from_users="CardXabarBot"))
    async def on_notice(event):
        text = event.raw_text or ""
        if text:
            try:
                await handle_sms(bot, text)
            except Exception:
                logging.exception("CardXabar xabarini qayta ishlashda xato")

    print("📩 CardXabarBot kuzatuvi: yoqilgan")
    return client


async def payment_tick(bot):
    """1) Chek yuborilgan, lekin admin 5 daqiqada tasdiqlamagan: mijozga avto-javob + adminga eslatma.
    2) Muddati o'tgan va chek yuborilmagan buyurtmalar bekor qilinadi."""
    now = int(time.time())
    for o in rows("SELECT no, user_id FROM zakaz WHERE pay = 'card' AND done = 0 AND approved = 0 AND receipt IS NOT NULL "
                  "AND late_notice = 0 AND receipt_at < ?", now - LATE_AFTER):
        run("UPDATE zakaz SET late_notice = 1 WHERE no = ?", o["no"])
        with suppress(Exception):
            await bot.send_message(
                o["user_id"], f"⏳ <b>Xavotir olmang!</b> (buyurtma #{o['no']})\n"
                "Hozir admin uchun buyurtmalar ko'p, to'lovingizni tez orada tekshirib tasdiqlaydi. "
                "Tasdiqlangach sizga darhol xabar beramiz 🙏\n\nShoshilinch bo'lsa, admin bilan bog'lanishingiz mumkin 👇",
                parse_mode="HTML", reply_markup=support_kb(o["no"]))
        await notify_admins(bot, f"⏰ Buyurtma #{o['no']}: mijoz chek yuborganiga 5 daqiqadan oshdi, to'lovni tekshiring.",
                            "📦 Buyurtmalar", o["no"])
    for o in rows("SELECT no, user_id FROM zakaz WHERE pay = 'card' AND done = 0 AND approved = 0 AND receipt IS NULL "
                  "AND created < ?", now - PAY_TTL):
        run("UPDATE zakaz SET done = 2 WHERE no = ?", o["no"])
        await notify(bot, o["user_id"], f"⌛ Buyurtma #{o['no']} uchun to'lov muddati tugadi, buyurtma bekor qilindi.\n"
                     "Xohlasangiz, ilovada qaytadan buyurtma bering.")


async def payment_watch(bot):
    while True:
        try:
            await payment_tick(bot)
        except Exception:
            logging.exception("To'lov nazoratida xato")
        await asyncio.sleep(30)


async def sms_hook(request):
    """Telefondagi SMS yo'naltirgich ilovasi shu manzilga POST yuboradi: /sms?key=SMS_SECRET (JSON yoki forma)."""
    if not SMS_SECRET:
        raise web.HTTPNotFound()
    key = request.headers.get("X-Secret") or request.query.get("key", "")
    if not hmac.compare_digest(key, SMS_SECRET):
        raise web.HTTPForbidden()
    try:
        body = await request.json()
    except Exception:
        body = dict(await request.post())
    if not isinstance(body, dict):
        body = {}
    text = str(next((body[k] for k in ("text", "message", "body", "sms", "content") if body.get(k)), ""))[:1000]
    if not text:
        return web.json_response({"ok": False, "error": "matn yo'q"}, status=400)
    await handle_sms(request.app["bot"], text)
    return web.json_response({"ok": True})


# ---------------- Mini App API ----------------
def check_init_data(init_data: str):
    """Telegram imzosini tekshiradi. To'g'ri bo'lsa foydalanuvchi ID qaytadi."""
    try:
        data = dict(parse_qsl(init_data, strict_parsing=True))
        received = data.pop("hash")
        text = "\n".join(f"{k}={data[k]}" for k in sorted(data))
        secret = hmac.new(b"WebAppData", TOKEN.encode(), hashlib.sha256).digest()
        expected = hmac.new(secret, text.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected, received) or time.time() - int(data["auth_date"]) > 86400:
            return None
        return int(json.loads(data["user"])["id"])
    except (ValueError, KeyError, TypeError):
        return None


def api(*roles):
    def wrap(handler):
        async def inner(request):
            user_id = check_init_data(request.headers.get("X-Init", ""))
            if not user_id:
                return web.json_response({"error": "Ilovani Telegramdan qayta oching"}, status=401)
            if roles and role_of(user_id) not in roles:
                return web.json_response({"error": "Ruxsat yo'q"}, status=403)
            try:
                body = await request.json() if request.method == "POST" else {}
                result = await handler(request, user_id, body)
            except (ValueError, KeyError, TypeError, IndexError, AttributeError) as error:
                logging.warning("API xatosi: %r", error)
                return web.json_response({"error": str(error) or "Xato ma'lumot"}, status=400)
            return web.json_response(result)
        return inner
    return wrap


async def notify(bot, chat_id, text, button="🍕 Ilovani ochish", order=None):
    """Xabar yuboradi (button=None bo'lsa tugmasiz). Yetib bormasa sababini qaytaradi."""
    try:
        await bot.send_message(chat_id, text, reply_markup=app_button(button, order) if button else None)
        return None
    except Exception as error:
        logging.warning("Xabar bormadi (ID %s): %s", chat_id, error)
        return str(error)


def menu_list():
    return [{"id": r["id"], "cat": r["cat"], "name": r["name"], "v": json.loads(r["v"])}
            for r in db.execute("SELECT * FROM menu WHERE hidden = 0 ORDER BY id")]


def order_list(where, *args):
    result = rows("SELECT z.*, u.name, u.phone, c.name AS cname, COALESCE(c.phone, cu.phone) AS cphone, c.vehicle AS cvehicle "
                  "FROM zakaz z LEFT JOIN users u ON u.id = z.user_id "
                  "LEFT JOIN couriers c ON c.id = z.courier LEFT JOIN users cu ON cu.id = z.courier "
                  f"WHERE {where} ORDER BY z.no DESC LIMIT 50", *args)
    now = int(time.time())
    for order in result:
        order["items"] = json.loads(order["items"])
        order["ago"] = now - order["done_at"] if order.get("done_at") else None
        order["taken_ago"] = now - order["taken_at"] if order.get("taken_at") and order.get("taken") else None
    return result


def map_link(lat, lon):
    """Buyurtma nuqtasi uchun Google Maps havolasi (aniq koordinata)."""
    return f"\n🗺 https://www.google.com/maps/search/?api=1&query={lat:.6f},{lon:.6f}" if lat is not None and lon is not None else ""


def courier_text(order):
    """Kuryerga boradigan xabar (taxi uslubida): mijoz ismi va raqami, ostida taomlar. Har doim bitta buyurtma."""
    foods = "\n".join("• " + re.sub(r" x (\d+)$", r" × \1", line) for line in order["items"])
    address = f"\n🏠 {order['address']}" if order.get("address") else ""
    link = map_link(order.get("lat"), order.get("lon"))
    money = (f"💰 Jami: {order['total']} so'm" + (f" (dostavka {order['fee']})" if order.get("fee") else "")
             + ("\n💳 To'langan, pul olinmaydi" if order.get("paid") else f"\n💵 Naqd olinadi: {order['total']} so'm"))
    return (f"🆕 YANGI BUYURTMA #{order['no']}\n\n👤 {order.get('name') or '-'}\n📞 {order.get('phone') or '-'}\n\n"
            f"🍽 Taomlar:\n{foods}\n\n{money}{address}{link}")


@api()
async def me(request, user_id, body):
    user = one("SELECT name, phone FROM users WHERE id = ?", user_id)
    result = {"role": role_of(user_id), "user": dict(user) if user else None, "menu": menu_list(),
              "card": bool(CARD_NUMBER)}
    if result["role"] == "courier":
        c = one("SELECT name, vehicle FROM couriers WHERE id = ?", user_id)
        phone = courier_phone(user_id)
        result["courier"] = {"name": c["name"], "phone": "" if phone == "-" else phone, "vehicle": c["vehicle"]}
    return result


@api()
async def new_order(request, user_id, body):
    user = one("SELECT name, phone FROM users WHERE id = ?", user_id)
    if not user:
        raise ValueError("Avval botda /royxat orqali ro'yxatdan o'ting")
    lines, items_total = [], 0
    for item_id, variant, count in body["items"][:60]:
        item = one("SELECT * FROM menu WHERE id = ? AND hidden = 0", int(item_id))
        if not item or int(variant) < 0 or not 1 <= int(count) <= 50:
            raise ValueError("Menyu o'zgargan, ilovani qayta oching")
        label, price = json.loads(item["v"])[int(variant)]
        lines.append(f"{item['name']}{f' ({label})' if label else ''} x {int(count)}")
        items_total += price * int(count)
    if not lines:
        raise ValueError("Savat bo'sh")
    kind = "Olib ketish" if body.get("type") == "Olib ketish" else "Yetkazib berish"
    geo = body.get("geo")
    lat, lon = (float(geo["lat"]), float(geo["lon"])) if geo else (None, None)
    address = str(body.get("address") or "").strip()[:200]
    km, fee = 0, 0
    if kind == "Yetkazib berish":
        if lat is None:
            raise ValueError("Xaritadan yetkazish nuqtasini belgilang")
        km, fee = delivery_cost(lat, lon)  # narx doim serverda hisoblanadi
    pay = "cash" if body.get("pay") == "cash" else "card"  # mijoz tanlaydi: naqd yoki karta
    if pay == "card" and not CARD_NUMBER:
        raise ValueError("Karta ma'lumoti sozlanmagan (.env: CARD_NUMBER)")
    comment = str(body.get("comment") or "")[:300]
    no = run("INSERT INTO zakaz (user_id, items, total, type, comment, lat, lon, created, address, fee, pay) "
             "VALUES (?,?,?,?,?,?,?,?,?,?,?)", user_id, json.dumps(lines), items_total + fee, kind, comment,
             lat, lon, int(time.time()), address, fee, pay).lastrowid
    bot = request.app["bot"]
    if pay == "card":
        await notify(bot, user_id, f"💳 Buyurtma #{no} yaratildi. To'lovni ilovaning o'zida bajaring: karta, summa va chek yuklash shu yerda.",
                     "💳 To'lash", no)
    else:
        await notify(bot, user_id, f"💵 Buyurtma #{no} qabul qilindi (naqd to'lov). Admin tasdiqlashini kuting.",
                     "🛵 Kuzatuv", no)
        await notify_admins(bot, f"🆕 Yangi buyurtma #{no} (💵 naqd)\n💰 {fmt_sum(items_total + fee)} so'm\n"
                            f"👤 {user['name']} · {user['phone']}", "📦 Buyurtmalar", no)
    return {"no": no, "fee": fee}


def pay_state(o):
    if o["done"] == 2:
        return "no"
    if o["approved"]:
        return "ok"
    return "check" if o["receipt"] else "pay"


@api()
async def pay_info(request, user_id, body):
    """Mijozning so'nggi karta buyurtmalari holati: to'lov kutilmoqda / chek tekshirilmoqda / tasdiqlandi / rad etildi."""
    now = int(time.time())
    out = []
    for o in rows("SELECT * FROM zakaz WHERE user_id = ? AND pay = 'card' AND created > ? ORDER BY no DESC LIMIT 5",
                  user_id, now - 86400):
        state = pay_state(o)
        out.append({"no": o["no"], "state": state, "total": o["total"], "fee": o["fee"] or 0,
                    "items_total": o["total"] - (o["fee"] or 0), "type": o["type"],
                    "deadline": (o["created"] or now) + PAY_TTL, "receipt": bool(o["receipt"])})
    return {"now": now, "card": fmt_card(CARD_NUMBER), "holder": CARD_HOLDER, "orders": out}


@api()
async def send_receipt(request, user_id, body):
    """Ilova ichidan chek (skrinshot) yuklash: adminlarga tasdiqlash tugmalari bilan boradi."""
    no = int(body["no"])
    o = one("SELECT receipt FROM zakaz WHERE no = ? AND user_id = ? AND pay = 'card' AND done = 0 AND approved = 0", no, user_id)
    if not o:
        raise ValueError("Buyurtma topilmadi yoki allaqachon ko'rib chiqilgan")
    raw = str(body.get("image") or "")
    if "," in raw[:80]:
        raw = raw.split(",", 1)[1]
    try:
        blob = base64.b64decode(raw, validate=True)
    except Exception:
        raise ValueError("Rasm noto'g'ri")
    if not (blob.startswith(b"\xff\xd8") or blob.startswith(b"\x89PNG")) or len(blob) > 6 * 1024 * 1024:
        raise ValueError("Faqat rasm (JPG/PNG), 6 MB gacha")
    bot, file_id = request.app["bot"], None
    caption = receipt_caption(no)
    for admin in admin_ids():
        try:
            if file_id is None:
                msg = await bot.send_photo(admin, BufferedInputFile(blob, "chek.jpg"), caption=caption,
                                           parse_mode="HTML", reply_markup=receipt_kb(no))
                file_id = msg.photo[-1].file_id
            else:
                await bot.send_photo(admin, file_id, caption=caption, parse_mode="HTML", reply_markup=receipt_kb(no))
        except Exception:
            logging.exception("Chekni adminga yuborib bo'lmadi (%s)", admin)
    if not file_id:
        raise ValueError("Hozir adminga yetkazib bo'lmadi, birozdan keyin urinib ko'ring")
    run("UPDATE zakaz SET receipt = ?, receipt_at = ?, late_notice = 0 WHERE no = ?", file_id, int(time.time()), no)
    return {"state": "check"}


@api()
async def cancel_pay(request, user_id, body):
    no = int(body["no"])
    o = one("SELECT receipt FROM zakaz WHERE no = ? AND user_id = ? AND done = 0 AND approved = 0", no, user_id)
    if not o:
        raise ValueError("Buyurtma topilmadi yoki allaqachon ko'rib chiqilgan")
    if o["receipt"]:
        raise ValueError("Chek yuborilgan, admin ko'rib chiqmoqda. Bekor qilish uchun admin bilan bog'laning.")
    run("UPDATE zakaz SET done = 2 WHERE no = ?", no)
    return {}


@api()
async def my_orders(request, user_id, body):
    """Mijozning o'z buyurtmalari tarixi (profil → Buyurtmalar tarixi)."""
    result = rows("SELECT no, items, total, type, done, taken, approved, paid, pay, created FROM zakaz "
                  "WHERE user_id = ? AND (COALESCE(pay, 'cash') = 'cash' OR paid = 1 OR receipt IS NOT NULL) "
                  "ORDER BY no DESC LIMIT 30", user_id)
    for order in result:
        order["items"] = json.loads(order["items"])
    return result


@api("courier")
async def profile(request, user_id, body):
    """Kuryer o'zi kiritadi: ism, telefon, transport (mashina yoki skuter)."""
    name = str(body.get("name") or "").strip()[:50]
    phone = re.sub(r"[^\d+]", "", str(body.get("phone") or ""))[:16]
    vehicle = body.get("vehicle")
    if len(name) < 2:
        raise ValueError("Ismingizni kiriting")
    if len(re.sub(r"\D", "", phone)) < 9:
        raise ValueError("Telefon raqamini to'liq kiriting (+998...)")
    if vehicle not in VEHICLES:
        raise ValueError("Transportni tanlang: mashina yoki skuter")
    run("UPDATE couriers SET name = ?, phone = ?, vehicle = ? WHERE id = ?", name, phone, vehicle, user_id)
    return {"name": name, "phone": phone, "vehicle": vehicle}


@api()
async def track(request, user_id, body):
    """Mijoz faqat O'Z buyurtmasining kuryerini ko'radi (kuryer olgandan keyin)."""
    now = int(time.time())
    result = []
    for o in order_list("z.user_id = ? AND z.done = 0 AND (COALESCE(z.pay, 'cash') = 'cash' OR z.paid = 1)", user_id):
        courier = None
        if o["taken"] and o["courier"]:
            c = one("SELECT name, vehicle, lat, lon, seen FROM couriers WHERE id = ?", o["courier"])
            if c:
                courier = {"name": c["name"], "phone": courier_phone(o["courier"]), "vehicle": c["vehicle"] or "scooter",
                           "lat": c["lat"], "lon": c["lon"], "age": now - c["seen"] if c["seen"] else None}
        result.append({"no": o["no"], "items": o["items"], "total": o["total"], "type": o["type"],
                       "sent": o["sent"], "taken": o["taken"], "lat": o["lat"], "lon": o["lon"],
                       "address": o["address"], "arrived": o["arrived"] or 0, "courier": courier})
    return {"orders": result}


@api("admin", "courier")
async def orders(request, user_id, body):
    if role_of(user_id) == "admin":
        return order_list("(COALESCE(z.pay, 'cash') = 'cash' OR z.paid = 1 OR z.receipt IS NOT NULL)")
    run("UPDATE couriers SET ping = ? WHERE id = ?", int(time.time()), user_id)
    return order_list("z.done = 0 AND z.type = 'Yetkazib berish' AND z.sent = 1 AND z.approved = 1 "
                      "AND (z.courier IS NULL OR z.courier = ?)", user_id)


@api()
async def share_contact(request, user_id, body):
    """Mini-appda telefon tugmasi bosilganda: kontakt kartasi botda foydalanuvchi chatiga yuboriladi (bosib qo'ng'iroq qilinadi)."""
    digits = re.sub(r"\D", "", str(body.get("phone") or ""))
    if len(digits) < 9:
        raise ValueError("Telefon raqami noto'g'ri")
    tail = digits[-9:]
    people = [(u["name"], u["phone"]) for u in rows("SELECT name, phone FROM users")]
    people += [(c["name"], courier_phone(c["id"])) for c in rows("SELECT id, name FROM couriers")]
    match = next(((n, p) for n, p in people if p and re.sub(r"\D", "", p).endswith(tail)), None)
    if not match:
        raise ValueError("Bu raqam topilmadi")
    if role_of(user_id) == "client":  # mijoz faqat o'z buyurtmasini olgan kuryerga qo'ng'iroq qila oladi
        mine = rows("SELECT courier FROM zakaz WHERE user_id = ? AND done = 0 AND taken = 1", user_id)
        if not any(re.sub(r"\D", "", courier_phone(m["courier"])).endswith(tail) for m in mine):
            raise ValueError("Bu raqamga qo'ng'iroq qilish mumkin emas")
    name = (match[0] or "Kontakt")[:60]
    await request.app["bot"].send_contact(user_id, phone_number="+" + re.sub(r"\D", "", match[1]), first_name=name)
    return {"name": name}


@api("admin")
async def approve(request, user_id, body):
    await approve_order(request.app["bot"], int(body["no"]))
    return {}


@api("admin")
async def reject(request, user_id, body):
    await reject_order(request.app["bot"], int(body["no"]))
    return {}


@api("courier")
async def take(request, user_id, body):
    no = int(body["no"])
    me_row = one("SELECT name, vehicle FROM couriers WHERE id = ?", user_id)
    phone = courier_phone(user_id)
    if not me_row or not me_row["vehicle"] or phone == "-":
        raise ValueError("Avval 👤 Profil bo'limida ism, telefon va transportni (mashina yoki skuter) kiriting")
    before = one("SELECT courier, user_id FROM zakaz WHERE no = ? AND done = 0", no)
    if not before or not run("UPDATE zakaz SET courier = ?, taken = 1, taken_at = ?, arrived = 0 WHERE no = ? AND done = 0 AND taken = 0 "
                             "AND sent = 1 AND approved = 1 AND (courier IS NULL OR courier = ?)",
                             user_id, int(time.time()), no, user_id).rowcount:
        raise ValueError("Bu buyurtmani boshqa kuryer olgan")
    name = me_row["name"] or str(user_id)
    vehicle = VEHICLES.get(me_row["vehicle"], "")
    bot = request.app["bot"]
    await notify_admins(bot, f"🛵 BUYURTMA #{no} OLINDI\n👤 Kuryer: {name}\n📞 {phone}\n{vehicle}\n"
                 "Kuryer yo'lga chiqdi.", "📦 Buyurtmalar", no)
    await notify(bot, before["user_id"], f"🛵 Dostavka yo'lga chiqdi! (#{no})\n👤 {name}\n📞 {phone}\n{vehicle}\n\n"
                 "Kuryer qayerda ketayotganini xaritada kuzating 👇", "🗺 Kuryerni kuzatish", no)
    if before["courier"] is None:  # hammaga yuborilgan edi, qolganlarga "olindi" deb aytamiz
        for other in rows("SELECT id FROM couriers WHERE id != ?", user_id):
            await notify(bot, other["id"], f"ℹ️ Buyurtma #{no} ni {name} oldi. Sizga kerak emas.", None)
    return {}


async def notify_arrived(bot, no, courier_id):
    """Mijozga «kuryer yetib keldi» xabarini bir marta yuboradi. Yuborilgan bo'lsa True."""
    o = one("SELECT user_id FROM zakaz WHERE no = ? AND courier = ? AND taken = 1 AND done = 0 AND arrived = 0",
            no, courier_id)
    if not o:
        return False
    run("UPDATE zakaz SET arrived = 1 WHERE no = ?", no)
    c = one("SELECT name, vehicle FROM couriers WHERE id = ?", courier_id)
    await notify(bot, o["user_id"],
                 f"🛵 Kuryer yetib keldi! (#{no})\n👤 {c['name']}\n📞 {courier_phone(courier_id)}\n"
                 f"{VEHICLES.get(c['vehicle'], '')}\n\nIltimos, chiqib buyurtmangizni qabul qiling 🙏",
                 "📍 Kuryerni ko'rish", no)
    return True


@api("courier")
async def pos(request, user_id, body):
    now = int(time.time())
    lat, lon = float(body["lat"]), float(body["lon"])
    run("UPDATE couriers SET lat = ?, lon = ?, live = 1, seen = ?, ping = ? WHERE id = ?", lat, lon, now, now, user_id)
    for o in rows("SELECT no, lat, lon FROM zakaz WHERE courier = ? AND taken = 1 AND done = 0 "
                  "AND arrived = 0 AND lat IS NOT NULL", user_id):
        if meters(lat, lon, o["lat"], o["lon"]) <= NEAR_M:
            await notify_arrived(request.app["bot"], o["no"], user_id)
    return {}


@api("courier")
async def arrive(request, user_id, body):
    """Kuryer qo'lda «Yetib keldim» bosadi (GPS aniq bo'lmasa)."""
    if not await notify_arrived(request.app["bot"], int(body["no"]), user_id):
        raise ValueError("Mijozga allaqachon xabar berilgan yoki buyurtma sizda emas")
    return {}


@api("admin")
async def assign(request, user_id, body):
    found = order_list("z.no = ? AND z.done = 0 AND z.type = 'Yetkazib berish'", int(body["no"]))
    if not found:
        raise ValueError("Bu buyurtmani yuborib bo'lmaydi")
    order = found[0]
    bot = request.app["bot"]
    if body["courier"] == "all":
        targets = rows("SELECT id, name FROM couriers")
        if not targets:
            raise ValueError("Kuryer qo'shilmagan")
        if order["sent"] and order["courier"] is None and not order["taken"]:
            raise ValueError("Allaqachon hammaga yuborilgan")
        new_courier = None
        text = courier_text(order) + "\n\n👇 Birinchi bo'lib «Zakazni olish» ni bosgan kuryer oladi."
    else:
        courier = one("SELECT * FROM couriers WHERE id = ?", int(body["courier"]))
        if not courier:
            raise ValueError("Kuryer topilmadi")
        if order["courier"] == courier["id"]:
            raise ValueError("Buyurtma allaqachon shu kuryerda")
        targets = [{"id": courier["id"], "name": courier["name"]}]
        new_courier = courier["id"]
        text = courier_text(order) + "\n\n👇 Buyurtma aynan sizga biriktirildi."
    run("UPDATE zakaz SET sent = 1, approved = 1, taken = 0, taken_at = NULL, arrived = 0, courier = ? WHERE no = ?",
        new_courier, order["no"])
    if order["courier"] and order["courier"] not in [t["id"] for t in targets]:
        await notify(bot, order["courier"], f"❌ Buyurtma #{order['no']} sizdan olindi, boshqa kuryerga berildi.", None)
    failed = []
    for target in targets:
        if await notify(bot, target["id"], text, "📦 Buyurtmalar", order["no"]):
            failed.append(target["name"])
    if failed:
        return {"warning": "Yuborildi, lekin xabar bormadi: " + ", ".join(failed) + ". Ular botga /start bossin."}
    return {}


@api("admin", "courier")
async def done(request, user_id, body):
    order = one("SELECT * FROM zakaz WHERE no = ? AND done = 0", int(body["no"]))
    if not order:
        raise ValueError("Buyurtma topilmadi")
    if role_of(user_id) == "admin" and order["type"] != "Olib ketish":
        raise ValueError("Yetkazib berishni faqat kuryer yakunlaydi. Buyurtmani boshqa kuryerga o'tkazishingiz mumkin.")
    if not order["approved"]:
        raise ValueError("Avval buyurtmani tasdiqlang")
    if role_of(user_id) == "courier":
        if order["courier"] != user_id or not order["taken"]:
            raise ValueError("Avval buyurtmani oling")
        if order["lat"] is not None:
            c = one("SELECT lat, lon, seen FROM couriers WHERE id = ?", user_id)
            if not c or c["lat"] is None or time.time() - (c["seen"] or 0) > 180:
                raise ValueError("Lokatsiyangiz aniqlanmadi. Ilovada lokatsiyaga ruxsat bering.")
            if meters(c["lat"], c["lon"], order["lat"], order["lon"]) > ARRIVE_M:
                raise ValueError("Siz hali manzilga yetib bormadingiz")
    run("UPDATE zakaz SET done = 1, live = 0, done_at = ? WHERE no = ?", int(time.time()), order["no"])
    if role_of(user_id) == "courier":
        who = one("SELECT name FROM couriers WHERE id = ?", user_id)
        client = one("SELECT name, phone FROM users WHERE id = ?", order["user_id"])
        await notify_admins(request.app["bot"],
                     f"✅ Buyurtma #{order['no']} yetkazildi\n👤 {client['name'] if client else '-'}\n"
                     f"📞 {client['phone'] if client else '-'}\n🛵 {who['name'] if who else user_id}", None)
    stars = [InlineKeyboardButton(text=f"{n}⭐", callback_data=f"rate:{order['no']}:{n}") for n in range(1, 6)]
    with suppress(Exception):
        await request.app["bot"].send_message(
            order["user_id"], f"Buyurtma #{order['no']} topshirildi. Xizmatimizni baholang:",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[stars]))
    return {}


@api("courier")
async def history(request, user_id, body):
    result = rows("SELECT z.*, u.name, u.phone FROM zakaz z LEFT JOIN users u ON u.id = z.user_id "
                  "WHERE z.courier = ? AND z.done = 1 ORDER BY COALESCE(z.done_at, 0) DESC, z.no DESC LIMIT 200",
                  user_id)
    for order in result:
        order["items"] = json.loads(order["items"])
    group = ("SELECT strftime('{f}', done_at, 'unixepoch', 'localtime') AS d, COUNT(*) AS n, "
             "COALESCE(SUM(total), 0) AS s FROM zakaz WHERE courier = ? AND done = 1 AND done_at IS NOT NULL "
             "GROUP BY d ORDER BY d DESC LIMIT {n}")
    days = rows(group.format(f="%Y-%m-%d", n=62), user_id)
    months = rows(group.format(f="%Y-%m", n=12), user_id)
    zero = {"n": 0, "s": 0}
    today = next((d for d in days if d["d"] == time.strftime("%Y-%m-%d")), zero)
    month = next((m for m in months if m["d"] == time.strftime("%Y-%m")), zero)
    return {"orders": result, "days": days, "months": months, "today": today, "month": month}


@api("admin")
async def report(request, user_id, body):
    """Admin hisoboti: kunlik (00:00 da yangilanadi), oylik va umumiy tushum. Faqat yakunlangan buyurtmalar."""
    ts = "COALESCE(done_at, created)"
    day = request.query.get("day")
    if day:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
            raise ValueError("Sana noto'g'ri")
        result = rows(f"SELECT z.no, z.items, z.total, z.type, {ts} AS t, u.name, u.phone, c.name AS cname "
                      "FROM zakaz z LEFT JOIN users u ON u.id = z.user_id LEFT JOIN couriers c ON c.id = z.courier "
                      f"WHERE z.done = 1 AND strftime('%Y-%m-%d', {ts}, 'unixepoch', 'localtime') = ? ORDER BY t DESC", day)
        for order in result:
            order["items"] = json.loads(order["items"])
        return {"orders": result}

    def group(fmt):
        return {r["d"]: r for r in rows(f"SELECT strftime('{fmt}', {ts}, 'unixepoch', 'localtime') AS d, COUNT(*) AS n, "
                                        f"COALESCE(SUM(total), 0) AS s FROM zakaz WHERE done = 1 GROUP BY d")}
    days, months = group("%Y-%m-%d"), group("%Y-%m")
    today = date.today()
    first = date.fromisoformat(min(days)) if days else today
    span = min(90, max(7, (today - first).days + 1))  # oxirgi kunlar (kamida 7, ko'pi bilan 90)
    day_list = []
    for i in range(span):
        d = (today - timedelta(days=i)).isoformat()
        r = days.get(d) or {"n": 0, "s": 0}
        day_list.append({"d": d, "n": r["n"], "s": r["s"]})
    this_month = today.strftime("%Y-%m")
    months.setdefault(this_month, {"d": this_month, "n": 0, "s": 0})
    month_list = sorted(months.values(), key=lambda r: r["d"], reverse=True)[:24]
    total = one("SELECT COUNT(*) AS n, COALESCE(SUM(total), 0) AS s FROM zakaz WHERE done = 1")
    return {"today": day_list[0], "yesterday": day_list[1], "month": months[this_month],
            "all": {"n": total["n"], "s": total["s"]}, "days": day_list, "months": month_list,
            "open": one("SELECT COUNT(*) AS n FROM zakaz WHERE done = 0 AND (COALESCE(pay, 'cash') = 'cash' OR paid = 1 OR receipt IS NOT NULL)")["n"]}


@api("admin")
async def save_item(request, user_id, body):
    name, cat = str(body["name"]).strip()[:60], str(body["cat"]).strip()[:30]
    variants = [[str(label).strip()[:20], int(price)] for label, price in body["v"]]
    if not name or not cat or not variants or any(price <= 0 for _, price in variants):
        raise ValueError("Nom, bo'lim va narxni to'ldiring")
    img = body.get("img")
    if img:
        if not base64.b64decode(img, validate=True).startswith(b"\xff\xd8"):
            raise ValueError("Rasm noto'g'ri")
    if body.get("id"):
        run("UPDATE menu SET cat = ?, name = ?, v = ?, img = COALESCE(?, img) WHERE id = ?",
            cat, name, json.dumps(variants), img, int(body["id"]))
    else:
        run("INSERT INTO menu (cat, name, v, img) VALUES (?, ?, ?, ?)", cat, name, json.dumps(variants), img)
    return menu_list()


@api("admin")
async def delete_item(request, user_id, body):
    run("UPDATE menu SET hidden = 1 WHERE id = ?", int(body["id"]))
    return menu_list()


@api("admin")
async def staff(request, user_id, body):
    if body.get("add"):
        new_id, name = int(body["add"]), str(body.get("name") or "Kuryer")[:50]
        phone = str(body.get("phone") or "").strip()[:20] or None
        if new_id in admin_ids():
            raise ValueError("Bu admin ID si. Kuryer boshqa akkaunt bo'lishi kerak.")
        run("INSERT INTO couriers (id, name, phone) VALUES (?, ?, ?) ON CONFLICT(id) DO UPDATE SET "
            "name = excluded.name, phone = COALESCE(excluded.phone, couriers.phone)", new_id, name, phone)
    if body.get("remove"):
        run("UPDATE zakaz SET courier = NULL, taken = 0 WHERE courier = ? AND done = 0", int(body["remove"]))
        run("DELETE FROM couriers WHERE id = ?", int(body["remove"]))
    average = one("SELECT AVG(stars) AS a, COUNT(stars) AS c FROM zakaz")
    now = int(time.time())
    clock = time.localtime(now)
    day_start = now - (clock.tm_hour * 3600 + clock.tm_min * 60 + clock.tm_sec)
    couriers = rows("SELECT * FROM couriers")
    for c in couriers:
        c["phone"] = courier_phone(c["id"])
        c["online"] = now - max(c.get("ping") or 0, c.get("seen") or 0) <= 90
        c["busy"] = [r["no"] for r in db.execute("SELECT no FROM zakaz WHERE courier = ? AND done = 0 AND taken = 1", (c["id"],))]
        c["done_today"] = one("SELECT COUNT(*) AS n FROM zakaz WHERE courier = ? AND done = 1 AND done_at >= ?",
                              c["id"], day_start)["n"]
    return {
        "couriers": couriers,
        "customers": rows("SELECT u.name, u.phone, COUNT(z.no) AS count, COALESCE(SUM(z.total), 0) AS sum "
                          "FROM users u LEFT JOIN zakaz z ON z.user_id = u.id GROUP BY u.id"),
        "rating": [average["a"], average["c"]],
    }


async def page(request):
    with open(os.path.join(HERE, "index.html"), "rb") as file:
        content = file.read()
    return web.Response(body=content, content_type="text/html", charset="utf-8",
                        headers={"Cache-Control": "no-store"})


CALL_PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Qo'ng'iroq</title>
<style>body{margin:0;min-height:100vh;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:18px;
font-family:Arial,sans-serif;background:#FFFBF5;color:#111318}b{font-size:26px}
a{display:block;padding:18px 34px;border-radius:16px;background:#18B981;color:#fff;font-size:20px;font-weight:700;text-decoration:none}
small{color:#6B7280}</style></head><body>
<div style="font-size:56px">📞</div><b>{num}</b>
<a href="tel:{num}">Qo'ng'iroq qilish</a><small>Qo'ng'iroq oynasi chiqmasa, yashil tugmani bosing</small>
<script>location.href = "tel:{num}";</script></body></html>"""


async def call_page(request):
    """Mini App ichidan qo'ng'iroq: Telegram tel: ni bloklaydi, shu sahifa brauzerda ochilib qo'ng'iroq qiladi."""
    num = re.sub(r"[^\d+]", "", request.query.get("n", ""))[:16]
    if len(re.sub(r"\D", "", num)) < 5:
        raise web.HTTPBadRequest(text="Raqam noto'g'ri")
    return web.Response(text=CALL_PAGE.replace("{num}", num), content_type="text/html",
                        headers={"Cache-Control": "no-store"})


async def image(request):
    item = one("SELECT img FROM menu WHERE id = ?", int(request.match_info["id"]))
    if not item or not item["img"]:
        raise web.HTTPNotFound()
    return web.Response(body=base64.b64decode(item["img"]), content_type="image/jpeg")


def make_app(bot):
    app = web.Application(client_max_size=10 * 1024 * 1024)
    app["bot"] = bot
    app.router.add_get("/", page)
    app.router.add_get("/healthz", lambda request: web.Response(text="ok"))
    app.router.add_get(r"/img/{id:\d+}", image)
    app.router.add_get("/api/me", me)
    app.router.add_get("/api/orders", orders)
    app.router.add_get("/api/myorders", my_orders)
    app.router.add_get("/api/history", history)
    app.router.add_get("/api/track", track)
    app.router.add_get("/api/payinfo", pay_info)
    app.router.add_get("/api/report", report)
    app.router.add_get("/call", call_page)
    app.router.add_post("/sms", sms_hook)
    for path, handler in (("order", new_order), ("take", take), ("done", done), ("item", save_item),
                          ("delete", delete_item), ("staff", staff), ("assign", assign), ("pos", pos),
                          ("profile", profile), ("approve", approve), ("reject", reject), ("contact", share_contact),
                          ("receipt", send_receipt), ("cancelpay", cancel_pay), ("arrive", arrive)):
        app.router.add_post(f"/api/{path}", handler)
    return app


async def drain(stream):
    while await stream.readline():
        pass


async def open_tunnel():
    """cloudflared ni ishga tushirib, havolasini o'zi oladi."""
    if not shutil.which("cloudflared"):
        raise SystemExit("cloudflared topilmadi. O'rnating: winget install --id Cloudflare.cloudflared\n"
                         "Keyin VS Code'ni qayta oching.")
    process = await asyncio.create_subprocess_exec(
        "cloudflared", "tunnel", "--protocol", "http2", "--url", f"http://127.0.0.1:{PORT}",
        stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)

    async def find_url():
        while line := await process.stderr.readline():
            found = re.search(r"https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com", line.decode(errors="ignore"))
            if found:
                return found.group(0)

    try:
        url = await asyncio.wait_for(find_url(), 60)
    except asyncio.TimeoutError:
        url = None
    if not url:
        if process.returncode is None:
            process.terminate()
        raise SystemExit("Tunnel ochilmadi. Internetni tekshirib, qayta urinib ko'ring.")
    return process, url + "/", asyncio.create_task(drain(process.stderr))


async def main():
    global WEBAPP_URL
    if not TOKEN:
        raise SystemExit(".env faylida BOT_TOKEN ni yozing")
    bot = Bot(TOKEN)
    runner = web.AppRunner(make_app(bot))
    await runner.setup()
    await web.TCPSite(runner, HOST, PORT).start()
    tunnel = None
    if WEBAPP_URL in ("", "auto"):
        print("⏳ Tunnel ochilyapti...")
        tunnel, WEBAPP_URL, reader = await open_tunnel()
    print(f"🌐 Ilova manzili: {WEBAPP_URL}")
    await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text="Menyu", web_app=WebAppInfo(url=WEBAPP_URL)))
    info = await bot.get_me()
    print(f"✅ Bot ishlayapti: @{info.username} | server: http://127.0.0.1:{PORT}")
    print("💳 Karta ma'lumoti: " + (f"yoqilgan ({CARD_NUMBER[-4:]})" if CARD_NUMBER else "o'chiq (.env da CARD_NUMBER yo'q)"))
    print("📩 SMS orqali pul tushishini aniqlash: " + ("yoqilgan" + (", avto-tasdiq" if AUTO_APPROVE else "")
                                                   if SMS_SECRET else "o'chiq (.env da SMS_SECRET yo'q)"))
    if not owner_id():
        print(f"👑 Bot egasi yo'q. Telegramda botga yozing:  /egasi {CLAIM_CODE}")
    for admin in admin_ids():
        await admin_menu_commands(bot, admin)
    watcher = await start_cardxabar_watch(bot)
    watch_task = asyncio.create_task(payment_watch(bot))
    try:
        await dp.start_polling(bot)
    finally:
        watch_task.cancel()
        if watcher:
            await watcher.disconnect()
        await runner.cleanup()
        if tunnel and tunnel.returncode is None:
            tunnel.terminate()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(message)s")
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    finally:
        print("❌ Bot to'xtadi")