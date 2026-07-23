import asyncio
import logging
import json
import sqlite3
import random
import string
import os
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List
import aiohttp
from aiogram import Bot, Dispatcher, types, F
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton, ReplyKeyboardMarkup, KeyboardButton
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage

# ============================================
# КОНФИГУРАЦИЯ
# ============================================
TOKEN = "ВАШ_ТОКЕН_БОТА"
ADMIN_IDS = [8557521484, 7757856152]
BANNER_PATH = "/storage/emulated/0/Download/AyuGram/Telegram/IMG_20260723_080327_334.jpg"

APIS = {
    "easyapi": {
        "url": "https://easyapi-production-cb27.up.railway.app",
        "key": "router:2zANwjuE"
    },
    "anyscan": {
        "url": "http://anyscan.duckdns.org",
        "key": "8d99e46b-30d1-4018-9dc3-09029506cc06"
    },
    "bigbase": {
        "url": "https://bigbase.top/api",
        "key": "n1rBgz1z2LPXHYmVvXIRR4ccIKhrsqFi"
    },
    "jitler": {
        "url": "https://api.jitler.top",
        "key": "JPl3E4Ng68hyIyWnojUL8XxF"
    }
}

logging.basicConfig(level=logging.INFO)
storage = MemoryStorage()
bot = Bot(token=TOKEN)
dp = Dispatcher(storage=storage)

# ============================================
# БАЗА ДАННЫХ
# ============================================
def init_db():
    conn = sqlite3.connect('fish_osint.db')
    cursor = conn.cursor()
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            last_name TEXT,
            is_admin INTEGER DEFAULT 0,
            is_owner INTEGER DEFAULT 0,
            balance INTEGER DEFAULT 10,
            requests_used INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            invited_by INTEGER
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS promocodes (
            code TEXT PRIMARY KEY,
            bonus INTEGER,
            created_by INTEGER,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            expires_at TIMESTAMP,
            is_active INTEGER DEFAULT 1
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS used_promocodes (
            user_id INTEGER,
            code TEXT,
            used_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(user_id),
            FOREIGN KEY(code) REFERENCES promocodes(code)
        )
    ''')
    
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            query_type TEXT,
            query_value TEXT,
            api_used TEXT,
            result TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(user_id)
        )
    ''')
    
    for admin_id in ADMIN_IDS:
        cursor.execute('''
            INSERT OR REPLACE INTO users (user_id, is_admin, is_owner, balance)
            VALUES (?, 1, 1, 100)
        ''', (admin_id,))
    
    conn.commit()
    conn.close()

# ============================================
# КЛАССЫ СОСТОЯНИЙ
# ============================================
class SearchStates(StatesGroup):
    waiting_for_query = State()

class AdminStates(StatesGroup):
    waiting_for_user_id = State()
    waiting_for_promo_bonus = State()

# ============================================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ============================================
async def get_user_data(user_id: int) -> Optional[Dict]:
    conn = sqlite3.connect('fish_osint.db')
    cursor = conn.cursor()
    cursor.execute('SELECT * FROM users WHERE user_id = ?', (user_id,))
    user = cursor.fetchone()
    conn.close()
    
    if user:
        return {
            "user_id": user[0],
            "username": user[1],
            "first_name": user[2],
            "last_name": user[3],
            "is_admin": user[4],
            "is_owner": user[5],
            "balance": user[6],
            "requests_used": user[7],
            "created_at": user[8],
            "invited_by": user[9]
        }
    return None

async def save_user(user_id: int, username: str, first_name: str, last_name: str):
    conn = sqlite3.connect('fish_osint.db')
    cursor = conn.cursor()
    cursor.execute('''
        INSERT OR IGNORE INTO users (user_id, username, first_name, last_name)
        VALUES (?, ?, ?, ?)
    ''', (user_id, username, first_name, last_name))
    conn.commit()
    conn.close()

async def update_user_balance(user_id: int, amount: int):
    conn = sqlite3.connect('fish_osint.db')
    cursor = conn.cursor()
    cursor.execute('UPDATE users SET balance = balance + ? WHERE user_id = ?', (amount, user_id))
    conn.commit()
    conn.close()

async def save_search_result(user_id: int, query_type: str, query_value: str, api_used: str, result: str):
    conn = sqlite3.connect('fish_osint.db')
    cursor = conn.cursor()
    cursor.execute('''
        INSERT INTO requests (user_id, query_type, query_value, api_used, result)
        VALUES (?, ?, ?, ?, ?)
    ''', (user_id, query_type, query_value, api_used, result))
    conn.commit()
    conn.close()

async def get_user_balance(user_id: int) -> int:
    conn = sqlite3.connect('fish_osint.db')
    cursor = conn.cursor()
    cursor.execute('SELECT balance FROM users WHERE user_id = ?', (user_id,))
    balance = cursor.fetchone()
    conn.close()
    return balance[0] if balance else 0

