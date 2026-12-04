import hashlib
import hmac
import os
import sqlite3

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "qkd_vault.db")


def hash_password(password: str, salt_hex: str = None) -> str:
    if salt_hex is None:
        salt_hex = os.urandom(16).hex()
    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt_hex),
        100_000,
    ).hex()
    return f"{salt_hex}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt_hex, expected_digest = stored_hash.split("$", 1)
    except ValueError:
        return False
    actual_digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt_hex),
        100_000,
    ).hex()
    return hmac.compare_digest(actual_digest, expected_digest)


def init_db(db_path: str = DB_PATH) -> None:
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'operator'
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS audit_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                operator_name TEXT NOT NULL,
                created_utc TEXT NOT NULL,
                distance_km REAL NOT NULL,
                qber_pct REAL NOT NULL,
                secret_bits INTEGER NOT NULL,
                status TEXT NOT NULL,
                audit_md TEXT NOT NULL
            )
            """
        )
        seeds = [
            ("alice", "bb84qkd", "operator"),
            ("admin", "quantum2026", "admin"),
        ]
        for uname, pwd, role in seeds:
            conn.execute(
                """
                INSERT OR IGNORE INTO users (username, password_hash, role)
                VALUES (?, ?, ?)
                """,
                (uname, hash_password(pwd), role),
            )
        conn.commit()
    finally:
        conn.close()


def register_operator(username: str, password: str, db_path: str = DB_PATH) -> tuple:
    clean_user = username.strip().lower()
    if len(clean_user) < 3:
        return False, "Operator ID must be at least 3 characters."
    if len(password) < 6:
        return False, "Access Key must be at least 6 characters."

    init_db(db_path)
    conn = sqlite3.connect(db_path)
    try:
        cur = conn.execute("SELECT 1 FROM users WHERE username = ?", (clean_user,))
        if cur.fetchone() is not None:
            return False, "That Operator ID already exists."
        conn.execute(
            "INSERT INTO users (username, password_hash, role) VALUES (?, ?, ?)",
            (clean_user, hash_password(password), "operator"),
        )
        conn.commit()
        return True, f"Account created for '{clean_user}'. Switch to Sign In to enter."
    finally:
        conn.close()


def authenticate_operator(username: str, password: str, db_path: str = DB_PATH) -> bool:
    clean_user = username.strip().lower()
    init_db(db_path)
    conn = sqlite3.connect(db_path)
    try:
        cur = conn.execute(
            "SELECT password_hash FROM users WHERE username = ?",
            (clean_user,),
        )
        row = cur.fetchone()
        if row is None:
            return False
        return verify_password(password, row[0])
    finally:
        conn.close()


def save_audit_run(
    operator_name: str,
    created_utc: str,
    distance_km: float,
    qber_pct: float,
    secret_bits: int,
    status: str,
    audit_md: str,
    db_path: str = DB_PATH,
) -> None:
    init_db(db_path)
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            """
            INSERT INTO audit_runs (
                operator_name, created_utc, distance_km,
                qber_pct, secret_bits, status, audit_md
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                operator_name.strip().lower() or "operator",
                created_utc,
                float(distance_km),
                float(qber_pct),
                int(secret_bits),
                status,
                audit_md,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def list_recent_runs(operator_name: str, limit: int = 10, db_path: str = DB_PATH) -> list:
    init_db(db_path)
    clean_user = operator_name.strip().lower()
    conn = sqlite3.connect(db_path)
    try:
        if clean_user == "admin":
            cur = conn.execute(
                """
                SELECT id, operator_name, created_utc, distance_km, qber_pct, secret_bits, status
                FROM audit_runs
                ORDER BY id DESC
                LIMIT ?
                """,
                (int(limit),),
            )
        else:
            cur = conn.execute(
                """
                SELECT id, operator_name, created_utc, distance_km, qber_pct, secret_bits, status
                FROM audit_runs
                WHERE operator_name = ?
                ORDER BY id DESC
                LIMIT ?
                """,
                (clean_user, int(limit)),
            )
        cols = ["ID", "Operator", "UTC Time", "Distance (km)", "QBER (%)", "Secret Bits", "Status"]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    finally:
        conn.close()