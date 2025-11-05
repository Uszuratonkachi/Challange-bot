from aiogram import Router, F
from aiogram.types import Message, CallbackQuery
from aiogram.enums import ChatType
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import StatesGroup, State
from aiogram.utils.keyboard import InlineKeyboardBuilder
from datetime import datetime
from functools import wraps

from config import ADMIN_ID, ADMIN_IDS, NICKS
from utils import process_submission, format_report_list
from db import get_all_reports_for_date, delete_all_reports_for_date

router = Router()


# --- Декораторы ---
def private_only(func):
    """Декоратор для ограничения команд только личными сообщениями"""
    @wraps(func)
    async def wrapper(message: Message, *args, **kwargs):
        if message.chat.type != ChatType.PRIVATE:
            await message.answer("❌ Эта команда работает только в личных сообщениях с ботом!")
            return
        return await func(message, *args, **kwargs)
    return wrapper


# --- Состояния FSM ---
class ReportStates(StatesGroup):
    reading = State()
    steps = State()
    sugar = State()

class NickSelectionStates(StatesGroup):
    waiting_for_nick = State()


# --- Функция для проверки выбранного ника ---
async def get_user_nick(user_id: int) -> str | None:
    """Получает ник пользователя из базы данных"""
    import aiosqlite
    from db import DB_FILE
    
    async with aiosqlite.connect(DB_FILE) as db:
        cur = await db.execute("SELECT nick FROM user_nicks WHERE user_id = ?", (user_id,))
        row = await cur.fetchone()
        await cur.close()
        return row[0] if row else None

async def is_nick_available(nick: str) -> bool:
    """Проверяет, свободен ли ник"""
    import aiosqlite
    from db import DB_FILE
    
    async with aiosqlite.connect(DB_FILE) as db:
        cur = await db.execute("SELECT user_id FROM user_nicks WHERE nick = ?", (nick,))
        row = await cur.fetchone()
        await cur.close()
        return row is None

async def get_nick_owner(nick: str) -> int | None:
    """Получает user_id владельца ника"""
    import aiosqlite
    from db import DB_FILE
    
    async with aiosqlite.connect(DB_FILE) as db:
        cur = await db.execute("SELECT user_id FROM user_nicks WHERE nick = ?", (nick,))
        row = await cur.fetchone()
        await cur.close()
        return row[0] if row else None

async def save_user_nick(user_id: int, nick: str):
    """Сохраняет ник пользователя в базу данных"""
    import aiosqlite
    from db import DB_FILE
    
    async with aiosqlite.connect(DB_FILE) as db:
        await db.execute(
            "INSERT OR REPLACE INTO user_nicks (user_id, nick) VALUES (?, ?)",
            (user_id, nick)
        )
        await db.commit()

# --- Команда /start ---
@router.message(Command("start"))
@private_only
async def start_cmd(message: Message, state: FSMContext):
    user_id = message.from_user.id
    
    # Проверяем, выбрал ли пользователь уже ник
    current_nick = await get_user_nick(user_id)
    
    if current_nick:
        await message.answer(
            f"👋 Привет, {current_nick}! Это Divergent Challenge бот.\n\n"
            "Каждый день отправляйте отчёт в формате:\n"
            "📘 Прочитано страниц\n🚶 Пройдено шагов\n🚫 No Sugar — без сахара.\n\n"
            "Используйте /report чтобы отправить отчёт пошагово.\n"
            "📅 Администратор может посмотреть дневной отчёт: /reports\n\n"
            "Если хотите сменить ник, используйте /change_nick"
        )
    else:
        # Показываем список ников для выбора
        builder = InlineKeyboardBuilder()
        
        # Получаем занятые ники
        occupied_nicks = set()
        for nick in NICKS:
            if not await is_nick_available(nick):
                occupied_nicks.add(nick)
        
        # Разбиваем ники на группы по 5 для удобства
        for i in range(0, len(NICKS), 5):
            for nick in NICKS[i:i+5]:
                if nick in occupied_nicks:
                    # Показываем занятый ник с пометкой
                    builder.button(text=f"{nick} (занят)", callback_data=f"select_nick_{nick}")
                else:
                    # Свободный ник
                    builder.button(text=nick, callback_data=f"select_nick_{nick}")
            builder.adjust(2)  # 2 кнопки в ряду

        # Добавляем кнопку Admin (выбрать может только администратор)
        admin_button_text = "Admin (только админ)" if message.from_user.id not in ADMIN_IDS else "Admin"
        builder.button(text=admin_button_text, callback_data="select_nick_Admin")
        builder.adjust(2)
        
        occupied_count = len(occupied_nicks)
        total_count = len(NICKS)
        free_count = total_count - occupied_count
        
        await message.answer(
            f"👋 Привет! Это Divergent Challenge бот.\n\n"
            f"Выберите ваш ник из списка участников:\n"
            f"📊 Свободно: {free_count}/{total_count} ников\n\n"
            f"⚠️ Ники с пометкой '(занят)' уже выбраны другими участниками.",
            reply_markup=builder.as_markup()
        )
        await state.set_state(NickSelectionStates.waiting_for_nick)


