#!/usr/bin/env python3
"""Локальный сервер для статического сайта с сохранением заявок."""

import argparse
import http.server
import json
import os
import socketserver
import sqlite3
import uuid
import webbrowser
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
SUBMISSIONS_DIR = ROOT / "submissions"
DB_PATH = DATA_DIR / "submissions.db"


def init_db() -> None:
    DATA_DIR.mkdir(exist_ok=True)
    SUBMISSIONS_DIR.mkdir(exist_ok=True)

    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS submissions (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT NOT NULL,
                service TEXT,
                message TEXT NOT NULL,
                created_at TEXT NOT NULL,
                json_file TEXT NOT NULL
            )
        """)


def save_submission(data: dict) -> dict:
    submission_id = uuid.uuid4().hex[:12]
    created_at = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")

    record = {
        "id": submission_id,
        "name": data.get("name", "").strip(),
        "email": data.get("email", "").strip(),
        "service": data.get("service", "").strip(),
        "message": data.get("message", "").strip(),
        "created_at": created_at,
    }

    if not record["name"] or not record["email"] or not record["message"]:
        raise ValueError("Заполните обязательные поля")

    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    json_filename = f"{timestamp}_{submission_id}.json"
    json_path = SUBMISSIONS_DIR / json_filename

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(record, f, ensure_ascii=False, indent=2)

    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            INSERT INTO submissions (id, name, email, service, message, created_at, json_file)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                submission_id,
                record["name"],
                record["email"],
                record["service"],
                record["message"],
                created_at,
                json_filename,
            ),
        )

    return record


class SiteHandler(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)

        if parsed.path != "/api/submit":
            self.send_error(404)
            return

        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length)

        try:
            data = json.loads(body.decode("utf-8"))
            record = save_submission(data)
            response = {"ok": True, "id": record["id"]}
            payload = json.dumps(response, ensure_ascii=False).encode("utf-8")

            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        except ValueError as e:
            self._send_json_error(400, str(e))
        except json.JSONDecodeError:
            self._send_json_error(400, "Некорректный JSON")
        except Exception:
            self._send_json_error(500, "Ошибка сохранения заявки")

    def _send_json_error(self, code: int, message: str) -> None:
        payload = json.dumps({"ok": False, "error": message}, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, format: str, *args) -> None:
        if args and isinstance(args[0], str) and "/api/" in args[0]:
            super().log_message(format, *args)


def main() -> None:
    parser = argparse.ArgumentParser(description="Запуск локального веб-сервера")
    parser.add_argument("-p", "--port", type=int, default=8080, help="Порт (по умолчанию: 8080)")
    parser.add_argument("--no-open", action="store_true", help="Не открывать браузер автоматически")
    args = parser.parse_args()

    os.chdir(ROOT)
    init_db()

    socketserver.TCPServer.allow_reuse_address = True

    with socketserver.TCPServer(("", args.port), SiteHandler) as httpd:
        url = f"http://localhost:{args.port}"
        print(f"Сервер запущен: {url}")
        print(f"База данных: {DB_PATH}")
        print(f"Заявки (JSON): {SUBMISSIONS_DIR}/")
        print("Нажмите Ctrl+C для остановки")

        if not args.no_open:
            webbrowser.open(url)

        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nСервер остановлен")


if __name__ == "__main__":
    main()
