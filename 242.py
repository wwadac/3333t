import asyncio
import logging
from pyrogram import Client, filters
from pyrogram.types import Message
from telethon import TelegramClient
from telethon.sessions import StringSession
import sqlite3
import os

# Настройка логирования
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Конфигурация
API_ID = '29385016'  # Получите на my.telegram.org
API_HASH = '3c57df8805ab5de5a23a032ed39b9af9'  # Получите на my.telegram.org
BOT_TOKEN = '8324933170:AAFatQ1T42ZJ70oeWS2UJkcXFeiwUFCIXAk'  # Получите у @BotFather

# Инициализация Pyrogram бота
bot = Client("auth_bot", api_id=API_ID, api_hash=API_HASH, bot_token=BOT_TOKEN)

# База данных для хранения сессий
def init_db():
    conn = sqlite3.connect('sessions.db')
    cursor = conn.cursor()
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS user_sessions (
            user_id INTEGER PRIMARY KEY,
            session_string TEXT,
            phone_number TEXT,
            is_authenticated BOOLEAN DEFAULT FALSE
        )
    ''')
    conn.commit()
    conn.close()

init_db()

def save_session(user_id, session_string, phone_number):
    conn = sqlite3.connect('sessions.db')
    cursor = conn.cursor()
    cursor.execute('''
        INSERT OR REPLACE INTO user_sessions 
        (user_id, session_string, phone_number, is_authenticated) 
        VALUES (?, ?, ?, ?)
    ''', (user_id, session_string, phone_number, True))
    conn.commit()
    conn.close()

def get_session(user_id):
    conn = sqlite3.connect('sessions.db')
    cursor = conn.cursor()
    cursor.execute('SELECT session_string FROM user_sessions WHERE user_id = ?', (user_id,))
    result = cursor.fetchone()
    conn.close()
    return result[0] if result else None

# Команда старт
@bot.on_message(filters.command("start"))
async def start_command(client: Client, message: Message):
    await message.reply_text(
        "👋 Привет! Я бот для авторизации в Telegram аккаунте.\n\n"
        "📱 Для начала авторизации используйте команду /auth\n"
        "📤 Для отправки сообщения используйте /send\n"
        "ℹ️ Для проверки статуса используйте /status"
    )

# Команда авторизации
@bot.on_message(filters.command("auth"))
async def auth_command(client: Client, message: Message):
    user_id = message.from_user.id
    
    # Проверяем, не авторизован ли пользователь уже
    session = get_session(user_id)
    if session:
        await message.reply_text("✅ Вы уже авторизованы!")
        return
    
    await message.reply_text(
        "🔐 Процесс авторизации:\n\n"
        "1. Отправьте мне свой номер телефона в формате +79123456789\n"
        "2. Я пришлю вам код подтверждения\n"
        "3. Отправьте мне полученный код\n\n"
        "📞 Отправьте ваш номер телефона:"
    )

# Обработка номера телефона
@bot.on_message(filters.text & filters.private & ~filters.command)
async def handle_phone_number(client: Client, message: Message):
    user_id = message.from_user.id
    text = message.text
    
    # Проверяем, является ли текст номером телефона
    if text.startswith('+') and text[1:].isdigit() and len(text) > 5:
        await process_phone_number(user_id, text, message)
    elif text.isdigit() and len(text) == 5:  # Код подтверждения
        await process_verification_code(user_id, text, message)
    else:
        await message.reply_text("❌ Пожалуйста, отправьте номер телефона в формате +79123456789")

async def process_phone_number(user_id, phone_number, message: Message):
    try:
        # Создаем временную сессию для авторизации
        client = TelegramClient(StringSession(), API_ID, API_HASH)
        
        await client.connect()
        
        # Отправляем код подтверждения
        sent_code = await client.send_code_request(phone_number)
        
        # Сохраняем временные данные
        temp_data = {
            'phone_number': phone_number,
            'phone_code_hash': sent_code.phone_code_hash,
            'client': client
        }
        
        # Сохраняем в глобальную переменную (в реальном проекте используйте БД)
        global temp_sessions
        temp_sessions[user_id] = temp_data
        
        await message.reply_text(
            "📲 Код подтверждения отправлен!\n\n"
            "🔢 Пожалуйста, отправьте мне 5-значный код, который вы получили в Telegram:"
        )
        
    except Exception as e:
        logger.error(f"Error sending code: {e}")
        await message.reply_text("❌ Ошибка при отправке кода. Попробуйте позже.")

async def process_verification_code(user_id, code, message: Message):
    global temp_sessions
    
    if user_id not in temp_sessions:
        await message.reply_text("❌ Сначала отправьте номер телефона!")
        return
    
    temp_data = temp_sessions[user_id]
    
    try:
        # Авторизуем пользователя
        await temp_data['client'].sign_in(
            phone=temp_data['phone_number'],
            code=code,
            phone_code_hash=temp_data['phone_code_hash']
        )
        
        # Получаем строку сессии
        session_string = temp_data['client'].session.save()
        
        # Сохраняем сессию в базу данных
        save_session(user_id, session_string, temp_data['phone_number'])
        
        # Закрываем временного клиента
        await temp_data['client'].disconnect()
        
        # Удаляем временные данные
        del temp_sessions[user_id]
        
        await message.reply_text("✅ Авторизация успешна! Теперь вы можете управлять своим аккаунтом.")
        
    except Exception as e:
        logger.error(f"Error during verification: {e}")
        await message.reply_text("❌ Ошибка авторизации. Проверьте код и попробуйте снова.")

# Команда отправки сообщения
@bot.on_message(filters.command("send"))
async def send_message_command(client: Client, message: Message):
    user_id = message.from_user.id
    
    session_string = get_session(user_id)
    if not session_string:
        await message.reply_text("❌ Сначала авторизуйтесь с помощью /auth")
        return
    
    # Разбиваем команду: /send номер_телефона текст_сообщения
    try:
        parts = message.text.split(' ', 2)
        if len(parts) < 3:
            await message.reply_text(
                "📝 Формат команды:\n"
                "/send номер_телефона текст_сообщения\n\n"
                "Пример:\n"
                "/send +79123456789 Привет! Это тестовое сообщение"
            )
            return
        
        target_phone = parts[1]
        message_text = parts[2]
        
        await message.reply_text("⏳ Отправляю сообщение...")
        
        # Отправляем сообщение через авторизованного клиента
        await send_message_via_session(session_string, target_phone, message_text, user_id)
        
        await message.reply_text("✅ Сообщение отправлено!")
        
    except Exception as e:
        logger.error(f"Error sending message: {e}")
        await message.reply_text("❌ Ошибка при отправке сообщения")

async def send_message_via_session(session_string, target_phone, text, user_id):
    """Отправка сообщения через сохраненную сессию"""
    try:
        client = TelegramClient(StringSession(session_string), API_ID, API_HASH)
        await client.connect()
        
        # Отправляем сообщение
        await client.send_message(target_phone, text)
        
        await client.disconnect()
        
    except Exception as e:
        logger.error(f"Error in send_message_via_session: {e}")
        raise e

# Команда проверки статуса
@bot.on_message(filters.command("status"))
async def status_command(client: Client, message: Message):
    user_id = message.from_user.id
    
    session_string = get_session(user_id)
    if session_string:
        await message.reply_text("✅ Статус: Авторизован\nВы можете отправлять сообщения!")
    else:
        await message.reply_text("❌ Статус: Не авторизован\nИспользуйте /auth для авторизации")

# Глобальная переменная для временных сессий
temp_sessions = {}

# Запуск бота
if __name__ == "__main__":
    print("🤖 Бот запускается...")
    bot.run()