def get_user_is_admin(user_id: int) -> bool:
    conn = sqlite3.connect('fish_osint.db')
    cursor = conn.cursor()
    cursor.execute('SELECT is_admin FROM users WHERE user_id = ?', (user_id,))
    result = cursor.fetchone()
    conn.close()
    return bool(result[0]) if result else False

# ============================================
# ГЕНЕРАЦИЯ HTML ОТЧЕТА
# ============================================
def generate_html_report(query_type: str, query_value: str, data: Dict, api_used: str) -> str:
    html = """
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="UTF-8">
        <title>Fish OSINT Report</title>
        <style>
            body {
                font-family: 'Courier New', monospace;
                background-color: #ffffff;
                color: #000000;
                margin: 0;
                padding: 20px;
            }
            .header {
                text-align: center;
                border-bottom: 2px solid #000000;
                padding: 20px 0;
                margin-bottom: 30px;
            }
            .header h1 {
                font-size: 32px;
                letter-spacing: 4px;
                text-transform: uppercase;
                font-weight: bold;
                margin: 0;
            }
            .header .subtitle {
                font-size: 14px;
                margin-top: 5px;
                color: #555555;
            }
            .section {
                border: 1px solid #000000;
                padding: 15px;
                margin-bottom: 20px;
                background-color: #f9f9f9;
            }
            .section-title {
                font-size: 18px;
                font-weight: bold;
                text-decoration: underline;
                margin-bottom: 15px;
                padding-bottom: 5px;
                border-bottom: 1px dashed #000000;
            }
            .field {
                padding: 8px 0;
                border-bottom: 1px dotted #cccccc;
            }
            .field:last-child {
                border-bottom: none;
            }
            .field-label {
                font-weight: bold;
                display: inline-block;
                min-width: 150px;
                text-decoration: underline;
            }
            .field-value {
                display: inline-block;
                word-break: break-all;
            }
            .footer {
                margin-top: 30px;
                padding-top: 20px;
                border-top: 2px solid #000000;
                text-align: center;
                font-size: 12px;
                color: #555555;
            }
            .api-badge {
                display: inline-block;
                padding: 3px 10px;
                border: 1px solid #000000;
                font-size: 12px;
                font-weight: bold;
            }
            .data-container {
                background-color: #f5f5f5;
                padding: 10px;
                border: 1px solid #000000;
                margin-top: 10px;
                font-size: 13px;
                white-space: pre-wrap;
                word-break: break-all;
            }
            .query-info {
                background-color: #eeeeee;
                padding: 10px;
                border-left: 4px solid #000000;
                margin-bottom: 20px;
            }
            .empty-data {
                color: #666666;
                font-style: italic;
                text-align: center;
                padding: 20px;
            }
        </style>
    </head>
    <body>
        <div class="header">
            <h1>Fish OSINT</h1>
            <div class="subtitle">Information Security Research Tool</div>
        </div>
    """
    
    html += f"""
        <div class="query-info">
            <div class="field">
                <span class="field-label">Query Type</span>
                <span class="field-value">{query_type.upper()}</span>
            </div>
            <div class="field">
                <span class="field-label">Query Value</span>
                <span class="field-value">{query_value}</span>
            </div>
            <div class="field">
                <span class="field-label">API Used</span>
                <span class="field-value"><span class="api-badge">{api_used.upper()}</span></span>
            </div>
            <div class="field">
                <span class="field-label">Timestamp</span>
                <span class="field-value">{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</span>
            </div>
        </div>
    """
    
    if data and "error" not in data:
        html += '<div class="section">'
        html += '<div class="section-title">Search Results</div>'
        
        def format_data(obj, prefix=""):
            result = ""
            if isinstance(obj, dict):
                for key, value in obj.items():
                    if isinstance(value, (dict, list)):
                        result += f'<div class="field"><span class="field-label">{prefix}{key}</span>'
                        result += '<div class="data-container">'
                        result += format_data(value, "  ")
                        result += '</div></div>'
                    else:
                        result += f'<div class="field"><span class="field-label">{prefix}{key}</span>'
                        result += f'<span class="field-value">{value}</span></div>'
            elif isinstance(obj, list):
                for item in obj:
                    if isinstance(item, dict):
                        result += format_data(item, "  ")
                    else:
                        result += f'<div class="field"><span class="field-value">{item}</span></div>'
            else:
                result += f'<div class="field"><span class="field-value">{obj}</span></div>'
            return result
        
        formatted = format_data(data)
        if formatted:
            html += formatted
        else:
            html += '<div class="empty-data">No structured data found</div>'
        
        html += '</div>'
        
        html += '<div class="section">'
        html += '<div class="section-title">Raw Data</div>'
        html += f'<div class="data-container">{json.dumps(data, ensure_ascii=False, indent=2)}</div>'
        html += '</div>'
    else:
        html += '<div class="section">'
        html += '<div class="section-title">Error</div>'
        html += f'<div class="data-container">{data.get("error", "Unknown error")}</div>'
        html += '</div>'
    
    html += f"""
        <div class="footer">
            <div>Fish OSINT Report</div>
            <div>Generated at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}</div>
            <div style="margin-top: 5px;">Confidential - For authorized use only</div>
        </div>
    </body>
    </html>
    """
    
    return html

