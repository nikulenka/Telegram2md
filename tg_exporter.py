import os
import sys
import json
import asyncio
import re
from datetime import datetime, timedelta, timezone
from telethon import TelegramClient, events, errors
from telethon.tl.types import Channel, Chat, User
from dotenv import load_dotenv
from tqdm import tqdm

# Определение базового пути (папка, где лежит скрипт или EXE)
if getattr(sys, 'frozen', False):
    # Если запущено как скомпилированный файл
    BASE_DIR = os.path.dirname(sys.executable)
else:
    # Если запущено как обычный .py скрипт
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Загрузка переменных окружения из файла рядом с исполняемым файлом
load_dotenv(os.path.join(BASE_DIR, '.env'))

API_ID = os.getenv('API_ID')
API_HASH = os.getenv('API_HASH')
PHONE = os.getenv('PHONE')

# Загрузка конфигурации
def load_config():
    config_path = os.path.join(BASE_DIR, 'config.json')
    default_config = {
        "export_path": "exports", 
        "days_back": 7,
        "tracked_chats": [] # Список объектов {"id": int, "name": "str"}
    }
    if os.path.exists(config_path):
        try:
            with open(config_path, 'r', encoding='utf-8') as f:
                config = json.load(f)
                # Гарантируем наличие всех полей
                for key, value in default_config.items():
                    if key not in config:
                        config[key] = value
                return config
        except Exception:
            return default_config
    return default_config

def save_config(config):
    config_path = os.path.join(BASE_DIR, 'config.json')
    with open(config_path, 'w', encoding='utf-8') as f:
        json.dump(config, f, indent=4, ensure_ascii=False)

CONFIG = load_config()
EXPORT_PATH = os.path.join(BASE_DIR, CONFIG.get('export_path', 'exports'))
DAYS_BACK = CONFIG.get('days_back', 7)
TRACKED_CHATS = CONFIG.get('tracked_chats', [])

# Создание папки для экспорта
if not os.path.exists(EXPORT_PATH):
    os.makedirs(EXPORT_PATH)

def clean_filename(name):
    """Очистка имени файла от запрещенных символов."""
    return re.sub(r'[\\/*?:"<>|]', "", name)

async def get_active_chats(client, days, tracked_chats_list):
    """Поиск активных чатов за последние N дней + чаты из конфига."""
    print(f"🔍 Поиск активных чатов за последние {days} дней и проверка отслеживаемых...")
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    
    tracked_ids = {item['id'] for item in tracked_chats_list}
    found_dialogs = []
    
    async for dialog in client.iter_dialogs():
        entity = dialog.entity
        is_valid = False
        
        # 1. Проверяем, есть ли чат в списке отслеживаемых
        if dialog.id in tracked_ids:
            is_valid = True
        else:
            # 2. Если нет в конфиге, проверяем на активность и тип (фильтрация)
            if dialog.date >= cutoff:
                if isinstance(entity, User):
                    if not entity.bot and not entity.is_self:
                        is_valid = True
                elif isinstance(entity, Chat):
                    is_valid = True
                elif isinstance(entity, Channel):
                    if not entity.broadcast:
                        if entity.megagroup and not entity.username:
                            is_valid = True
        
        if is_valid:
            found_dialogs.append(dialog)
            
    return found_dialogs

def parse_selection(user_input, total_count):
    """Парсинг ввода пользователя (all, +, -)."""
    user_input = user_input.strip().lower()
    
    if not user_input:
        return []
    
    if user_input == 'all':
        return list(range(total_count))
    
    # Обработка +(1, 2, 3) или -(1, 2, 3)
    match = re.match(r'^([+-])\s*\((.*)\)$', user_input)
    if match:
        sign = match.group(1)
        nums_str = match.group(2)
        try:
            indices = [int(n.strip()) for n in nums_str.split(',') if n.strip().isdigit()]
            indices = [i for i in indices if 0 <= i < total_count]
            
            if sign == '+':
                return indices
            else:
                return [i for i in range(total_count) if i not in indices]
        except ValueError:
            return []
            
    # Обработка просто списка чисел через запятую: 0, 2, 5
    try:
        indices = [int(n.strip()) for n in user_input.split(',') if n.strip().isdigit()]
        return [i for i in indices if 0 <= i < total_count]
    except ValueError:
        return []

