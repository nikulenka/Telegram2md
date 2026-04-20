#!/bin/bash

# Скрипт для сборки Telegram2md в исполняемый файл для macOS

echo "🚀 Начинаю сборку Telegram2md..."

# Проверка наличия venv
if [ -d "venv" ]; then
    source venv/bin/activate
fi

# Установка PyInstaller, если его нет
pip install pyinstaller

# Сборка
# --onefile: один исполняемый файл
# --name: имя файла
# --clean: очистка кеша перед сборкой
pyinstaller --onefile --name "Telegram2md" --clean tg_exporter.py

echo "✅ Сборка завершена! Файл находится в папке dist/Telegram2md"
echo "⚠️ Не забудьте положить .env и config.json рядом с исполняемым файлом."