# ============================================
# API ПОИСКА
# ============================================
async def search_easyapi(query_type: str, query_value: str) -> Dict:
    url = f"{APIS['easyapi']['url']}/search"
    params = {
        "api_key": APIS['easyapi']['key'],
        query_type: query_value
    }
    
    async with aiohttp.ClientSession() as session:
        try:
            async with session.get(url, params=params, timeout=30) as response:
                if response.status == 200:
                    data = await response.json()
                    return {"success": True, "data": data, "api": "easyapi"}
                return {"error": f"EasyAPI error: {response.status}"}
        except Exception as e:
            return {"error": f"EasyAPI error: {str(e)}"}

async def search_anyscan(query_type: str, query_value: str) -> Dict:
    type_mapping = {
        "phone": "phone",
        "email": "email",
        "ip": "ip",
        "fio": "name",
        "car": "plate",
        "vin": "vin",
        "inn": "inn",
        "telegram": "telegram",
        "vk": "vk"
    }
    
    any_type = type_mapping.get(query_type, query_type)
    url = f"{APIS['anyscan']['url']}/api/search"
    params = {
        "key": APIS['anyscan']['key'],
        "type": any_type,
        "query": query_value
    }
    
    async with aiohttp.ClientSession() as session:
        try:
            async with session.get(url, params=params, timeout=30) as response:
                if response.status == 200:
                    data = await response.json()
                    return {"success": True, "data": data, "api": "anyscan"}
                return {"error": f"AnyScan error: {response.status}"}
        except Exception as e:
            return {"error": f"AnyScan error: {str(e)}"}

async def search_bigbase(query_type: str, query_value: str) -> Dict:
    type_mapping = {
        "phone": "phone",
        "email": "email",
        "ip": "ip",
        "fio": "fio",
        "inn": "inn",
        "car": "car",
        "vin": "vin",
        "telegram": "telegram",
        "vk": "vk"
    }
    
    big_type = type_mapping.get(query_type, query_type)
    url = f"{APIS['bigbase']['url']}/search"
    params = {
        "apikey": APIS['bigbase']['key'],
        "type": big_type,
        "query": query_value
    }
    
    async with aiohttp.ClientSession() as session:
        try:
            async with session.get(url, params=params, timeout=30) as response:
                if response.status == 200:
                    data = await response.json()
                    return {"success": True, "data": data, "api": "bigbase"}
                return {"error": f"BIGBASE error: {response.status}"}
        except Exception as e:
            return {"error": f"BIGBASE error: {str(e)}"}

async def search_jitler(query_type: str, query_value: str) -> Dict:
    jitler_methods = {
        "phone": "/api/v1/user/phone",
        "telegram": "/api/v1/user/telegram",
        "vk": "/api/v1/user/vk"
    }
    
    if query_type not in jitler_methods:
        return {"error": f"JITLER does not support {query_type} search"}
    
    endpoint = jitler_methods[query_type]
    url = f"{APIS['jitler']['url']}{endpoint}"
    headers = {
        "Authorization": f"Bearer {APIS['jitler']['key']}",
        "Content-Type": "application/json"
    }
    payload = {"query": query_value}
    
    async with aiohttp.ClientSession() as session:
        try:
            async with session.post(url, headers=headers, json=payload, timeout=30) as response:
                if response.status == 200:
                    result = await response.json()
                    return {"success": True, "data": result, "api": "jitler"}
                elif response.status == 404:
                    return {"error": "User not found in JITLER"}
                return {"error": f"JITLER error: {response.status}"}
        except Exception as e:
            return {"error": f"JITLER error: {str(e)}"}

async def search_all_apis(query_type: str, query_value: str) -> Dict[str, Any]:
    apis_to_try = []
    
    apis_to_try.append(("easyapi", search_easyapi))
    apis_to_try.append(("anyscan", search_anyscan))
    apis_to_try.append(("bigbase", search_bigbase))
    
    if query_type in ["phone", "telegram", "vk"]:
        apis_to_try.append(("jitler", search_jitler))
    
    for api_name, api_func in apis_to_try:
        try:
            result = await api_func(query_type, query_value)
            if result and "success" in result and result["success"]:
                return result
        except Exception as e:
            logging.error(f"Error in {api_name}: {str(e)}")
            continue
    
    return {"error": "No results found in any API"}

