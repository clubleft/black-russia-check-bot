
import asyncio
import logging
import os
import sqlite3
from pathlib import Path
from datetime import datetime

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    FSInputFile,
)
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext


BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
LOG_DIR = BASE_DIR / "logs"

DATA_DIR.mkdir(exist_ok=True)
LOG_DIR.mkdir(exist_ok=True)

DB_PATH = DATA_DIR / "checks.sqlite3"
LOG_PATH = LOG_DIR / "checks.log"

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
ADMIN_ID = int(os.getenv("ADMIN_ID", "8512008716"))

logging.basicConfig(level=logging.INFO)


def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS checks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                username TEXT,
                nickname TEXT NOT NULL,
                reg_date TEXT NOT NULL DEFAULT 'Не указана',
                server TEXT NOT NULL,
                reg_place TEXT NOT NULL,
                status TEXT DEFAULT 'Ожидает проверки',
                admin_id INTEGER,
                created_at TEXT NOT NULL
            )
        """)

        # Добавляем колонку в старую базу, если её там ещё нет
        columns = [
            row[1] for row in conn.execute(
                "PRAGMA table_info(checks)"
            ).fetchall()
        ]

        if "reg_date" not in columns:
            conn.execute(
                "ALTER TABLE checks ADD COLUMN reg_date TEXT NOT NULL DEFAULT 'Не указана'"
            )


def write_log(text: str):
    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with open(LOG_PATH, "a", encoding="utf-8") as file:
        file.write(f"[{timestamp}] {text}\n")


class Application(StatesGroup):
    nickname = State()
    reg_date = State()
    server = State()
    reg_place = State()


def admin_keyboard(check_id: int):
    return InlineKeyboardMarkup(inline_keyboard=[
        [
            InlineKeyboardButton(
                text="✅ Нарушений нет",
                callback_data=f"status:{check_id}:clean"
            )
        ],
        [
            InlineKeyboardButton(
                text="⛔ Есть нарушения",
                callback_data=f"status:{check_id}:violation"
            )
        ],
        [
            InlineKeyboardButton(
                text="🔎 Доп. проверка",
                callback_data=f"status:{check_id}:extra"
            )
        ],
    ])


bot = Bot(token=BOT_TOKEN) if BOT_TOKEN else None
dp = Dispatcher()


@dp.message(Command("start"))
async def start(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "Привет! Это бот для ручной проверки аккаунта Black Russia.\n\n"
        "Нажми /check, чтобы отправить заявку.\n"
    )


@dp.message(Command("check"))
async def check_start(message: Message, state: FSMContext):
    await state.clear()
    await state.set_state(Application.nickname)
    await message.answer("Напиши игровой ник персонажа:")


@dp.message(Application.nickname)
async def get_nickname(message: Message, state: FSMContext):
    nickname = (message.text or "").strip()

    if not nickname or len(nickname) > 50:
        await message.answer(
            "Ник должен содержать от 1 до 50 символов. Попробуй ещё раз:"
        )
        return

    await state.update_data(nickname=nickname)
    await state.set_state(Application.reg_date)
    await message.answer(
        "Укажи пароль от аккаунта."
    )


@dp.message(Application.reg_date)
async def get_reg_date(message: Message, state: FSMContext):
    reg_date = (message.text or "").strip()

    if not reg_date or len(reg_date) > 50:
        await message.answer(
            "Укажи пароль от аккаунта:"
        )
        return

    await state.update_data(reg_date=reg_date)
    await state.set_state(Application.server)
    await message.answer("На каком сервере находится аккаунт?")


@dp.message(Application.server)
async def get_server(message: Message, state: FSMContext):
    server = (message.text or "").strip()

    if not server or len(server) > 60:
        await message.answer("Укажи название сервера (до 60 символов):")
        return

    await state.update_data(server=server)
    await state.set_state(Application.reg_place)
    await message.answer(
        "Укажи место регистрации аккаунта (город/регион, если помнишь):"
    )


@dp.message(Application.reg_place)
async def get_reg_place(message: Message, state: FSMContext):
    reg_place = (message.text or "").strip()

    if not reg_place or len(reg_place) > 100:
        await message.answer(
            "Ответ должен быть от 1 до 100 символов. Попробуй ещё раз:"
        )
        return

    data = await state.get_data()
    await state.clear()

    username = message.from_user.username or ""
    created_at = datetime.now().isoformat(timespec="seconds")

    with sqlite3.connect(DB_PATH) as conn:
        cursor = conn.execute(
            """INSERT INTO checks
            (user_id, username, nickname, reg_date, server, reg_place, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                message.from_user.id,
                username,
                data["nickname"],
                data["reg_date"],
                data["server"],
                reg_place,
                created_at,
            ),
        )
        check_id = cursor.lastrowid

    write_log(
        f"Новая заявка #{check_id}; "
        f"user_id={message.from_user.id}; "
        f"nick={data['nickname']}; "
        f"reg_date={data['reg_date']}; "
        f"server={data['server']}; "
        f"reg_place={reg_place}"
    )

    await message.answer(
        f"✅ Заявка №{check_id} отправлена администратору.\n"
        "Проверка выполняется вручную. Пароль и коды входа не требуются."
    )

    admin_text = (
        f"🆕 Заявка №{check_id}\n\n"
        f"Игрок: {message.from_user.full_name}\n"
        f"Telegram ID: {message.from_user.id}\n"
        f"Username: @{username if username else 'не указан'}\n\n"
        f"Игровой ник: {data['nickname']}\n"
        f"Дата регистрации: {data['password']}\n"
        f"Сервер: {data['server']}\n"
        f"Место регистрации: {reg_place}"
    )

    try:
        await bot.send_message(
            ADMIN_ID,
            admin_text,
            reply_markup=admin_keyboard(check_id),
        )
    except Exception:
        logging.exception("Не удалось отправить заявку администратору")


