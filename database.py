import sqlite3
import os
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'qrcode.db')


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_db()
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            nome TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'funcionario',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS scans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            scanned_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            ip_address TEXT,
            user_agent TEXT,
            FOREIGN KEY (user_id) REFERENCES users(id)
        );

        CREATE TABLE IF NOT EXISTS config (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );
    ''')
    conn.commit()
    conn.close()


def seed_admin():
    conn = get_db()
    admin = conn.execute("SELECT id FROM users WHERE username = ?", ('admin',)).fetchone()
    if not admin:
        from werkzeug.security import generate_password_hash
        conn.execute(
            "INSERT INTO users (username, password_hash, nome, role) VALUES (?, ?, ?, ?)",
            ('admin', generate_password_hash('admin123'), 'Administrador', 'admin')
        )
        conn.commit()
    conn.close()


def get_user_by_id(user_id):
    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    conn.close()
    return user


def get_user_by_username(username):
    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    conn.close()
    return user


def get_all_users():
    conn = get_db()
    users = conn.execute("SELECT * FROM users ORDER BY nome").fetchall()
    conn.close()
    return users


def get_funcionarios():
    conn = get_db()
    users = conn.execute(
        "SELECT * FROM users WHERE role = 'funcionario' ORDER BY nome"
    ).fetchall()
    conn.close()
    return users


def create_user(username, password_hash, nome, role='funcionario'):
    conn = get_db()
    conn.execute(
        "INSERT INTO users (username, password_hash, nome, role) VALUES (?, ?, ?, ?)",
        (username, password_hash, nome, role)
    )
    conn.commit()
    conn.close()


def delete_user(user_id):
    conn = get_db()
    conn.execute("DELETE FROM scans WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
    conn.commit()
    conn.close()


def log_scan(user_id, ip_address=None, user_agent=None):
    conn = get_db()
    conn.execute(
        "INSERT INTO scans (user_id, ip_address, user_agent) VALUES (?, ?, ?)",
        (user_id, ip_address, user_agent)
    )
    conn.commit()
    conn.close()


def get_scan_count(user_id, start_date=None, end_date=None):
    conn = get_db()
    query = "SELECT COUNT(*) as count FROM scans WHERE user_id = ?"
    params = [user_id]

    if start_date:
        query += " AND scanned_at >= ?"
        params.append(start_date)
    if end_date:
        query += " AND scanned_at <= ?"
        params.append(end_date)

    result = conn.execute(query, params).fetchone()
    conn.close()
    return result['count']


def get_all_scan_counts(start_date=None, end_date=None):
    conn = get_db()
    query = '''
        SELECT u.id, u.nome, u.username, COUNT(s.id) as total_scans
        FROM users u
        LEFT JOIN scans s ON u.id = s.user_id
    '''
    params = []
    conditions = []

    if start_date:
        conditions.append("s.scanned_at >= ?")
        params.append(start_date)
    if end_date:
        conditions.append("s.scanned_at <= ?")
        params.append(end_date)

    if conditions:
        query += " WHERE " + " AND ".join(conditions)

    query += " GROUP BY u.id ORDER BY total_scans DESC"

    result = conn.execute(query, params).fetchall()
    conn.close()
    return result


def get_scans_by_user(user_id, limit=50):
    conn = get_db()
    scans = conn.execute(
        "SELECT * FROM scans WHERE user_id = ? ORDER BY scanned_at DESC LIMIT ?",
        (user_id, limit)
    ).fetchall()
    conn.close()
    return scans


def get_recent_scans(limit=100):
    conn = get_db()
    scans = conn.execute('''
        SELECT s.*, u.nome as user_nome
        FROM scans s
        JOIN users u ON s.user_id = u.id
        ORDER BY s.scanned_at DESC
        LIMIT ?
    ''', (limit,)).fetchall()
    conn.close()
    return scans


def get_config(key):
    conn = get_db()
    row = conn.execute("SELECT value FROM config WHERE key = ?", (key,)).fetchone()
    conn.close()
    return row['value'] if row else None


def set_config(key, value):
    conn = get_db()
    conn.execute(
        "INSERT OR REPLACE INTO config (key, value) VALUES (?, ?)",
        (key, value)
    )
    conn.commit()
    conn.close()