# ============================================
# КЛАВИАТУРЫ
# ============================================
def get_main_keyboard(user_id: int) -> ReplyKeyboardMarkup:
    is_admin = get_user_is_admin(user_id)
    
    buttons = [
        [KeyboardButton(text="📋 ЛИЧНЫЕ ДАННЫЕ")],
        [KeyboardButton(text="🌐 СОЦИАЛЬНЫЕ СЕТИ")],
        [KeyboardButton(text="🚗 АВТО")],
        [KeyboardButton(text="📂 ДОКУМЕНТЫ")],
        [KeyboardButton(text="📊 СИСТЕМА")]
    ]
    
    if is_admin:
        buttons.append([KeyboardButton(text="⚙️ АДМИН ПАНЕЛЬ")])
    
    return ReplyKeyboardMarkup(keyboard=buttons, resize_keyboard=True)

def get_personal_data_keyboard() -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton(text="⌕ ФИО", callback_data="search_fio")],
        [InlineKeyboardButton(text="☏ Номер телефона", callback_data="search_phone")],
        [InlineKeyboardButton(text="⛨ Email", callback_data="search_email")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="back_main")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)

def get_social_keyboard() -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton(text="♪ TikTok", callback_data="search_tiktok")],
        [InlineKeyboardButton(text="Ⓥ VK", callback_data="search_vk")],
        [InlineKeyboardButton(text="Ⓣ Telegram", callback_data="search_telegram")],
        [InlineKeyboardButton(text="Ⓘ Instagram", callback_data="search_instagram")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="back_main")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)

def get_auto_keyboard() -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton(text="☼ Госномер", callback_data="search_car")],
        [InlineKeyboardButton(text="☼ VIN", callback_data="search_vin")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="back_main")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)

def get_documents_keyboard() -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton(text="⌘ ИНН", callback_data="search_inn")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="back_main")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)

def get_system_keyboard() -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton(text="📌 Как искать?", callback_data="system_howto")],
        [InlineKeyboardButton(text="👨‍💻 Создатель", callback_data="system_creator")],
        [InlineKeyboardButton(text="💰 Прайс", callback_data="system_price")],
        [InlineKeyboardButton(text="🎁 Промокод", callback_data="system_promo")],
        [InlineKeyboardButton(text="👥 Рефералы", callback_data="system_ref")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="back_main")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)

def get_admin_keyboard() -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton(text="👥 Все пользователи", callback_data="admin_users")],
        [InlineKeyboardButton(text="🎫 Выдать админку", callback_data="admin_give")],
        [InlineKeyboardButton(text="❌ Забрать админку", callback_data="admin_take")],
        [InlineKeyboardButton(text="🎁 Создать промокод", callback_data="admin_promo")],
        [InlineKeyboardButton(text="📊 Запросы пользователей", callback_data="admin_requests")],
        [InlineKeyboardButton(text="◀️ Назад", callback_data="back_main")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)

def back_to_menu_keyboard() -> InlineKeyboardMarkup:
    buttons = [
        [InlineKeyboardButton(text="◀️ Назад", callback_data="back_main")]
    ]
    return InlineKeyboardMarkup(inline_keyboard=buttons)

# ============================================
# ОБРАБОТЧИКИ КОМАНД
# ============================================
@dp.message(Command("start"))
async def cmd_start(message: types.Message):
    user_id = message.from_user.id
    username = message.from_user.username or ""
    first_name = message.from_user.first_name or ""
    last_name = message.from_user.last_name or ""
    
    await save_user(user_id, username, first_name, last_name)
    
    if message.text and "ref_" in message.text:
        try:
            ref_id = int(message.text.split("ref_")[1])
            if ref_id != user_id:
                conn = sqlite3.connect('fish_osint.db')
                cursor = conn.cursor()
                cursor.execute('UPDATE users SET invited_by = ? WHERE user_id = ?', (ref_id, user_id))
                conn.commit()
                conn.close()
                await update_user_balance(ref_id, 5)
        except:
            pass
    
    if os.path.exists(BANNER_PATH):
        try:
            with open(BANNER_PATH, 'rb') as photo:
                await message.answer_photo(
                    photo=types.FSInputFile(BANNER_PATH),
                    caption="🐟 FISH OSINT\n\nИнформационно-поисковая система\n\nВыберите категорию для поиска:",
                    reply_markup=get_main_keyboard(user_id)
                )
                return
        except:
            pass
    
    await message.answer(
        "🐟 FISH OSINT\n\nИнформационно-поисковая система\n\nВыберите категорию для поиска:",
        reply_markup=get_main_keyboard(user_id)
    )

# ============================================
# ОБРАБОТЧИКИ МЕНЮ
# ============================================
@dp.message(F.text == "📋 ЛИЧНЫЕ ДАННЫЕ")
async def personal_data_menu(message: types.Message):
    await message.answer(
        "📋 ЛИЧНЫЕ ДАННЫЕ\n\nВыберите тип данных для поиска:",
        reply_markup=get_personal_data_keyboard()
    )

@dp.message(F.text == "🌐 СОЦИАЛЬНЫЕ СЕТИ")
async def social_menu(message: types.Message):
    await message.answer(
        "🌐 СОЦИАЛЬНЫЕ СЕТИ\n\nВыберите социальную сеть для поиска:",
        reply_markup=get_social_keyboard()
    )

