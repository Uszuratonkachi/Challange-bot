# config.py
from datetime import date
import os

# --- Bot settings ---
BOT_TOKEN = os.getenv("BOT_TOKEN", "8290831916:AAFGggRzdcEdaskAQZC9Bqar7amioryuOfc")

# Поддержка нескольких администраторов (через переменную ADMIN_IDS, разделённую запятыми)
ADMIN_IDS = [int(x) for x in os.getenv("ADMIN_IDS", os.getenv("ADMIN_ID", "814820863")).split(",") if x.strip()]
# Для обратной совместимости
ADMIN_ID = ADMIN_IDS[0]

# Fill with your group chat id (for supergroups usually -100...) OR test with your user id
GROUP_CHAT_ID = int(os.getenv("GROUP_CHAT_ID", "-4812610014"))

# --- Challenge settings ---
START_DATE = date(2025, 10, 20)  # запуск челленджа (день 1)
# Времена (Asia/Almaty)
MORNING_TIME = "08:00"
EVENING_TIME = "20:00"
REPORT_TIME = "00:05"  # когда бот шлёт итог и очищает дневные записи

# Нормы
MIN_PAGES = 20
MIN_STEPS = 10000
MIN_STEPS_REDUCED = 5000  # Для участников с особыми требованиями

# Участники с уменьшенным минимумом шагов (5000 вместо 10000)
REDUCED_STEPS_PARTICIPANTS = [
    # Добавьте сюда ники участников с меньшим минимумом
    # Например: "Khaba", "Shka"
]

# Таймзона для APScheduler
SCHEDULER_TZ = "Asia/Almaty"

# Ники участников (как будут отображаться в отчётах)
NICKS = [
"Khaba","Shka","Danday","Baga","Beknazar","Socrates","Zelimkhan","Korzh","МБ",
"Tobi","Önel","Yera","Klo","Tokashi","Marlen","Di","A7","Malike","Bee","Fari",
"Aida","Abdi","Akyerkesha","Haya","Kirill","Gazen","Fazen","Nurs","Aru","Beks"
]

# Создаем словарь номеров участников (ник -> номер)
PARTICIPANT_NUMBERS = {nick: idx + 1 for idx, nick in enumerate(NICKS)}