# --- Команда /help ---
@router.message(Command("help"))
@private_only
async def help_cmd(message: Message):
    await message.answer(
        "ℹ️ Команды:\n"
        "/start — начать работу с ботом\n"
        "/report — отправить отчёт\n"
        "/change_nick — сменить ник\n"
        "/whoami — показать ваш ID\n"
        "/reports — посмотреть все отчёты за сегодня (только админ)\n"
        "/clear_reports — удалить все отчёты за сегодня (только админ)\n"
        "/send_to_group — отправить отчёт в группу (только админ)\n"
        "/deactivate — деактивировать участника (только админ)\n"
        "/undeactivate — активировать участника (только админ)\n"
        "/reduced_steps — показать участников с уменьшенным минимумом (только админ)\n"
        "/add_reduced — добавить участника с уменьшенным минимумом (только админ)\n"
        "/remove_reduced — удалить участника из списка с уменьшенным минимумом (только админ)\n"
        "/list_participants — показать список всех участников (только админ)"
    )


# --- Команда /whoami ---
@router.message(Command("whoami"))
@private_only
async def whoami_cmd(message: Message):
    await message.answer(f"🪪 Ваш Telegram ID: `{message.from_user.id}`", parse_mode="Markdown")


# --- Отправка отчёта пошагово ---
@router.message(Command("report"))
@private_only
async def start_report(message: Message, state: FSMContext):
    # Проверяем, выбран ли ник
    user_nick = await get_user_nick(message.from_user.id)
    if not user_nick:
        await message.answer("❌ Сначала выберите ваш ник командой /start")
        return
    
    await state.set_state(ReportStates.reading)
    await message.answer("📘 Сколько страниц вы прочитали сегодня?")


@router.message(ReportStates.reading)
@private_only
async def process_reading(message: Message, state: FSMContext):
    try:
        pages = int(message.text)
        await state.update_data(reading=pages)
        await state.set_state(ReportStates.steps)
        await message.answer("🚶 Сколько шагов вы прошли сегодня?")
    except ValueError:
        await message.answer("❗ Введите число страниц (например: 30).")


@router.message(ReportStates.steps)
@private_only
async def process_steps(message: Message, state: FSMContext):
    try:
        steps = int(message.text)
        await state.update_data(steps=steps)

        # Inline кнопки для No Sugar
        builder = InlineKeyboardBuilder()
        builder.button(text="✅ Без сахара", callback_data="sugar_yes")
        builder.button(text="❌ Ел(а) сахар", callback_data="sugar_no")
        await message.answer("🍭 Сегодня без сахара?", reply_markup=builder.as_markup())
        await state.set_state(ReportStates.sugar)
    except ValueError:
        await message.answer("❗ Введите число шагов (например: 10000).")


@router.callback_query(ReportStates.sugar, F.data.in_({"sugar_yes", "sugar_no"}))
async def process_sugar(callback: CallbackQuery, state: FSMContext):
    sugar_free = callback.data == "sugar_yes"
    data = await state.get_data()

    report_text = (
        f"📘 Страницы: {data['reading']}\n"
        f"🚶 Шаги: {data['steps']}\n"
        f"🍭 Без сахара: {'Да' if sugar_free else 'Нет'}"
    )

    await callback.message.edit_text(
        f"✅ Ваш отчёт сохранён!\n\n{report_text}"
    )

    import aiosqlite
    from db import DB_FILE
    
    # Получаем сохранённый ник пользователя
    user_nick = await get_user_nick(callback.from_user.id)
    if not user_nick:
        await callback.message.answer("❌ Сначала выберите ваш ник командой /start")
        return
    
    async with aiosqlite.connect(DB_FILE) as db:
        await process_submission(
            db=db,
            user_id=callback.from_user.id,
            name=user_nick,
            steps=data["steps"],
            pages=data["reading"],
            no_sugar=sugar_free
        )

    await state.clear()


