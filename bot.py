import asyncio
import logging
import os
import uuid
from datetime import datetime, timezone
from html import escape
from zoneinfo import ZoneInfo
from aiogram.client.session.aiohttp import AiohttpSession
from dotenv import load_dotenv
from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from storage import load_json, save_json

load_dotenv()
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)

BOT_TOKEN = os.getenv("BOT_TOKEN")
if not BOT_TOKEN:
    raise RuntimeError("BOT_TOKEN не задан в .env")
ADMIN_IDS = {int(x.strip()) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()}

bot = Bot(
    token=BOT_TOKEN,
    default=DefaultBotProperties(parse_mode=ParseMode.HTML),
)
dp = Dispatcher()
HMA_TZ = ZoneInfo("Asia/Yekaterinburg")  # Ханты-Мансийск (UTC+5)
MAX_NAME_LENGTH = 60
MAX_SUGGESTIONS_PER_NOM = 2

async def get_deadline() -> datetime | None:
    data = await load_json("nominations.json", {})
    deadline_str = data.get("deadline")
    if not deadline_str:
        return None
    return datetime.fromisoformat(deadline_str)

async def is_voting_ended() -> bool:
    deadline = await get_deadline()
    if deadline is None:
        return False
    return datetime.now(timezone.utc) >= deadline

async def get_countdown_text() -> str:
    deadline = await get_deadline()
    if deadline is None:
        return "⏳ Дедлайн не установлен."

    now_utc = datetime.now(timezone.utc)
    delta = deadline - now_utc

    if delta.total_seconds() <= 0:
        return "⏰ <b>Голосование завершено.</b>"

    deadline_local = deadline.astimezone(HMA_TZ)
    days = delta.days
    hours, rem = divmod(delta.seconds, 3600)
    minutes, _ = divmod(rem, 60)

    return (
        f"⏳ До конца голосования: <b>{days} дн. {hours} ч. {minutes} мин.</b>\n"
        f"🕒 Дедлайн (Ханты-Мансийск): <b>{deadline_local.strftime('%d.%m.%Y %H:%M')}</b>"
    )

def main_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🗳 Голосовать", callback_data="vote_menu")],
        [InlineKeyboardButton(text="✨ Предложить кандидата", callback_data="suggest_menu")],
    ])

def back_to_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔙 В меню", callback_data="main_menu")],
    ])

@dp.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext):
    current = await state.get_state()
    if current is None:
        await message.answer("Нечего отменять.")
        return
    await state.clear()
    await message.answer("Действие отменено.", reply_markup=back_to_menu_kb())

@dp.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    countdown = await get_countdown_text()
    await message.answer(
        f"👋 Привет! Это номинация <b>SlayBF</b>.\n\n"
        f"{countdown}\n\n"
        f"Выбери действие в меню ниже 👇",
        reply_markup=main_menu_kb(),
    )

@dp.message(Command("help"))
async def cmd_help(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "📋 <b>Доступные команды:</b>\n\n"
        "/start — открыть меню и увидеть обратный отсчёт\n"
        "/vote — перейти к голосованию\n"
        "/suggest — предложить своего кандидата\n"
        "/cancel — отменить текущее действие\n"
        "/help — эта справка",
        reply_markup=back_to_menu_kb(),
    )

@dp.message(Command("vote"))
async def cmd_vote(message: Message, state: FSMContext):
    await state.clear()
    await show_vote_menu(message)

@dp.message(Command("suggest"))
async def cmd_suggest(message: Message, state: FSMContext):
    await state.clear()
    await show_suggest_menu(message)

