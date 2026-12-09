from datetime import datetime
import os
from pathlib import Path
import sqlite3
from zoneinfo import ZoneInfo

from telegram import KeyboardButton, ReplyKeyboardMarkup, ReplyKeyboardRemove, Update
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

# ====== ការកំណត់ ======
# ទាញ Token ពី Render (Environment Variable) ជំនួសការសរសេរ Token ផ្ទាល់ក្នុងកូដ
TOKEN = os.getenv("BOT_TOKEN", "").strip()
if not TOKEN:
    raise RuntimeError("សូមកំណត់ Environment Variable ឈ្មោះ BOT_TOKEN ជាមុនសិន។")

TZ = ZoneInfo("Asia/Phnom_Penh")

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = Path(os.getenv("DB_PATH", str(BASE_DIR / "attendance.db")))

ACTIONS = {
    "in": ("📚 ចូលរៀន", "📚 ចូលរៀន"),
    "play": ("⚽ ចេញលេង", "⚽ ចេញលេង"),
    "wc": ("🚻 ទៅ WC", "🚻 ទៅ WC"),
    "eat": ("🍜 ទៅញាំអី", "🍜 ទៅញាំអី"),
    "smoke": ("🚬 ជក់បារី", "🚬 ទៅជក់បារី"),
    "back": ("🏫 ត្រឡប់មកថ្នាក់", "🏫 ត្រឡប់មកថ្នាក់"),
    "home": ("🏠 ចេញទៅផ្ទះ", "🏠 ចេញទៅផ្ទះ"),
}
OUT_ACTIONS = {"play", "wc", "eat", "smoke"}

LABEL_TO_KEY = {label: key for key, (label, _) in ACTIONS.items()}


def init_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.execute(
        """CREATE TABLE IF NOT EXISTS logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            chat_id INTEGER, user_id INTEGER, name TEXT,
            action TEXT, ts TEXT, day TEXT
        )"""
    )
    con.commit()
    con.close()


def fmt_duration(seconds: int) -> str:
    m, s = divmod(seconds, 60)
    h, m = divmod(m, 60)
    parts = []
    if h:
        parts.append(f"{h} ម៉ោង")
    if m:
        parts.append(f"{m} នាទី")
    parts.append(f"{s} វិនាទី")
    return " ".join(parts)


def keyboard() -> ReplyKeyboardMarkup:
    keys = list(ACTIONS.keys())
    rows = []
    for i in range(0, len(keys), 2):
        rows.append([KeyboardButton(ACTIONS[k][0]) for k in keys[i : i + 2]])
    return ReplyKeyboardMarkup(
        rows,
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder="ជ្រើសរើសសកម្មភាព...",
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "សូមជ្រើសរើសសកម្មភាពរបស់អ្នកនៅលើ keyboard ខាងក្រោម 👇\n(ចំណាំ៖ ត្រូវចុច ចូលរៀន ជាមុនសិន និងរង់ចាំ ៣នាទី ទើបអាចចុចម្តងទៀតបាន)",
        reply_markup=keyboard(),
    )