@dp.message(F.text == "🚗 АВТО")
async def auto_menu(message: types.Message):
    await message.answer(
        "🚗 АВТО\n\nВыберите тип данных для поиска:",
        reply_markup=get_auto_keyboard()
    )

@dp.message(F.text == "📂 ДОКУМЕНТЫ")
async def documents_menu(message: types.Message):
    await message.answer(
        "📂 ДОКУМЕНТЫ\n\nВыберите тип документа для поиска:",
        reply_markup=get_documents_keyboard()
    )

@dp.message(F.text == "📊 СИСТЕМА")
async def system_menu(message: types.Message):
    await message.answer(
        "📊 СИСТЕМА\n\nВыберите раздел:",
        reply_markup=get_system_keyboard()
    )

@dp.message(F.text == "⚙️ АДМИН ПАНЕЛЬ")
async def admin_panel(message: types.Message):
    user_id = message.from_user.id
    user_data = await get_user_data(user_id)
    
    if not user_data or not user_data.get('is_admin', 0):
        await message.answer("❌ Доступ запрещен")
        return
    
    await message.answer(
        "⚙️ АДМИН ПАНЕЛЬ\n\nВыберите действие:",
        reply_markup=get_admin_keyboard()
    )

# ============================================
# СИСТЕМНЫЕ ФУНКЦИИ
# ============================================
@dp.callback_query(F.data == "system_howto")
async def system_howto(callback: types.CallbackQuery):
    await callback.message.edit_text(
        "📌 КАК ИСКАТЬ?\n\n"
        "1. Выберите категорию из главного меню\n"
        "2. Выберите тип данных для поиска\n"
        "3. Введите значение для поиска\n"
        "4. Бот выполнит поиск по всем доступным API\n"
        "5. Получите HTML отчет с результатами\n\n"
        "🔍 Доступные типы поиска:\n"
        "  📋 ЛИЧНЫЕ ДАННЫЕ:\n"
        "    • ⌕ ФИО\n"
        "    • ☏ Номер телефона\n"
        "    • ⛨ Email\n"
        "  🌐 СОЦИАЛЬНЫЕ СЕТИ:\n"
        "    • ♪ TikTok\n"
        "    • Ⓥ VK\n"
        "    • Ⓣ Telegram\n"
        "    • Ⓘ Instagram\n"
        "  🚗 АВТО:\n"
        "    • ☼ Госномер\n"
        "    • ☼ VIN\n"
        "  📂 ДОКУМЕНТЫ:\n"
        "    • ⌘ ИНН\n\n"
        "📡 Используемые API:\n"
        "  • EasyAPI (универсальный)\n"
        "  • AnyScan (универсальный)\n"
        "  • BIGBASE (универсальный)\n"
        "  • JITLER (только телефон, Telegram, VK)\n\n"
        "💰 Каждый запрос стоит 1 кредит",
        reply_markup=back_to_menu_keyboard()
    )
    await callback.answer()

@dp.callback_query(F.data == "system_creator")
async def system_creator(callback: types.CallbackQuery):
    await callback.message.edit_text(
        "👨‍💻 СОЗДАТЕЛЬ\n\n"
        "Разработчик: Fish OSINT Team\n"
        "Версия: 2.0.0\n\n"
        "По всем вопросам обращаться:\n"
        "@fish_osint_support",
        reply_markup=back_to_menu_keyboard()
    )
    await callback.answer()

@dp.callback_query(F.data == "system_price")
async def system_price(callback: types.CallbackQuery):
    await callback.message.edit_text(
        "💰 ПРАЙС\n\n"
        "Стоимость одного запроса: 1 кредит\n\n"
        "🎁 Бонусы:\n"
        "  • За приглашение друга: +5 кредитов\n"
        "  • Промокоды: до 50 кредитов\n\n"
        "💳 Пополнение баланса:\n"
        "  • Через реферальную систему\n"
        "  • Через промокоды",
        reply_markup=back_to_menu_keyboard()
    )
    await callback.answer()

@dp.callback_query(F.data == "system_promo")
async def system_promo(callback: types.CallbackQuery, state: FSMContext):
    await callback.message.edit_text(
        "🎁 ВВЕДИТЕ ПРОМОКОД:\n\nПример: FISH2024",
        reply_markup=back_to_menu_keyboard()
    )
    await state.set_state(SearchStates.waiting_for_query)
    await state.update_data(action="activate_promo")
    await callback.answer()