async def export_chat_to_md(client, dialog, days):
    """Экспорт сообщений чата в Markdown файл."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    chat_name = dialog.name or "Unknown Chat"
    safe_name = clean_filename(chat_name)
    date_str = datetime.now().strftime("%Y-%m-%d")
    filename = f"[{date_str}] {safe_name}.md"
    filepath = os.path.join(EXPORT_PATH, filename)
    
    messages_to_write = []
    
    print(f"\n📦 Выгрузка: {chat_name}")
    pbar = tqdm(desc="Прогресс", unit="сообщ")
    
    async for message in client.iter_messages(dialog, offset_date=datetime.now(timezone.utc)):
        if message.date < cutoff:
            break
            
        pbar.update(1)
        
        # Пропускаем сервисные сообщения
        if not message.message and not message.media:
            continue
            
        sender = await message.get_sender()
        sender_name = "Unknown"
        if isinstance(sender, User):
            sender_name = f"{sender.first_name or ''} {sender.last_name or ''}".strip() or sender.username or "User"
        elif isinstance(sender, (Chat, Channel)):
            sender_name = sender.title
            
        msg_time = message.date.astimezone().strftime("%H:%M")
        msg_text = message.message or ""
        
        # Обработка Reply
        reply_info = ""
        if message.is_reply:
            reply = await message.get_reply_message()
            if reply:
                reply_text = (reply.message[:50] + "...") if reply.message and len(reply.message) > 50 else (reply.message or "[Медиа]")
                reply_info = f"> В ответ на: {reply_text}\n"
        
        # Форматирование
        formatted_msg = f"**[{msg_time}] {sender_name}:**\n{reply_info}{msg_text}\n---\n"
        messages_to_write.append(formatted_msg)

    pbar.close()

    if messages_to_write:
        # Пишем в обратном порядке (хронологическом)
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(f"# {chat_name}\n\n")
            for msg in reversed(messages_to_write):
                f.write(msg + "\n")
        return len(messages_to_write)
    return 0

async def main():
    if not all([API_ID, API_HASH, PHONE]):
        print("❌ ОШИБКА: API_ID, API_HASH или PHONE не найдены в .env")
        print("Создайте файл .env на основе .env.example")
        return

    session_path = os.path.join(BASE_DIR, 'session_name')
    client = TelegramClient(session_path, API_ID, API_HASH)
    
    try:
        await client.start(phone=PHONE)
        
        active_dialogs = await get_active_chats(client, DAYS_BACK, TRACKED_CHATS)
        
        if not active_dialogs:
            print(f"Никакой активности за последние {DAYS_BACK} дней не найдено и список отслеживаемых пуст.")
            return

        print("\n📋 СПИСОК ДОСТУПНЫХ ЧАТОВ (Отслеживаемые + Активные):")
        for i, dialog in enumerate(active_dialogs):
            # Пометка, если чат уже в отслеживаемых
            is_tracked = any(item['id'] == dialog.id for item in TRACKED_CHATS)
            tag = "[📌]" if is_tracked else "[NEW]"
            print(f"[{i}] {tag} {dialog.name}")

        print("\n✍️  ВВЕДИТЕ НОМЕРА чатов через запятую (например: 0, 2, 5)")
        print("   ИЛИ введите 'all', чтобы выгрузить всё из списка.")
        print("   ИЛИ используйте +(1, 2) или -(1, 2) для выбора/исключения.")
        
        choice = input("Ваш выбор: ")
        selected_indices = parse_selection(choice, len(active_dialogs))
        
        if not selected_indices:
            print("Выгрузка отменена.")
            return
            
        total_messages = 0
        exported_chats_count = 0
        new_tracked_list = CONFIG.get('tracked_chats', [])
        tracked_ids_set = {item['id'] for item in new_tracked_list}
        
        for idx in selected_indices:
            dialog = active_dialogs[idx]
            count = await export_chat_to_md(client, dialog, DAYS_BACK)
            if count > 0:
                total_messages += count
                exported_chats_count += 1
                print(f"  ✅ Сохранено сообщений: {count}")
                
                # Добавляем в список отслеживаемых, если еще не там
                if dialog.id not in tracked_ids_set:
                    new_tracked_list.append({"id": dialog.id, "name": dialog.name})
                    tracked_ids_set.add(dialog.id)
            else:
                print(f"  ⚠️ Сообщений не найдено.")

        # Сохраняем обновленный конфиг
        CONFIG['tracked_chats'] = new_tracked_list
        save_config(CONFIG)
        print("\n💾 Конфигурация обновлена: новые чаты добавлены в список отслеживаемых.")

        print(f"\n✅ Итого: выгружено {exported_chats_count} чатов, всего {total_messages} сообщений.")
        
    except errors.FloodWaitError as e:
        print(f"[!] Превышен лимит запросов. Ожидание {e.seconds} сек...")
        await asyncio.sleep(e.seconds)
    except Exception as e:
        print(f"❌ Произошла ошибка: {e}")
    finally:
        await client.disconnect()

if __name__ == '__main__':
    asyncio.run(main())
