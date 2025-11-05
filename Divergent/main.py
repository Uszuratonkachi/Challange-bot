import asyncio
from aiogram import Bot, Dispatcher, types, F
from aiogram.client.default import DefaultBotProperties
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.enums import ChatType
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
import aiosqlite
from datetime import date

from db import (
    init_db,
    get_all_reports_for_date,
    delete_all_reports_for_date,
    DB_FILE,
    get_penalty,
    update_penalty,
)
from handlers import router
from utils import format_report_row, day_number_for_date
from config import (
    BOT_TOKEN,
    GROUP_CHAT_ID,
    MORNING_TIME,
    EVENING_TIME,
    REPORT_TIME,
    SCHEDULER_TZ,
    START_DATE,
    ADMIN_ID,
    ADMIN_IDS,
    NICKS,
    PARTICIPANT_NUMBERS,
    REDUCED_STEPS_PARTICIPANTS,
)

# --- Utility ---
def compute_day_number():
    return day_number_for_date(date.today())

async def format_full_report(db: aiosqlite.Connection, submitted_reports: list, header: str) -> str:
    """Формирует полный отчёт со всеми участниками, включая тех, кто не сдал отчёт."""
    from db import get_penalty
    
    # Создаем словарь сданных отчётов {ник: (steps, pages, no_sugar)}
    submitted_dict = {}
    for user_id, name, steps, pages, no_sugar in submitted_reports:
        submitted_dict[name] = (steps, pages, bool(no_sugar))
    
    parts = [header]
    
    # Проходим по всем участникам в порядке их номеров
    for nick in NICKS:
        participant_num = PARTICIPANT_NUMBERS[nick]
        
        if nick in submitted_dict:
            # Участник сдал отчёт
            steps, pages, no_sugar = submitted_dict[nick]
            line = f"{participant_num}. {nick}: {format_report_row(nick, pages, no_sugar, steps)}"
        else:
            # Участник НЕ сдал отчёт
            penalty_row = await get_penalty(db, nick)
            is_inactive = bool(penalty_row and penalty_row[4] == 0)
            if is_inactive:
                # Дисквалифицированный участник — белые флаги
                line = f"{participant_num}. {nick}: R - 🏳️, NS - 🏳️, A - 🏳️"
            else:
                # Любой активный участник без отчёта — красные флаги
                line = f"{participant_num}. {nick}: R - 🚩, NS - 🚩, A - 🚩"
        
        parts.append(line)
    
    # Добавляем статистику
    submitted_count = len(submitted_reports)
    total_count = len(NICKS)
    parts.append(f"\n📊 Статистика: {submitted_count}/{total_count} сдали отчёт")
    
    return "\n".join(parts)


# --- Daily messages ---
async def send_morning(bot: Bot):
    text = "🌞 Доброе утро, Divergents! Удачи всем на челлендже 💪 Не забывайте про шаги, книги и no sugar!"
    try:
        await bot.send_message(GROUP_CHAT_ID, text)
    except Exception as e:
        print("Failed to send morning message:", e)


async def send_evening(bot: Bot):
    text = "⏰ Напоминание: отправьте свой отчёт до полуночи в личку боту!"
    try:
        await bot.send_message(GROUP_CHAT_ID, text)
    except Exception as e:
        print("Failed to send evening message:", e)


async def send_daily_report(bot: Bot):
    """Автоматический отчёт в 00:05 - ОЧИЩАЕТ БД после отправки!"""
    date_iso = date.today().isoformat()
    async with aiosqlite.connect(DB_FILE) as db:
        rows = await get_all_reports_for_date(db, date_iso)
        day_num = compute_day_number()
        header = f"📊 День {day_num} — Отчёт Team Divergents\n"
        
        # Формируем полный отчёт со всеми участниками
        txt = await format_full_report(db, rows, header)
        await bot.send_message(GROUP_CHAT_ID, txt)

        # ВАЖНО: Автоматический отчёт очищает БД
        await delete_all_reports_for_date(db, date_iso)
        await db.commit()


