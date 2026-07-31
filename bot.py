"""
Telegram-бот с расписанием занятий и статусом транспорта Токио.
"""

import os
from datetime import datetime

import requests
import telebot
import pykakasi
import sqlite3
import webbrowser
import json
from bs4 import BeautifulSoup
from telebot import types

weather_api = "cf069726840a5350d6e7a90a21ecf341"

# ============================================================
# КОНФИГУРАЦИЯ
# ============================================================

BOT_TOKEN = os.environ.get("BOT_TOKEN")
if not BOT_TOKEN:
    raise RuntimeError(
        "BOT_TOKEN не задан. Установите переменную окружения BOT_TOKEN."
    )

DB_PATH = "schedule.db"

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")
kakasi = pykakasi.kakasi()

DAYS_MAP = {
    0: "Monday",
    1: "Tuesday",
    2: "Wednesday",
    3: "Thursday",
    4: "Friday",
    5: "Saturday",
    6: "Sunday",
}

# Словарь произношений для учителей (исправлять при необходимости!)
TEACHER_READINGS = {
    "岡": "おか",
    "小笠原": "おがさわら",
    "田邊": "たなべ",
    "熊谷": "くまがい",      # pykakasi даёт くまがや
    "山崎": "やまざき",
    "岡本": "おかもと",
    "日本語": "にほんご",
    "矢ケ崎": "やがさき",    # pykakasi даёт やケさき
    "花井": "はない",
    "柳谷": "やなぎや",      # pykakasi даёт やなぎたに
}

TOKYO_LINES = [
    "山手線", "中央線", "総武線", "京浜東北線", "埼京線",
    "湘南新宿ライン", "東京メトロ", "丸ノ内線", "銀座線",
    "日比谷線", "東西線", "千代田線", "有楽町線", "半蔵門線",
    "南北線", "副都心線", "都営", "浅草線", "三田線",
    "新宿線", "大江戸線", "京王", "小田急", "東急", "西武",
]

METRO_URL = "https://transit.yahoo.co.jp/diainfo/area/4"


# ============================================================
# ФУРИГАНА
# ============================================================

def add_furigana(text: str, use_teacher_dict: bool = False) -> str:
    """Добавляет фуригану к тексту с кандзи."""
    if use_teacher_dict and text in TEACHER_READINGS:
        return f"{text}（{TEACHER_READINGS[text]}）"

    has_kanji = any('\u4e00' <= char <= '\u9fff' for char in text)
    if not has_kanji:
        return text

    result = kakasi.convert(text)
    reading = ''.join(item['hira'] for item in result)

    if reading == text:
        return text

    return f"{text}（{reading}）"


# ============================================================
# РАБОТА С БАЗОЙ ДАННЫХ (РАСПИСАНИЕ)
# ============================================================

