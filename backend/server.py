import hashlib
import hmac
import json
import mimetypes
import re
import secrets
import argparse
import os
import socket
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from statistics import mean
from urllib.parse import parse_qs, urlparse

from database import get_conn, init_db, row_to_dict

ROOT_DIR = Path(__file__).resolve().parent.parent
MOBILE_DIR = ROOT_DIR / "mobile"
SESSION_DAYS = 30
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class ChronoMedHandler(BaseHTTPRequestHandler):
    server_version = "ChronoMed/1.0"

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_cors_headers()
        self.end_headers()

    def do_GET(self):
        parsed = urlparse(self.path)
        query = parse_qs(parsed.query)

        try:
            if parsed.path == "/api/health":
                self.send_json({"status": "ok", "service": "chronomed"})
            elif parsed.path == "/api/auth/me":
                self.send_json({"user": get_profile(self.require_user_id())})
            elif parsed.path == "/api/profile":
                self.send_json(get_profile(self.require_user_id()))
            elif parsed.path == "/api/diary/entries":
                self.send_json(list_entries(self.require_user_id(), _int_query(query, "limit", 30)))
            elif parsed.path == "/api/analytics/summary":
                self.send_json(analytics_summary(self.require_user_id(), _int_query(query, "days", 14)))
            elif parsed.path == "/api/reports/doctor":
                self.send_json(doctor_report(self.require_user_id(), _int_query(query, "days", 14)))
            elif parsed.path == "/":
                self.send_file(MOBILE_DIR / "index.html")
            elif parsed.path.startswith("/assets/"):
                self.send_file(MOBILE_DIR / parsed.path.lstrip("/"))
            else:
                self.send_error(404, "Not found")
        except AuthError as error:
            self.send_json({"detail": str(error)}, status=401)
        except ValueError as error:
            self.send_json({"detail": str(error)}, status=400)
        except Exception as error:
            self.send_json({"detail": str(error)}, status=500)

    def do_POST(self):
        parsed = urlparse(self.path)

        try:
            if parsed.path == "/api/auth/register":
                self.send_json(register_user(self.read_json()), status=201)
            elif parsed.path == "/api/auth/login":
                self.send_json(login_user(self.read_json()))
            elif parsed.path == "/api/auth/logout":
                logout_user(self.bearer_token())
                self.send_json({"status": "ok"})
            elif parsed.path == "/api/diary/entries":
                self.send_json(create_entry(self.require_user_id(), self.read_json()), status=201)
            elif parsed.path == "/api/account/clear-diary":
                clear_diary(self.require_user_id())
                self.send_json({"status": "ok"})
            else:
                self.send_error(404, "Not found")
        except AuthError as error:
            self.send_json({"detail": str(error)}, status=401)
        except ValueError as error:
            self.send_json({"detail": str(error)}, status=400)
        except Exception as error:
            self.send_json({"detail": str(error)}, status=500)

    def do_PUT(self):
        parsed = urlparse(self.path)

        try:
            if parsed.path == "/api/profile":
                self.send_json(update_profile(self.require_user_id(), self.read_json()))
            else:
                self.send_error(404, "Not found")
        except AuthError as error:
            self.send_json({"detail": str(error)}, status=401)
        except ValueError as error:
            self.send_json({"detail": str(error)}, status=400)
        except Exception as error:
            self.send_json({"detail": str(error)}, status=500)

    def read_json(self):
        length = int(self.headers.get("Content-Length", "0"))
        if length == 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8")
        return json.loads(raw)

    def bearer_token(self):
        header = self.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            raise AuthError("Нужно войти в аккаунт")
        return header.removeprefix("Bearer ").strip()

    def require_user_id(self):
        token = self.bearer_token()
        with get_conn() as conn:
            row = conn.execute(
                """
                SELECT user_id
                FROM sessions
                WHERE token = ? AND expires_at > datetime('now')
                """,
                (token,),
            ).fetchone()
        if row is None:
            raise AuthError("Сессия истекла, войдите снова")
        return row["user_id"]

    def send_cors_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization")

    def send_json(self, payload, status=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_cors_headers()
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path):
        if not path.exists() or not path.is_file():
            self.send_error(404, "File not found")
            return

        body = path.read_bytes()
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        return


