"""Georgian-language paid daily tennis analysis Telegram bot."""
import asyncio
import logging
import os
import sqlite3
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandObject
from aiogram.types import (
    CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup,
    LabeledPrice, Message, PreCheckoutQuery,
)
from dotenv import load_dotenv

TZ = ZoneInfo("Asia/Tbilisi")
DB_PATH = Path(__file__).with_name("tennis.db")
load_dotenv(Path(__file__).with_name(".env"))
TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0"))
PACKAGE_STARS = int(os.getenv("PACKAGE_STARS", "0"))
SUPPORT_USERNAME = os.getenv("SUPPORT_USERNAME", "").lstrip("@")

dp = Dispatcher()

RULES = (
    "📜 *სერვისის წესები*\n\n"
    "1. დღის პროგნოზების პაკეტის მითითებული ფასია 10 ₾; "
    "Telegram-ში ჩაშენებული გადახდისას რეალური ფასი Stars-ში გამოჩნდება.\n"
    "2. პაკეტი მოქმედებს შეძენის დღეს, თბილისის დროით 23:59-მდე.\n"
    "3. გადახდის დადასტურების შემდეგ გაიხსნება იმ დღის პროგნოზები.\n"
    "4. პროგნოზები არის ანალიტიკური ინფორმაცია და არ იძლევა მოგების გარანტიას.\n"
    "5. სერვისი არ იღებს ფსონებს და არ მართავს აზარტულ თამაშებს.\n"
    "6. მომხმარებელმა უნდა დაიცვას ადგილობრივი კანონი და ასაკობრივი შეზღუდვები.\n"
    "7. ხარვეზის ან დაბრუნების საკითხზე მიმართეთ მხარდაჭერას."
)


def local_today() -> str:
    return datetime.now(TZ).date().isoformat()


def connection():
    conn = sqlite3.connect(DB_PATH, timeout=20)
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=20000")
    return conn


