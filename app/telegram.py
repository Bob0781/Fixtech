import asyncio
import os

from aiogram import Bot, Dispatcher
from aiogram.filters import CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from dotenv import load_dotenv
from sqlalchemy import text

from app.database import engine


# =========================================
# Настройки
# =========================================

load_dotenv()

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
ADMIN_CHAT_ID = os.getenv("ADMIN_CHAT_ID")


if not BOT_TOKEN:
    raise RuntimeError(
        "TELEGRAM_BOT_TOKEN не найден в .env"
    )


if not ADMIN_CHAT_ID:
    raise RuntimeError(
        "ADMIN_CHAT_ID не найден в .env"
    )


try:
    ADMIN_CHAT_ID = int(ADMIN_CHAT_ID)
except ValueError as exc:
    raise RuntimeError(
        "ADMIN_CHAT_ID должен быть числом"
    ) from exc


# =========================================
# Telegram
# =========================================

bot = Bot(token=BOT_TOKEN)

dp = Dispatcher()


# =========================================
# /start
# =========================================

@dp.message(CommandStart())
async def start_handler(message: Message):

    await message.answer(
        "👋 Добро пожаловать в FixTech!\n\n"
        "Бот автоматизации заявок работает."
    )


# =========================================
# Получение Chat ID
# =========================================

@dp.message()
async def get_chat_id(message: Message):

    await message.answer(
        f"Твой chat_id: {message.chat.id}"
    )


# =========================================
# Кнопки заявок
# =========================================

@dp.callback_query()
async def button_handler(
    callback: CallbackQuery,
):

    if not callback.data:
        await callback.answer(
            "Неизвестное действие"
        )
        return


    try:
        action, request_id = (
            callback.data.split(":")
        )

        request_id = int(request_id)

    except (
        ValueError,
        AttributeError,
    ):

        await callback.answer(
            "Ошибка данных"
        )

        return


    # =====================================
    # Взять в работу
    # =====================================

    if action == "take":

        new_status = "in_progress"

        status_text = "🔧 В работе"

        keyboard = InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text="✅ Завершить",
                        callback_data=(
                            f"complete:{request_id}"
                        ),
                    )
                ]
            ]
        )


    # =====================================
    # Отклонить
    # =====================================

    elif action == "reject":

        new_status = "rejected"

        status_text = "❌ Отклонена"

        keyboard = None


    # =====================================
    # Завершить
    # =====================================

    elif action == "complete":

        new_status = "completed"

        status_text = "✅ Завершена"

        keyboard = None


    else:

        await callback.answer(
            "Неизвестное действие"
        )

        return


    # =====================================
    # Обновляем PostgreSQL
    # =====================================

    query = text(
        """
        UPDATE requests
        SET status = :status
        WHERE id = :request_id
        """
    )


    with engine.begin() as connection:

        result = connection.execute(
            query,
            {
                "status": new_status,
                "request_id": request_id,
            },
        )


    if result.rowcount == 0:

        await callback.answer(
            "Заявка не найдена"
        )

        return


    # =====================================
    # Обновляем сообщение Telegram
    # =====================================

    await callback.answer(
        "Статус изменён!"
    )


    if callback.message:

        old_text = (
            callback.message.text
            or ""
        )


        if "\n\nСтатус:" in old_text:

            old_text = old_text.split(
                "\n\nСтатус:",
                1,
            )[0]


        new_text = (
            old_text
            + f"\n\nСтатус: {status_text}"
        )


        await callback.message.edit_text(
            new_text,
            reply_markup=keyboard,
        )


# =========================================
# Отправка новой заявки
# =========================================

async def send_new_request(
    request_id: int,
    name: str,
    phone: str,
    device: str,
    problem: str,
):

    message = (
        f"🔔 <b>Новая заявка #{request_id}</b>\n\n"
        f"👤 Клиент: {name}\n"
        f"📱 Телефон: {phone}\n"
        f"💻 Устройство: {device}\n"
        f"🔧 Проблема: {problem}\n\n"
        f"Статус: 🆕 Новая"
    )


    keyboard = InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🔧 Взять в работу",
                    callback_data=(
                        f"take:{request_id}"
                    ),
                ),
                InlineKeyboardButton(
                    text="❌ Отклонить",
                    callback_data=(
                        f"reject:{request_id}"
                    ),
                ),
            ]
        ]
    )


    await bot.send_message(
        chat_id=ADMIN_CHAT_ID,
        text=message,
        parse_mode="HTML",
        reply_markup=keyboard,
    )


# =========================================
# Запуск Telegram polling
# =========================================

async def start_bot():

    print(
        "Telegram bot started!"
    )


    try:

        await dp.start_polling(
            bot
        )

    finally:

        await bot.session.close()


# =========================================
# Остановка Telegram
# =========================================

async def stop_bot():

    await bot.session.close()