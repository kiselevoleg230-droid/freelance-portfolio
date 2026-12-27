"""Small Telegram Bot API demo. Python 3.11+, standard library only."""
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
import argparse
import csv
import io
import json
import logging
import os
import re
import sqlite3
import tempfile
import time
from urllib import error, request
from uuid import uuid4

MENU = [["Оставить заявку", "FAQ"], ["Отмена"]]
CONFIRM = [["Подтвердить", "Отмена"]]
SERVICES = ("Консультация", "Обработка данных", "Презентация")
FAQ = ("Выберите услугу, опишите задачу и подтвердите заявку. "
       "Администратор сможет просматривать заявки. Это демонстрационный бот: "
       "не присылайте конфиденциальную информацию, телефон или пароль.")
LIMIT = 500


@dataclass
class Reply:
    text: str
    keyboard: list[list[str]] | None = None
    document: bytes | None = None


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def csv_cell(text):
    """Treat strings that could be spreadsheet formulas as text."""
    text = str(text)
    if text.lstrip().startswith(("=", "+", "-", "@")) or text.startswith(("\t", "\r", "\n")):
        return "'" + text
    return text


class Storage:
    def __init__(self, path):
        self.conn = sqlite3.connect(path)
        self.conn.execute("""CREATE TABLE IF NOT EXISTS requests (
            id INTEGER PRIMARY KEY,
            update_id INTEGER UNIQUE NOT NULL,
            user_id INTEGER NOT NULL,
            service TEXT NOT NULL,
            details TEXT NOT NULL,
            created_at TEXT NOT NULL)""")
        self.conn.commit()

    def save(self, update_id, user_id, service, details):
        with self.conn:
            self.conn.execute(
                "INSERT OR IGNORE INTO requests(update_id,user_id,service,details,created_at) VALUES(?,?,?,?,?)",
                (update_id, user_id, service, details, utc_now()))
            row = self.conn.execute("SELECT id FROM requests WHERE update_id=?", (update_id,)).fetchone()
        return row[0]

    def rows(self, limit=None):
        sql = "SELECT id,service,details,created_at FROM requests ORDER BY id DESC"
        if limit is None:
            return self.conn.execute(sql).fetchall()
        return self.conn.execute(sql + " LIMIT ?", (limit,)).fetchall()

    def export(self):
        out = io.StringIO(newline="")
        writer = csv.writer(out)
        writer.writerow(["id", "service", "details", "created_at_utc"])
        for row in self.rows():
            writer.writerow([csv_cell(value) for value in row])
        return out.getvalue().encode("utf-8-sig")

    def close(self):
        self.conn.close()


class Bot:
    def __init__(self, storage, admins=()):
        self.storage = storage
        self.admins = frozenset(admins)
        self.sessions = {}

    def handle(self, update):
        message = update.get("message", {})
        chat = message.get("chat", {})
        sender = message.get("from", {})
        uid = sender.get("id")
        cid = chat.get("id")
        update_id = update.get("update_id")
        if chat.get("type") != "private" or type(uid) is not int or type(cid) is not int or type(update_id) is not int:
            return None
        text = message.get("text")
        if not isinstance(text, str):
            return cid, Reply("Пожалуйста, используйте текст или кнопки меню.")
        text = text.strip()
        cmd = text.split(maxsplit=1)[0].split("@", 1)[0] if text else ""
        if cmd in ("/list", "/export"):
            if uid not in self.admins:
                return cid, Reply("Эта команда доступна только администратору.")
            if cmd == "/export":
                data = self.storage.export()
                # Limit file size before uploading, avoid silently truncating data.
                if len(data) > 10 * 1024 * 1024:
                    return cid, Reply("Экспорт превышает 10 МБ. Обратитесь к администратору системы.")
                return cid, Reply("Экспорт заявок", document=data)
            rows = self.storage.rows(10)
            summary = "\n".join(f"#{i} · {service} · {stamp[:10]}" for i, service, _, stamp in rows)
            return cid, Reply("Последние 10 заявок:\n" + (summary or "Пока нет заявок."))
        if cmd in ("/start", "/menu") or cmd == "/cancel" or text == "Отмена":
            self.sessions.pop(uid, None)
            return cid, Reply("Главное меню. Выберите действие.", MENU)
        if cmd in ("/help", "/faq") or text == "FAQ":
            return cid, Reply(FAQ, MENU)
        if text == "Оставить заявку":
            self.sessions[uid] = {"step": "service"}
            return cid, Reply("Выберите услугу. Не отправляйте личные данные. После подтверждения описание и ID чата сохраняются в SQLite и доступны администратору.",
                              [[s] for s in SERVICES] + [["Отмена"]])
        session = self.sessions.get(uid)
        if not session:
            return cid, Reply("Выберите действие в меню.", MENU)
        if session["step"] == "service":
            if text not in SERVICES:
                return cid, Reply("Выберите одну из предложенных услуг.", [[s] for s in SERVICES] + [["Отмена"]])
            session.update(step="details", service=text)
            return cid, Reply(f"Опишите задачу (от 5 до {LIMIT} символов).", [["Отмена"]])
        if session["step"] == "details":
            if not 5 <= len(text) <= LIMIT or any(ord(c) < 32 and c not in "\n\t" for c in text):
                return cid, Reply(f"Нужно от 5 до {LIMIT} символов обычного текста.", [["Отмена"]])
            session.update(step="confirm", details=text)
            return cid, Reply(f"Услуга: {session['service']}\nОписание: {text}\nСохранить заявку?", CONFIRM)
        if text != "Подтвердить":
            return cid, Reply("Подтвердите заявку или отмените.", CONFIRM)
        number = self.storage.save(update_id, uid, session["service"], session["details"])
        self.sessions.pop(uid, None)
        return cid, Reply(f"Заявка №{number} принята. Спасибо!", MENU)