@dp.message(Command("results"))
async def cmd_results(message: Message, state: FSMContext):
    await state.clear()

    if message.from_user.id not in ADMIN_IDS:
        await message.answer("⛔ У тебя нет доступа к этой команде.")
        return

    data = await load_json("nominations.json", {})
    votes = await load_json("votes.json", {})

    counts: dict[tuple[str, str], int] = {}
    for user_votes in votes.values():
        for nom_id, cand_id in user_votes.items():
            key = (nom_id, cand_id)
            counts[key] = counts.get(key, 0) + 1

    lines = ["📊 <b>Текущие результаты:</b>"]

    for nom in data.get("nominations", []):
        lines.append(f"\n<b>{escape(nom['title'])}</b>")
        rows = [
            (c, counts.get((nom["id"], c["id"]), 0))
            for c in nom["candidates"]
        ]
        rows.sort(key=lambda x: -x[1])

        if all(cnt == 0 for _, cnt in rows):
            lines.append("<i>пока никто не голосовал</i>")
        else:
            for cand, cnt in rows:
                if cnt > 0:
                    lines.append(f"  {escape(cand['name'])} — <b>{cnt}</b>")

    await message.answer("\n".join(lines), reply_markup=back_to_menu_kb())

@dp.callback_query(F.data == "main_menu")
async def cb_main_menu(call: CallbackQuery):
    countdown = await get_countdown_text()
    await call.message.edit_text(
        f"👋 Это номинация <b>SlayBF</b>.\n\n{countdown}\n\nВыбери действие:",
        reply_markup=main_menu_kb(),
    )
    await call.answer()

@dp.callback_query(F.data == "vote_menu")
async def cb_vote_menu(call: CallbackQuery):
    await show_vote_menu(call.message)
    await call.answer()

@dp.callback_query(F.data == "suggest_menu")
async def cb_suggest_menu(call: CallbackQuery):
    await show_suggest_menu(call.message)
    await call.answer()

async def show_vote_menu(target: Message):
    data = await load_json("nominations.json", {})
    nominations = data.get("nominations", [])

    if not nominations:
        await target.edit_text(
            "Пока нет ни одной номинации.",
            reply_markup=back_to_menu_kb(),
        )
        return

    if await is_voting_ended():
        await target.edit_text(
            "⏰ Голосование завершено. Смотри результаты: /results",
            reply_markup=back_to_menu_kb(),
        )
        return

    kb = [
        [InlineKeyboardButton(text=n["title"], callback_data=f"vote_nom:{n['id']}")]
        for n in nominations
    ]
    kb.append([InlineKeyboardButton(text="🔙 В меню", callback_data="main_menu")])

    await target.edit_text(
        "🗳 <b>Выбери номинацию для голосования:</b>",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=kb),
    )

async def show_suggest_menu(target: Message):
    data = await load_json("nominations.json", {})
    nominations = data.get("nominations", [])

    if not nominations:
        await target.edit_text(
            "Пока нет ни одной номинации.",
            reply_markup=back_to_menu_kb(),
        )
        return

    kb = [
        [InlineKeyboardButton(text=n["title"], callback_data=f"suggest_nom:{n['id']}")]
        for n in nominations
    ]
    kb.append([InlineKeyboardButton(text="🔙 В меню", callback_data="main_menu")])

    await target.edit_text(
        "✨ <b>В какую номинацию хочешь предложить кандидата?</b>\n\n"
        "<i>Можно предложить до 2 кандидатов в каждую номинацию.</i>",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=kb),
    )

