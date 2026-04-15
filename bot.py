import telebot
import sqlite3
import requests
import pykakasi
from datetime import datetime


BOT_TOKEN = "***"

bot = telebot.TeleBot(BOT_TOKEN, parse_mode="HTML")

# Initializing pykakasi (new API)
kakasi = pykakasi.kakasi()

# Dictionary of Readings for Teachers (correct if necessary!)
TEACHER_READINGS = {
    "岡": "おか",
    "小笠原(義)": "おがさわら(よし)",
    "田邊": "たなべ",
    "熊谷": "くまがい",      # pykakasi - くまがや
    "山崎": "やまざき",
    "岡本": "おかもと",
    "日本語": "にほんご",
    "矢ケ崎": "やがさき",    # pykakasi - やケさき
    "花井": "はない",
    "柳谷": "やなぎや",      # pykakasi - やなぎたに
}


def add_furigana(text, use_teacher_dict=False):
    """Adds furigana to kanji text.."""
    if use_teacher_dict and text in TEACHER_READINGS:
        return f"{text}（{TEACHER_READINGS[text]}）"

    # Checking if there are kanji in the text
    has_kanji = any('\u4e00' <= char <= '\u9fff' for char in text)
    if not has_kanji:
        return text

    # Using Pykakasi for conversion (new API)
    result = kakasi.convert(text)
    reading = ''.join([item['hira'] for item in result])

    # If the reading matches the original, furigana is not needed.
    if reading == text:
        return text

    return f"{text}（{reading}）"

def get_all_schedule():
    conn = sqlite3.connect("schedule.db")
    cursor = conn.cursor()

    # Select everything, sorting by day
    cursor.execute("""
        SELECT day, subject, teacher, room, time
        FROM schedule
        ORDER BY id  -- or another column that determines the order of lessons
    """)

    rows = cursor.fetchall()
    conn.close()
    return rows

def get_today_schedule():
    """Получает расписание на сегодня."""
    conn = sqlite3.connect("schedule.db")
    cursor = conn.cursor()

    # Determine the day of the week in English (as in the database)
    days_map = {
        0: "Monday",
        1: "Tuesday",
        2: "Wednesday",
        3: "Thursday",
        4: "Friday",
        5: "Saturday",
        6: "Sunday"
    }
    today = days_map[datetime.now().weekday()]

    cursor.execute("""
        SELECT day, subject, teacher, room, time
        FROM schedule
        WHERE day = ?
        ORDER BY id
    """, (today,))

    rows = cursor.fetchall()
    conn.close()
    return rows, today


def parse_time(time_str):
    """Parses time from a string like '9:20 - 10:50' and returns start, end."""
    try:
        parts = time_str.split(" - ")
        start = datetime.strptime(parts[0].strip(), "%H:%M").time()
        end = datetime.strptime(parts[1].strip(), "%H:%M").time()
        return start, end
    except:
        return None, None


def get_current_lesson_index(rows):
    """Determines the index of the current lesson. Returns -1 if there is no lesson."""
    now = datetime.now().time()

    for i, (day, subject, teacher, room, time_str) in enumerate(rows):
        start, end = parse_time(time_str)
        if start and end and start <= now <= end:
            return i
    return -1


def get_tokyo_delays():
    url = "https://tetsudo.rti-giken.jp/free/tetsudo_ver=0.1/last.json"

    tokyo_keywords = [
        "東京メトロ",
        "都営",
        "JR東日本",
        "京王",
        "小田急",
        "西武",
        "東急"
    ]

    try:
        response = requests.get(url, timeout=5)
        response.raise_for_status()
        data = response.json()

        tokyo_delays = []

        for line in data:
            company = line.get("company", "")
            name = line.get("name", "")
            status = line.get("status", "")

            if any(k in company for k in tokyo_keywords):
                tokyo_delays.append(f"{company} {name} — {status}")

        return tokyo_delays

    except Exception as e:
        print("METRO ERROR:", e)
        return None


@bot.message_handler(commands=["start"])
def start(message):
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
        "/metro — 東京の地下鉄遅延情報"
    )


@bot.message_handler(commands=["schedule"])
def schedule(message):
    rows = get_all_schedule()

    if not rows:
        bot.send_message(message.chat.id, "Schedule is empty.")
        return

    text = "🗓 <b>Full schedule for the week</b>\n\n"
    current_day = ""

    for day, subject, teacher, room, time in rows:
        # If the day has changed, add a nice separator
        if day != current_day:
            text += f"\n─── <b>{day}</b> ───\n"
            current_day = day

        # Adding furigana to the subject and teacher
        subject_with_reading = add_furigana(subject)
        teacher_with_reading = add_furigana(teacher, use_teacher_dict=True)

        text += f"⏰ {time} | <b>{subject_with_reading}</b>\n"
        text += f"└ {teacher_with_reading} ({room})\n"

    bot.send_message(message.chat.id, text, parse_mode="HTML")


@bot.message_handler(commands=["now"])
def now(message):
    rows, today = get_today_schedule()

    if not rows:
        bot.send_message(message.chat.id, f"📅 Today is <b>{today}</b> — a day off or no classes!!", parse_mode="HTML")
        return

    current_index = get_current_lesson_index(rows)
    now_time = datetime.now().strftime("%H:%M")

    text = f"📅 <b>{today}</b> | 🕐 {now_time}\n\n"

    for i, (day, subject, teacher, room, time_str) in enumerate(rows):
        subject_with_reading = add_furigana(subject)
        teacher_with_reading = add_furigana(teacher, use_teacher_dict=True)

        if i == current_index:
            # Current lesson - highlight
            text += f"▶️ <b>今の授業:</b>\n"
            text += f"   ⏰ {time_str}\n"
            text += f"   📚 <b>{subject_with_reading}</b>\n"
            text += f"   👨‍🏫 {teacher_with_reading}\n"
            text += f"   🚪 {room}\n\n"
        else:
            # Regular lesson
            text += f"⏰ {time_str} | {subject_with_reading}\n"
            text += f"└ {teacher_with_reading} ({room})\n"

    if current_index == -1:
        text += "\n✨ There are no classes right now"

    bot.send_message(message.chat.id, text, parse_mode="HTML")


@bot.message_handler(commands=["metro"])
def metro_status(message):
    delays = get_tokyo_delays()
    
    if not delays:
        bot.send_message(message.chat.id, "✅ 東京の地下鉄は現在正常に運行しています。")
    else:
        text = "⚠️ <b>東京の地下鉄遅延情報:</b>\n\n"
        # We'll limit the output if there are too many delays to avoid spam.
        for line in delays[:10]: 
            text += f"• {line}\n"
        bot.send_message(message.chat.id, text, parse_mode="HTML")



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


if __name__ == "__main__":
    print("Bot is running...")
    bot.infinity_polling()