class APIError(RuntimeError):
    pass


class TelegramAPI:
    def __init__(self, token):
        if not re.fullmatch(r"[0-9]+:[A-Za-z0-9_-]+", token):
            raise ValueError("BOT_TOKEN имеет недопустимый формат")
        self.url = f"https://api.telegram.org/bot{token}/"

    def call(self, method, data=None, *, content_type="application/json", raw=None, timeout=15):
        body = raw if raw is not None else json.dumps(data or {}).encode("utf-8")
        try:
            req = request.Request(self.url + method, data=body, headers={"Content-Type": content_type})
            with request.urlopen(req, timeout=timeout) as response:
                result = json.load(response)
        except (error.URLError, TimeoutError, ValueError, OSError):
            # Do not log request URLs: they contain the bot token.
            raise APIError(f"{method}: транспортная ошибка или неверный ответ") from None
        if not result.get("ok"):
            raise APIError(f"{method}: Telegram API вернул ошибку")
        return result["result"]

    def get_updates(self, offset):
        return self.call("getUpdates", {"offset": offset, "timeout": 25, "allowed_updates": ["message"]}, timeout=35)

    def send(self, chat_id, reply):
        if reply.document is not None:
            boundary = uuid4().hex
            parts = [
                f'--{boundary}\r\nContent-Disposition: form-data; name="chat_id"\r\n\r\n{chat_id}\r\n'.encode(),
                f'--{boundary}\r\nContent-Disposition: form-data; name="document"; filename="requests.csv"\r\nContent-Type: text/csv\r\n\r\n'.encode(),
                reply.document,
                f"\r\n--{boundary}--\r\n".encode(),
            ]
            self.call("sendDocument", raw=b"".join(parts), content_type=f"multipart/form-data; boundary={boundary}", timeout=60)
            return
        data = {"chat_id": chat_id, "text": reply.text}
        if reply.keyboard:
            data["reply_markup"] = {"keyboard": [[{"text": s} for s in row] for row in reply.keyboard], "resize_keyboard": True}
        self.call("sendMessage", data)


def poll(api, bot, *, stop_after_batches=None, pause=time.sleep):
    offset = 0
    batches = 0
    backoff = 1
    while stop_after_batches is None or batches < stop_after_batches:
        try:
            updates = api.get_updates(offset)
        except APIError as exc:
            logging.warning("%s; повтор через %d с", exc, backoff)
            pause(backoff)
            backoff = min(backoff * 2, 60)
            continue
        batches += 1
        backoff = 1
        for update in updates:
            result = bot.handle(update)
            if result is not None:
                try:
                    api.send(*result)
                except APIError:
                    # An ambiguous send should not replay a state-changing update.
                    logging.warning("Не удалось отправить ответ; сохранённая заявка остаётся в БД")
            offset = max(offset, update["update_id"] + 1)


def demo():
    """Run the same handler with synthetic input; no network or credentials."""
    with tempfile.TemporaryDirectory() as folder:
        store = Storage(Path(folder) / "demo.sqlite")
        bot = Bot(store, admins={42})
        try:
            for i, text in enumerate(("/start", "FAQ", "Оставить заявку", "Обработка данных",
                                     "Нужен сводный отчёт по тестовым продажам", "Подтвердить", "/list", "/export"), 1):
                _, reply = bot.handle({"update_id": i, "message": {"chat": {"id": 42, "type": "private"},
                                       "from": {"id": 42}, "text": text}})
                print(f"> {text}\n{reply.text}")
                if reply.document:
                    print(reply.document.decode("utf-8-sig"))
        finally:
            store.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--demo", action="store_true", help="сценарий с тестовыми данными, без Telegram")
    args = parser.parse_args()
    if args.demo:
        demo()
        return
    token = os.environ.get("BOT_TOKEN", "")
    try:
        api = TelegramAPI(token)
        admins = {int(s.strip()) for s in os.environ.get("ADMIN_IDS", "").split(",") if s.strip()}
        if not admins or any(i <= 0 for i in admins):
            raise ValueError("Укажите положительные числовые ADMIN_IDS через запятую")
    except ValueError as exc:
        parser.error(str(exc))
    store = Storage(os.environ.get("DB_PATH", "requests.sqlite"))
    try:
        poll(api, Bot(store, admins))
    except KeyboardInterrupt:
        print("Бот остановлен.")
    finally:
        store.close()


if __name__ == "__main__":
    main()
