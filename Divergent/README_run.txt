1) Создайте виртуальное окружение и установите зависимости:
   python -m venv venv
   source venv/bin/activate  # Linux/macOS
   venv\Scripts\activate     # Windows
   pip install -r requirements.txt

2) Настройте переменные окружения:
   - Скопируйте env.example в .env
   - Заполните BOT_TOKEN (от BotFather)
   - Заполните ADMIN_ID (ваш Telegram ID)
   - Заполните GROUP_CHAT_ID (если хотите, чтобы сообщения в группу)
   - Или отредактируйте config.py напрямую

3) Запустите бота:
   python main.py

4) Тестирование:
   - В личке: /start -> выбрать ник -> /report -> ввести шаги -> страницы -> выбрать NoSugar
   - В группе: бот будет отправлять утро/вечер/итог по расписанию (timezone Asia/Almaty)

5) Логи: в консоли будут ошибки/информативные вещи. Если бот не отправляет в группу — проверьте GROUP_CHAT_ID и права бота.