class AuthError(Exception):
    pass


def register_user(payload):
    email = _email(payload)
    password = _password(payload)
    name = _required_str(payload, "name", 2, 80)
    condition = _required_str(payload, "condition", 2, 120)
    age = _required_int(payload, "age", 1, 120)
    salt = secrets.token_hex(16)
    password_hash = _hash_password(password, salt)

    with get_conn() as conn:
        existing = conn.execute(
            "SELECT id FROM users WHERE lower(email) = lower(?)", (email,)
        ).fetchone()
        if existing is not None:
            raise ValueError("Пользователь с таким email уже зарегистрирован")

        cursor = conn.execute(
            """
            INSERT INTO users (email, password_hash, password_salt, name, condition, age)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (email, password_hash, salt, name, condition, age),
        )
        user_id = cursor.lastrowid
        _save_health_profile(conn, user_id, payload)
        _replace_medications(conn, user_id, payload.get("medications", []))

    token = create_session(user_id)
    return {"token": token, "user": get_profile(user_id)}


def login_user(payload):
    email = _email(payload)
    password = _password(payload)

    with get_conn() as conn:
        user = conn.execute(
            """
            SELECT id, password_hash, password_salt
            FROM users
            WHERE lower(email) = lower(?)
            """,
            (email,),
        ).fetchone()

    if user is None or not _verify_password(password, user["password_salt"], user["password_hash"]):
        raise AuthError("Неверный email или пароль")

    token = create_session(user["id"])
    return {"token": token, "user": get_profile(user["id"])}


def logout_user(token):
    with get_conn() as conn:
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))


def create_session(user_id):
    token = secrets.token_urlsafe(32)
    expires_at = datetime.now(UTC) + timedelta(days=SESSION_DAYS)
    with get_conn() as conn:
        conn.execute(
            "INSERT INTO sessions (token, user_id, expires_at) VALUES (?, ?, ?)",
            (token, user_id, expires_at.strftime("%Y-%m-%d %H:%M:%S")),
        )
    return token


def get_profile(user_id):
    with get_conn() as conn:
        user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        profile = conn.execute(
            "SELECT * FROM health_profiles WHERE user_id = ?", (user_id,)
        ).fetchone()
        medications = conn.execute(
            """
            SELECT id, name, dosage, schedule, active
            FROM medications
            WHERE user_id = ? AND active = 1
            ORDER BY id
            """,
            (user_id,),
        ).fetchall()

    if user is None:
        raise AuthError("Пользователь не найден")

    data = row_to_dict(user)
    data.pop("password_hash", None)
    data.pop("password_salt", None)
    data.update(row_to_dict(profile) or {})
    data["medications"] = [dict(item) for item in medications]
    return data


def update_profile(user_id, payload):
    name = _required_str(payload, "name", 2, 80)
    condition = _required_str(payload, "condition", 2, 120)
    age = _required_int(payload, "age", 1, 120)

    with get_conn() as conn:
        conn.execute(
            "UPDATE users SET name = ?, condition = ?, age = ? WHERE id = ?",
            (name, condition, age, user_id),
        )
        _save_health_profile(conn, user_id, payload)
        if "medications" in payload:
            _replace_medications(conn, user_id, payload.get("medications", []))
    return get_profile(user_id)


def list_entries(user_id, limit=30):
    limit = min(max(int(limit), 1), 100)
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT *
            FROM diary_entries
            WHERE user_id = ?
            ORDER BY created_at DESC, id DESC
            LIMIT ?
            """,
            (user_id, limit),
        ).fetchall()
    return [dict(row) for row in rows]