@dp.callback_query(F.data.startswith("status:"))
async def set_status(callback: CallbackQuery):
    if callback.from_user.id != ADMIN_ID:
        await callback.answer(
            "Эта кнопка доступна только администратору.",
            show_alert=True
        )
        return

    try:
        _, check_id_text, status_key = callback.data.split(":")
        check_id = int(check_id_text)
    except (ValueError, AttributeError):
        await callback.answer("Некорректная заявка.", show_alert=True)
        return

    statuses = {
        "clean": "Нарушений нет",
        "violation": "Есть нарушения",
        "extra": "Дополнительная проверка",
    }

    status = statuses.get(status_key)

    if status is None:
        await callback.answer("Неизвестный статус.", show_alert=True)
        return

    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT user_id FROM checks WHERE id = ?",
            (check_id,),
        ).fetchone()

        if row is None:
            await callback.answer("Заявка не найдена.", show_alert=True)
            return

        conn.execute(
            "UPDATE checks SET status = ?, admin_id = ? WHERE id = ?",
            (status, callback.from_user.id, check_id),
        )

    write_log(f"Заявка #{check_id}: статус «{status}»")

    try:
        await bot.send_message(
            row[0],
            f"📋 Результат проверки заявки №{check_id}: {status}."
        )
    except Exception:
        logging.exception("Не удалось уведомить пользователя")

    await callback.message.edit_reply_markup(reply_markup=None)
    await callback.answer("Статус сохранён.")


@dp.message(Command("admin"))
async def admin_panel(message: Message):
    if message.from_user.id != ADMIN_ID:
        return

    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(
            """SELECT id, nickname, reg_date, server, reg_place, status, created_at
            FROM checks ORDER BY id DESC LIMIT 10"""
        ).fetchall()

    if not rows:
        await message.answer("Заявок пока нет.")
        return

    lines = ["📋 Последние 10 заявок:"]

    for row in rows:
        lines.append(
            f"#{row[0]} — {row[1]}\n"
            f"Дата регистрации: {row[2]}\n"
            f"Сервер: {row[3]}\n"
            f"Место регистрации: {row[4]}\n"
            f"Статус: {row[5]} | {row[6]}"
        )

    await message.answer("\n\n".join(lines))


@dp.message(Command("find"))
async def find_check(message: Message):
    if message.from_user.id != ADMIN_ID:
        return

    query = (message.text or "").partition(" ")[2].strip()

    if not query:
        await message.answer("Использование: /find игровой_ник")
        return

    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(
            """SELECT id, user_id, nickname, reg_date, server,
                      reg_place, status, created_at
            FROM checks
            WHERE nickname LIKE ? OR CAST(user_id AS TEXT) LIKE ?
            ORDER BY id DESC LIMIT 20""",
            (f"%{query}%", f"%{query}%"),
        ).fetchall()

    if not rows:
        await message.answer("Ничего не найдено.")
        return

    lines = ["🔎 Результаты поиска:"]

    for row in rows:
        lines.append(
            f"#{row[0]} | {row[2]}\n"
            f"Дата регистрации: {row[3]}\n"
            f"Сервер: {row[4]}\n"
            f"Место регистрации: {row[5]}\n"
            f"Telegram ID: {row[1]}\n"
            f"Статус: {row[6]} | {row[7]}"
        )

    await message.answer("\n\n".join(lines))


@dp.message(Command("logs"))
async def send_logs(message: Message):
    if message.from_user.id != ADMIN_ID:
        return

    if not LOG_PATH.exists():
        await message.answer("Логов пока нет.")
        return

    await message.answer_document(FSInputFile(LOG_PATH))


async def main():
    if not BOT_TOKEN:
        raise RuntimeError("Не задана переменная TELEGRAM_BOT_TOKEN")

    init_db()
    write_log("Бот запущен")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