@dp.callback_query(F.data.startswith("vote_nom:"))
async def cb_vote_nom(call: CallbackQuery):
    nom_id = call.data.split(":")[1]

    if await is_voting_ended():
        await call.answer("Голосование завершено.", show_alert=True)
        return

    data = await load_json("nominations.json", {})
    nom = next((n for n in data.get("nominations", []) if n["id"] == nom_id), None)
    if not nom:
        await call.answer("Номинация не найдена.", show_alert=True)
        return

    votes = await load_json("votes.json", {})
    user_votes = votes.get(str(call.from_user.id), {})
    user_choice = user_votes.get(nom_id)

    lines = [f"<b>{escape(nom['title'])}</b>"]
    if user_choice:
        chosen_name = next(
            (c["name"] for c in nom["candidates"] if c["id"] == user_choice),
            None,
        )
        if chosen_name:
            lines.append(f"Твой голос: <b>{escape(chosen_name)}</b>")
    lines.append("")
    lines.append("Выбери одного кандидата:")

    kb = []
    for c in nom["candidates"]:
        prefix = "✅ " if c["id"] == user_choice else ""
        kb.append([InlineKeyboardButton(
            text=f"{prefix}{c['name']}",
            callback_data=f"vote_cand:{nom_id}:{c['id']}",
        )])
    kb.append([InlineKeyboardButton(text="🔙 Назад", callback_data="vote_menu")])

    await call.message.edit_text(
        "\n".join(lines),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=kb),
    )
    await call.answer()

@dp.callback_query(F.data.startswith("vote_cand:"))
async def cb_vote_cand(call: CallbackQuery):
    parts = call.data.split(":")
    if len(parts) != 3:
        await call.answer("Некорректный запрос.", show_alert=True)
        return
    _, nom_id, cand_id = parts
    user_id = str(call.from_user.id)

    if await is_voting_ended():
        await call.answer("Голосование завершено.", show_alert=True)
        return

    votes = await load_json("votes.json", {})
    user_votes = votes.get(user_id, {})

    if nom_id in user_votes:
        await call.answer(
            "Ты уже голосовал в этой номинации. Один голос — один кандидат.",
            show_alert=True,
        )
        return

    data = await load_json("nominations.json", {})
    nom = next((n for n in data.get("nominations", []) if n["id"] == nom_id), None)
    if not nom:
        await call.answer("Номинация не найдена.", show_alert=True)
        return

    cand = next((c for c in nom["candidates"] if c["id"] == cand_id), None)
    if not cand:
        await call.answer("Кандидат не найден.", show_alert=True)
        return

    user_votes[nom_id] = cand_id
    votes[user_id] = user_votes
    await save_json("votes.json", votes)

    await call.message.edit_text(
        f"✅ <b>Голос учтён!</b>\n\n"
        f"Номинация: <b>{escape(nom['title'])}</b>\n"
        f"Твой выбор: <b>{escape(cand['name'])}</b>",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="🗳 Голосовать ещё", callback_data="vote_menu")],
            [InlineKeyboardButton(text="🔙 В меню", callback_data="main_menu")],
        ]),
    )
    await call.answer()

class Suggest(StatesGroup):
    waiting_name = State()

@dp.callback_query(F.data.startswith("suggest_nom:"))
async def cb_suggest_nom(call: CallbackQuery, state: FSMContext):
    nom_id = call.data.split(":")[1]
    user_id = str(call.from_user.id)

    data = await load_json("nominations.json", {})
    nom = next((n for n in data.get("nominations", []) if n["id"] == nom_id), None)
    if not nom:
        await call.answer("Номинация не найдена.", show_alert=True)
        return

    suggestions = await load_json("suggestions.json", {})
    user_sugg = suggestions.get(user_id, {})
    current = user_sugg.get(nom_id, [])
    remaining = MAX_SUGGESTIONS_PER_NOM - len(current)

    if remaining <= 0:
        await call.answer(
            f"Ты уже предложил {MAX_SUGGESTIONS_PER_NOM} кандидата в эту номинацию.",
            show_alert=True,
        )
        return

    await state.update_data(nom_id=nom_id)
    await state.set_state(Suggest.waiting_name)

    await call.message.edit_text(
        f"✨ Номинация <b>{escape(nom['title'])}</b>\n\n"
        f"Ты можешь предложить ещё <b>{remaining}</b> из {MAX_SUGGESTIONS_PER_NOM}.\n\n"
        f"Напиши имя или название кандидата одним сообщением.\n"
        f"Для отмены отправь /cancel.",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="❌ Отмена", callback_data="cancel_suggest")],
        ]),
    )
    await call.answer()