def create_entry(user_id, payload):
    content = _required_str(payload, "content", 3, 1200)
    pain_level = _required_int(payload, "pain_level", 0, 10)
    mood = _required_int(payload, "mood", 1, 5)
    energy = _required_int(payload, "energy", 1, 5)

    with get_conn() as conn:
        cursor = conn.execute(
            """
            INSERT INTO diary_entries (
                user_id, content, pain_level, mood, energy,
                sleep_hours, medication_taken, triggers
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                content,
                pain_level,
                mood,
                energy,
                _optional_float(payload, "sleep_hours", 0, 24),
                1 if payload.get("medication_taken") else 0,
                _optional_str(payload, "triggers", 300) or "",
            ),
        )
        row = conn.execute(
            "SELECT * FROM diary_entries WHERE id = ?", (cursor.lastrowid,)
        ).fetchone()
    return dict(row)


def analytics_summary(user_id, days=14):
    days = min(max(int(days), 1), 180)
    since = datetime.now(UTC) - timedelta(days=days)
    rows = _entries_since(user_id, since)

    if not rows:
        return {
            "days": days,
            "entries_count": 0,
            "average_pain": None,
            "average_mood": None,
            "average_energy": None,
            "medication_adherence": None,
            "flags": ["Пока нет записей за выбранный период"],
            "timeline": [],
        }

    average_pain = mean(row["pain_level"] for row in rows)
    average_mood = mean(row["mood"] for row in rows)
    average_energy = mean(row["energy"] for row in rows)
    adherence = sum(row["medication_taken"] for row in rows) / len(rows)

    return {
        "days": days,
        "entries_count": len(rows),
        "average_pain": round(average_pain, 1),
        "average_mood": round(average_mood, 1),
        "average_energy": round(average_energy, 1),
        "medication_adherence": round(adherence * 100),
        "flags": _build_flags(rows, average_pain, average_mood, adherence),
        "timeline": [
            {
                "date": row["created_at"][:10],
                "pain_level": row["pain_level"],
                "mood": row["mood"],
                "energy": row["energy"],
            }
            for row in reversed(rows)
        ],
    }


def doctor_report(user_id, days=14):
    profile = get_profile(user_id)
    summary = analytics_summary(user_id, days)
    entries = [
        entry
        for entry in list_entries(user_id, limit=min(int(days) * 3, 100))
        if _parse_sqlite_datetime(entry["created_at"])
        >= datetime.now(UTC) - timedelta(days=int(days))
    ]

    return {
        "title": f"Отчет для врача за {days} дней",
        "generated_at": datetime.now(UTC).isoformat(),
        "patient": {
            "name": profile["name"],
            "age": profile["age"],
            "condition": profile["condition"],
            "doctor_name": profile.get("doctor_name"),
        },
        "summary": summary,
        "medications": profile["medications"],
        "recent_entries": entries[:10],
        "questions_for_doctor": _doctor_questions(summary),
        "disclaimer": "Отчет помогает подготовиться к приему и не заменяет консультацию врача.",
    }


def clear_diary(user_id):
    with get_conn() as conn:
        conn.execute("DELETE FROM diary_entries WHERE user_id = ?", (user_id,))


def _save_health_profile(conn, user_id, payload):
    conn.execute(
        """
        INSERT INTO health_profiles
            (user_id, sex, height_cm, weight_kg, city, doctor_name, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, datetime('now'))
        ON CONFLICT(user_id) DO UPDATE SET
            sex = excluded.sex,
            height_cm = excluded.height_cm,
            weight_kg = excluded.weight_kg,
            city = excluded.city,
            doctor_name = excluded.doctor_name,
            updated_at = datetime('now')
        """,
        (
            user_id,
            _optional_str(payload, "sex", 20),
            _optional_int(payload, "height_cm", 40, 260),
            _optional_float(payload, "weight_kg", 1, 300),
            _optional_str(payload, "city", 80),
            _optional_str(payload, "doctor_name", 120),
        ),
    )


def _replace_medications(conn, user_id, medications):
    if isinstance(medications, str):
        medications = [
            {"name": line.strip()}
            for line in medications.splitlines()
            if line.strip()
        ]
    if not isinstance(medications, list):
        medications = []

    conn.execute("UPDATE medications SET active = 0 WHERE user_id = ?", (user_id,))
    for medication in medications[:20]:
        if isinstance(medication, str):
            medication = {"name": medication}
        name = str(medication.get("name", "")).strip()
        if not name:
            continue
        conn.execute(
            """
            INSERT INTO medications (user_id, name, dosage, schedule, active)
            VALUES (?, ?, ?, ?, 1)
            """,
            (
                user_id,
                name[:120],
                str(medication.get("dosage", "")).strip()[:80] or None,
                str(medication.get("schedule", "")).strip()[:120] or None,
            ),
        )


def _entries_since(user_id, since):
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT *
            FROM diary_entries
            WHERE user_id = ? AND created_at >= ?
            ORDER BY created_at DESC, id DESC
            """,
            (user_id, since.strftime("%Y-%m-%d %H:%M:%S")),
        ).fetchall()
    return [dict(row) for row in rows]