async def hide(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("បានលាក់ប៉ូតុង។ ផ្ញើ /menu ដើម្បីបង្ហាញវិញ។", reply_markup=ReplyKeyboardRemove())


async def report(update: Update, context: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    day = datetime.now(TZ).strftime("%Y-%m-%d")

    con = sqlite3.connect(DB_PATH)
    rows = con.execute(
        """SELECT name, action, COUNT(*) FROM logs
           WHERE chat_id=? AND day=? GROUP BY user_id, action ORDER BY name""",
        (chat_id, day),
    ).fetchall()
    con.close()

    if not rows:
        await update.message.reply_text("ថ្ងៃនេះមិនទាន់មានកំណត់ត្រាទេ។")
        return

    data = {}
    for name, action, c in rows:
        data.setdefault(name, []).append(f"{ACTIONS[action][1]} {c} ដង")
    lines = [f"📊 សរុបថ្ងៃទី {day}\n"]
    for name, items in data.items():
        lines.append(f"👤 {name}\n   " + " | ".join(items))
    await update.message.reply_text("\n".join(lines))


async def on_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message
    if not msg or not msg.text:
        return

    key = LABEL_TO_KEY.get(msg.text.strip())
    if key is None:
        return

    user = update.effective_user
    chat_id = update.effective_chat.id
    now = datetime.now(TZ)
    day = now.strftime("%Y-%m-%d")
    time_str = now.strftime("%H:%M:%S")
    name = user.full_name + (f" (@{user.username})" if user.username else "")

    con = sqlite3.connect(DB_PATH)

    last_today_action = con.execute(
        """SELECT action, ts FROM logs
           WHERE chat_id=? AND user_id=? AND day=? ORDER BY id DESC LIMIT 1""",
        (chat_id, user.id, day),
    ).fetchone()

    if last_today_action:
        last_act_key = last_today_action[0]
        last_act_time = datetime.fromisoformat(last_today_action[1])
        elapsed_since_last = (now - last_act_time).total_seconds()

        if last_act_key == "home":
            if elapsed_since_last < 1800:
                con.close()
                try:
                    await msg.delete()
                except Exception:
                    pass
                return
            else:
                if key != "in":
                    con.close()
                    try:
                        await msg.delete()
                    except Exception:
                        pass
                    return

        if last_act_key in OUT_ACTIONS and key in OUT_ACTIONS:
            con.close()
            try:
                await msg.delete()
            except Exception:
                pass
            return

        if key == "back" and last_act_key not in OUT_ACTIONS:
            con.close()
            try:
                await msg.delete()
            except Exception:
                pass
            return

        if key == "in" and last_act_key != "home" and last_act_key != "back" and last_act_key != "in":
            con.close()
            try:
                await msg.delete()
            except Exception:
                pass
            return

    elif key != "in":
        con.close()
        try:
            await msg.delete()
        except Exception:
            pass
        return

    last_action = con.execute(
        """SELECT ts FROM logs
           WHERE chat_id=? AND user_id=? ORDER BY id DESC LIMIT 1""",
        (chat_id, user.id),
    ).fetchone()

    if last_action:
        last_time = datetime.fromisoformat(last_action[0])
        elapsed_seconds = (now - last_time).total_seconds()

        if elapsed_seconds < 180:
            con.close()
            try:
                await msg.delete()
            except Exception:
                pass
            return

    con.execute(
        "INSERT INTO logs (chat_id, user_id, name, action, ts, day) VALUES (?,?,?,?,?,?)",
        (chat_id, user.id, name, key, now.isoformat(), day),
    )
    con.commit()

    previous_action = con.execute(
        """SELECT action, ts FROM logs
           WHERE chat_id=? AND user_id=? AND day=?
           ORDER BY id DESC LIMIT 1 OFFSET 1""",
        (chat_id, user.id, day),
    ).fetchone()

    count = con.execute(
        "SELECT COUNT(*) FROM logs WHERE chat_id=? AND user_id=? AND day=? AND action=?",
        (chat_id, user.id, day, key),
    ).fetchone()[0]

    total_out = con.execute(
        f"""SELECT COUNT(*) FROM logs WHERE chat_id=? AND user_id=? AND day=?
            AND action IN ({",".join("?" * len(OUT_ACTIONS))})""",
        (chat_id, user.id, day, *OUT_ACTIONS),
    ).fetchone()[0]

    con.close()

    label = ACTIONS[key][1]
    text = f"👤 {name}\n{label}\n🕒 ម៉ោង: {time_str}  ({day})\n"

    if key == "back":
        if previous_action and previous_action[0] in OUT_ACTIONS:
            out_time = datetime.fromisoformat(previous_action[1])
            secs = int((now - out_time).total_seconds())
            text += (
                f"\n↩️ ត្រឡប់មកពី: {ACTIONS[previous_action[0]][1]}\n"
                f"⏱ ចេញម៉ោង: {out_time.strftime('%H:%M:%S')}\n"
                f"⏱ ចូលម៉ោង: {time_str}\n"
                f"⌛ ចំណាយពេល: {fmt_duration(secs)}\n"
            )
        text += f"🔢 ត្រឡប់មកថ្នាក់ថ្ងៃនេះ: {count} ដង"
    elif key in OUT_ACTIONS:
        text += f"\n🔢 {label} ថ្ងៃនេះ: {count} ដង"
        text += f"\n🚶 ចេញពីថ្នាក់សរុបថ្ងៃនេះ: {total_out} ដង"
    else:
        text += f"\n🔢 ថ្ងៃនេះ: {count} ដង"

    await msg.reply_text(text)


def main():
    init_db()
    app = Application.builder().token(TOKEN).build()
    app.add_handler(CommandHandler(["start", "menu"], start))
    app.add_handler(CommandHandler("hide", hide))
    app.add_handler(CommandHandler("report", report))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    print(f"Bot កំពុងដំណើរការ... Database ត្រូវបានរក្សាទុកនៅ: {DB_PATH}")
    app.run_polling()


if __name__ == "__main__":
    main()