# --- Обработчик выбора ника ---
@router.callback_query(F.data.startswith("select_nick_"))
async def handle_nick_selection(callback: CallbackQuery, state: FSMContext):
    nick = callback.data.replace("select_nick_", "")
    user_id = callback.from_user.id
    
    # Блокируем выбор Admin для не-админа
    if nick == "Admin" and user_id not in ADMIN_IDS:
        await callback.answer("❌ Этот ник доступен только администратору!", show_alert=True)
        await state.clear()
        return

    # Проверяем, свободен ли ник
    if not await is_nick_available(nick):
        # Проверяем, не пытается ли пользователь выбрать свой же ник
        current_nick = await get_user_nick(user_id)
        if current_nick == nick:
            await callback.answer("✅ Это уже ваш ник!", show_alert=True)
            await state.clear()
            return
        
        # Ник занят другим пользователем
        owner_id = await get_nick_owner(nick)
        await callback.answer(f"❌ Ник '{nick}' уже занят другим участником!", show_alert=True)
        await state.clear()
        return
    
    # Сохраняем выбранный ник
    await save_user_nick(user_id, nick)
    
    await callback.message.edit_text(
        f"✅ Отлично! Теперь вы зарегистрированы как <b>{nick}</b>.\n\n"
        "Каждый день отправляйте отчёт в формате:\n"
        "📘 Прочитано страниц\n🚶 Пройдено шагов\n🚫 No Sugar — без сахара.\n\n"
        "Используйте /report чтобы отправить отчёт пошагово.",
        parse_mode="HTML"
    )
    
    await state.clear()


# --- Команда смены ника ---
@router.message(Command("change_nick"))
@private_only
async def change_nick_cmd(message: Message, state: FSMContext):
    user_id = message.from_user.id
    current_nick = await get_user_nick(user_id)
    
    if not current_nick:
        await message.answer("❌ Сначала выберите ник командой /start")
        return
    
    builder = InlineKeyboardBuilder()
    
    # Получаем занятые ники
    occupied_nicks = set()
    for nick in NICKS:
        if not await is_nick_available(nick):
            occupied_nicks.add(nick)
    
    # Разбиваем ники на группы по 5 для удобства
    for i in range(0, len(NICKS), 5):
        for nick in NICKS[i:i+5]:
            if nick == current_nick:
                # Текущий ник пользователя
                builder.button(text=f"{nick} (ваш)", callback_data=f"select_nick_{nick}")
            elif nick in occupied_nicks:
                # Занятый ник
                builder.button(text=f"{nick} (занят)", callback_data=f"select_nick_{nick}")
            else:
                # Свободный ник
                builder.button(text=nick, callback_data=f"select_nick_{nick}")
        builder.adjust(2)  # 2 кнопки в ряду

    # Добавляем кнопку Admin (выбрать может только администратор)
    admin_button_text = "Admin (только админ)" if message.from_user.id not in ADMIN_IDS else "Admin"
    builder.button(text=admin_button_text, callback_data="select_nick_Admin")
    builder.adjust(2)
    
    occupied_count = len(occupied_nicks)
    total_count = len(NICKS)
    free_count = total_count - occupied_count
    
    await message.answer(
        f"Текущий ник: <b>{current_nick}</b>\n\n"
        f"Выберите новый ник из списка участников:\n"
        f"📊 Свободно: {free_count}/{total_count} ников\n\n"
        f"⚠️ Ники с пометкой '(занят)' уже выбраны другими участниками.",
        reply_markup=builder.as_markup(),
        parse_mode="HTML"
    )
    await state.set_state(NickSelectionStates.waiting_for_nick)


# --- Команда /reports (для админа) ---
@router.message(Command("reports"))
@private_only
async def show_reports(message: Message):
    if message.from_user.id not in ADMIN_IDS:
        return await message.answer("🚫 У вас нет доступа к этой команде.")

    date_str = datetime.now().strftime("%Y-%m-%d")  # Используем ISO формат
    import aiosqlite
    from db import DB_FILE
    
    async with aiosqlite.connect(DB_FILE) as db:
        reports = await get_all_reports_for_date(db, date_str)

    if not reports:
        await message.answer("📭 Сегодня ещё никто не отправил отчёт.")
        return

    formatted = format_report_list(reports)
    await message.answer(f"📅 Отчёты за {date_str}:\n\n{formatted}")


# --- Команда /clear_reports (для админа) ---
@router.message(Command("clear_reports"))
@private_only
async def clear_reports(message: Message):
    if message.from_user.id not in ADMIN_IDS:
        return await message.answer("🚫 У вас нет доступа к этой команде.")

    date_str = datetime.now().strftime("%Y-%m-%d")  # Используем ISO формат
    import aiosqlite
    from db import DB_FILE
    
    async with aiosqlite.connect(DB_FILE) as db:
        await delete_all_reports_for_date(db, date_str)
        await db.commit()
    await message.answer(f"🗑️ Все отчёты за {date_str} удалены.")