@dp.callback_query(F.data == "cancel_suggest")
async def cb_cancel_suggest(call: CallbackQuery, state: FSMContext):
    await state.clear()
    await call.message.edit_text(
        "Отменено.",
        reply_markup=back_to_menu_kb(),
    )
    await call.answer()

@dp.message(Suggest.waiting_name)
async def process_suggest_name(message: Message, state: FSMContext):
    if message.text is None:
        await message.answer("Пришли, пожалуйста, текстом.")
        return

    if message.text.startswith("/"):
        await message.answer(
            "Похоже, это команда. Отправь /cancel для отмены или напиши имя кандидата."
        )
        return

    name = message.text.strip()
    if not name:
        await message.answer("Пустое имя. Попробуй ещё раз или /cancel.")
        return
    if len(name) > MAX_NAME_LENGTH:
        await message.answer(
            f"Слишком длинно (максимум {MAX_NAME_LENGTH} символов). Попробуй короче."
        )
        return

    user_id = str(message.from_user.id)
    data = await state.get_data()
    nom_id = data.get("nom_id")
    if not nom_id:
        await state.clear()
        await message.answer("Что-то пошло не так. Начни заново: /suggest")
        return

    # Лимит предложений
    suggestions = await load_json("suggestions.json", {})
    user_sugg = suggestions.get(user_id, {})
    current = user_sugg.get(nom_id, [])

    if len(current) >= MAX_SUGGESTIONS_PER_NOM:
        await message.answer(
            f"Лимит исчерпан — {MAX_SUGGESTIONS_PER_NOM} кандидата в эту номинацию.",
            reply_markup=back_to_menu_kb(),
        )
        await state.clear()
        return

    # Проверка на дубликат
    nominations_data = await load_json("nominations.json", {})
    nom = next(
        (n for n in nominations_data.get("nominations", []) if n["id"] == nom_id),
        None,
    )
    if not nom:
        await message.answer("Номинация не найдена.")
        await state.clear()
        return

    if any(c["name"].lower() == name.lower() for c in nom["candidates"]):
        await message.answer(
            "Такой кандидат уже есть в номинации. Введи другое имя или /cancel."
        )
        return

    # Сохраняем в suggestions.json
    current.append(name)
    user_sugg[nom_id] = current
    suggestions[user_id] = user_sugg
    await save_json("suggestions.json", suggestions)

    # Добавляем кандидата в nominations.json
    new_id = f"{nom_id}_u_{uuid.uuid4().hex[:8]}"
    nom["candidates"].append({"id": new_id, "name": name})
    await save_json("nominations.json", nominations_data)

    remaining = MAX_SUGGESTIONS_PER_NOM - len(current)

    await message.answer(
        f"✅ Кандидат <b>{escape(name)}</b> добавлен в номинацию "
        f"<b>{escape(nom['title'])}</b>!\n\n"
        f"Ты предложил уже <b>{len(current)}</b> из {MAX_SUGGESTIONS_PER_NOM}"
        + (f". Осталось ещё <b>{remaining}</b>." if remaining > 0 else ". Лимит исчерпан."),
        reply_markup=InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="✨ Предложить ещё", callback_data="suggest_menu")],
            [InlineKeyboardButton(text="🗳 Голосовать", callback_data="vote_menu")],
            [InlineKeyboardButton(text="🔙 В меню", callback_data="main_menu")],
        ]),
    )
    await state.clear()

@dp.message()
async def fallback(message: Message):
    if message.text is None:
        await message.answer("Я понимаю только текстовые сообщения.")
        return
    await message.answer(
        "Не понял. Отправь /start чтобы открыть меню, или /help для справки.",
        reply_markup=main_menu_kb(),
    )

async def main():
    await dp.start_polling(bot)



if __name__ == "__main__":
    asyncio.run(main())