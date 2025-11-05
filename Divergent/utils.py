from datetime import date
import aiosqlite
from config import START_DATE, MIN_PAGES, MIN_STEPS, MIN_STEPS_REDUCED, REDUCED_STEPS_PARTICIPANTS
from db import get_report, upsert_report, ensure_penalty_row, update_penalty, get_penalty


# ---------- Общие утилиты ----------

def get_min_steps_for_participant(name: str) -> int:
    """Возвращает минимальное количество шагов для участника."""
    return MIN_STEPS_REDUCED if name in REDUCED_STEPS_PARTICIPANTS else MIN_STEPS

def day_number_for_date(target_date: date):
    """Возвращает номер дня челленджа относительно START_DATE."""
    return (target_date - START_DATE).days + 1


def today_iso() -> str:
    """Текущая дата в ISO-формате."""
    return date.today().isoformat()


def format_report_row(name: str, pages: int, ns_bool: bool, steps: int) -> str:
    """Форматирует одну строку отчёта с 🚩, если не выполнена норма."""
    parts = []
    rpart = f"R - {pages}"
    if pages < MIN_PAGES:
        rpart += " 🚩"
    parts.append(rpart)

    ns_part = "NS" if ns_bool else "NS - 🚩"
    parts.append(ns_part)

    # Разделяем тысячи пробелом и проверяем индивидуальный минимум
    min_steps = get_min_steps_for_participant(name)
    ap = f"A - {steps:,}".replace(",", " ")
    if steps < min_steps:
        ap += " 🚩"
    parts.append(ap)

    return ", ".join(parts)


# ---------- Основная логика обработки отчёта ----------

async def process_submission(db: aiosqlite.Connection, user_id: int, name: str, steps: int, pages: int, no_sugar: bool):
    """
    Обрабатывает ежедневный отчёт участника:
    - Проверяет, выполнены ли нормы.
    - Обновляет флаги штрафов (🚩).
    - При достижении 3 нарушений деактивирует участника.
    """
    date_iso = today_iso()
    await ensure_penalty_row(db, name)

    old = await get_report(db, user_id, date_iso)
    old_steps = old[2] if old else None
    old_pages = old[3] if old else None
    old_ns = bool(old[4]) if old else None

    r_delta = a_delta = ns_delta = 0

    # --- Проверяем страницы (R)
    old_bad_r = (old_pages is not None and old_pages < MIN_PAGES)
    new_bad_r = (pages < MIN_PAGES)
    if old_pages is None:
        if new_bad_r:
            r_delta += 1
    else:
        if old_bad_r and not new_bad_r:
            r_delta -= 1
        elif not old_bad_r and new_bad_r:
            r_delta += 1

    # --- Проверяем шаги (A) с индивидуальным минимумом
    min_steps = get_min_steps_for_participant(name)
    old_bad_a = (old_steps is not None and old_steps < min_steps)
    new_bad_a = (steps < min_steps)
    if old_steps is None:
        if new_bad_a:
            a_delta += 1
    else:
        if old_bad_a and not new_bad_a:
            a_delta -= 1
        elif not old_bad_a and new_bad_a:
            a_delta += 1

    # --- Проверяем No Sugar
    old_bad_ns = (old_ns is not None and old_ns is False)
    new_bad_ns = (not no_sugar)
    if old_ns is None:
        if new_bad_ns:
            ns_delta += 1
    else:
        if old_bad_ns and not new_bad_ns:
            ns_delta -= 1
        elif not old_bad_ns and new_bad_ns:
            ns_delta += 1

    # --- Применяем штрафы
    if r_delta or a_delta or ns_delta:
        await update_penalty(db, name, r_delta=r_delta, a_delta=a_delta, ns_delta=ns_delta)

    # --- Обновляем отчёт за день
    await upsert_report(db, user_id, name, steps, pages, 1 if no_sugar else 0, date_iso)

    # --- Проверяем статус участника
    row = await get_penalty(db, name)
    if row is None:
        r_flags = a_flags = ns_flags = active = 0
    else:
        _, r_flags, a_flags, ns_flags, active = row

    just_deactivated = False
    if active == 1 and (r_flags >= 3 or a_flags >= 3 or ns_flags >= 3):
        await update_penalty(db, name, set_active=False)
        just_deactivated = True
        active = 0

    await db.commit()

    return {
        "old": {"steps": old_steps, "pages": old_pages, "ns": old_ns},
        "deltas": {"r_delta": r_delta, "a_delta": a_delta, "ns_delta": ns_delta},
        "penalties": {"r_flags": r_flags, "a_flags": a_flags, "ns_flags": ns_flags, "active": active},
        "deactivated_now": just_deactivated
    }


# ---------- Форматирование данных ----------

def format_penalty_status(name: str, r: int, a: int, ns: int, active: int) -> str:
    """Форматирует статус штрафов для команды /status."""
    status = "🟢 Активен" if active else "🔴 Деактивирован"
    return f"{name}: R🚩={r}, A🚩={a}, NS🚩={ns} — {status}"


def format_report_list(reports: list) -> str:
    """Форматирует список отчётов (для /reports)."""
    if not reports:
        return "📭 Нет отчётов за этот день."

    lines = []
    for idx, (user_id, username, steps, pages, sugar_free) in enumerate(reports, start=1):
        ns_symbol = "✅" if sugar_free else "❌"
        line = f"{idx}. {username}: 📘 {pages} стр. | 🚶 {steps:,} | 🍭 {ns_symbol}"
        lines.append(line)

    return "\n".join(lines)