# --- Admin commands ---
async def setup_admin_commands(dp: Dispatcher, bot: Bot):
    # Проверка прав
    def admin_only(func):
        async def wrapper(message: types.Message, *args, **kwargs):
            if message.from_user.id not in ADMIN_IDS:
                await message.answer("⛔ У вас нет прав для этой команды.")
                return
            return await func(message, *args, **kwargs)
        return wrapper


    @dp.message(F.text == "/status")
    @admin_only
    async def show_status(message: types.Message, *args, **kwargs):
        # Проверяем, что команда в личном чате
        if message.chat.type != ChatType.PRIVATE:
            await message.answer("❌ Эта команда работает только в личных сообщениях с ботом!")
            return
        async with aiosqlite.connect(DB_FILE) as db:
            text_lines = ["📋 <b>Статус участников</b>\n"]
            for name in NICKS:
                row = await get_penalty(db, name)
                if not row:
                    continue
                _, r_flags, a_flags, ns_flags, active = row
                status = "🟢 Активен" if active else "🔴 Неактивен"
                text_lines.append(
                    f"<b>{name}</b>: R🚩={r_flags}, A🚩={a_flags}, NS🚩={ns_flags} — {status}"
                )
            await message.answer("\n".join(text_lines))

    @dp.message(F.text.startswith("/undeactivate"))
    @admin_only
    async def undeactivate_user(message: types.Message, *args, **kwargs):
        # Проверяем, что команда в личном чате
        if message.chat.type != ChatType.PRIVATE:
            await message.answer("❌ Эта команда работает только в личных сообщениях с ботом!")
            return
        parts = message.text.split(maxsplit=1)
        if len(parts) < 2:
            await message.answer("⚠️ Использование: /undeactivate &lt;ник&gt;")
            return
        name = parts[1].strip()
        async with aiosqlite.connect(DB_FILE) as db:
            await update_penalty(db, name, set_active=True)
            await db.commit()
        await message.answer(f"✅ Участник <b>{name}</b> снова активен!")

    @dp.message(F.text.startswith("/deactivate"))
    @admin_only
    async def deactivate_user(message: types.Message, *args, **kwargs):
        # Проверяем, что команда в личном чате
        if message.chat.type != ChatType.PRIVATE:
            await message.answer("❌ Эта команда работает только в личных сообщениях с ботом!")
            return
        parts = message.text.split(maxsplit=1)
        if len(parts) < 2:
            await message.answer("⚠️ Использование: /deactivate &lt;ник&gt;")
            return
        name = parts[1].strip()
        async with aiosqlite.connect(DB_FILE) as db:
            await update_penalty(db, name, set_active=False)
            await db.commit()
        await message.answer(f"🏳️ Участник <b>{name}</b> деактивирован!")

    @dp.message(F.text == "/result")
    @admin_only
    async def result_private(message: types.Message, *args, **kwargs):
        """Отправляет отчёт админу в личку (без постинга в чат)."""
        # Проверяем, что команда в личном чате
        if message.chat.type != ChatType.PRIVATE:
            await message.answer("❌ Эта команда работает только в личных сообщениях с ботом!")
            return
        date_iso = date.today().isoformat()
        async with aiosqlite.connect(DB_FILE) as db:
            rows = await get_all_reports_for_date(db, date_iso)
            day_num = compute_day_number()
            header = f"📊 День {day_num} — Отчёт Team Divergents\n"
            if not rows:
                await message.answer(header + "\nНет отчётов за сегодня.")
                return

            parts = [header]
            for idx, (user_id, name, steps, pages, no_sugar) in enumerate(rows, start=1):
                line = f"{idx}. {name}: {format_report_row(name, pages, bool(no_sugar), steps)}"
                parts.append(line)
            txt = "\n".join(parts)
            await message.answer(txt)

    @dp.message(F.text == "/send_to_group")
    @admin_only
    async def send_result_to_group(message: types.Message, *args, **kwargs):
        """Отправляет отчёт в группу вручную (без очистки БД)."""
        # Проверяем, что команда в личном чате
        if message.chat.type != ChatType.PRIVATE:
            await message.answer("❌ Эта команда работает только в личных сообщениях с ботом!")
            return
        await message.answer("⏳ Формирую отчёт для группы...")
        date_iso = date.today().isoformat()
        async with aiosqlite.connect(DB_FILE) as db:
            rows = await get_all_reports_for_date(db, date_iso)
            day_num = compute_day_number()
            header = f"📊 День {day_num} — Отчёт Team Divergents\n"
            
            # Формируем полный отчёт со всеми участниками
            txt = await format_full_report(db, rows, header)
            await bot.send_message(GROUP_CHAT_ID, txt)
            await message.answer("✅ Отчёт отправлен в группу.")

    # --- Тестовые команды для проверки расписания ---
    @dp.message(F.text == "/test_morning")
    @admin_only
    async def test_morning_message(message: types.Message, *args, **kwargs):
        """Тестирует утреннее сообщение."""
        # Проверяем, что команда в личном чате
        if message.chat.type != ChatType.PRIVATE:
            await message.answer("❌ Эта команда работает только в личных сообщениях с ботом!")
            return
        await message.answer("🧪 Тестирую утреннее сообщение...")
        try:
            await send_morning(bot)
            await message.answer("✅ Утреннее сообщение отправлено в группу!")
        except Exception as e:
            await message.answer(f"❌ Ошибка: {e}")

    @dp.message(F.text == "/test_evening")
    @admin_only
    async def test_evening_message(message: types.Message, *args, **kwargs):
        """Тестирует вечернее сообщение."""
        # Проверяем, что команда в личном чате
        if message.chat.type != ChatType.PRIVATE:
            await message.answer("❌ Эта команда работает только в личных сообщениях с ботом!")
            return
        await message.answer("🧪 Тестирую вечернее сообщение...")
        try:
            await send_evening(bot)
            await message.answer("✅ Вечернее сообщение отправлено в группу!")
        except Exception as e:
            await message.answer(f"❌ Ошибка: {e}")

    @dp.message(F.text == "/test_report")
    @admin_only
    async def test_daily_report(message: types.Message, *args, **kwargs):
        """Тестирует ежедневный отчёт (БЕЗ очистки БД)."""
        # Проверяем, что команда в личном чате
        if message.chat.type != ChatType.PRIVATE:
            await message.answer("❌ Эта команда работает только в личных сообщениях с ботом!")
            return
        await message.answer("🧪 Тестирую ежедневный отчёт...")
        try:
            date_iso = date.today().isoformat()
            async with aiosqlite.connect(DB_FILE) as db:
                rows = await get_all_reports_for_date(db, date_iso)
                day_num = compute_day_number()
                header = f"📊 День {day_num} — Отчёт Team Divergents (ТЕСТ)\n"
                
                # Формируем полный отчёт со всеми участниками
                txt = await format_full_report(db, rows, header)
                await bot.send_message(GROUP_CHAT_ID, txt)
                await message.answer("✅ Тестовый отчёт отправлен в группу!")
        except Exception as e:
            await message.answer(f"❌ Ошибка: {e}")

    @dp.message(F.text == "/scheduler_info")
    @admin_only
    async def show_scheduler_info(message: types.Message, *args, **kwargs):
        """Показывает информацию о расписании."""
        # Проверяем, что команда в личном чате
        if message.chat.type != ChatType.PRIVATE:
            await message.answer("❌ Эта команда работает только в личных сообщениях с ботом!")
            return
        from datetime import datetime, timezone
        import pytz
        
        # Текущее время в разных зонах
        utc_now = datetime.now(timezone.utc)
        almaty_tz = pytz.timezone('Asia/Almaty')
        almaty_now = utc_now.astimezone(almaty_tz)
        
        info = f"""
🕐 Информация о расписании:

🌍 Временная зона: {SCHEDULER_TZ}
📅 Текущее время в Алматы: {almaty_now.strftime('%H:%M:%S %d.%m.%Y')}
📅 Текущее время UTC: {utc_now.strftime('%H:%M:%S %d.%m.%Y')}

⏰ Расписание:
🌅 Утреннее сообщение: {MORNING_TIME}
🌆 Вечернее сообщение: {EVENING_TIME}
📊 Автоматический отчёт: {REPORT_TIME}

📋 Следующие запуски:
🌅 Утро: завтра в {MORNING_TIME}
🌆 Вечер: сегодня в {EVENING_TIME}
📊 Отчёт: завтра в {REPORT_TIME}

💬 GROUP_CHAT_ID: {GROUP_CHAT_ID}
        """
        await message.answer(info)

    @dp.message(F.text == "/nicks_status")
    @admin_only
    async def show_nicks_status(message: types.Message, *args, **kwargs):
        """Показывает статус всех ников."""
        # Проверяем, что команда в личном чате
        if message.chat.type != ChatType.PRIVATE:
            await message.answer("❌ Эта команда работает только в личных сообщениях с ботом!")
            return
        import aiosqlite
        from db import DB_FILE
        
        async with aiosqlite.connect(DB_FILE) as db:
            # Получаем все занятые ники
            cur = await db.execute("SELECT nick, user_id FROM user_nicks")
            occupied = await cur.fetchall()
            await cur.close()
            
            occupied_nicks = {nick: user_id for nick, user_id in occupied}
            
            # Формируем список
            lines = ["📋 Статус ников участников:\n"]
            
            for nick in NICKS:
                if nick in occupied_nicks:
                    user_id = occupied_nicks[nick]
                    lines.append(f"🔴 {nick} - занят (ID: {user_id})")
                else:
                    lines.append(f"🟢 {nick} - свободен")
            
            occupied_count = len(occupied_nicks)
            total_count = len(NICKS)
            free_count = total_count - occupied_count
            
            lines.append(f"\n📊 Статистика: {occupied_count}/{total_count} занято, {free_count} свободно")
            
            # Разбиваем на части, если сообщение слишком длинное
            text = "\n".join(lines)
            if len(text) > 4000:
                # Отправляем по частям
                for i in range(0, len(lines), 20):
                    part = "\n".join(lines[i:i+20])
                    await message.answer(part)
            else:
                await message.answer(text)

    @dp.message(F.text == "/reduced_steps")
    @admin_only
    async def show_reduced_steps(message: types.Message, *args, **kwargs):
        """Показывает список участников с уменьшенным минимумом шагов."""
        if message.chat.type != ChatType.PRIVATE:
            await message.answer("❌ Эта команда работает только в личных сообщениях с ботом!")
            return
        
        if not REDUCED_STEPS_PARTICIPANTS:
            await message.answer("📝 Список участников с уменьшенным минимумом (5000 шагов) пуст.")
        else:
            text = "📝 Участники с уменьшенным минимумом (5000 шагов):\n\n"
            for nick in REDUCED_STEPS_PARTICIPANTS:
                text += f"• {nick}\n"
            await message.answer(text)

    @dp.message(F.text.startswith("/add_reduced"))
    @admin_only
    async def add_reduced_steps(message: types.Message, *args, **kwargs):
        """Добавляет участника в список с уменьшенным минимумом."""
        if message.chat.type != ChatType.PRIVATE:
            await message.answer("❌ Эта команда работает только в личных сообщениях с ботом!")
            return
        
        parts = message.text.split(maxsplit=1)
        if len(parts) < 2:
            await message.answer("⚠️ Использование: /add_reduced &lt;ник&gt;")
            return
        
        name = parts[1].strip()
        if name not in NICKS:
            await message.answer(f"❌ Участник '{name}' не найден в списке.")
            return
        
        if name in REDUCED_STEPS_PARTICIPANTS:
            await message.answer(f"ℹ️ Участник '{name}' уже в списке с уменьшенным минимумом.")
        else:
            REDUCED_STEPS_PARTICIPANTS.append(name)
            await message.answer(f"✅ Участник '{name}' добавлен в список (минимум 5000 шагов).")

    @dp.message(F.text.startswith("/remove_reduced"))
    @admin_only
    async def remove_reduced_steps(message: types.Message, *args, **kwargs):
        """Удаляет участника из списка с уменьшенным минимумом."""
        if message.chat.type != ChatType.PRIVATE:
            await message.answer("❌ Эта команда работает только в личных сообщениях с ботом!")
            return
        
        parts = message.text.split(maxsplit=1)
        if len(parts) < 2:
            await message.answer("⚠️ Использование: /remove_reduced &lt;ник&gt;")
            return
        
        name = parts[1].strip()
        if name not in REDUCED_STEPS_PARTICIPANTS:
            await message.answer(f"ℹ️ Участник '{name}' не в списке с уменьшенным минимумом.")
        else:
            REDUCED_STEPS_PARTICIPANTS.remove(name)
            await message.answer(f"✅ Участник '{name}' удалён из списка (минимум 10000 шагов).")

    @dp.message(F.text == "/list_participants")
    @admin_only
    async def list_participants(message: types.Message, *args, **kwargs):
        """Показывает список всех участников."""
        if message.chat.type != ChatType.PRIVATE:
            await message.answer("❌ Эта команда работает только в личных сообщениях с ботом!")
            return
        
        # Разбиваем список на части по 15 участников для удобства чтения
        lines = ["📋 <b>Список всех участников</b>\n", "Admin (не участвует в отчётах)\n"]
        
        for i, nick in enumerate(NICKS, 1):
            participant_num = PARTICIPANT_NUMBERS[nick]
            reduced = " (5000 шагов)" if nick in REDUCED_STEPS_PARTICIPANTS else ""
            lines.append(f"{participant_num}. {nick}{reduced}")
            
            # Отправляем по частям каждые 15 участников
            if i % 15 == 0:
                await message.answer("\n".join(lines))
                lines = []
        
        # Отправляем оставшихся участников, если есть
        if lines:
            await message.answer("\n".join(lines))
        
        await message.answer(f"\n📊 Всего участников: {len(NICKS)} (плюс Admin)")