@dp.callback_query(F.data == "system_ref")
async def system_ref(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    
    conn = sqlite3.connect('fish_osint.db')
    cursor = conn.cursor()
    
    cursor.execute('SELECT user_id, created_at FROM users WHERE invited_by = ?', (user_id,))
    referrals = cursor.fetchall()
    
    cursor.execute('SELECT balance FROM users WHERE user_id = ?', (user_id,))
    balance = cursor.fetchone()
    
    conn.close()
    
    balance = balance[0] if balance else 0
    
    text = "👥 РЕФЕРАЛЬНАЯ СИСТЕМА\n\n"
    text += f"💰 Баланс: {balance} кредитов\n"
    text += f"👤 Приглашено: {len(referrals)} пользователей\n\n"
    
    if referrals:
        for i, ref in enumerate(referrals[:10], 1):
            text += f"{i}. ID: {ref[0]} - {ref[1][:10]}\n"
    else:
        text += "У вас пока нет рефералов.\n\n"
    
    text += "🔗 Ваша реферальная ссылка:\n"
    text += f"https://t.me/{bot.username}?start=ref_{user_id}"
    
    await callback.message.edit_text(text, reply_markup=back_to_menu_keyboard())
    await callback.answer()

# ============================================
# ОБРАБОТЧИКИ ПОИСКА
# ============================================
@dp.callback_query(F.data.startswith("search_"))
async def handle_search_type(callback: types.CallbackQuery, state: FSMContext):
    search_type = callback.data.replace("search_", "")
    
    type_names = {
        "fio": "⌕ ФИО",
        "phone": "☏ Номер телефона",
        "email": "⛨ Email",
        "tiktok": "♪ TikTok",
        "vk": "Ⓥ VK",
        "telegram": "Ⓣ Telegram",
        "instagram": "Ⓘ Instagram",
        "car": "☼ Госномер",
        "vin": "☼ VIN",
        "inn": "⌘ ИНН"
    }
    
    user_id = callback.from_user.id
    user_data = await get_user_data(user_id)
    
    if user_data and user_data.get('balance', 0) < 1:
        await callback.message.edit_text(
            "❌ Недостаточно кредитов!\n\n"
            "Для выполнения запроса нужно 1 кредит.\n"
            "Получите кредиты через реферальную систему или промокоды.",
            reply_markup=back_to_menu_keyboard()
        )
        await callback.answer()
        return
    
    await callback.message.edit_text(
        f"🔍 Поиск: {type_names.get(search_type, search_type)}\n\n"
        f"Введите значение для поиска:",
        reply_markup=back_to_menu_keyboard()
    )
    
    await state.set_state(SearchStates.waiting_for_query)
    await state.update_data(search_type=search_type)
    await callback.answer()

@dp.message(StateFilter(SearchStates.waiting_for_query))
async def handle_search_query(message: types.Message, state: FSMContext):
    user_id = message.from_user.id
    query_value = message.text.strip()
    
    data = await state.get_data()
    action = data.get("action")
    
    if action == "activate_promo":
        await activate_promo(message, query_value, state)
        return
    
    search_type = data.get("search_type")
    
    if not search_type:
        await message.answer("❌ Ошибка: не указан тип поиска")
        await state.clear()
        return
    
    status_msg = await message.answer("⏳ Поиск данных по всем API...")
    
    result = await search_all_apis(search_type, query_value)
    
    await status_msg.delete()
    
    if "error" not in result and result.get("success"):
        await update_user_balance(user_id, -1)
        api_used = result.get("api", "unknown")
        data_result = result.get("data", {})
        success = True
    else:
        api_used = "none"
        data_result = {"error": result.get("error", "Unknown error")}
        success = False
    
    result_text = json.dumps(data_result, ensure_ascii=False, indent=2)
    await save_search_result(user_id, search_type, query_value, api_used, result_text)
    
    if not success or "error" in data_result:
        await message.answer(
            f"❌ Ошибка поиска:\n{data_result.get('error', 'Unknown error')}\n\n💸 Кредит не списан",
            reply_markup=get_main_keyboard(user_id)
        )
    else:
        html_report = generate_html_report(search_type, query_value, data_result, api_used)
        
        filename = f"/tmp/report_{user_id}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.html"
        with open(filename, 'w', encoding='utf-8') as f:
            f.write(html_report)
        
        await message.answer_document(
            types.FSInputFile(filename),
            caption=f"📄 Отчет по {search_type}: {query_value}\n📡 API: {api_used.upper()}",
            reply_markup=get_main_keyboard(user_id)
        )
        
        os.remove(filename)
    
    await state.clear()

# ============================================
# АКТИВАЦИЯ ПРОМОКОДА
# ============================================
async def activate_promo(message: types.Message, promo_code: str, state: FSMContext):
    user_id = message.from_user.id
    
    conn = sqlite3.connect('fish_osint.db')
    cursor = conn.cursor()
    
    cursor.execute('''
        SELECT bonus, expires_at, is_active FROM promocodes 
        WHERE code = ? AND is_active = 1
    ''', (promo_code,))
    promo = cursor.fetchone()
    
    if not promo:
        await message.answer("❌ Промокод не найден или неактивен")
        conn.close()
        await state.clear()
        return
    
    bonus, expires_at, is_active = promo
    
    if expires_at and datetime.now() > datetime.fromisoformat(expires_at):
        await message.answer("❌ Срок действия промокода истек")
        conn.close()
        await state.clear()
        return
    
    cursor.execute('SELECT * FROM used_promocodes WHERE user_id = ? AND code = ?', (user_id, promo_code))
    if cursor.fetchone():
        await message.answer("❌ Вы уже использовали этот промокод")
        conn.close()
        await state.clear()
        return
    
    cursor.execute('INSERT INTO used_promocodes (user_id, code) VALUES (?, ?)', (user_id, promo_code))
    await update_user_balance(user_id, bonus)
    
    conn.commit()
    conn.close()
    
    balance = await get_user_balance(user_id)
    await message.answer(
        f"✅ ПРОМОКОД АКТИВИРОВАН!\n\n"
        f"🎁 Бонус: {bonus} кредитов\n"
        f"💰 Новый баланс: {balance} кредитов",
        reply_markup=get_main_keyboard(user_id)
    )
    
    await state.clear()

# ============================================
# ОБРАБОТЧИК ВОЗВРАТА
# ============================================
@dp.callback_query(F.data == "back_main")
async def back_to_main(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    await callback.message.delete()
    await callback.message.answer(
        "🐟 FISH OSINT\n\nВыберите категорию для поиска:",
        reply_markup=get_main_keyboard(user_id)
    )
    await callback.answer()

# ============================================
# АДМИН ПАНЕЛЬ
# ============================================
@dp.callback_query(F.data == "admin_users")
async def admin_show_users(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    user_data = await get_user_data(user_id)
    
    if not user_data or not user_data.get('is_admin', 0):
        await callback.answer("❌ Доступ запрещен")
        return
    
    conn = sqlite3.connect('fish_osint.db')
    cursor = conn.cursor()
    cursor.execute('SELECT user_id, username, first_name, last_name, is_admin, balance, requests_used, created_at FROM users ORDER BY created_at DESC')
    users = cursor.fetchall()
    conn.close()
    
    text = f"👥 ВСЕ ПОЛЬЗОВАТЕЛИ: {len(users)}\n\n"
    for i, user in enumerate(users[:30], 1):
        text += f"{i}. ID: {user[0]}"
        if user[1]:
            text += f" @{user[1]}"
        text += f"\n   👤 {user[2]} {user[3] or ''}"
        text += f"\n   {'👑 Админ' if user[4] else '👤 Пользователь'}"
        text += f"\n   💰 Баланс: {user[5]} кредитов"
        text += f"\n   📝 Запросов: {user[6]}"
        text += f"\n   📅 Дата: {user[7][:10]}\n\n"
    
    if len(users) > 30:
        text += f"... и еще {len(users) - 30} пользователей"
    
    await callback.message.edit_text(text, reply_markup=back_to_menu_keyboard())
    await callback.answer()

@dp.callback_query(F.data == "admin_give")
async def admin_give_admin(callback: types.CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id
    user_data = await get_user_data(user_id)
    
    if not user_data or not user_data.get('is_owner', 0):
        await callback.answer("❌ Только владельцы могут выдавать админку")
        return
    
    await callback.message.edit_text(
        "👑 ВЫДАЧА ПРАВ АДМИНИСТРАТОРА\n\nВведите ID пользователя:",
        reply_markup=back_to_menu_keyboard()
    )
    await state.set_state(AdminStates.waiting_for_user_id)
    await state.update_data(action="give_admin")
    await callback.answer()

@dp.callback_query(F.data == "admin_take")
async def admin_take_admin(callback: types.CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id
    user_data = await get_user_data(user_id)
    
    if not user_data or not user_data.get('is_owner', 0):
        await callback.answer("❌ Только владельцы могут забирать админку")
        return
    
    await callback.message.edit_text(
        "👑 ЗАБРАТЬ ПРАВА АДМИНИСТРАТОРА\n\nВведите ID пользователя:",
        reply_markup=back_to_menu_keyboard()
    )
    await state.set_state(AdminStates.waiting_for_user_id)
    await state.update_data(action="take_admin")
    await callback.answer()

@dp.callback_query(F.data == "admin_promo")
async def admin_create_promo(callback: types.CallbackQuery, state: FSMContext):
    user_id = callback.from_user.id
    user_data = await get_user_data(user_id)
    
    if not user_data or not user_data.get('is_admin', 0):
        await callback.answer("❌ Доступ запрещен")
        return
    
    await callback.message.edit_text(
        "🎁 СОЗДАНИЕ ПРОМОКОДА\n\nВведите количество кредитов для бонуса:",
        reply_markup=back_to_menu_keyboard()
    )
    await state.set_state(AdminStates.waiting_for_promo_bonus)
    await callback.answer()

@dp.callback_query(F.data == "admin_requests")
async def admin_show_requests(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    user_data = await get_user_data(user_id)
    
    if not user_data or not user_data.get('is_admin', 0):
        await callback.answer("❌ Доступ запрещен")
        return
    
    conn = sqlite3.connect('fish_osint.db')
    cursor = conn.cursor()
    cursor.execute('''
        SELECT id, user_id, query_type, query_value, api_used, created_at 
        FROM requests 
        ORDER BY created_at DESC 
        LIMIT 20
    ''')
    requests = cursor.fetchall()
    conn.close()
    
    text = "📊 ПОСЛЕДНИЕ ЗАПРОСЫ:\n\n"
    for req in requests:
        text += f"🆔 ID: {req[0]} | Пользователь: {req[1]}\n"
        text += f"   🔍 {req[2]}: {req[3][:30]}\n"
        text += f"   📡 API: {req[4].upper() if req[4] else 'None'}\n"
        text += f"   📅 {req[5]}\n\n"
    
    await callback.message.edit_text(text, reply_markup=back_to_menu_keyboard())
    await callback.answer()

@dp.message(StateFilter(AdminStates.waiting_for_user_id))
async def admin_handle_user_id(message: types.Message, state: FSMContext):
    user_id = message.from_user.id
    user_data = await get_user_data(user_id)
    
    if not user_data or not user_data.get('is_owner', 0):
        await message.answer("❌ Доступ запрещен")
        await state.clear()
        return
    
    target_id = message.text.strip()
    try:
        target_id = int(target_id)
    except:
        await message.answer("❌ Введите корректный ID пользователя")
        return
    
    data = await state.get_data()
    action = data.get("action")
    
    conn = sqlite3.connect('fish_osint.db')
    cursor = conn.cursor()
    
    if action == "give_admin":
        cursor.execute('UPDATE users SET is_admin = 1 WHERE user_id = ?', (target_id,))
        conn.commit()
        await message.answer(f"✅ Пользователь {target_id} получил права администратора")
    elif action == "take_admin":
        cursor.execute('UPDATE users SET is_admin = 0 WHERE user_id = ?', (target_id,))
        conn.commit()
        await message.answer(f"✅ У пользователя {target_id} забраны права администратора")
    
    conn.close()
    await state.clear()
    await message.answer("Выберите действие:", reply_markup=get_main_keyboard(user_id))

@dp.message(StateFilter(AdminStates.waiting_for_promo_bonus))
async def admin_handle_promo_bonus(message: types.Message, state: FSMContext):
    user_id = message.from_user.id
    user_data = await get_user_data(user_id)
    
    if not user_data or not user_data.get('is_admin', 0):
        await message.answer("❌ Доступ запрещен")
        await state.clear()
        return
    
    try:
        bonus = int(message.text.strip())
        if bonus <= 0:
            raise ValueError
    except:
        await message.answer("❌ Введите корректное число больше 0")
        return
    
    code = ''.join(random.choices(string.ascii_uppercase + string.digits, k=8))
    
    conn = sqlite3.connect('fish_osint.db')
    cursor = conn.cursor()
    
    expires_at = (datetime.now() + timedelta(days=30)).isoformat()
    cursor.execute('''
        INSERT INTO promocodes (code, bonus, created_by, expires_at)
        VALUES (?, ?, ?, ?)
    ''', (code, bonus, user_id, expires_at))
    
    conn.commit()
    conn.close()
    
    await message.answer(
        f"✅ ПРОМОКОД СОЗДАН!\n\n"
        f"🎫 Код: `{code}`\n"
        f"🎁 Бонус: {bonus} кредитов\n"
        f"📅 Действует до: {expires_at[:10]}\n\n"
        f"Отправьте этот код пользователям для активации.",
        parse_mode="Markdown"
    )
    
    await state.clear()
    await message.answer("Выберите действие:", reply_markup=get_main_keyboard(user_id))

# ============================================
# ЗАПУСК БОТА
# ============================================
async def main():
    init_db()
    print("=" * 50)
    print("🐟 Fish OSINT Bot запущен!")
    print("=" * 50)
    print("📋 МЕНЮ:")
    print("  📋 ЛИЧНЫЕ ДАННЫЕ")
    print("    ├── ⌕ ФИО")
    print("    ├── ☏ Номер телефона")
    print("    └── ⛨ Email")
    print("  🌐 СОЦИАЛЬНЫЕ СЕТИ")
    print("    ├── ♪ TikTok")
    print("    ├── Ⓥ VK")
    print("    ├── Ⓣ Telegram")
    print("    └── Ⓘ Instagram")
    print("  🚗 АВТО")
    print("    ├── ☼ Госномер")
    print("    └── ☼ VIN")
    print("  📂 ДОКУМЕНТЫ")
    print("    └── ⌘ ИНН")
    print("  📊 СИСТЕМА")
    print("    ├── 📌 Как искать?")
    print("    ├── 👨‍💻 Создатель")
    print("    └── 💰 Прайс")
    print("=" * 50)
    print("📡 Доступные API:")
    print("  - EasyAPI: универсальный поиск")
    print("  - AnyScan: универсальный поиск")
    print("  - BIGBASE: универсальный поиск")
    print("  - JITLER: только телефон, Telegram, VK")
    print("=" * 50)
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())