def _build_flags(rows, average_pain, average_mood, adherence):
    flags = []
    high_pain_days = sum(1 for row in rows if row["pain_level"] >= 7)
    if high_pain_days:
        flags.append(f"Сильная боль отмечена {high_pain_days} раз")
    if average_pain >= 5:
        flags.append("Средний уровень боли повышен")
    if average_mood <= 2.5:
        flags.append("Настроение снижено, стоит обсудить это на приеме")
    if adherence < 0.8:
        flags.append("Прием лекарств нерегулярен")
    if not flags:
        flags.append("Выраженных тревожных паттернов за период не найдено")
    return flags


def _doctor_questions(summary):
    questions = ["Какие показатели мне важно отслеживать ежедневно?"]
    if summary["average_pain"] is not None and summary["average_pain"] >= 5:
        questions.append("Нужно ли корректировать лечение из-за частой боли?")
    if summary["medication_adherence"] is not None and summary["medication_adherence"] < 80:
        questions.append("Что делать, если я пропускаю прием лекарств?")
    if summary["average_mood"] is not None and summary["average_mood"] <= 2.5:
        questions.append("Может ли заболевание или терапия влиять на настроение?")
    return questions


def _hash_password(password, salt):
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt.encode("utf-8"),
        120_000,
    )
    return digest.hex()


def _verify_password(password, salt, expected_hash):
    actual_hash = _hash_password(password, salt)
    return hmac.compare_digest(actual_hash, expected_hash)


def _email(payload):
    value = str(payload.get("email", "")).strip().lower()
    if not EMAIL_RE.match(value):
        raise ValueError("Введите корректный email")
    return value


def _password(payload):
    value = str(payload.get("password", ""))
    if len(value) < 8:
        raise ValueError("Пароль должен быть не короче 8 символов")
    return value


def _parse_sqlite_datetime(value):
    return datetime.strptime(value, "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)


def _int_query(query, name, default):
    return int((query.get(name) or [default])[0])


def _required_str(payload, name, min_len, max_len):
    value = str(payload.get(name, "")).strip()
    if len(value) < min_len or len(value) > max_len:
        raise ValueError(f"{name} is invalid")
    return value


def _optional_str(payload, name, max_len):
    value = payload.get(name)
    if value is None or str(value).strip() == "":
        return None
    value = str(value).strip()
    if len(value) > max_len:
        raise ValueError(f"{name} is too long")
    return value


def _required_int(payload, name, min_value, max_value):
    try:
        value = int(payload.get(name))
    except (TypeError, ValueError):
        raise ValueError(f"{name} is invalid")
    if value < min_value or value > max_value:
        raise ValueError(f"{name} is out of range")
    return value


def _optional_int(payload, name, min_value, max_value):
    if payload.get(name) in (None, ""):
        return None
    return _required_int(payload, name, min_value, max_value)


def _optional_float(payload, name, min_value, max_value):
    if payload.get(name) in (None, ""):
        return None
    try:
        value = float(payload.get(name))
    except (TypeError, ValueError):
        raise ValueError(f"{name} is invalid")
    if value < min_value or value > max_value:
        raise ValueError(f"{name} is out of range")
    return value


def local_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def run(host="0.0.0.0", port=8000):
    init_db()
    server = ThreadingHTTPServer((host, port), ChronoMedHandler)
    lan_ip = local_ip()
    print("ChronoMed запущен", flush=True)
    print(f"На этом компьютере: http://127.0.0.1:{port}", flush=True)
    print(f"С другого компьютера в этой сети: http://{lan_ip}:{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="ChronoMed server")
    parser.add_argument("--host", default=os.getenv("HOST", "0.0.0.0"))
    parser.add_argument("--port", default=int(os.getenv("PORT", "8000")), type=int)
    args = parser.parse_args()
    run(args.host, args.port)