def initialize():
    with connection() as con:
        con.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                telegram_id INTEGER PRIMARY KEY,
                username TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS predictions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                day TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS payments (
                charge_id TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                day TEXT NOT NULL,
                stars INTEGER NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS access_grants (
                user_id INTEGER NOT NULL,
                day TEXT NOT NULL,
                PRIMARY KEY(user_id, day)
            );
        """)


def register(user):
    with connection() as con:
        con.execute(
            "INSERT OR IGNORE INTO users VALUES (?, ?, ?)",
            (user.id, user.username, datetime.now(TZ).isoformat()),
        )


def has_access(user_id: int, day: str) -> bool:
    if user_id == ADMIN_ID:
        return True
    with connection() as con:
        return con.execute(
            "SELECT 1 FROM access_grants WHERE user_id=? AND day=?",
            (user_id, day),
        ).fetchone() is not None


def save_successful_payment(user_id, payment):
    """Idempotent purchase credit. Caller verifies currency/payload/price."""
    day = payment.invoice_payload.split(":", 1)[1]
    with connection() as con:
        changed = con.execute(
            "INSERT OR IGNORE INTO payments VALUES (?, ?, ?, ?, ?)",
            (payment.telegram_payment_charge_id, user_id, day,
             payment.total_amount, datetime.now(TZ).isoformat()),
        ).rowcount
        if changed:
            con.execute(
                "INSERT OR IGNORE INTO access_grants VALUES (?, ?)",
                (user_id, day),
            )
    return bool(changed)


def keyboard():
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🎾 დღის პროგნოზები", callback_data="predictions")],
        [InlineKeyboardButton(text="💎 დღის პაკეტი — 10 ₾", callback_data="package")],
        [InlineKeyboardButton(text="📜 წესები", callback_data="rules")],
        [InlineKeyboardButton(text="📞 მხარდაჭერა", callback_data="support")],
    ])


@dp.message(Command("start"))
async def start(msg: Message):
    register(msg.from_user)
    await msg.answer(
        "🎾 *Tennis Predictions*\n\n"
        "დღის ჩოგბურთის მატჩების ანალიზი და პროგნოზები. "
        "შედეგი გარანტირებული არ არის.\n\nაირჩიეთ მოქმედება:",
        parse_mode="Markdown", reply_markup=keyboard(),
    )


@dp.callback_query(F.data == "rules")
async def rules(query: CallbackQuery):
    await query.answer()
    await query.message.answer(RULES, parse_mode="Markdown")


@dp.callback_query(F.data == "support")
async def support(query: CallbackQuery):
    await query.answer()
    if SUPPORT_USERNAME:
        await query.message.answer(f"📞 მხარდაჭერა: @{SUPPORT_USERNAME}")
    else:
        await query.message.answer("📞 მხარდაჭერის საკონტაქტო ჯერ არ არის მითითებული.")


@dp.callback_query(F.data == "predictions")
async def predictions(query: CallbackQuery):
    await query.answer()
    day = local_today()
    if not has_access(query.from_user.id, day):
        await query.message.answer(
            "🔒 დღევანდელი პროგნოზებისთვის საჭიროა დღის პაკეტის შეძენა.",
            reply_markup=keyboard(),
        )
        return
    with connection() as con:
        rows = con.execute(
            "SELECT content FROM predictions WHERE day=? ORDER BY id ASC", (day,)
        ).fetchall()
    if not rows:
        await query.message.answer("🎾 დღევანდელი პროგნოზები ჯერ არ გამოქვეყნებულა.")
        return
    for (content,) in rows:
        await query.message.answer("🎾 " + content)


@dp.callback_query(F.data == "package")
async def package(query: CallbackQuery):
    await query.answer()
    day = local_today()
    if has_access(query.from_user.id, day):
        await query.message.answer("✅ დღევანდელ პროგნოზებზე წვდომა უკვე გაქვთ.")
        return
    if PACKAGE_STARS <= 0:
        await query.message.answer(
            "💎 დღის პაკეტი — 10 ₾\n"
            "მოქმედებს თბილისის დროით დღევანდელი დღის ბოლომდე.\n\n"
            "⚙️ შეძენა ჯერ არ არის გააქტიურებული. ადმინისტრატორმა "
            "უნდა განსაზღვროს ფასი Telegram Stars-ში."
        )
        return
    await query.message.answer_invoice(
        title="დღის ჩოგბურთის პროგნოზები",
        description=f"{day} დღის ანალიტიკური პროგნოზები; გარანტირებული მოგება არ არსებობს.",
        payload=f"daily:{day}",
        currency="XTR",
        prices=[LabeledPrice(label="დღის პაკეტი", amount=PACKAGE_STARS)],
        provider_token="",
    )


@dp.pre_checkout_query()
async def pre_checkout(query: PreCheckoutQuery):
    payload = query.invoice_payload
    valid = (
        PACKAGE_STARS > 0
        and query.currency == "XTR"
        and query.total_amount == PACKAGE_STARS
        and payload == f"daily:{local_today()}"
    )
    if valid and has_access(query.from_user.id, local_today()):
        await query.answer(ok=False, error_message="დღევანდელი პაკეტი უკვე გაქვთ.")
    elif valid:
        await query.answer(ok=True)
    else:
        await query.answer(ok=False, error_message="გადახდა ვერ დადასტურდა. სცადეთ თავიდან.")


@dp.message(F.successful_payment)
async def successful_payment(msg: Message):
    payment = msg.successful_payment
    if (payment.currency != "XTR"
            or payment.total_amount != PACKAGE_STARS
            or payment.invoice_payload != f"daily:{local_today()}"
            or not payment.telegram_payment_charge_id):
        logging.error("Unmatched paid transaction charge=%s", payment.telegram_payment_charge_id)
        await msg.answer("გადახდა მიღებულია, თუმცა წვდომის გასახსნელად დაუკავშირდით მხარდაჭერას.")
        return
    save_successful_payment(msg.from_user.id, payment)
    await msg.answer("✅ გადახდა მიღებულია! დღევანდელი პროგნოზები ხელმისაწვდომია.", reply_markup=keyboard())


@dp.message(Command("admin"))
async def admin(msg: Message):
    if msg.from_user.id != ADMIN_ID:
        return
    await msg.answer(
        "🔐 ადმინისტრატორი\n\n"
        "/add ტექსტი — დღევანდელი პროგნოზის დამატება\n"
        "/list — დღევანდელი პროგნოზების ნახვა\n"
        "/delete ID — პროგნოზის წაშლა\n"
        "/stats — დღევანდელი სტატისტიკა\n"
        "/myid — თქვენი Telegram ID"
    )


@dp.message(Command("myid"))
async def myid(msg: Message):
    await msg.answer(f"თქვენი Telegram ID: {msg.from_user.id}")


@dp.message(Command("add"))
async def add_prediction(msg: Message, command: CommandObject):
    if msg.from_user.id != ADMIN_ID:
        return
    content = (command.args or "").strip()
    if not content or len(content) > 3000:
        await msg.answer("ფორმატი: /add Player A vs Player B — ანალიზი (მაქს. 3000 სიმბოლო)")
        return
    with connection() as con:
        cursor = con.execute(
            "INSERT INTO predictions(day, content, created_at) VALUES (?, ?, ?)",
            (local_today(), content, datetime.now(TZ).isoformat()),
        )
    await msg.answer(f"✅ პროგნოზი #{cursor.lastrowid} დაემატა.")


@dp.message(Command("list"))
async def list_predictions(msg: Message):
    if msg.from_user.id != ADMIN_ID:
        return
    with connection() as con:
        rows = con.execute(
            "SELECT id, content FROM predictions WHERE day=? ORDER BY id", (local_today(),)
        ).fetchall()
    if not rows:
        await msg.answer("დღეს პროგნოზები არ არის.")
    else:
        for prediction_id, content in rows:
            await msg.answer(f"#{prediction_id}: {content}")


@dp.message(Command("delete"))
async def delete_prediction(msg: Message, command: CommandObject):
    if msg.from_user.id != ADMIN_ID:
        return
    try:
        prediction_id = int(command.args or "")
    except ValueError:
        await msg.answer("ფორმატი: /delete 1")
        return
    with connection() as con:
        deleted = con.execute(
            "DELETE FROM predictions WHERE id=? AND day=?",
            (prediction_id, local_today()),
        ).rowcount
    await msg.answer("✅ წაიშალა." if deleted else "პროგნოზი ვერ მოიძებნა.")


@dp.message(Command("stats"))
async def stats(msg: Message):
    if msg.from_user.id != ADMIN_ID:
        return
    with connection() as con:
        users = con.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        purchases = con.execute(
            "SELECT COUNT(*) FROM payments WHERE day=?", (local_today(),)
        ).fetchone()[0]
    await msg.answer(f"📊 მომხმარებლები: {users}\nდღევანდელი გაყიდვები: {purchases}")


async def main():
    if not TOKEN or TOKEN == "PASTE_BOTFATHER_TOKEN_HERE" or ADMIN_ID <= 0:
        raise SystemExit("შეავსეთ BOT_TOKEN და ADMIN_ID .env ფაილში")
    if PACKAGE_STARS < 0:
        raise SystemExit("PACKAGE_STARS არ შეიძლება იყოს უარყოფითი")
    logging.basicConfig(level=logging.INFO)
    initialize()
    bot = Bot(TOKEN)
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