def get_all_schedule():
    """Возвращает всё расписание, отсортированное по порядку добавления."""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT day, subject, teacher, room, time
        FROM schedule
        ORDER BY id
    """)
    rows = cursor.fetchall()
    conn.close()
    return rows


def get_today_schedule():
    """Возвращает расписание на сегодня и название дня недели."""
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    today = DAYS_MAP[datetime.now().weekday()]

    cursor.execute("""
        SELECT day, subject, teacher, room, time
        FROM schedule
        WHERE day = ?
        ORDER BY id
    """, (today,))

    rows = cursor.fetchall()
    conn.close()
    return rows, today


# ============================================================
# РАБОТА СО ВРЕМЕНЕМ / ТЕКУЩИЙ УРОК
# ============================================================

def parse_time(time_str: str):
    """Парсит строку вида '9:20 - 10:50' в (start, end)."""
    try:
        parts = time_str.split(" - ")
        start = datetime.strptime(parts[0].strip(), "%H:%M").time()
        end = datetime.strptime(parts[1].strip(), "%H:%M").time()
        return start, end
    except (ValueError, IndexError):
        return None, None


def get_current_lesson_index(rows) -> int:
    """Возвращает индекс текущего урока или -1, если урока нет."""
    now = datetime.now().time()

    for i, (_day, _subject, _teacher, _room, time_str) in enumerate(rows):
        start, end = parse_time(time_str)
        if start and end and start <= now <= end:
            return i
    return -1


# ============================================================
# СТАТУС МЕТРО/ЖД ТОКИО
# ============================================================

def get_tokyo_delays() -> str:
    """Парсит страницу Yahoo Transit и возвращает статус линий Токио."""
    headers = {"User-Agent": "Mozilla/5.0"}

    r = requests.get(METRO_URL, headers=headers, timeout=10)
    soup = BeautifulSoup(r.text, "html.parser")

    result = []
    rows = soup.select("tr")

    for row in rows:
        cols = row.find_all("td")
        if len(cols) < 3:
            continue

        line = cols[0].get_text(" ", strip=True)
        status = cols[1].get_text(" ", strip=True)
        detail = cols[2].get_text(" ", strip=True)

        if any(x in line for x in TOKYO_LINES) and "平常運転" not in status:
            result.append(f"🚃 {line}\n⚠️ {status}\n📝 {detail}")

    if result:
        return "\n\n".join(result)

    return "✅ 東京の電車は平常運転です"


# ============================================================
# ХЕНДЛЕРЫ БОТА
# ============================================================

@bot.message_handler(commands=["start"])
def start(message):
    markup = types.ReplyKeyboardMarkup()
    start_button = types.KeyboardButton("/start")
    now_button = types.KeyboardButton("/now")
    schedule_button = types.KeyboardButton("/schedule")
    metro_button = types.KeyboardButton("/metro")
    help_button = types.KeyboardButton("/help")
    music_button = types.KeyboardButton("/site")
    
    markup.add(start_button)
    markup.add(now_button)
    markup.add(schedule_button)
    markup.add(metro_button)
    markup.add(help_button)
    markup.add(music_button)
    

    last_name = message.from_user.last_name or ""
    first_name = message.from_user.first_name or ""

    bot.send_message(
        message.chat.id,
        f"こんにちは、{last_name} {first_name}さん！\n"
        "このボットは授業の時間割を表示します。\n\n"
        "使えるコマンド:\n"
        "/now — 今日の時間割（現在の授業をハイライト）\n"
        "/schedule — 週間時間割\n"
        "/help — ヘルプ\n"
        "/metro — 東京の地下鉄遅延情報", reply_markup=markup
    )

@bot.message_handler(commands=["site", "website"])
def site(message):
    webbrowser.open("https://suno.com/@ender4el")
    
@bot.message_handler(commands=["weather"])
def weather(message): 
    city = message.text.replace("/weather", "").strip().lower()
    res = requests.get(f"https://api.openweathermap.org/data/2.5/weather?q={city}&appid={weather_api}&units=metric&lang=ja")
    bot.reply_to(message, f"🌤 {city}の天気情報を取得しました。")
    data = json.loads(res.text)
    bot.reply_to(message, str(data["main"]["temp"]))

@bot.message_handler(commands=["schedule"])
def schedule(message):
    rows = get_all_schedule()

    if not rows:
        bot.send_message(message.chat.id, "Schedule is empty.")
        return

    text = "🗓 <b>Full schedule for the week</b>\n\n"
    current_day = ""

    for day, subject, teacher, room, time in rows:
        if day != current_day:
            text += f"\n─── <b>{day}</b> ───\n"
            current_day = day

        subject_with_reading = add_furigana(subject)
        teacher_with_reading = add_furigana(teacher, use_teacher_dict=True)

        text += f"⏰ {time} | <b>{subject_with_reading}</b>\n"
        text += f"└ {teacher_with_reading} ({room})\n"

    bot.send_message(message.chat.id, text, parse_mode="HTML")


@bot.message_handler(commands=["now"])
def now(message):
    rows, today = get_today_schedule()

    if not rows:
        bot.send_message(
            message.chat.id,
            f"📅 Today is <b>{today}</b> — a day off or no classes!!",
            parse_mode="HTML",
        )
        return

    current_index = get_current_lesson_index(rows)
    now_time = datetime.now().strftime("%H:%M")

    text = f"📅 <b>{today}</b> | 🕐 {now_time}\n\n"

    for i, (day, subject, teacher, room, time_str) in enumerate(rows):
        subject_with_reading = add_furigana(subject)
        teacher_with_reading = add_furigana(teacher, use_teacher_dict=True)

        if i == current_index:
            text += "▶️ <b>今の授業:</b>\n"
            text += f"   ⏰ {time_str}\n"
            text += f"   📚 <b>{subject_with_reading}</b>\n"
            text += f"   👨‍🏫 {teacher_with_reading}\n"
            text += f"   🚪 {room}\n\n"
        else:
            text += f"⏰ {time_str} | {subject_with_reading}\n"
            text += f"└ {teacher_with_reading} ({room})\n"

    if current_index == -1:
        text += "\n✨ There are no classes right now"

    bot.send_message(message.chat.id, text, parse_mode="HTML")


@bot.message_handler(commands=["metro"])
def metro_status(message):
    text = get_tokyo_delays()

    bot.send_message(
        message.chat.id,
        f"<b>🚆 東京の運行情報</b>\n\n{text}",
        parse_mode="HTML",
    )


@bot.message_handler(commands=["help"])
def help_message(message):
    bot.send_message(
        message.chat.id,
        "<b>Help information</b>\n"
        "/start — 開始\n"
        "/now — 今日の時間割（現在の授業をハイライト）\n"
        "/schedule — 週間時間割表示\n"
        "/metro — 東京の地下鉄遅延情報"
    )


# ============================================================
# ЗАПУСК
# ============================================================

if __name__ == "__main__":
    print("Bot is running...")
    bot.infinity_polling()