# --- Main ---
async def main():
    print("Инициализация бота...")
    
    try:
        print("Инициализация базы данных...")
        await init_db()
        print("База данных инициализирована")
        
        print("Создание бота...")
        bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode="HTML"))
        print("Бот создан")
        
        print("Настройка диспетчера...")
        dp = Dispatcher(storage=MemoryStorage())
        dp.include_router(router)
        print("Диспетчер настроен")
        
        print("Настройка админских команд...")
        await setup_admin_commands(dp, bot)
        print("Админские команды настроены")
        
        print("Настройка планировщика...")
        scheduler = AsyncIOScheduler(timezone=SCHEDULER_TZ)
        hr, mn = MORNING_TIME.split(":")
        scheduler.add_job(lambda: asyncio.create_task(send_morning(bot)), CronTrigger(hour=int(hr), minute=int(mn)))
        hr, mn = EVENING_TIME.split(":")
        scheduler.add_job(lambda: asyncio.create_task(send_evening(bot)), CronTrigger(hour=int(hr), minute=int(mn)))
        hr, mn = REPORT_TIME.split(":")
        scheduler.add_job(lambda: asyncio.create_task(send_daily_report(bot)), CronTrigger(hour=int(hr), minute=int(mn)))
        scheduler.start()
        print("Планировщик запущен")
        
        print("Бот запущен и готов к работе!")
        print("Отправьте /start боту для начала работы")
        print("Нажмите Ctrl+C для остановки")
        
        await dp.start_polling(bot)
        
    except Exception as e:
        print(f"Ошибка при запуске бота: {e}")
        print(f"Тип ошибки: {type(e).__name__}")
        import traceback
        traceback.print_exc()
        raise
    finally:
        print("Закрытие сессии бота...")
        await bot.session.close()
        print("Сессия закрыта")


if __name__ == "__main__":
    print("Проверка конфигурации...")
    print(f"BOT_TOKEN: {'Установлен' if BOT_TOKEN else 'Не установлен'}")
    print(f"ADMIN_IDS: {ADMIN_IDS}")
    print(f"GROUP_CHAT_ID: {GROUP_CHAT_ID}")
    print(f"START_DATE: {START_DATE}")
    print(f"MORNING_TIME: {MORNING_TIME}")
    print(f"EVENING_TIME: {EVENING_TIME}")
    print(f"REPORT_TIME: {REPORT_TIME}")
    print(f"SCHEDULER_TZ: {SCHEDULER_TZ}")
    print()
    
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        print("Бот остановлен пользователем")
    except Exception as e:
        print(f"Критическая ошибка: {e}")
        import traceback
        traceback.print_exc()
