#!/usr/bin/env python3
"""
Lugeja - Kaasaegne, minimalistlik veebirakendus RSS voogude ja veebiuudiste lugemiseks.
"""

import os
import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

TALLINN_TZ = ZoneInfo("Europe/Tallinn")
import base64
import hashlib
import html
import json
import re
import secrets
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from functools import wraps
import requests
from flask import Flask, render_template, request, jsonify, Response, send_from_directory, make_response, session
from werkzeug.security import generate_password_hash, check_password_hash

import parser

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = (os.environ.get('DATABASE_PATH') or os.path.join(BASE_DIR, 'lugeja.db')).strip()

# Laeme lokaalselt .env faili väärtused, kui fail eksisteerib
_env_file = os.path.join(BASE_DIR, '.env')
try:
    from dotenv import load_dotenv
    load_dotenv(_env_file)
except ImportError:
    if os.path.exists(_env_file):
        try:
            with open(_env_file, 'r', encoding='utf-8') as _f:
                for _line in _f:
                    _line = _line.strip()
                    if _line and not _line.startswith('#') and '=' in _line:
                        _k, _v = _line.split('=', 1)
                        _k, _v = _k.strip(), _v.strip().strip('"').strip("'")
                        if _k and _k not in os.environ:
                            os.environ[_k] = _v
        except Exception:
            pass

def _get_env_int(name: str, default: int, min_val: int = 1) -> int:
    try:
        val = os.environ.get(name)
        return max(min_val, int(val.strip())) if val and val.strip() else default
    except (ValueError, TypeError):
        return default

# Artiklite säilitamise piirangud allika kohta (konfigureeritavad keskkonnamuutujatega)
MAX_UNREAD_PER_SOURCE = _get_env_int('MAX_UNREAD_PER_SOURCE', 1000, min_val=50)
MAX_READ_PER_SOURCE = _get_env_int('MAX_READ_PER_SOURCE', 250, min_val=10)
DELETED_ARTICLES_RETENTION_DAYS = _get_env_int('DELETED_ARTICLES_RETENTION_DAYS', 30, min_val=1)


app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024
app.config['DATABASE'] = DB_PATH
configured_secret = os.environ.get('SECRET_KEY')
if not configured_secret:
    # Turvaline võti, kui keskkonnamuutujat pole määratud.
    # Salvestame lokaalsesse faili, et mitme Gunicorni töötajaga (multi-worker) seansid püsiksid stabiilsena.
    secret_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.secret_key')
    try:
        if os.path.exists(secret_file):
            with open(secret_file, 'r', encoding='utf-8') as f:
                app.secret_key = f.read().strip()
        else:
            new_key = secrets.token_hex(32)
            with open(secret_file, 'w', encoding='utf-8') as f:
                f.write(new_key)
            app.secret_key = new_key
    except Exception:
        app.secret_key = secrets.token_hex(32)
        if not app.debug:
            app.logger.warning("HOIATUS: SECRET_KEY puudub ja .secret_key faili ei saanud salvestada.")
else:
    app.secret_key = configured_secret
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_NAME'] = 'lugeja_session'
app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(days=365)
is_render = bool(os.environ.get('RENDER') or os.environ.get('RENDER_SERVICE_ID'))
is_railway = bool(os.environ.get('RAILWAY_ENVIRONMENT') or os.environ.get('RAILWAY_SERVICE_ID') or os.environ.get('RAILWAY_PROJECT_ID'))
is_secure_env = os.environ.get('SESSION_COOKIE_SECURE', '').strip().lower() in ('1', 'true', 'yes')
app.config['SESSION_COOKIE_SECURE'] = bool(is_render or is_railway or is_secure_env)

# Lukustus andmebaasi tehingute ja uuendamiste koordineerimiseks
refresh_lock = threading.Lock()
active_user_refreshes = set()
global_is_refreshing = False
user_refresh_results = {}  # user_id -> dict
global_refresh_result = {
    'completed_at': None,
    'new_articles': 0,
    'error': None
}

# Turso pilve-andmebaasi seadistus (kui keskkonnamuutujad on määratud)
TURSO_DATABASE_URL = (os.environ.get('TURSO_DATABASE_URL') or os.environ.get('DATABASE_URL') or '').strip()
TURSO_AUTH_TOKEN = (os.environ.get('TURSO_AUTH_TOKEN') or '').strip().strip('"').strip("'")
IS_TURSO = bool(TURSO_DATABASE_URL and ('turso.io' in TURSO_DATABASE_URL or TURSO_DATABASE_URL.startswith(('libsql://', 'https://', 'http://'))))

class LibsqlRow:
    """Row-objekt, mis tagab sqlite3.Row-ga identse liidese nii indeksite kui veergude nimedega."""
    def __init__(self, description, values):
        self._values = tuple(values)
        self._fields = {}
        for i, col in enumerate(description):
            name = col[0]
            self._fields[name] = i
            self._fields[name.lower()] = i

    def __getitem__(self, item):
        if isinstance(item, int):
            return self._values[item]
        if isinstance(item, str):
            if item in self._fields:
                return self._values[self._fields[item]]
            item_lower = item.lower()
            if item_lower in self._fields:
                return self._values[self._fields[item_lower]]
        raise KeyError(item)

    def get(self, item, default=None):
        try:
            return self[item]
        except (KeyError, IndexError):
            return default

    def __contains__(self, item):
        if isinstance(item, str):
            return item in self._fields or item.lower() in self._fields
        return False

    def keys(self):
        seen = set()
        res = []
        for k in self._fields.keys():
            if k.lower() not in seen:
                seen.add(k.lower())
                res.append(k)
        return res

    def values(self):
        return self._values

    def items(self):
        return [(k, self[k]) for k in self.keys()]

    def __iter__(self):
        return iter(self.keys())

    def __len__(self):
        return len(self._values)

    def __repr__(self):
        return f"<LibsqlRow {dict(self.items())}>"

class TursoCursor:
    """Cursor-wrapper Turso HTTP Pipeline API jaoks."""
    def __init__(self, client):
        self._client = client
        self._rows = []
        self._idx = 0
        self._cols = []
        self.lastrowid = None
        self.rowcount = -1
        self.description = None

    def execute(self, sql, params=None):
        cols, rows, affected, last_id = self._client._execute_single(sql, params)
        self._cols = cols
        self._rows = rows
        self._idx = 0
        self.rowcount = affected if affected is not None else -1
        try:
            self.lastrowid = int(last_id) if last_id is not None else None
        except (ValueError, TypeError):
            self.lastrowid = last_id
        if cols:
            self.description = [(c, None, None, None, None, None, None) for c in cols]
        else:
            self.description = None
        return self

    def executemany(self, sql, params_list):
        if not params_list:
            self._rows = []
            self._idx = 0
            self.rowcount = 0
            self.description = None
            return self
        total_affected, last_id = self._client._execute_batch(sql, params_list)
        self._rows = []
        self._idx = 0
        self.rowcount = total_affected
        try:
            self.lastrowid = int(last_id) if last_id is not None else None
        except (ValueError, TypeError):
            self.lastrowid = last_id
        self.description = None
        return self

    def fetchone(self):
        if self._idx < len(self._rows):
            row = self._rows[self._idx]
            self._idx += 1
            if self.description:
                return LibsqlRow(self.description, row)
            return row
        return None

    def fetchall(self):
        if self._idx >= len(self._rows):
            return []
        remaining = self._rows[self._idx:]
        self._idx = len(self._rows)
        if self.description:
            return [LibsqlRow(self.description, r) for r in remaining]
        return remaining

    def close(self):
        self._rows = []
        self._idx = 0

_thread_local = threading.local()

def _get_turso_session(auth_token):
    session = getattr(_thread_local, 'turso_session', None)
    stored_token = getattr(_thread_local, 'turso_token', None)
    if session is None or stored_token != auth_token:
        if session:
            try:
                session.close()
            except Exception:
                pass
        session = requests.Session()
        adapter = requests.adapters.HTTPAdapter(pool_connections=10, pool_maxsize=20)
        session.mount('https://', adapter)
        session.mount('http://', adapter)
        session.headers.update({
            'Authorization': f'Bearer {auth_token}',
            'Content-Type': 'application/json'
        })
        _thread_local.turso_session = session
        _thread_local.turso_token = auth_token
    return session

class TursoHttpClient:
    """
    Turso HTTP Pipeline API klient.
    Kasutab Turso ametlikku /v2/pipeline otspunkti üle HTTPS-i.
    Eelised:
      - Töötab 100% stabiilselt ilma Rust/C lisamoodulite hangumiste või ühenduse katkemisteta.
      - Toetab rangeid päringute ajalõppe (timeout=15s), välistades lõputu laadimise.
      - Lõimeturvaline ja sobib ideaalselt Render / Gunicorn pilvekeskkondadesse.
      - Kasutab lõimepõhist ühenduste basseini (Connection Pool), vältides TLS kätlusi igal päringul.
    """
    def __init__(self, db_url, auth_token, timeout=15):
        clean_url = db_url.strip()
        if clean_url.startswith('libsql://'):
            self.base_url = 'https://' + clean_url[len('libsql://'):]
        elif clean_url.startswith(('http://', 'https://')):
            self.base_url = clean_url
        else:
            self.base_url = 'https://' + clean_url
        self.endpoint = self.base_url.rstrip('/') + '/v2/pipeline'
        self.auth_token = auth_token.strip()
        self.timeout = timeout
        self.session = _get_turso_session(self.auth_token)

    def _to_arg(self, val):
        if val is None:
            return {'type': 'null'}
        elif isinstance(val, bool):
            return {'type': 'integer', 'value': str(int(val))}
        elif isinstance(val, int):
            return {'type': 'integer', 'value': str(val)}
        elif isinstance(val, float):
            return {'type': 'float', 'value': val}
        elif isinstance(val, bytes):
            return {'type': 'blob', 'base64': base64.b64encode(val).decode('ascii')}
        else:
            return {'type': 'text', 'value': str(val)}

    def _from_val(self, v):
        if not isinstance(v, dict):
            return v
        t = v.get('type')
        if t == 'null':
            return None
        elif t == 'integer':
            val = v.get('value', 0)
            try:
                return int(val)
            except (ValueError, TypeError):
                return val
        elif t == 'float':
            return float(v.get('value', 0.0))
        elif t == 'blob':
            b64 = v.get('base64', '')
            return base64.b64decode(b64) if b64 else b''
        return v.get('value')

    def _execute_single(self, sql, params=None):
        args = []
        if params is not None:
            if isinstance(params, (list, tuple)):
                args = [self._to_arg(p) for p in params]
            else:
                args = [self._to_arg(params)]

        payload = {
            "requests": [
                {
                    "type": "execute",
                    "stmt": {
                        "sql": sql,
                        "args": args
                    }
                },
                {"type": "close"}
            ]
        }

        resp = self.session.post(
            self.endpoint,
            json=payload,
            timeout=self.timeout
        )

        if resp.status_code != 200:
            raise Exception(f"Turso HTTP viga ({resp.status_code}): {resp.text}")

        data = resp.json()
        results = data.get('results', [])
        if not results:
            return [], [], 0, None

        res0 = results[0]
        if res0.get('type') == 'error':
            err_msg = (res0.get('error') or {}).get('message', 'Tundmatu Turso viga')
            if 'unique' in err_msg.lower():
                raise sqlite3.IntegrityError(err_msg)
            raise sqlite3.OperationalError(err_msg)

        resp_dict = res0.get('response') or {}
        exec_res = resp_dict.get('result') or {}
        raw_cols = exec_res.get('cols') or []
        cols = [c['name'] for c in raw_cols] if raw_cols else []
        raw_rows = exec_res.get('rows') or []
        rows = [[self._from_val(cell) for cell in r] for r in raw_rows] if raw_rows else []
        affected = exec_res.get('affected_row_count', 0)
        last_id = exec_res.get('last_insert_rowid')
        return cols, rows, affected, last_id

    def _execute_batch(self, sql, params_list):
        if not params_list:
            return 0, None

        chunk_size = 30
        total_affected = 0
        last_id = None

        for i in range(0, len(params_list), chunk_size):
            chunk = params_list[i:i + chunk_size]
            pipeline_requests = []
            for params in chunk:
                args = []
                if params is not None:
                    if isinstance(params, (list, tuple)):
                        args = [self._to_arg(p) for p in params]
                    else:
                        args = [self._to_arg(params)]
                pipeline_requests.append({
                    "type": "execute",
                    "stmt": {
                        "sql": sql,
                        "args": args
                    }
                })
            pipeline_requests.append({"type": "close"})

            resp = self.session.post(
                self.endpoint,
                json={"requests": pipeline_requests},
                timeout=max(self.timeout, 25)
            )

            if resp.status_code != 200:
                raise Exception(f"Turso batch HTTP viga ({resp.status_code}): {resp.text}")

            data = resp.json()
            for r in data.get('results', []):
                if r.get('type') == 'error':
                    err_msg = (r.get('error') or {}).get('message', 'Tundmatu Turso viga')
                    if 'unique' in err_msg.lower():
                        continue
                    raise sqlite3.OperationalError(err_msg)
                if r.get('type') == 'ok':
                    resp_dict = r.get('response') or {}
                    res_data = resp_dict.get('result') or {}
                    total_affected += res_data.get('affected_row_count', 0)
                    if res_data.get('last_insert_rowid') is not None:
                        last_id = res_data.get('last_insert_rowid')

        return total_affected, last_id

    def cursor(self):
        return TursoCursor(self)

    def execute(self, sql, params=None):
        cur = self.cursor()
        cur.execute(sql, params)
        return cur

    def executemany(self, sql, params_list):
        cur = self.cursor()
        cur.executemany(sql, params_list)
        return cur

    def execute_transaction(self, statements_and_params):
        """
        Käivitab mitu SQL-lauset ühes aatomilises Turso Hrana v2 batch-transaktsioonis
        (BEGIN ... COMMIT, vea korral automaatne ROLLBACK) ja tagastab iga lause affected_row_count loendi.
        statements_and_params on loend (sql, params) paaridest.
        """
        if not statements_and_params:
            return []
        steps = [{"stmt": {"sql": "BEGIN"}}]
        for idx, (sql, params) in enumerate(statements_and_params, start=1):
            args = []
            if params is not None:
                if isinstance(params, (list, tuple)):
                    args = [self._to_arg(p) for p in params]
                else:
                    args = [self._to_arg(params)]
            steps.append({
                "condition": {"type": "ok", "step": idx - 1},
                "stmt": {"sql": sql, "args": args}
            })
        last_stmt_idx = len(statements_and_params)
        steps.append({
            "condition": {"type": "ok", "step": last_stmt_idx},
            "stmt": {"sql": "COMMIT"}
        })
        steps.append({
            "condition": {"type": "not", "cond": {"type": "ok", "step": last_stmt_idx}},
            "stmt": {"sql": "ROLLBACK"}
        })

        resp = self.session.post(
            self.endpoint,
            json={"requests": [{"type": "batch", "batch": {"steps": steps}}, {"type": "close"}]},
            timeout=max(self.timeout, 25)
        )
        if resp.status_code != 200:
            raise Exception(f"Turso transaktsiooni HTTP viga ({resp.status_code}): {resp.text}")
        data = resp.json()
        results = data.get('results') or []
        if not results:
            return []
        res0 = results[0]
        if res0.get('type') == 'error':
            err_msg = (res0.get('error') or {}).get('message', 'Tundmatu Turso transaktsiooni viga')
            raise sqlite3.OperationalError(err_msg)

        batch_res = (res0.get('response') or {}).get('result') or {}
        for err in (batch_res.get('step_errors') or []):
            if err:
                err_msg = err.get('message', 'Tundmatu Turso transaktsiooni viga')
                raise sqlite3.OperationalError(err_msg)

        step_results = batch_res.get('step_results') or []
        return [
            int(sr.get('affected_row_count', 0)) if sr else 0
            for sr in step_results[1:1 + last_stmt_idx]
        ]

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        # Sessioon säilitatakse lõimes ühenduste taaskasutamiseks (Connection Pooling)
        pass

def get_db_connection():
    if IS_TURSO:
        return TursoHttpClient(TURSO_DATABASE_URL, TURSO_AUTH_TOKEN)
    else:
        conn = sqlite3.connect(app.config['DATABASE'], timeout=30.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA foreign_keys = ON")
        except Exception:
            pass
        return conn

def prune_unread_articles(cursor, source_id, max_unread=None, max_read=None):
    """
    Iga andmeallika kohta hoitakse alles maksimaalselt `max_unread` (vaikimisi 1000) lugemata uudist
    ja maksimaalselt `max_read` (vaikimisi 250) loetud uudist.
    Uute uudiste lisandumisel alustatakse vanemate kustutamist tagantpoolt.
    Kärbitud artiklite URL-id lisatakse tabelisse deleted_articles, et RSS uuendus neid tagasi ei laadiks.
    Hiljem lugemiseks märgitud lood (is_read_later = 1) ei kustu andmebaasist kunagi.
    """
    if max_unread is None:
        max_unread = MAX_UNREAD_PER_SOURCE
    if max_read is None:
        max_read = MAX_READ_PER_SOURCE

    try:
        # 1. Salvesta ja kärbi loetud uudised (kuni max_read viimast allika kohta)
        cursor.execute("""
            INSERT OR IGNORE INTO deleted_articles (source_id, url)
            SELECT source_id, url FROM articles
            WHERE source_id = ? AND is_read = 1 AND (is_read_later = 0 OR is_read_later IS NULL)
            ORDER BY published_at DESC, id DESC
            LIMIT 100000 OFFSET ?
        """, (source_id, max_read))

        cursor.execute("""
            DELETE FROM articles
            WHERE id IN (
                SELECT id FROM articles
                WHERE source_id = ? AND is_read = 1 AND (is_read_later = 0 OR is_read_later IS NULL)
                ORDER BY published_at DESC, id DESC
                LIMIT 100000 OFFSET ?
            )
        """, (source_id, max_read))

        # 2. Salvesta ja kärbi üleliigsed lugemata uudised (max_unread)
        cursor.execute("""
            INSERT OR IGNORE INTO deleted_articles (source_id, url)
            SELECT source_id, url FROM articles
            WHERE source_id = ? AND is_read = 0 AND (is_read_later = 0 OR is_read_later IS NULL)
            ORDER BY published_at DESC, id DESC
            LIMIT 100000 OFFSET ?
        """, (source_id, max_unread))

        cursor.execute("""
            DELETE FROM articles
            WHERE id IN (
                SELECT id FROM articles
                WHERE source_id = ? AND is_read = 0 AND (is_read_later = 0 OR is_read_later IS NULL)
                ORDER BY published_at DESC, id DESC
                LIMIT 100000 OFFSET ?
            )
        """, (source_id, max_unread))
    except Exception as e:
        print(f"Hoiatus artiklite kärpimisel: {e}")

def init_db():
    if IS_TURSO:
        print(f"[Lugeja] Kasutatakse Turso pilve-andmebaasi HTTP API kaudu: {TURSO_DATABASE_URL}")
    else:
        print(f"[Lugeja] Kasutatakse kohalikku SQLite andmebaasi: {app.config['DATABASE']}")
    conn = get_db_connection()
    cursor = conn.cursor()

    # 0. Users tabel
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            email TEXT,
            is_admin BOOLEAN DEFAULT 0,
            api_token TEXT UNIQUE,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)
    try:
        cursor.execute("ALTER TABLE users ADD COLUMN api_token TEXT")
    except Exception:
        pass

    # 1. Sources tabel (kasutajapõhine, paindlike siltidega)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sources (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            url TEXT NOT NULL,
            is_rss BOOLEAN DEFAULT 1,
            logo_url TEXT,
            tags TEXT DEFAULT '',
            last_polled_at DATETIME,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, url)
        )
    """)

    # 2. Articles tabel (allikapõhine, kuulub allika kaudu kasutajale)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS articles (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_id INTEGER NOT NULL REFERENCES sources (id) ON DELETE CASCADE,
            title TEXT NOT NULL,
            url TEXT NOT NULL,
            image_url TEXT,
            published_at DATETIME,
            is_read BOOLEAN DEFAULT 0,
            is_read_later BOOLEAN DEFAULT 0,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(source_id, url)
        )
    """)

    try:
        cursor.execute("ALTER TABLE users ADD COLUMN email TEXT")
    except Exception:
        pass
    # Migratsioon: eemaldame vajadusel vanad seadmete loendurite veerud
    try:
        cursor.execute("ALTER TABLE users DROP COLUMN device_mobile_count")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE users DROP COLUMN device_desktop_count")
    except Exception:
        pass

    # Migratsioon: eemaldame kasutajate tabelist vanad statistika loendurid
    try:
        cursor.execute("ALTER TABLE users DROP COLUMN total_scrolled_count")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE users DROP COLUMN total_opened_count")
    except Exception:
        pass

    # Migratsioon: eemaldame allikate tabelist vanad loendurite veerud (aktiivseim ja loetuim)
    try:
        cursor.execute("ALTER TABLE sources DROP COLUMN total_articles_count")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE sources DROP COLUMN total_opened_count")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE sources DROP COLUMN total_read_count")
    except Exception:
        pass
    try:
        cursor.execute("DROP INDEX IF EXISTS idx_users_email")
    except Exception:
        pass

    # Migratsioon: eemaldame artiklite tabelist vana statistika veeru is_opened ja selle indeksi
    try:
        cursor.execute("DROP INDEX IF EXISTS idx_articles_source_opened")
    except Exception:
        pass
    try:
        cursor.execute("ALTER TABLE articles DROP COLUMN is_opened")
    except Exception:
        pass

    # Migratsioon: lisame vajadusel tags veeru allikate tabelisse
    try:
        cursor.execute("ALTER TABLE sources ADD COLUMN tags TEXT DEFAULT ''")
    except Exception:
        pass

    # Migratsioon: kopeeri vanad kategooriate nimed tags veergu, kui categories tabel veel eksisteerib
    try:
        cursor.execute("""
            UPDATE sources
            SET tags = LOWER((SELECT name FROM categories WHERE categories.id = sources.category_id))
            WHERE category_id IS NOT NULL AND (tags IS NULL OR tags = '')
        """)
    except Exception:
        pass

    # Kustuta category_id veerg sources tabelist, et vältida foreign key vigu
    try:
        cursor.execute("ALTER TABLE sources DROP COLUMN category_id")
    except Exception:
        pass

    # Kustuta vanad kategooriate indeksid ja tabel
    try:
        cursor.execute("DROP INDEX IF EXISTS idx_categories_user")
    except Exception:
        pass
    try:
        cursor.execute("DROP INDEX IF EXISTS idx_categories_user_name")
    except Exception:
        pass
    try:
        cursor.execute("DROP INDEX IF EXISTS idx_sources_category")
    except Exception:
        pass
    try:
        cursor.execute("DROP TABLE IF EXISTS categories")
    except Exception:
        pass

    # 4. Password resets tabel (parooli taastamise koodid)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS password_resets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
            token_hash TEXT NOT NULL,
            expires_at DATETIME NOT NULL,
            used_at DATETIME,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 5. Keyword filters tabel (kasutajapõhised pealkirjade märksõnafiltrid)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS keyword_filters (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users (id) ON DELETE CASCADE,
            keyword TEXT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(user_id, keyword)
        )
    """)

    # 6. Kustutatud artiklite tabel (väldib kustutatud lugude uuesti lisamist RSS uuendamisel)
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS deleted_articles (
            source_id INTEGER NOT NULL REFERENCES sources (id) ON DELETE CASCADE,
            url TEXT NOT NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY(source_id, url)
        )
    """)

    # Migratsioon: lisame vajadusel created_at veeru deleted_articles tabelisse olemasolevates andmebaasides
    try:
        cursor.execute("ALTER TABLE deleted_articles ADD COLUMN created_at DATETIME")
    except Exception:
        pass
    try:
        cursor.execute("UPDATE deleted_articles SET created_at = CURRENT_TIMESTAMP WHERE created_at IS NULL")
    except Exception:
        pass

    # Indeksid kiireks pärimiseks
    try:
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_sources_user ON sources(user_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_sources_tags ON sources(tags)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_articles_source_read ON articles(source_id, is_read)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_articles_source_read_pub ON articles(source_id, is_read, published_at DESC, id DESC)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_articles_published ON articles(published_at DESC)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_articles_read_later ON articles(is_read_later)")
        cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_email_nocase ON users(email COLLATE NOCASE) WHERE email IS NOT NULL")
        cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username_nocase ON users(username COLLATE NOCASE)")
        cursor.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_users_api_token ON users(api_token) WHERE api_token IS NOT NULL")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_password_resets_token ON password_resets(token_hash)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_password_resets_user ON password_resets(user_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_keyword_filters_user ON keyword_filters(user_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_deleted_articles_created ON deleted_articles(created_at)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_deleted_articles_source_created ON deleted_articles(source_id, created_at)")
    except Exception as e:
        print(f"Hoiatus indeksite loomisel: {e}")

    # Kärbime vananenud deleted_articles kirjed (vanemad kui DELETED_ARTICLES_RETENTION_DAYS päeva)
    try:
        cursor.execute("""
            DELETE FROM deleted_articles
            WHERE created_at < datetime('now', ?)
        """, (f"-{DELETED_ARTICLES_RETENTION_DAYS} days",))
    except Exception as e:
        print(f"Hoiatus deleted_articles esialgsel kärpimisel: {e}")

    # Kärbime olemasolevad loetud artiklid (kuni MAX_READ_PER_SOURCE viimast allika kohta) ühes komplektses päringus
    try:
        cursor.execute("""
            INSERT OR IGNORE INTO deleted_articles (source_id, url)
            SELECT source_id, url FROM (
                SELECT source_id, url, ROW_NUMBER() OVER (PARTITION BY source_id ORDER BY published_at DESC, id DESC) as rn
                FROM articles
                WHERE is_read = 1 AND (is_read_later = 0 OR is_read_later IS NULL)
            ) WHERE rn > ?
        """, (MAX_READ_PER_SOURCE,))
        cursor.execute("""
            DELETE FROM articles
            WHERE id IN (
                SELECT id FROM (
                    SELECT id, ROW_NUMBER() OVER (PARTITION BY source_id ORDER BY published_at DESC, id DESC) as rn
                    FROM articles
                    WHERE is_read = 1 AND (is_read_later = 0 OR is_read_later IS NULL)
                ) WHERE rn > ?
            )
        """, (MAX_READ_PER_SOURCE,))
    except Exception as e:
        print(f"Hoiatus loetud artiklite esialgsel kärpimisel: {e}")

    conn.commit()
    conn.close()

def is_valid_email(email_str):
    """Kontrollib e-posti aadressi baasvormingu korrektsust."""
    if not email_str or not isinstance(email_str, str):
        return False
    email_regex = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"
    return bool(re.match(email_regex, email_str.strip()))

def send_password_reset_email(to_email, reset_url, username=""):
    """
    Saadab parooli taastamise e-kirja.
    Kui SMTP keskkonnamuutujat SMTP_HOST pole määratud, kuvab taastamislingi konsoolis
    ja tagastab True (arendus- ja testrežiim).
    """
    smtp_host = os.environ.get('SMTP_HOST', '').strip()
    smtp_port_raw = os.environ.get('SMTP_PORT', '587').strip()
    try:
        smtp_port = int(smtp_port_raw)
    except ValueError:
        smtp_port = 587
    smtp_user = os.environ.get('SMTP_USER', '').strip()
    smtp_pass = os.environ.get('SMTP_PASSWORD', '').strip()
    smtp_from = os.environ.get('SMTP_FROM', '').strip() or smtp_user or 'noreply@lugeja.app'
    use_tls = os.environ.get('SMTP_TLS', 'true').strip().lower() in ('1', 'true', 'yes')
    use_ssl = os.environ.get('SMTP_SSL', 'false').strip().lower() in ('1', 'true', 'yes') or smtp_port == 465

    if not to_email or '\r' in to_email or '\n' in to_email:
        return False
    clean_to = to_email.strip()
    if not is_valid_email(clean_to):
        return False

    if not smtp_host:
        print("\n" + "=" * 60)
        print("[Lugeja] PAROOLI TAASTAMINE (SMTP_HOST pole määratud)")
        print(f"Saaja e-post: {clean_to}")
        if username:
            print(f"Kasutaja:     {username}")
        print(f"Taastamislink: {reset_url}")
        print("=" * 60 + "\n")
        return True

    try:
        escaped_username = html.escape(username)
        escaped_reset_url = html.escape(reset_url)

        msg = MIMEMultipart('alternative')
        msg['Subject'] = 'Lugeja - Parooli taastamine'
        msg['From'] = f"Lugeja <{smtp_from}>"
        msg['To'] = clean_to

        user_greeting = f" {username}" if username else ""
        plain_text = (
            f"Tere{user_greeting}!\n\n"
            f"Oled taotlenud Lugeja rakenduse parooli taastamist.\n"
            f"Uue parooli määramiseks ava järgmine link:\n\n"
            f"{reset_url}\n\n"
            f"See link kehtib 1 tund. Kui sa ei taotlenud parooli taastamist, võid seda kirja eirata.\n\n"
            f"Parimate soovidega,\nLugeja meeskond"
        )

        html_content = f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <style>
    body {{
      font-family: Roboto, -apple-system, BlinkMacSystemFont, 'Segoe UI', Helvetica, Arial, sans-serif;
      background-color: #0F1511;
      color: #DEE4DE;
      padding: 30px 15px;
      margin: 0;
    }}
    .container {{
      max-width: 500px;
      margin: 0 auto;
      background-color: #1B211D;
      border: 1px solid #303632;
      border-radius: 20px;
      padding: 32px 28px;
    }}
    .brand-title {{
      font-size: 22px;
      font-weight: 700;
      color: #8BD69E;
      letter-spacing: -0.01em;
      margin-bottom: 20px;
    }}
    h1 {{
      font-size: 18px;
      font-weight: 600;
      color: #DEE4DE;
      margin: 0 0 16px 0;
    }}
    p {{
      font-size: 14px;
      line-height: 1.6;
      color: #BFC9C0;
      margin: 0 0 18px 0;
    }}
    .btn {{
      display: inline-block;
      background-color: #8BD69E;
      color: #003919 !important;
      text-decoration: none;
      font-weight: 600;
      font-size: 14px;
      padding: 12px 28px;
      border-radius: 9999px;
      margin: 8px 0 20px 0;
    }}
    .link-alt {{
      font-size: 12px;
      color: #89938B;
      word-break: break-all;
    }}
    .footer {{
      font-size: 12px;
      color: #89938B;
      border-top: 1px solid #303632;
      padding-top: 16px;
      margin-top: 24px;
    }}
  </style>
</head>
<body>
  <div class="container">
    <div class="brand-title">Lugeja</div>
    <h1>Parooli taastamine</h1>
    <p>Tere{f' <strong>{escaped_username}</strong>' if escaped_username else ''}! Oled taotlenud oma konto parooli taastamist.</p>
    <p>Uue parooli määramiseks vajuta allolevale nupule:</p>
    <p><a href="{escaped_reset_url}" class="btn">Määra uus parool</a></p>
    <p class="link-alt">Kui nupp ei toimi, kopeeri brauserisse järgmine aadress:<br>{escaped_reset_url}</p>
    <div class="footer">
      Taastamislink kehtib 1 tund.<br>Kui sa ei taotlenud parooli taastamist, võid seda teadet rahulikult eirata.
    </div>
  </div>
</body>
</html>"""

        msg.attach(MIMEText(plain_text, 'plain', 'utf-8'))
        msg.attach(MIMEText(html_content, 'html', 'utf-8'))

        if use_ssl:
            server = smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=15)
        else:
            server = smtplib.SMTP(smtp_host, smtp_port, timeout=15)
            if use_tls:
                server.starttls()

        if smtp_user and smtp_pass:
            server.login(smtp_user, smtp_pass)

        server.sendmail(smtp_from, [clean_to], msg.as_string())
        server.quit()
        return True
    except Exception as e:
        print(f"[Lugeja] Viga e-kirja saatmisel ({clean_to}): {e}")
        return False

def get_trusted_base_url():
    """
    Tagastab usaldusväärse rakenduse baas-URL-i parooli taastamise, teadete ja MCP jaoks.
    Valideerib esmalt Host-päist rangelt lubatud hostide loendi ja tuntud pilveplatvormide vastu.
    """
    raw_host = ''
    try:
        raw_host = request.host.split(':')[0].strip().lower()
    except Exception:
        pass

    # 1. Eelistame alati reaalset sissetulevat hosti, kui see on usaldusväärne pilvedomeen või localhost
    is_trusted = False
    if raw_host:
        if raw_host in {'127.0.0.1', 'localhost'}:
            is_trusted = True
        elif raw_host.endswith('.railway.app') or raw_host.endswith('.onrender.com'):
            is_trusted = True
        elif os.environ.get('ALLOWED_HOSTS'):
            allowed = [h.strip().lower() for h in os.environ['ALLOWED_HOSTS'].split(',') if h.strip()]
            if raw_host in allowed:
                is_trusted = True

    if is_trusted and raw_host:
        proto = (request.headers.get('X-Forwarded-Proto') or request.scheme or 'https').strip().lower()
        scheme = 'http' if raw_host in {'127.0.0.1', 'localhost'} else ('https' if proto == 'https' else 'http')
        return f"{scheme}://{request.host}".rstrip('/')

    # 2. Kui päringu kontekst puudub (nt taustalõim), kasuta keskkonnamuutujat APP_URL
    configured_app_url = os.environ.get('APP_URL', '').strip().rstrip('/')
    if configured_app_url and not configured_app_url.startswith(('https://lugeja-production.', 'http://lugeja-production.')):
        return configured_app_url

    # 3. Railway / Render automaatsed keskkonnamuutujad fallbackina
    railway_domain = (os.environ.get('RAILWAY_PUBLIC_DOMAIN') or os.environ.get('RAILWAY_STATIC_URL') or '').strip().lower()
    if railway_domain and not railway_domain.startswith('lugeja-production.'):
        return f"https://{railway_domain}".rstrip('/')

    return "https://lugeja.up.railway.app"

AUTH_RATE_LIMITS = {}
RATE_LIMIT_LOCK = threading.Lock()

def check_rate_limit(ip: str, endpoint: str, max_requests: int = 10, window_seconds: int = 60) -> bool:
    """Kontrollib, kas antud IP on ületanud lubatud päringute arvu antud ajaaknas."""
    now = time.time()
    with RATE_LIMIT_LOCK:
        records = AUTH_RATE_LIMITS.get(ip, [])
        records = [r for r in records if now - r[0] < window_seconds]
        endpoint_count = sum(1 for r in records if r[1] == endpoint)
        if endpoint_count >= max_requests:
            AUTH_RATE_LIMITS[ip] = records
            return False
        records.append((now, endpoint))
        AUTH_RATE_LIMITS[ip] = records
        if len(AUTH_RATE_LIMITS) > 1000:
            for k in list(AUTH_RATE_LIMITS.keys()):
                AUTH_RATE_LIMITS[k] = [r for r in AUTH_RATE_LIMITS[k] if now - r[0] < window_seconds]
                if not AUTH_RATE_LIMITS[k]:
                    del AUTH_RATE_LIMITS[k]
        return True

def get_client_ip():
    """Tuvastab usaldusväärse kliendi IP aadressi kiiruspiirangute jaoks."""
    # 1. Cloudflare ametlik päis (kui spetsiaalselt sisse lülitatud)
    if os.environ.get('TRUST_CLOUDFLARE', '').strip().lower() in ('1', 'true', 'yes'):
        cf_ip = request.headers.get('CF-Connecting-IP', '').strip()
        if cf_ip:
            return cf_ip

    # 2. Pöördpuhverserver (Render.com, Railway või spetsiaalselt seadistatud TRUST_PROXY)
    trust_proxy = is_render or is_railway or os.environ.get('TRUST_PROXY', '').strip().lower() in ('1', 'true', 'yes')
    if trust_proxy:
        forwarded = request.headers.get('X-Forwarded-For', '')
        if forwarded:
            parts = [p.strip() for p in forwarded.split(',') if p.strip()]
            if parts:
                return parts[0]

    # 3. Otseühendus (turvaline vaikeväärtus ilma võltsitavate päisteta)
    return request.remote_addr or '127.0.0.1'

def get_pwd_version(pwd_hash: str) -> str:
    """Genereerib parooliräsi SHA-256 kontrollkoodi seansside kehtetuks tunnistamiseks."""
    if not pwd_hash:
        return ''
    return hashlib.sha256(pwd_hash.encode('utf-8')).hexdigest()[:16]

@app.before_request
def make_session_permanent():
    if 'user_id' in session:
        session.permanent = True

def get_current_user():
    """Tagastab hetkel sisselogitud kasutaja sõnastikuna või None."""
    user_id = session.get('user_id')
    if not user_id:
        return None
    session.permanent = True
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT id, username, email, is_admin, created_at, password_hash FROM users WHERE id = ?", (user_id,))
        row = cursor.fetchone()
    finally:
        conn.close()
    if not row:
        session.clear()
        return None

    pwd_hash = row['password_hash']
    pwd_version = get_pwd_version(pwd_hash)
    saved_version = session.get('pwd_version')
    if saved_version and saved_version != pwd_version:
        session.clear()
        return None
    if not saved_version and pwd_version:
        session['pwd_version'] = pwd_version

    user_dict = dict(row)
    user_dict.pop('password_hash', None)
    return user_dict

def login_required(f):
    """Dekoraator, mis tagab et marsruudile pääseb ligi ainult sisselogitud kasutaja."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user = get_current_user()
        if not user:
            return jsonify({'error': 'Autentimine on nõutav', 'authenticated': False}), 401
        return f(user, *args, **kwargs)
    return decorated_function


def admin_required(f):
    """Dekoraator, mis tagab et marsruudile pääseb ligi ainult administraator."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user = get_current_user()
        if not user:
            return jsonify({'error': 'Autentimine on nõutav', 'authenticated': False}), 401
        if not user.get('is_admin'):
            return jsonify({'error': 'Administraatori õigused on nõutavad'}), 403
        return f(user, *args, **kwargs)
    return decorated_function


def _fetch_source_worker(s):
    """Tõmbab üksiku allika artiklid eraldi lõimes."""
    try:
        items = parser.fetch_articles(s['url'], bool(s['is_rss']))
        return s, items, None
    except Exception as e:
        return s, [], e

def refresh_all_sources(specific_source_id=None, is_new_source=False, user_id=None):
    """
    Käivitab allikate uuendamise ja salvestab uued artiklid andmebaasi.
    Kasutab paralleelset allikate allalaadimist (ThreadPoolExecutor) ja
    andmebaasi hulgilisamist (executemany / batch API), tagades ülikiire toimimise
    ilma ajalõppude või hangumisteta.
    """
    global global_is_refreshing, active_user_refreshes, user_refresh_results, global_refresh_result
    with refresh_lock:
        if user_id:
            active_user_refreshes.add(user_id)
        else:
            if global_is_refreshing:
                print("[Lugeja] Globaalne uuendamine juba käib teises lõimes, vahelejätmine.")
                return 0
            global_is_refreshing = True

    new_articles_count = 0
    conn = None
    try:
        conn = get_db_connection()
        cursor = conn.cursor()

        if specific_source_id:
            if isinstance(specific_source_id, (list, tuple, set)):
                id_list = [int(sid) for sid in specific_source_id if sid]
                if not id_list:
                    return 0
                placeholders = ','.join(['?'] * len(id_list))
                if user_id:
                    cursor.execute(f"SELECT id, name, url, is_rss FROM sources WHERE id IN ({placeholders}) AND user_id = ?", id_list + [user_id])
                else:
                    cursor.execute(f"SELECT id, name, url, is_rss FROM sources WHERE id IN ({placeholders})", id_list)
            else:
                if user_id:
                    cursor.execute("SELECT id, name, url, is_rss FROM sources WHERE id = ? AND user_id = ?", (specific_source_id, user_id))
                else:
                    cursor.execute("SELECT id, name, url, is_rss FROM sources WHERE id = ?", (specific_source_id,))
        elif user_id:
            cursor.execute("SELECT id, name, url, is_rss FROM sources WHERE user_id = ?", (user_id,))
        else:
            cursor.execute("SELECT id, name, url, is_rss FROM sources")
        
        sources = cursor.fetchall()
        if not sources:
            return 0

        now_str = datetime.now(TALLINN_TZ).strftime("%Y-%m-%d %H:%M:%S")

        # Paralleelne uudiste tõmbamine välisveebidest (kõik allikad korraga paralleelselt, kuni 12 lõime)
        max_threads = min(len(sources), 12)
        if max_threads > 1:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=max_threads) as executor:
                fetched_results = list(executor.map(_fetch_source_worker, sources))
        else:
            fetched_results = [_fetch_source_worker(s) for s in sources]

        # Küsime kõigi allikate minimaalse avaldamisaja korraga üheainsa koondpäringuga (väldib iga allika eraldi võrgupäringut)
        min_pub_map = {}
        if not is_new_source:
            try:
                if specific_source_id:
                    if isinstance(specific_source_id, (list, tuple, set)):
                        id_list = [int(sid) for sid in specific_source_id if sid]
                        placeholders = ','.join(['?'] * len(id_list))
                        cursor.execute(f"SELECT source_id, MIN(published_at) FROM articles WHERE source_id IN ({placeholders}) GROUP BY source_id", id_list)
                    else:
                        cursor.execute("SELECT source_id, MIN(published_at) FROM articles WHERE source_id = ? GROUP BY source_id", (specific_source_id,))
                elif sources:
                    s_ids = [int(s['id']) for s in sources]
                    if s_ids:
                        placeholders = ','.join(['?'] * len(s_ids))
                        cursor.execute(f"SELECT source_id, MIN(published_at) FROM articles WHERE source_id IN ({placeholders}) GROUP BY source_id", s_ids)
                    else:
                        cursor.execute("SELECT source_id, MIN(published_at) FROM articles GROUP BY source_id")
                else:
                    cursor.execute("SELECT source_id, MIN(published_at) FROM articles GROUP BY source_id")
                for r in cursor.fetchall():
                    min_pub_map[r[0]] = r[1]
            except Exception as min_err:
                print(f"Hoiatus min_pub pärimisel: {min_err}")

        # Laeme teadaolevalt hiljuti kustutatud artiklid, et vältida nende uuesti lisamist RSS uuendamisel
        deleted_urls = set()
        try:
            source_ids = [int(s['id']) for s in sources]
            if source_ids:
                placeholders = ','.join(['?'] * len(source_ids))
                cursor.execute(
                    f"SELECT source_id, url FROM deleted_articles WHERE source_id IN ({placeholders}) AND created_at >= datetime('now', ?)",
                    source_ids + [f"-{DELETED_ARTICLES_RETENTION_DAYS} days"]
                )
                for dr in cursor.fetchall():
                    deleted_urls.add((dr[0], dr[1]))
        except Exception as del_err:
            print(f"Hoiatus deleted_articles laadimisel: {del_err}")

        # Kogume kõigi allikate uued artiklid ühte nimekirja
        all_rows_to_insert = []
        sources_with_new_articles = set()

        for s, items, fetch_err in fetched_results:
            source_id = s['id']
            if fetch_err:
                print(f"Viga allika uuendamisel ({s['name']}): {fetch_err}")
                continue

            try:
                # Deduplikeeri URL järgi ja jäta välja eelnevalt kustutatud artiklid
                seen_urls = set()
                unique_items = []
                for item in items:
                    u = item.get('url', '').strip()
                    if u and u not in seen_urls and (source_id, u) not in deleted_urls:
                        seen_urls.add(u)
                        unique_items.append(item)
                items = unique_items

                # Sorteeri avaldamisaja järgi kahanevalt (kõige uuemad ees)
                items.sort(key=lambda x: x.get('published_at') or '', reverse=True)

                if is_new_source:
                    top_items = items[:20]
                    for it in top_items:
                        all_rows_to_insert.append((source_id, it['title'], it['url'], it.get('image_url'), it['published_at']))
                    if top_items:
                        sources_with_new_articles.add(source_id)
                else:
                    min_pub = min_pub_map.get(source_id)
                    if min_pub is None:
                        # Kui allikal pole veel andmebaasis ühtegi artiklit, piirame samuti 20 viimase uudisega
                        top_items = items[:20]
                        for it in top_items:
                            all_rows_to_insert.append((source_id, it['title'], it['url'], it.get('image_url'), it['published_at']))
                        if top_items:
                            sources_with_new_articles.add(source_id)
                    else:
                        added_for_source = 0
                        for it in items:
                            if min_pub and it.get('published_at') and it['published_at'] < min_pub:
                                continue
                            all_rows_to_insert.append((source_id, it['title'], it['url'], it.get('image_url'), it['published_at']))
                            added_for_source += 1
                        if added_for_source > 0:
                            sources_with_new_articles.add(source_id)
            except Exception as src_err:
                print(f"Viga allika andmete ettevalmistamisel ({s['name']}): {src_err}")

        # Salvestame kõikide allikate uued artiklid andmebaasi (kontrollides, et allikas pole vahepeal kustutatud)
        if all_rows_to_insert:
            from collections import defaultdict
            rows_by_source = defaultdict(list)
            for r in all_rows_to_insert:
                rows_by_source[r[0]].append(r)

            existing_source_ids = set(rows_by_source.keys())
            try:
                cand_ids = [int(sid) for sid in rows_by_source.keys()]
                if cand_ids:
                    placeholders = ','.join(['?'] * len(cand_ids))
                    cursor.execute(f"SELECT id FROM sources WHERE id IN ({placeholders})", cand_ids)
                    existing_source_ids = {int(r[0]) for r in cursor.fetchall()}
            except Exception as chk_err:
                print(f"Hoiatus allikate olemasolu kontrollimisel: {chk_err}")

            insert_sql = """
                INSERT OR IGNORE INTO articles (source_id, title, url, image_url, published_at, is_read)
                VALUES (?, ?, ?, ?, ?, 0)
            """
            for s_id, s_rows in rows_by_source.items():
                if s_id not in existing_source_ids:
                    sources_with_new_articles.discard(s_id)
                    continue
                if IS_TURSO:
                    cursor.executemany(insert_sql, s_rows)
                    added = cursor.rowcount if cursor.rowcount and cursor.rowcount > 0 else 0
                else:
                    before_changes = conn.total_changes
                    cursor.executemany(insert_sql, s_rows)
                    added = max(0, conn.total_changes - before_changes)

                if added > 0:
                    new_articles_count += added
                    sources_with_new_articles.add(s_id)

        # Kärbime vanu artikleid ainult nendes allikates, kuhu reaalselt lisandus uusi lugusid
        sources_to_prune = [s for s in sources if s['id'] in sources_with_new_articles]
        for s in sources_to_prune:
            prune_unread_articles(cursor, s['id'])

        # Uuendame allikate viimase pärimise aja üheainsa päringuga
        if specific_source_id:
            if isinstance(specific_source_id, (list, tuple, set)):
                id_list = [int(sid) for sid in specific_source_id if sid]
                placeholders = ','.join(['?'] * len(id_list))
                cursor.execute(f"UPDATE sources SET last_polled_at = ? WHERE id IN ({placeholders})", [now_str] + id_list)
            else:
                cursor.execute("UPDATE sources SET last_polled_at = ? WHERE id = ?", (now_str, specific_source_id))
        elif user_id:
            cursor.execute("UPDATE sources SET last_polled_at = ? WHERE user_id = ?", (now_str, user_id))
        else:
            cursor.execute("UPDATE sources SET last_polled_at = ?", (now_str,))

        # Kärbime vananenud deleted_articles kirjed (vanemad kui DELETED_ARTICLES_RETENTION_DAYS päeva)
        try:
            cursor.execute("DELETE FROM deleted_articles WHERE created_at < datetime('now', ?)", (f"-{DELETED_ARTICLES_RETENTION_DAYS} days",))
        except Exception as del_prune_err:
            print(f"Hoiatus deleted_articles taustakärpimisel: {del_prune_err}")

        conn.commit()
        conn.close()
        conn = None

        res_info = {
            'completed_at': datetime.now().isoformat(),
            'new_articles': new_articles_count,
            'error': None
        }
        if user_id:
            user_refresh_results[user_id] = res_info
        else:
            global_refresh_result = res_info
    except Exception as e:
        print(f"Viga refresh_all_sources täitmisel: {e}")
        err_info = {
            'completed_at': datetime.now().isoformat(),
            'new_articles': 0,
            'error': str(e)
        }
        if user_id:
            user_refresh_results[user_id] = err_info
        else:
            global_refresh_result = err_info
    finally:
        if conn:
            try:
                conn.close()
            except Exception:
                pass
        with refresh_lock:
            if user_id:
                active_user_refreshes.discard(user_id)
            else:
                global_is_refreshing = False

    return new_articles_count

def background_scheduler():
    """
    Automaatne taustauuenduse lõim (iga 30 minuti ehk 1800 sekundi järel).
    """
    # Teeme alguses väikese viitega esimese uuenduse
    time.sleep(2)
    refresh_all_sources()
    
    while True:
        time.sleep(1800)
        try:
            print(f"[{datetime.now().strftime('%H:%M:%S')}] Automaatne taustauuendus käivitus...")
            refresh_all_sources()
        except Exception as e:
            print("Viga taustauuenduses:", e)

# Marsruudid

@app.route('/')
def index():
    reset_token = request.args.get('token', '').strip() or None
    user = get_current_user()
    user_initial = (user['username'][:1].upper() if user and user.get('username') else None)
    has_users = True
    if not user:
        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM users")
            row = cursor.fetchone()
            has_users = bool(row[0] > 0) if row else False
        finally:
            conn.close()
    return render_template('index.html', user=user, user_initial=user_initial, has_users=has_users, reset_token=reset_token)

@app.route('/reset-password')
def reset_password_page():
    reset_token = request.args.get('token', '').strip() or None
    user = get_current_user()
    user_initial = (user['username'][:1].upper() if user and user.get('username') else None)
    has_users = True
    if not user:
        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) FROM users")
            row = cursor.fetchone()
            has_users = bool(row[0] > 0) if row else False
        finally:
            conn.close()
    return render_template('index.html', user=user, user_initial=user_initial, has_users=has_users, reset_token=reset_token)

@app.route('/manifest.json')
def manifest():
    response = make_response(send_from_directory('static', 'manifest.json'))
    response.headers['Content-Type'] = 'application/manifest+json'
    return response

@app.route('/sw.js')
def service_worker():
    response = make_response(send_from_directory('static', 'sw.js'))
    response.headers['Content-Type'] = 'application/javascript'
    response.headers['Service-Worker-Allowed'] = '/'
    response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    return response

@app.after_request
def add_security_headers(response):
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY' if request.path.startswith('/oauth/authorize') else 'SAMEORIGIN'
    response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
    frame_ancestor = "'none'" if request.path.startswith('/oauth/authorize') else "'self'"
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; "
        f"frame-ancestors {frame_ancestor}; "
        "img-src 'self' data: https: http:; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        "connect-src 'self'; "
        "script-src 'self' 'unsafe-inline'; "
        "manifest-src 'self'; "
        "object-src 'none'; "
        "base-uri 'self';"
    )
    if request.path.startswith(('/api/', '/mcp')):
        if not response.headers.get('Cache-Control'):
            response.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate, max-age=0'
            response.headers['Pragma'] = 'no-cache'
            response.headers['Expires'] = '0'
    return response

# ==============================================================================
# Autentimise marsruudid (Auth API)
# ==============================================================================

@app.route('/api/auth/me', methods=['GET'])
def auth_me():
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT COUNT(*) FROM users")
        row = cursor.fetchone()
        user_count = row[0] if row else 0
    finally:
        conn.close()

    user = get_current_user()
    if not user:
        return jsonify({
            'authenticated': False,
            'user': None,
            'has_users': user_count > 0,
            'user_count': user_count
        })
    return jsonify({
        'authenticated': True,
        'user': {
            'id': user['id'],
            'username': user['username'],
            'email': user.get('email'),
            'is_admin': bool(user['is_admin']),
            'created_at': user.get('created_at')
        },
        'has_users': user_count > 0,
        'user_count': user_count
    })

@app.route('/api/auth/register', methods=['POST'])
def auth_register():
    client_ip = get_client_ip()
    if not check_rate_limit(client_ip, 'register', max_requests=10, window_seconds=60):
        return jsonify({'error': 'Liiga palju registreerimiskatseid! Palun oota minut aega.'}), 429

    data = request.get_json(silent=True) or {}
    username = (data.get('username') or '').strip()
    password = (data.get('password') or '').strip()
    raw_email = (data.get('email') or '').strip()
    email_val = raw_email if raw_email else None

    if not username or len(username) < 3:
        return jsonify({'error': 'Kasutajanimi peab olema vähemalt 3 tähemärki pikk!'}), 400
    if len(username) > 50:
        return jsonify({'error': 'Kasutajanimi ei tohi olla pikem kui 50 tähemärki!'}), 400
    if not re.match(r'^[a-zA-Z0-9_\-\.]{3,50}$', username):
        return jsonify({'error': 'Kasutajanimi tohib sisaldada ainult tähti, numbreid, alakriipsu, sidekriipsu ja punkti (3-50 märki)!'}), 400
    if not password or len(password) < 8:
        return jsonify({'error': 'Salasõna peab olema vähemalt 8 tähemärki pikk!'}), 400
    if email_val and not is_valid_email(email_val):
        return jsonify({'error': 'Vigane e-posti aadressi formaat!'}), 400

    conn = get_db_connection()
    try:
        cursor = conn.cursor()

        # Kontrolli, kas kasutajanimi on juba olemas
        cursor.execute("SELECT id FROM users WHERE username = ? COLLATE NOCASE", (username,))
        if cursor.fetchone():
            return jsonify({'error': 'Sellise nimega kasutaja on juba olemas!'}), 400

        # Kontrolli, kas e-post on juba olemas
        if email_val:
            cursor.execute("SELECT id FROM users WHERE email = ? COLLATE NOCASE", (email_val,))
            if cursor.fetchone():
                return jsonify({'error': 'Sellise e-posti aadressiga kasutaja on juba olemas!'}), 400

        # Kontrolli, kas tegemist on esimese registreeritud kasutajaga (Admin)
        cursor.execute("SELECT COUNT(*) FROM users")
        row = cursor.fetchone()
        user_count = row[0] if row else 0
        is_admin = 1 if user_count == 0 else 0

        password_hash = generate_password_hash(password)

        try:
            cursor.execute("""
                INSERT INTO users (username, password_hash, is_admin, email)
                VALUES (?, ?, ?, ?)
                RETURNING id, created_at
            """, (username, password_hash, is_admin, email_val))
            ret_row = cursor.fetchone()
            user_id = ret_row[0] if ret_row else cursor.lastrowid
            created_at = ret_row['created_at'] if ret_row and 'created_at' in ret_row.keys() else datetime.now().isoformat()
            conn.commit()
        except Exception as e:
            app.logger.error(f"Konto loomisel tekkis viga: {e}", exc_info=True)
            return jsonify({'error': 'Konto loomisel tekkis viga. Palun proovi hiljem uuesti.'}), 500
    finally:
        conn.close()

    # Seadistame püsiva sessiooni ja parooli versiooni
    session.clear()
    session.permanent = True
    session['user_id'] = user_id
    session['username'] = username
    session['pwd_version'] = get_pwd_version(password_hash)

    return jsonify({
        'success': True,
        'user': {
            'id': user_id,
            'username': username,
            'email': email_val,
            'is_admin': bool(is_admin),
            'created_at': created_at
        }
    }), 201

@app.route('/api/auth/login', methods=['POST'])
def auth_login():
    client_ip = get_client_ip()
    if not check_rate_limit(client_ip, 'login', max_requests=10, window_seconds=60):
        return jsonify({'error': 'Liiga palju sisselogimiskatseid! Palun oota minut aega.'}), 429

    data = request.get_json(silent=True) or {}
    username = (data.get('username') or '').strip()
    password = (data.get('password') or '').strip()

    if not username or not password:
        return jsonify({'error': 'Kasutajanimi ja salasõna on kohustuslikud!'}), 400

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT id, username, email, password_hash, is_admin, created_at FROM users WHERE username = ? COLLATE NOCASE", (username,))
        user = cursor.fetchone()
    finally:
        conn.close()

    if not user or not check_password_hash(user['password_hash'], password):
        return jsonify({'error': 'Vale kasutajanimi või salasõna!'}), 401

    session.clear()
    session.permanent = True
    session['user_id'] = user['id']
    session['username'] = user['username']
    session['pwd_version'] = get_pwd_version(user['password_hash'])

    return jsonify({
        'success': True,
        'user': {
            'id': user['id'],
            'username': user['username'],
            'email': user['email'],
            'is_admin': bool(user['is_admin']),
            'created_at': user['created_at']
        }
    })

@app.route('/api/auth/forgot-password', methods=['POST'])
def auth_forgot_password():
    client_ip = get_client_ip()
    if not check_rate_limit(client_ip, 'forgot-password', max_requests=5, window_seconds=60):
        return jsonify({'error': 'Liiga palju taotlusi! Palun oota minut enne uue lingi küsimist.'}), 429

    data = request.get_json(silent=True) or {}
    identifier = (data.get('identifier') or '').strip()

    if not identifier:
        return jsonify({'error': 'Palun sisesta kasutajanimi või e-posti aadress!'}), 400

    generic_msg = 'Kui sisestatud kasutajanimi või e-post on süsteemis olemas ning kontoga on seotud e-posti aadress, saadeti taastamislink.'

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, username, email FROM users
            WHERE username = ? COLLATE NOCASE OR email = ? COLLATE NOCASE
            LIMIT 1
        """, (identifier, identifier))
        user = cursor.fetchone()

        if not user or not user['email']:
            # Turvakaalutlustel ei avalikustata, kas konto eksisteerib või kas email on seadistatud
            return jsonify({'success': True, 'message': generic_msg})

        raw_token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(raw_token.encode('utf-8')).hexdigest()
        expires_at = (datetime.now() + timedelta(hours=1)).strftime('%Y-%m-%d %H:%M:%S')

        try:
            cursor.execute("""
                INSERT INTO password_resets (user_id, token_hash, expires_at)
                VALUES (?, ?, ?)
            """, (user['id'], token_hash, expires_at))
            conn.commit()
        except Exception as e:
            app.logger.error(f"Taastamiskoodi salvestamisel tekkis viga: {e}", exc_info=True)
            return jsonify({'error': 'Taastamiskoodi salvestamisel tekkis viga. Palun proovi hiljem uuesti.'}), 500
    finally:
        conn.close()

    trusted_base_url = get_trusted_base_url()
    reset_url = f"{trusted_base_url}/reset-password?token={raw_token}"
    send_password_reset_email(user['email'], reset_url, username=user['username'])

    return jsonify({'success': True, 'message': generic_msg})

@app.route('/api/auth/reset-password', methods=['POST'])
def auth_reset_password():
    client_ip = get_client_ip()
    if not check_rate_limit(client_ip, 'reset-password', max_requests=10, window_seconds=60):
        return jsonify({'error': 'Liiga palju katseid! Palun oota minut aega.'}), 429

    data = request.get_json(silent=True) or {}
    raw_token = (data.get('token') or '').strip()
    new_password = (data.get('new_password') or data.get('password') or '').strip()

    if not raw_token:
        return jsonify({'error': 'Taastamiskood (token) puudub!'}), 400

    if not new_password or len(new_password) < 8:
        return jsonify({'error': 'Uus salasõna peab olema vähemalt 8 tähemärki pikk!'}), 400

    token_hash = hashlib.sha256(raw_token.encode('utf-8')).hexdigest()
    now_dt = datetime.now()
    now_str = now_dt.strftime('%Y-%m-%d %H:%M:%S')

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT id, user_id, expires_at, used_at FROM password_resets
            WHERE token_hash = ?
            ORDER BY id DESC LIMIT 1
        """, (token_hash,))
        reset_row = cursor.fetchone()

        if not reset_row:
            return jsonify({'error': 'Taastamislink on kehtetu või seda pole leitud.'}), 400

        if reset_row['used_at'] is not None:
            return jsonify({'error': 'Seda taastamislinki on juba kasutatud!'}), 400

        expires_at_val = reset_row['expires_at']
        is_expired = False
        try:
            exp_str = str(expires_at_val).replace('Z', '').split('.')[0]
            exp_dt = datetime.fromisoformat(exp_str) if 'T' in exp_str else datetime.strptime(exp_str, '%Y-%m-%d %H:%M:%S')
            if now_dt > exp_dt:
                is_expired = True
        except Exception:
            if str(expires_at_val) < now_str:
                is_expired = True

        if is_expired:
            return jsonify({'error': 'Taastamislink on aegunud (kehtivusaeg 1 tund). Palun taotle uus link.'}), 400

        user_id = reset_row['user_id']
        new_password_hash = generate_password_hash(new_password)

        try:
            cursor.execute("UPDATE users SET password_hash = ? WHERE id = ?", (new_password_hash, user_id))
            cursor.execute("UPDATE password_resets SET used_at = ? WHERE id = ?", (now_str, reset_row['id']))
            conn.commit()
        except Exception as e:
            app.logger.error(f"Parooli muutmisel tekkis viga: {e}", exc_info=True)
            return jsonify({'error': 'Parooli muutmisel tekkis viga. Palun proovi hiljem uuesti.'}), 500
    finally:
        conn.close()

    # Kui praegune seanss oli selle kasutaja oma, uuendame pwd_versionit
    if session.get('user_id') == user_id:
        session['pwd_version'] = get_pwd_version(new_password_hash)

    return jsonify({
        'success': True,
        'message': 'Parool on edukalt uuendatud! Saad nüüd uue parooliga sisse logida.'
    })

@app.route('/api/user/email', methods=['PUT'])
@login_required
def update_user_email(current_user):
    data = request.get_json(silent=True) or {}
    raw_email = (data.get('email') or '').strip()

    if raw_email and not is_valid_email(raw_email):
        return jsonify({'error': 'Vigane e-posti aadressi formaat!'}), 400

    email_val = raw_email if raw_email else None

    conn = get_db_connection()
    try:
        cursor = conn.cursor()

        if email_val:
            cursor.execute("SELECT id FROM users WHERE email = ? COLLATE NOCASE AND id != ?", (email_val, current_user['id']))
            if cursor.fetchone():
                return jsonify({'error': 'See e-posti aadress on juba teise kasutaja poolt kasutusel!'}), 400

        try:
            cursor.execute("UPDATE users SET email = ? WHERE id = ?", (email_val, current_user['id']))
            conn.commit()
        except Exception as e:
            app.logger.error(f"E-posti salvestamisel tekkis viga: {e}", exc_info=True)
            return jsonify({'error': 'E-posti salvestamisel tekkis viga. Palun proovi hiljem uuesti.'}), 500
    finally:
        conn.close()
    return jsonify({'success': True, 'email': email_val})

@app.route('/api/user/mcp-token', methods=['GET', 'POST'])
@login_required
def user_mcp_token(current_user):
    import mcp_server
    base_url = get_trusted_base_url()

    if request.method == 'POST':
        new_token = mcp_server.generate_user_mcp_token(current_user['id'], rotate=True)
        return jsonify({
            'success': True,
            'token': new_token,
            'mcp_url': f"{base_url}/mcp",
            'client_id': current_user['username'],
            'client_secret': new_token,
            'auth_url': f"{base_url}/oauth/authorize",
            'token_url': f"{base_url}/oauth/token",
            'message': 'Uus MCP ligipääsutoken genereeritud!'
        })

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT api_token FROM users WHERE id = ?", (current_user['id'],))
        row = cursor.fetchone()
    finally:
        conn.close()

    existing_token = None
    if row:
        if isinstance(row, dict):
            existing_token = row.get('api_token')
        elif hasattr(row, '__getitem__'):
            try:
                existing_token = row['api_token']
            except (KeyError, TypeError, IndexError):
                existing_token = row[0]

    if not existing_token:
        existing_token = mcp_server.generate_user_mcp_token(current_user['id'], rotate=False)

    return jsonify({
        'token': existing_token,
        'mcp_url': f"{base_url}/mcp",
        'client_id': current_user['username'],
        'client_secret': existing_token,
        'auth_url': f"{base_url}/oauth/authorize",
        'token_url': f"{base_url}/oauth/token"
    })

@app.route('/api/auth/logout', methods=['POST'])
def auth_logout():
    session.clear()
    return jsonify({'success': True})

def _delete_non_admin_user_in_db(conn, cursor, target_user_id: int) -> int:
    """
    Kustutab tavakasutaja (COALESCE(is_admin, 0) = 0) ja kõik tema seotud read aatomilises tehingus.
    Tagastab `users` tabelist tegelikult kustutatud ridade arvu (0 või 1).
    """
    non_admin_source_subq = (
        "SELECT s.id FROM sources s JOIN users u ON s.user_id = u.id "
        "WHERE u.id = ? AND COALESCE(u.is_admin, 0) = 0"
    )
    non_admin_user_subq = "SELECT id FROM users WHERE id = ? AND COALESCE(is_admin, 0) = 0"
    statements = [
        (f"DELETE FROM deleted_articles WHERE source_id IN ({non_admin_source_subq})", (target_user_id,)),
        (f"DELETE FROM articles WHERE source_id IN ({non_admin_source_subq})", (target_user_id,)),
        (f"DELETE FROM sources WHERE user_id IN ({non_admin_user_subq})", (target_user_id,)),
        (f"DELETE FROM password_resets WHERE user_id IN ({non_admin_user_subq})", (target_user_id,)),
        (f"DELETE FROM keyword_filters WHERE user_id IN ({non_admin_user_subq})", (target_user_id,)),
        ("DELETE FROM users WHERE id = ? AND COALESCE(is_admin, 0) = 0", (target_user_id,))
    ]
    if hasattr(conn, 'execute_transaction'):
        affected_counts = conn.execute_transaction(statements)
        return int(affected_counts[-1]) if affected_counts else 0
    try:
        for sql, params in statements:
            cursor.execute(sql, params)
        deleted_users = int(cursor.rowcount) if cursor.rowcount and cursor.rowcount > 0 else 0
        conn.commit()
        return deleted_users
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        raise


@app.route('/api/auth/delete-account', methods=['POST'])
@login_required
def auth_delete_account(current_user):
    if current_user['is_admin']:
        return jsonify({'error': 'Peakasutaja (admin) kontot ei saa kustutada!'}), 403

    user_id = current_user['id']
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        try:
            _delete_non_admin_user_in_db(conn, cursor, user_id)
        except Exception as e:
            app.logger.error(f"Konto kustutamisel tekkis viga: {e}", exc_info=True)
            return jsonify({'error': 'Konto kustutamisel tekkis viga. Palun proovi hiljem uuesti.'}), 500
    finally:
        conn.close()

    session.clear()
    with refresh_lock:
        active_user_refreshes.discard(user_id)
    user_refresh_results.pop(user_id, None)
    try:
        import mcp_server
        mcp_server.revoke_user_oauth_codes(user_id)
    except Exception:
        pass

    # Kontrollime järelejäänud kasutajate arvu
    conn2 = get_db_connection()
    try:
        cur2 = conn2.cursor()
        cur2.execute("SELECT COUNT(*) FROM users")
        row = cur2.fetchone()
        remaining_users = row[0] if row else 0
    finally:
        conn2.close()

    return jsonify({
        'success': True,
        'message': 'Konto ja kõik sellega seonduvad andmed on kustutatud.',
        'has_users': remaining_users > 0,
        'user_count': remaining_users
    })


# ==============================================================================
# Pealkirjade märksõnafiltrite marsruudid ja abifunktsioonid (Keyword Filters API)
# ==============================================================================

def get_user_keyword_filters(cursor, user_id):
    """Tagastab kasutaja aktiivsed märksõnafiltrid objektide loendina [{'id': id, 'keyword': kw}]."""
    try:
        cursor.execute("SELECT id, keyword, created_at FROM keyword_filters WHERE user_id = ? ORDER BY id ASC", (user_id,))
        rows = cursor.fetchall()
        result = []
        for r in rows:
            if isinstance(r, dict):
                kw_id = r['id']
                kw_val = r['keyword']
                created = r.get('created_at')
            elif hasattr(r, '__getitem__'):
                kw_id = r[0]
                kw_val = r[1]
                created = r[2] if len(r) > 2 else None
            else:
                continue
            if kw_val and str(kw_val).strip():
                result.append({'id': kw_id, 'keyword': str(kw_val).strip(), 'created_at': str(created) if created else None})
        return result
    except Exception as e:
        print(f"Hoiatus get_user_keyword_filters: {e}")
        return []

def escape_sql_like(val: str) -> str:
    """Varjestab SQL LIKE metamärgid (%, _, \\)."""
    return val.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')

def build_keyword_sql_conditions(keywords, table_prefix='a.'):
    """
    Genereerib SQL tingimused ja parameetrid märksõnade välistamiseks.
    Toetab suuri ja väikesi algustähti ning eesti täpitähti.
    Piirab SQL tingimusi maksimaalselt 50 märksõnani.
    """
    conditions = []
    params = []
    for item in keywords[:50]:
        kw = item['keyword'] if isinstance(item, dict) else str(item)
        kw = kw.strip()
        if not kw:
            continue
        variants = {kw, kw.lower(), kw.upper(), kw.capitalize()}
        for v in variants:
            escaped_v = escape_sql_like(v)
            conditions.append(f"{table_prefix}title NOT LIKE ? ESCAPE '\\'")
            params.append(f"%{escaped_v}%")
    return conditions, params

def filter_articles_by_keywords(articles, keywords):
    """
    Tagab 100% kindla tõstutundetu (Unicode casefold) filtreerimise Pythonis,
    sealhulgas kõigi eesti täpitähtede (ä, ö, ü, õ, š, ž) puhul.
    """
    clean_kws = [
        (item['keyword'] if isinstance(item, dict) else str(item)).strip().casefold()
        for item in keywords
        if (item['keyword'] if isinstance(item, dict) else str(item)).strip()
    ]
    if not clean_kws:
        return articles
    filtered = []
    for art in articles:
        title = (art.get('title') or '').casefold()
        if not any(kw in title for kw in clean_kws):
            filtered.append(art)
    return filtered

@app.route('/api/filters/keywords', methods=['GET'])
@login_required
def get_keyword_filters(current_user):
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        filters = get_user_keyword_filters(cursor, current_user['id'])
    finally:
        conn.close()
    return jsonify({'keywords': filters, 'count': len(filters)})

@app.route('/api/filters/keywords', methods=['POST'])
@login_required
def add_keyword_filter(current_user):
    data = request.get_json(silent=True) or {}
    keyword = (data.get('keyword') or '').strip()
    if not keyword:
        return jsonify({'error': 'Märksõna on kohustuslik!'}), 400
    if len(keyword) > 80:
        return jsonify({'error': 'Märksõna pikkus võib olla maksimaalselt 80 tähemärki!'}), 400

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT id, keyword FROM keyword_filters WHERE user_id = ?", (current_user['id'],))
        existing_rows = cursor.fetchall()
        if len(existing_rows) >= 50:
            return jsonify({'error': 'Maksimaalne märksõnade limiit (50) on saavutatud!'}), 400

        for r in existing_rows:
            ex_kw = r['keyword'] if hasattr(r, 'keys') else r[1]
            if str(ex_kw).strip().casefold() == keyword.casefold():
                return jsonify({'error': f'Märksõna "{keyword}" on juba lisatud!'}), 400

        cursor.execute("""
            INSERT INTO keyword_filters (user_id, keyword)
            VALUES (?, ?)
            RETURNING id, created_at
        """, (current_user['id'], keyword))
        ret_row = cursor.fetchone()
        new_id = ret_row[0] if ret_row else cursor.lastrowid
        conn.commit()

        return jsonify({
            'success': True,
            'id': new_id,
            'keyword': keyword,
            'message': f'Märksõna "{keyword}" lisatud!'
        }), 201
    except Exception as e:
        return jsonify({'error': f'Viga märksõna lisamisel: {str(e)}'}), 500
    finally:
        conn.close()

@app.route('/api/filters/keywords/<int:filter_id>', methods=['DELETE'])
@login_required
def delete_keyword_filter(current_user, filter_id):
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT id, keyword FROM keyword_filters WHERE id = ? AND user_id = ?", (filter_id, current_user['id']))
        row = cursor.fetchone()
        if not row:
            return jsonify({'error': 'Märksõnafiltrit ei leitud!'}), 404

        kw_name = row['keyword'] if hasattr(row, 'keys') else row[1]
        cursor.execute("DELETE FROM keyword_filters WHERE id = ? AND user_id = ?", (filter_id, current_user['id']))
        conn.commit()
    finally:
        conn.close()

    return jsonify({
        'success': True,
        'id': filter_id,
        'message': f'Märksõna "{kw_name}" eemaldatud!'
    })


def clean_tags(tags_input):
    """Puhastab ja normaliseerib sildid komadega eraldatud unikaalseks stringiks."""
    if not tags_input:
        return ""
    if isinstance(tags_input, list):
        items = tags_input
    else:
        items = str(tags_input).replace(';', ',').split(',')
    cleaned = []
    seen = set()
    for item in items:
        t = str(item).strip().lower().replace(',', '')
        if t and t not in seen and len(t) <= 30:
            seen.add(t)
            cleaned.append(t)
    return ','.join(cleaned)

# ==============================================================================
# Märksõnafiltrite import ja eksport
# ==============================================================================

@app.route('/api/filters/keywords/export', methods=['GET'])
@login_required
def export_keyword_filters(current_user):
    """Ekspordib kasutaja märksõnafiltrid puhta tekstifailina (.txt)."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        filters = get_user_keyword_filters(cursor, current_user['id'])
    finally:
        conn.close()

    lines = [f['keyword'] for f in filters]
    text_content = "\n".join(lines) + ("\n" if lines else "")

    filename = f"lugeja_marksonad_{datetime.now(TALLINN_TZ).strftime('%Y%m%d_%H%M%S')}.txt"
    return Response(
        text_content,
        mimetype='text/plain',
        headers={
            'Content-Disposition': f'attachment; filename="{filename}"',
            'Content-Type': 'text/plain; charset=utf-8'
        }
    )

@app.route('/api/filters/keywords/import', methods=['POST'])
@login_required
def import_keyword_filters(current_user):
    """Impordib märksõnu tekstifailist, JSON-ist või tekstist ja lisab need unikaalsena."""
    raw_keywords = []

    if 'file' in request.files:
        f = request.files['file']
        if f and f.filename:
            content = f.read().decode('utf-8', errors='ignore')
            if f.filename.endswith('.json'):
                try:
                    parsed = json.loads(content)
                    if isinstance(parsed, list):
                        raw_keywords = [str(x) for x in parsed]
                    elif isinstance(parsed, dict) and 'keywords' in parsed:
                        raw_keywords = [str(x) for x in parsed['keywords']]
                except Exception:
                    raw_keywords = content.splitlines()
            else:
                raw_keywords = content.splitlines()
    else:
        data = request.get_json(silent=True) or {}
        if 'keywords' in data and isinstance(data['keywords'], list):
            raw_keywords = [str(x) for x in data['keywords']]
        elif 'text' in data:
            raw_keywords = str(data['text']).splitlines()

    if not raw_keywords:
        return jsonify({'error': 'Ühtegi märksõna ei leitud impordiks!'}), 400

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT keyword FROM keyword_filters WHERE user_id = ?", (current_user['id'],))
        existing_keywords = {str(r['keyword']).strip().casefold() for r in cursor.fetchall()}

        added_count = 0
        skipped_count = 0

        for kw in raw_keywords:
            clean_kw = kw.strip()
            if not clean_kw or len(clean_kw) > 80:
                skipped_count += 1
                continue

            if clean_kw.casefold() in existing_keywords:
                skipped_count += 1
                continue

            if len(existing_keywords) >= 50:
                skipped_count += 1
                continue

            try:
                cursor.execute("""
                    INSERT INTO keyword_filters (user_id, keyword)
                    VALUES (?, ?)
                """, (current_user['id'], clean_kw))
                existing_keywords.add(clean_kw.casefold())
                added_count += 1
            except Exception:
                skipped_count += 1

        conn.commit()
    finally:
        conn.close()

    return jsonify({
        'success': True,
        'added_count': added_count,
        'skipped_count': skipped_count,
        'total_count': len(existing_keywords),
        'message': f"Imporditi {added_count} uut märksõna. {skipped_count} jäeti vahele (duplikaadid või limiit)."
    })

# ==============================================================================
# Diagnostika ja Haldus (Control Plane Diagnostics API)
# ==============================================================================

@app.route('/api/diagnostics', methods=['GET'])
@login_required
def get_diagnostics(current_user):
    """Tagastab süsteemi ja konto diagnostika ülevaate Control Plane töölauale."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()

        user_keywords = get_user_keyword_filters(cursor, current_user['id'])
        kw_conditions, kw_params = build_keyword_sql_conditions(user_keywords, table_prefix='a.')
        join_kw_clause = (" AND " + " AND ".join(kw_conditions)) if kw_conditions else ""

        cursor.execute("SELECT COUNT(*) FROM sources WHERE user_id = ?", (current_user['id'],))
        row = cursor.fetchone()
        total_sources = row[0] if row else 0

        cursor.execute("SELECT MAX(last_polled_at) FROM sources WHERE user_id = ?", (current_user['id'],))
        lp_row = cursor.fetchone()
        last_polled_at = lp_row[0] if lp_row and lp_row[0] else None

        unread_sql = f"""
            SELECT COUNT(a.id)
            FROM articles a
            JOIN sources s ON a.source_id = s.id
            WHERE s.user_id = ? AND a.is_read = 0{join_kw_clause}
        """
        unread_params = [current_user['id']] + list(kw_params)
        cursor.execute(unread_sql, unread_params)
        unr_row = cursor.fetchone()
        total_unread = unr_row[0] if unr_row else 0

        rl_sql = f"""
            SELECT COUNT(a.id)
            FROM articles a
            JOIN sources s ON a.source_id = s.id
            WHERE s.user_id = ? AND a.is_read_later = 1{join_kw_clause}
        """
        cursor.execute(rl_sql, unread_params)
        rl_row = cursor.fetchone()
        total_read_later = rl_row[0] if rl_row else 0

        rec_sql = f"""
            SELECT a.id, a.title, a.url, a.published_at, a.is_read, a.is_read_later, s.name as source_name, s.tags as source_tags
            FROM articles a
            JOIN sources s ON a.source_id = s.id
            WHERE s.user_id = ?{join_kw_clause}
            ORDER BY a.published_at DESC, a.id DESC
            LIMIT 10
        """
        cursor.execute(rec_sql, unread_params)
        recent_articles = [dict(r) for r in cursor.fetchall()]
    finally:
        conn.close()

    if user_keywords:
        recent_articles = filter_articles_by_keywords(recent_articles, user_keywords)

    is_refreshing = (current_user['id'] in active_user_refreshes) or global_is_refreshing

    return jsonify({
        'total_sources': total_sources,
        'total_unread': total_unread,
        'total_read_later': total_read_later,
        'last_polled_at': last_polled_at,
        'is_refreshing': is_refreshing,
        'recent_articles': recent_articles,
        'database': 'Turso' if IS_TURSO else 'SQLite',
        'keyword_filters_count': len(user_keywords)
    })

# ==============================================================================
# Administraatori ülevaade (Admin API)
# ==============================================================================

def _format_utc_to_tallinn(ts_str):
    """Konverteerib SQLite CURRENT_TIMESTAMP (UTC) ajavööndisse Europe/Tallinn."""
    if not ts_str:
        return None
    raw = str(ts_str).strip()
    try:
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(TALLINN_TZ).strftime('%Y-%m-%d %H:%M:%S')
    except Exception:
        return raw


@app.route('/api/admin/users', methods=['GET'])
@admin_required
def get_admin_users(current_user):
    """Tagastab administraatorile ülevaate kõigist registreeritud kasutajakontodest ja nende infost."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT
                u.id,
                u.username,
                u.email,
                u.is_admin,
                CASE WHEN u.api_token IS NOT NULL AND u.api_token != '' THEN 1 ELSE 0 END AS has_mcp_token,
                u.created_at,
                COALESCE(s_agg.sources_count, 0) AS sources_count,
                s_agg.last_polled_at AS last_polled_at,
                COALESCE(u_agg.unread_count, 0) AS unread_count,
                COALESCE(rl_agg.read_later_count, 0) AS read_later_count,
                COALESCE(k_agg.keyword_filters_count, 0) AS keyword_filters_count
            FROM users u
            LEFT JOIN (
                SELECT user_id, COUNT(*) AS sources_count, MAX(last_polled_at) AS last_polled_at
                FROM sources
                GROUP BY user_id
            ) s_agg ON s_agg.user_id = u.id
            LEFT JOIN (
                SELECT s.user_id, COUNT(*) AS unread_count
                FROM articles a
                JOIN sources s ON a.source_id = s.id
                WHERE a.is_read = 0
                GROUP BY s.user_id
            ) u_agg ON u_agg.user_id = u.id
            LEFT JOIN (
                SELECT s.user_id, COUNT(*) AS read_later_count
                FROM articles a
                JOIN sources s ON a.source_id = s.id
                WHERE a.is_read_later = 1
                GROUP BY s.user_id
            ) rl_agg ON rl_agg.user_id = u.id
            LEFT JOIN (
                SELECT user_id, COUNT(*) AS keyword_filters_count
                FROM keyword_filters
                GROUP BY user_id
            ) k_agg ON k_agg.user_id = u.id
            ORDER BY u.is_admin DESC, u.created_at DESC, u.id DESC
        """)
        rows = cursor.fetchall()
    finally:
        conn.close()

    users_list = []
    admin_count = 0
    mcp_active_count = 0
    total_sources_all = 0
    total_unread_all = 0

    for r in rows:
        is_adm = bool(r['is_admin'])
        has_mcp = bool(r['has_mcp_token'])
        src_cnt = int(r['sources_count'] or 0)
        unr_cnt = int(r['unread_count'] or 0)
        rl_cnt = int(r['read_later_count'] or 0)
        kw_cnt = int(r['keyword_filters_count'] or 0)

        if is_adm:
            admin_count += 1
        if has_mcp:
            mcp_active_count += 1
        total_sources_all += src_cnt
        total_unread_all += unr_cnt

        users_list.append({
            'id': r['id'],
            'username': r['username'],
            'email': r['email'],
            'is_admin': is_adm,
            'is_current_user': (r['id'] == current_user['id']),
            'has_mcp_token': has_mcp,
            'created_at': _format_utc_to_tallinn(r['created_at']),
            'sources_count': src_cnt,
            'unread_count': unr_cnt,
            'read_later_count': rl_cnt,
            'keyword_filters_count': kw_cnt,
            'last_polled_at': r['last_polled_at']
        })

    return jsonify({
        'total_users': len(users_list),
        'admin_count': admin_count,
        'regular_users_count': len(users_list) - admin_count,
        'mcp_active_count': mcp_active_count,
        'total_sources_all': total_sources_all,
        'total_unread_all': total_unread_all,
        'users': users_list
    })


@app.route('/api/admin/users/<int:target_user_id>', methods=['DELETE'])
@admin_required
def admin_delete_user(current_user, target_user_id):
    """Kustutab administraatori poolt valitud tavakasutaja konto ja kõik sellega seotud andmed."""
    if target_user_id == current_user['id']:
        return jsonify({'error': 'Enda (administraatori) kontot ei saa kustutada!'}), 403

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT id, username, is_admin FROM users WHERE id = ?", (target_user_id,))
        target = cursor.fetchone()
        if not target:
            return jsonify({'error': 'Kasutajat ei leitud!'}), 404

        if bool(target['is_admin']):
            return jsonify({'error': 'Administraatori kontot ei saa kustutada!'}), 403

        target_username = target['username']

        try:
            deleted_users = _delete_non_admin_user_in_db(conn, cursor, target_user_id)
        except Exception as e:
            app.logger.error(f"Kasutaja kustutamisel tekkis viga (target_user_id={target_user_id}): {e}", exc_info=True)
            return jsonify({'error': 'Kasutaja kustutamisel tekkis viga. Palun proovi hiljem uuesti.'}), 500
    finally:
        conn.close()

    if deleted_users == 0:
        return jsonify({'error': 'Kasutajat ei leitud või konto on kaitstud!'}), 404

    with refresh_lock:
        active_user_refreshes.discard(target_user_id)
    user_refresh_results.pop(target_user_id, None)
    try:
        import mcp_server
        mcp_server.revoke_user_oauth_codes(target_user_id)
    except Exception:
        pass

    return jsonify({
        'success': True,
        'deleted_user_id': target_user_id,
        'deleted_username': target_username,
        'message': f"Kasutaja '{target_username}' ja kõik sellega seotud andmed on kustutatud."
    })

# ==============================================================================
# Loe hiljem haldus (Read Later API)
# ==============================================================================

@app.route('/api/articles/read-later', methods=['GET'])
@login_required
def get_read_later_articles(current_user):
    """Tagastab kasutaja 'Loe hiljem' nimekirja kuuluvad artiklid."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()

        user_keywords = get_user_keyword_filters(cursor, current_user['id'])
        kw_conditions, kw_params = build_keyword_sql_conditions(user_keywords, table_prefix='a.')
        join_kw_clause = (" AND " + " AND ".join(kw_conditions)) if kw_conditions else ""

        sql = f"""
            SELECT a.id, a.source_id, a.title, a.url, a.image_url, a.published_at, a.is_read, a.is_read_later,
                   s.name as source_name, s.logo_url as source_logo, s.tags as source_tags
            FROM articles a
            JOIN sources s ON a.source_id = s.id
            WHERE s.user_id = ? AND a.is_read_later = 1{join_kw_clause}
            ORDER BY a.published_at DESC, a.id DESC
            LIMIT 100
        """
        params = [current_user['id']] + list(kw_params)
        cursor.execute(sql, params)
        rows = cursor.fetchall()
    finally:
        conn.close()

    articles = [dict(r) for r in rows]
    if user_keywords:
        articles = filter_articles_by_keywords(articles, user_keywords)

    return jsonify({'articles': articles, 'count': len(articles)})

@app.route('/api/articles/<int:article_id>/read-later', methods=['DELETE'])
@login_required
def remove_article_from_read_later(current_user, article_id):
    """Eemaldab artikli 'Loe hiljem' nimekirjast ja kustutab selle andmebaasist."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT a.id, a.source_id, a.url
            FROM articles a
            JOIN sources s ON a.source_id = s.id
            WHERE a.id = ? AND s.user_id = ? AND a.is_read_later = 1
        """, (article_id, current_user['id']))
        row = cursor.fetchone()
        if not row:
            return jsonify({'error': 'Artiklit ei leitud Loe hiljem nimekirjast!'}), 404

        source_id = row['source_id']
        url = row['url']

        cursor.execute("INSERT OR IGNORE INTO deleted_articles (source_id, url) VALUES (?, ?)", (source_id, url))
        cursor.execute("DELETE FROM articles WHERE id = ?", (article_id,))
        conn.commit()
    finally:
        conn.close()

    return jsonify({'success': True, 'id': article_id})

# ==============================================================================
# Allikate marsruudid (Sources API)
# ==============================================================================

@app.route('/api/sources', methods=['GET'])
@login_required
def get_sources(current_user):
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        user_keywords = get_user_keyword_filters(cursor, current_user['id'])
        kw_conditions, kw_params = build_keyword_sql_conditions(user_keywords, table_prefix='a.')
        join_kw_clause = (" AND " + " AND ".join(kw_conditions)) if kw_conditions else ""

        query_params = list(kw_params)
        query_params.append(current_user['id'])

        cursor.execute(f"""
            SELECT s.id, s.name, s.url, s.is_rss, s.logo_url, s.tags, s.last_polled_at, s.created_at,
                   COUNT(CASE WHEN a.is_read = 0 THEN 1 END) as unread_count,
                   COUNT(a.id) as total_count
            FROM sources s
            LEFT JOIN articles a ON s.id = a.source_id{join_kw_clause}
            WHERE s.user_id = ?
            GROUP BY s.id
            ORDER BY s.name COLLATE NOCASE ASC
        """, query_params)
        rows = cursor.fetchall()
        sources = []
        for r in rows:
            d = dict(r)
            raw_tags = d.get('tags') or ''
            d['tags_list'] = [t.strip() for t in raw_tags.split(',') if t.strip()]
            sources.append(d)

        rl_params = [current_user['id']]
        rl_kw_clause = ""
        if kw_conditions:
            rl_kw_clause = " AND " + " AND ".join(kw_conditions)
            rl_params.extend(kw_params)

        cursor.execute(f"""
            SELECT COUNT(*)
            FROM articles a
            JOIN sources s ON a.source_id = s.id
            WHERE s.user_id = ? AND a.is_read_later = 1{rl_kw_clause}
        """, rl_params)
        rl_row = cursor.fetchone()
        read_later_count = rl_row[0] if rl_row else 0
    finally:
        conn.close()
    is_user_refreshing = (current_user['id'] in active_user_refreshes) or global_is_refreshing
    return jsonify({
        'sources': sources,
        'read_later_count': read_later_count,
        'is_refreshing': is_user_refreshing
    })

def build_source_discovery_warning(meta: dict) -> dict | None:
    """
    Kontrollib allika esmase tuvastuse tulemust ja tagastab kasutajale mõeldud
    hoiatuse objekti, kui lehelt ei leitud ühtegi uudist ega RSS-voogu (nt SPA/JS kest).
    Kui allikas on toimiv RSS-voog või HTML-kraapimine leidis artikleid, tagastab None.
    """
    if not meta:
        return None
    if meta.get('is_rss'):
        return None
    if (meta.get('articles_count') or 0) > 0:
        return None

    if meta.get('fetch_error'):
        warning_code = 'fetch_failed'
        message = (
            'Sellelt aadressilt ei õnnestunud uudiseid laadida '
            '(leht ei vasta, tagastas vea või blokeerib automaatpäringuid).'
        )
    elif meta.get('is_dynamic_js'):
        warning_code = 'dynamic_js'
        message = (
            'Sellelt aadressilt ei leitud ühtegi uudist — leht laeb sisu '
            'dünaamiliselt JavaScriptiga ega sobi otsekraapimiseks.'
        )
    else:
        warning_code = 'no_articles'
        message = 'Sellelt lehelt ei leitud ühtegi uudisartiklit ega uudisvoogu (RSS/JSON).'

    return {
        'error': message,
        'warning_code': warning_code,
        'can_force': True,
        'suggested_rss_url': meta.get('suggested_rss_url')
    }


@app.route('/api/sources', methods=['POST'])
@login_required
def add_source(current_user):
    data = request.get_json(silent=True) or {}
    url = data.get('url', '').strip()
    name = data.get('name', '').strip()
    logo_url = data.get('logo_url', '').strip()
    tags = clean_tags(data.get('tags', ''))
    force = bool(data.get('force', False))

    if not url:
        return jsonify({'error': 'URL on kohustuslik!'}), 400

    if not url.startswith(('http://', 'https://')):
        url = 'https://' + url

    if not parser.is_safe_url(url):
        return jsonify({'error': 'Lubamatu või sisevõrgu veebiaadress!'}), 400

    # Tuvasta allika omadused turvaliselt
    try:
        meta = parser.discover_source(url)
    except Exception as disc_err:
        print(f"Hoiatus parser.discover_source ebaõnnestus: {disc_err}")
        from urllib.parse import urlparse
        parsed = urlparse(url)
        domain = parsed.netloc.replace('www.', '')
        name_parts = domain.split('.')
        default_name = name_parts[0].capitalize() if name_parts else domain
        meta = {
            'name': default_name,
            'url': url,
            'is_rss': False,
            'logo_url': f"https://www.google.com/s2/favicons?domain={domain}&sz=64",
            'articles_count': 0,
            'is_dynamic_js': False,
            'fetch_error': str(disc_err),
            'suggested_rss_url': None
        }

    final_name = name if name else (meta.get('name') or url)
    final_url = meta.get('url') or url
    custom_logo = parser.sanitize_image_url(logo_url, final_url) if logo_url else ''
    final_logo = custom_logo if custom_logo else parser.sanitize_image_url(meta.get('logo_url') or '', final_url)
    is_rss = 1 if meta.get('is_rss') else 0

    conn = get_db_connection()
    try:
        cursor = conn.cursor()

        # Kontrolli esmalt, kas täpselt sama URL on kasutajal juba olemas
        cursor.execute("SELECT id FROM sources WHERE user_id = ? AND url = ?", (current_user['id'], final_url))
        if cursor.fetchone():
            return jsonify({'error': 'See allikas või URL on juba lisatud!'}), 400

        # Kui allikast ei leitud ühtegi artiklit ega RSS-voogu ja kasutaja pole sundlisamist kinnitanud
        if not force:
            warning = build_source_discovery_warning(meta)
            if warning:
                return jsonify({'success': False, **warning}), 422

        try:
            cursor.execute("""
                INSERT INTO sources (user_id, name, url, is_rss, logo_url, tags)
                VALUES (?, ?, ?, ?, ?, ?)
                RETURNING id
            """, (current_user['id'], final_name, final_url, is_rss, final_logo, tags))
            ret_row = cursor.fetchone()
            source_id = ret_row[0] if ret_row else cursor.lastrowid
            conn.commit()
        except Exception as e:
            err_str = str(e).lower()
            if 'unique' in err_str or 'already exists' in err_str:
                return jsonify({'error': 'See allikas või URL on juba lisatud!'}), 400
            app.logger.error(f"Viga allika lisamisel andmebaasi: {e}", exc_info=True)
            return jsonify({'error': 'Allika salvestamine ebaõnnestus. Palun proovi hiljem uuesti.'}), 500
    finally:
        conn.close()

    # Tõmba kohe selle allika artiklid (20 viimast uudist) taustalõimes
    try:
        thread = threading.Thread(
            target=refresh_all_sources,
            args=(source_id, True, current_user['id']),
            daemon=True
        )
        thread.start()
    except Exception as ref_err:
        print(f"Hoiatus allika esmasel värskendamisel: {ref_err}")

    return jsonify({
        'success': True,
        'source': {
            'id': source_id,
            'name': final_name,
            'url': final_url,
            'is_rss': is_rss,
            'logo_url': final_logo,
            'tags': tags,
            'tags_list': [t for t in tags.split(',') if t]
        }
    }), 201

@app.route('/api/sources/<int:source_id>', methods=['PUT'])
@login_required
def update_source(current_user, source_id):
    data = request.get_json(silent=True) or {}
    name = data.get('name', '').strip()
    url = data.get('url', '').strip()
    tags = clean_tags(data.get('tags', ''))
    force = bool(data.get('force', False))

    if not name or not url:
        return jsonify({'error': 'Nimi ja veebiaadress on kohustuslikud!'}), 400

    if not url.startswith(('http://', 'https://')):
        url = 'https://' + url

    if not parser.is_safe_url(url):
        return jsonify({'error': 'Lubamatu või sisevõrgu veebiaadress!'}), 400

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT id, name, url, is_rss, logo_url, tags FROM sources WHERE id = ? AND user_id = ?", (source_id, current_user['id']))
        source = cursor.fetchone()
        source_dict = dict(source) if source else None
    finally:
        conn.close()

    if not source_dict:
        return jsonify({'error': 'Allikat ei leitud'}), 404

    url_changed = (url != source_dict['url'])
    is_rss = source_dict['is_rss']
    final_logo = source_dict['logo_url']
    meta = None

    # Välised võrgupäringud toimuvad väljaspool avatud andmebaasiühendust
    if url_changed:
        try:
            meta = parser.discover_source(url)
            url = meta['url']
            is_rss = 1 if meta['is_rss'] else 0
            if meta.get('logo_url'):
                sanitized_logo = parser.sanitize_image_url(meta['logo_url'], url)
                if sanitized_logo:
                    final_logo = sanitized_logo
        except Exception as disc_err:
            meta = {
                'url': url,
                'is_rss': False,
                'articles_count': 0,
                'is_dynamic_js': False,
                'fetch_error': str(disc_err),
                'suggested_rss_url': None
            }
        url_changed = (url != source_dict['url'])

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        if url_changed:
            cursor.execute("SELECT id FROM sources WHERE user_id = ? AND url = ? AND id != ?", (current_user['id'], url, source_id))
            if cursor.fetchone():
                return jsonify({'error': 'See veebiaadress on juba teise allika poolt kasutusel!'}), 400

            if not force and meta is not None:
                warning = build_source_discovery_warning(meta)
                if warning:
                    return jsonify({'success': False, **warning}), 422

        try:
            cursor.execute("""
                UPDATE sources
                SET name = ?, url = ?, is_rss = ?, logo_url = ?, tags = ?
                WHERE id = ? AND user_id = ?
            """, (name, url, is_rss, final_logo, tags, source_id, current_user['id']))
            conn.commit()
        except Exception as e:
            err_str = str(e).lower()
            if 'unique' in err_str:
                return jsonify({'error': 'See veebiaadress on juba teise allika poolt kasutusel!'}), 400
            app.logger.error(f"Viga allika uuendamisel: {e}", exc_info=True)
            return jsonify({'error': 'Allika uuendamine ebaõnnestus. Palun proovi hiljem uuesti.'}), 500
    finally:
        conn.close()

    if url_changed:
        thread = threading.Thread(target=refresh_all_sources, args=(source_id, True, current_user['id']))
        thread.daemon = True
        thread.start()

    return jsonify({
        'success': True,
        'source': {
            'id': source_id,
            'name': name,
            'url': url,
            'is_rss': is_rss,
            'logo_url': final_logo,
            'tags': tags,
            'tags_list': [t for t in tags.split(',') if t]
        }
    })

@app.route('/api/sources/<int:source_id>', methods=['DELETE'])
@login_required
def delete_source(current_user, source_id):
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT id FROM sources WHERE id = ? AND user_id = ?", (source_id, current_user['id']))
        if not cursor.fetchone():
            return jsonify({'error': 'Allikat ei leitud'}), 404

        try:
            cursor.execute("DELETE FROM deleted_articles WHERE source_id = ?", (source_id,))
            cursor.execute("DELETE FROM articles WHERE source_id = ?", (source_id,))
        except Exception:
            pass
        cursor.execute("DELETE FROM sources WHERE id = ? AND user_id = ?", (source_id, current_user['id']))
        conn.commit()
    except Exception as e:
        app.logger.error(f"Viga allika kustutamisel: {e}", exc_info=True)
        return jsonify({'error': 'Allika kustutamine ebaõnnestus. Palun proovi hiljem uuesti.'}), 500
    finally:
        conn.close()

    return jsonify({'success': True})

# ==============================================================================
# OPML eksport ja import (Siltidega)
# ==============================================================================

@app.route('/api/export/opml', methods=['GET'])
@login_required
def export_opml(current_user):
    """Ekspordib kasutaja uudisteallikad standardse OPML 2.0 XML failina koos siltidega."""
    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT s.id, s.name, s.url, s.is_rss, s.tags
            FROM sources s
            WHERE s.user_id = ?
            ORDER BY s.name COLLATE NOCASE ASC
        """, (current_user['id'],))
        rows = cursor.fetchall()
        sources = [dict(r) for r in rows]
    finally:
        conn.close()

    import xml.etree.ElementTree as ET
    from datetime import datetime, timezone
    from email.utils import format_datetime
    from urllib.parse import urlparse

    opml = ET.Element('opml', version='2.0')
    head = ET.SubElement(opml, 'head')

    title_el = ET.SubElement(head, 'title')
    title_el.text = f'Lugeja tellimused - {current_user["username"]}'

    date_created = ET.SubElement(head, 'dateCreated')
    date_created.text = format_datetime(datetime.now(timezone.utc))

    docs_el = ET.SubElement(head, 'docs')
    docs_el.text = 'http://opml.org/spec2.opml'

    body = ET.SubElement(opml, 'body')

    for s in sources:
        name = (s.get('name') or '').strip() or 'Nimetu allikas'
        url = (s.get('url') or '').strip()
        parsed = urlparse(url)
        html_url = f"{parsed.scheme}://{parsed.netloc}" if parsed.netloc else url
        tags_val = (s.get('tags') or '').strip()

        attribs = {
            'text': name,
            'title': name,
            'type': 'rss',
            'xmlUrl': url,
            'htmlUrl': html_url
        }
        if tags_val:
            attribs['category'] = tags_val

        ET.SubElement(body, 'outline', attribs)

    if hasattr(ET, 'indent'):
        ET.indent(opml, space='  ')

    xml_bytes = ET.tostring(opml, encoding='utf-8', xml_declaration=True)

    filename = f"lugeja_tellimused_{datetime.now(TALLINN_TZ).strftime('%Y%m%d_%H%M%S')}.opml"
    return Response(
        xml_bytes,
        mimetype='text/x-opml',
        headers={
            'Content-Disposition': f'attachment; filename="{filename}"',
            'Content-Type': 'text/x-opml; charset=utf-8'
        }
    )

def extract_opml_feeds(element, current_tags=None):
    """Parsib OPML puust rekursiivselt välja uudisteallikad ja nende sildid."""
    feeds = []
    for child in element:
        tag = child.tag.split('}')[-1].lower() if '}' in child.tag else child.tag.lower()
        if tag == 'outline':
            attrs = {k.lower(): v for k, v in child.attrib.items()}
            xml_url = (attrs.get('xmlurl') or attrs.get('url') or '').strip()
            html_url = (attrs.get('htmlurl') or '').strip()
            feed_type = (attrs.get('type') or '').lower()
            name = (attrs.get('text') or attrs.get('title') or '').strip()
            cat_attr = (attrs.get('category') or '').strip()

            combined_tags = []
            if current_tags:
                combined_tags.append(current_tags)
            if cat_attr:
                combined_tags.append(cat_attr)
            feed_tags = clean_tags(','.join(combined_tags))

            child_outlines = [c for c in child if (c.tag.split('}')[-1].lower() if '}' in c.tag else c.tag.lower()) == 'outline']

            if xml_url:
                feeds.append({
                    'name': name or html_url or xml_url,
                    'url': xml_url,
                    'html_url': html_url,
                    'tags': feed_tags
                })
            elif feed_type in ('rss', 'atom') and html_url:
                feeds.append({
                    'name': name or html_url,
                    'url': html_url,
                    'html_url': html_url,
                    'tags': feed_tags
                })

            if child_outlines:
                folder_tag = name if name else current_tags
                feeds.extend(extract_opml_feeds(child, current_tags=folder_tag))
        elif tag in ('body', 'opml'):
            feeds.extend(extract_opml_feeds(child, current_tags=current_tags))

    return feeds

@app.route('/api/import/opml', methods=['POST'])
@login_required
def import_opml(current_user):
    """Impordib kasutaja uudisteallikad ja sildid üleslaaditud OPML failist."""
    if 'file' not in request.files:
        return jsonify({'error': 'Ühtegi faili ei edastatud!'}), 400

    file = request.files['file']
    if not file or file.filename == '':
        return jsonify({'error': 'Ühtegi faili ei valitud!'}), 400

    try:
        file_bytes = file.read()
    except Exception as read_err:
        return jsonify({'error': f'Faili lugemine ebaõnnestus: {str(read_err)}'}), 400

    if not file_bytes:
        return jsonify({'error': 'Valitud fail on tühi!'}), 400

    if len(file_bytes) > 10 * 1024 * 1024:
        return jsonify({'error': 'Fail on liiga suur (maksimaalselt 10 MB)!'}), 400

    if file_bytes.startswith(b'\xef\xbb\xbf'):
        file_bytes = file_bytes[3:]

    if b'<!ENTITY' in file_bytes or b'<!DOCTYPE' in file_bytes:
        if b'SYSTEM' in file_bytes or b'PUBLIC' in file_bytes:
            return jsonify({'error': 'OPML fail sisaldab keelatud väliseid olemideklaratsioone!'}), 400
        try:
            import defusedxml.ElementTree as ET
        except ImportError:
            return jsonify({'error': 'OPML fail sisaldab XML entiteete, mille turvaliseks töötlemiseks on serveris nõutav defusedxml teek!'}), 400

    try:
        try:
            import defusedxml.ElementTree as ET
        except ImportError:
            import xml.etree.ElementTree as ET
        root = ET.fromstring(file_bytes)
    except Exception as e:
        return jsonify({'error': f'Faili parsimine ebaõnnestus: {str(e)}'}), 400

    raw_feeds = extract_opml_feeds(root)
    if not raw_feeds:
        return jsonify({'error': 'OPML failist ei leitud ühtegi uudisteallika (RSS/Atom) voogu!'}), 400

    seen_urls = set()
    feeds = []
    for f in raw_feeds:
        clean_url = (f.get('url') or '').strip()
        if not clean_url:
            continue
        url_lower = clean_url.lower()
        if url_lower not in seen_urls:
            seen_urls.add(url_lower)
            feeds.append(f)

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        cursor.execute("SELECT url FROM sources WHERE user_id = ?", (current_user['id'],))
        existing_urls = {row['url'].strip().lower() for row in cursor.fetchall()}

        from urllib.parse import urlparse

        imported_count = 0
        skipped_count = 0
        new_source_ids = []

        for feed in feeds:
            feed_url = feed['url'].strip()
            if not feed_url.startswith(('http://', 'https://')):
                feed_url = 'https://' + feed_url

            if not parser.is_safe_url(feed_url):
                skipped_count += 1
                continue

            url_lower = feed_url.lower()
            if url_lower in existing_urls:
                skipped_count += 1
                continue

            feed_tags = clean_tags(feed.get('tags', ''))

            try:
                parsed = urlparse(feed_url)
                domain = parsed.netloc.replace('www.', '')
                logo_url = f"https://www.google.com/s2/favicons?domain={domain}&sz=64" if domain else ""
            except Exception:
                logo_url = ""

            feed_name = feed.get('name') or feed_url

            try:
                cursor.execute("""
                    INSERT INTO sources (user_id, name, url, is_rss, logo_url, tags)
                    VALUES (?, ?, ?, 1, ?, ?)
                    RETURNING id
                """, (current_user['id'], feed_name, feed_url, logo_url, feed_tags))
                ret_row = cursor.fetchone()
                new_source_id = ret_row[0] if ret_row else cursor.lastrowid
                if new_source_id:
                    new_source_ids.append(new_source_id)
                existing_urls.add(url_lower)
                imported_count += 1
            except Exception as src_err:
                print(f"Hoiatus allika lisamisel OPML impordis: {src_err}")
                skipped_count += 1

        conn.commit()
    finally:
        conn.close()

    if new_source_ids:
        try:
            threading.Thread(
                target=refresh_all_sources,
                args=(new_source_ids, True, current_user['id']),
                daemon=True
            ).start()
        except Exception as ref_err:
            print(f"Hoiatus taustavärskenduse käivitamisel pärast OPML importi: {ref_err}")

    msg = f"Imporditi edukalt {imported_count} allikat."
    if skipped_count > 0:
        msg += f" ({skipped_count} oli juba olemas)."

    return jsonify({
        'success': True,
        'imported_count': imported_count,
        'skipped_count': skipped_count,
        'message': msg
    })


# ==============================================================================
# Artiklite marsruudid (Articles API)
# ==============================================================================

@app.route('/api/articles', methods=['GET'])
@login_required
def get_articles(current_user):
    source_id = request.args.get('source_id', type=int)
    tag = (request.args.get('tag') or '').strip().lower()
    include_read = request.args.get('include_read', '0') == '1'
    read_later = request.args.get('read_later', '0') == '1'
    limit_per_source = request.args.get('limit', type=int)
    include_read_sources_raw = request.args.get('include_read_sources', '')
    include_read_sources = []
    if include_read_sources_raw:
        for sid in include_read_sources_raw.split(','):
            sid = sid.strip()
            if sid.isdigit():
                include_read_sources.append(int(sid))

    conn = get_db_connection()
    try:
        cursor = conn.cursor()

        # Kasutaja märksõnafiltrid
        user_keywords = get_user_keyword_filters(cursor, current_user['id'])

        # Päringu koostamine kasutaja skoobis
        conditions = ["s.user_id = ?"]
        params = [current_user['id']]

        if read_later:
            conditions.append("a.is_read_later = 1")
        else:
            if include_read:
                pass
            elif include_read_sources:
                placeholders = ','.join(['?'] * len(include_read_sources))
                conditions.append(f"(a.is_read = 0 OR (a.is_read = 1 AND a.source_id IN ({placeholders})))")
                params.extend(include_read_sources)
            else:
                conditions.append("a.is_read = 0")

        if source_id:
            conditions.append("a.source_id = ?")
            params.append(source_id)
        elif tag:
            conditions.append("instr(',' || replace(s.tags, ' ', '') || ',', ',' || ? || ',') > 0")
            params.append(tag.strip().lower().replace(' ', ''))

        kw_conditions, kw_params = build_keyword_sql_conditions(user_keywords, table_prefix='a.')
        if kw_conditions:
            conditions.extend(kw_conditions)
            params.extend(kw_params)

        where_clause = "WHERE " + " AND ".join(conditions)

        # Iga andmeallika kohta hoitakse ja näidatakse maksimaalselt 25 viimast loetud uudist.
        # Lugemata uudiste arv ei ole piiratud (kõik lugemata uudised kuvatakse).
        if (include_read or include_read_sources) and not read_later:
            query = f"""
                SELECT a.id, a.source_id, a.title, a.url, a.image_url, a.published_at, a.is_read, a.is_read_later,
                       s.name as source_name, s.logo_url as source_logo
                FROM (
                    SELECT a2.id, a2.source_id, a2.title, a2.url, a2.image_url, a2.published_at, a2.is_read, a2.is_read_later,
                           CASE WHEN a2.is_read = 1 THEN
                               ROW_NUMBER() OVER (PARTITION BY a2.source_id, a2.is_read ORDER BY a2.published_at DESC, a2.id DESC)
                           ELSE 1 END as read_rn
                    FROM articles a2
                    JOIN sources s ON a2.source_id = s.id
                    {where_clause.replace('a.', 'a2.')}
                ) a
                JOIN sources s ON a.source_id = s.id
                WHERE a.read_rn <= 25
                ORDER BY s.name COLLATE NOCASE ASC, a.published_at DESC, a.id DESC
            """
        elif limit_per_source:
            max_limit = max(1, min(limit_per_source, 500))
            query = f"""
                SELECT a.id, a.source_id, a.title, a.url, a.image_url, a.published_at, a.is_read, a.is_read_later,
                       s.name as source_name, s.logo_url as source_logo
                FROM (
                    SELECT a2.id, a2.source_id, a2.title, a2.url, a2.image_url, a2.published_at, a2.is_read, a2.is_read_later,
                           ROW_NUMBER() OVER (PARTITION BY a2.source_id ORDER BY a2.published_at DESC, a2.id DESC) as rn
                    FROM articles a2
                    JOIN sources s ON a2.source_id = s.id
                    {where_clause.replace('a.', 'a2.')}
                ) a
                JOIN sources s ON a.source_id = s.id
                WHERE a.rn <= ?
                ORDER BY s.name COLLATE NOCASE ASC, a.published_at DESC, a.id DESC
            """
            params.append(max_limit)
        else:
            # Sorteerituna andmeallika nime ja seejärel avaldamise kuupäeva järgi
            query = f"""
                SELECT a.id, a.source_id, a.title, a.url, a.image_url, a.published_at, a.is_read, a.is_read_later,
                       s.name as source_name, s.logo_url as source_logo
                FROM articles a
                JOIN sources s ON a.source_id = s.id
                {where_clause}
                ORDER BY s.name COLLATE NOCASE ASC, a.published_at DESC, a.id DESC
            """

        cursor.execute(query, params)
        rows = cursor.fetchall()
        articles = [dict(r) for r in rows]
    finally:
        conn.close()

    # "Loe hiljem" vaates käsitletakse ja kuvatakse artikleid alati puhtalt lugemata kujul
    if read_later:
        for a in articles:
            a['is_read'] = 0

    # 100% tõstutundetu Unicode casefold tagatis Pythonis
    if user_keywords:
        articles = filter_articles_by_keywords(articles, user_keywords)

    return jsonify({'articles': articles, 'count': len(articles)})

@app.route('/api/articles/<int:article_id>/read-later', methods=['POST'])
@login_required
def toggle_read_later(current_user, article_id):
    data = request.get_json(silent=True) or {}
    conn = get_db_connection()
    try:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT a.id, a.source_id, a.url, a.is_read_later
            FROM articles a
            JOIN sources s ON a.source_id = s.id
            WHERE a.id = ? AND s.user_id = ?
        """, (article_id, current_user['id']))
        row = cursor.fetchone()
        if not row:
            return jsonify({'error': 'Artiklit ei leitud'}), 404

        current_val = bool(row['is_read_later'])
        if 'is_read_later' in data:
            new_val = 1 if data['is_read_later'] else 0
        else:
            new_val = 0 if current_val else 1

        # Kui uudiselt eemaldatakse märge "Loe hiljem", kustutatakse see andmebaasist ja salvestatakse URL tabelisse deleted_articles
        should_delete = bool(current_val and new_val == 0)

        if should_delete:
            try:
                cursor.execute("INSERT OR IGNORE INTO deleted_articles (source_id, url) VALUES (?, ?)", (row['source_id'], row['url']))
            except Exception as del_err:
                print(f"Hoiatus deleted_articles lisamisel: {del_err}")
            cursor.execute("DELETE FROM articles WHERE id = ?", (article_id,))
            conn.commit()
        else:
            cursor.execute("UPDATE articles SET is_read_later = 1 WHERE id = ?", (article_id,))
            conn.commit()

        cursor.execute("""
            SELECT COUNT(*)
            FROM articles a
            JOIN sources s ON a.source_id = s.id
            WHERE s.user_id = ? AND a.is_read_later = 1
        """, (current_user['id'],))
        rl_row = cursor.fetchone()
        read_later_count = rl_row[0] if rl_row else 0
    finally:
        conn.close()

    return jsonify({
        'success': True,
        'article_id': article_id,
        'is_read_later': False if should_delete else bool(new_val),
        'deleted': should_delete,
        'read_later_count': read_later_count
    })

@app.route('/api/articles/<int:article_id>/read', methods=['POST'])
@login_required
def mark_article_read(current_user, article_id):
    data = request.get_json(silent=True) or {}
    is_read = 1 if data.get('is_read', True) else 0

    conn = get_db_connection()
    try:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT a.id, a.is_read, a.source_id
            FROM articles a
            JOIN sources s ON a.source_id = s.id
            WHERE a.id = ? AND s.user_id = ?
        """, (article_id, current_user['id']))
        row = cursor.fetchone()
        if not row:
            return jsonify({'error': 'Artiklit ei leitud'}), 404

        cursor.execute("UPDATE articles SET is_read = ? WHERE id = ?", (is_read, article_id))
        if is_read == 1:
            try:
                s_id = row['source_id']
            except (TypeError, KeyError, IndexError):
                s_id = row[2]
            prune_unread_articles(cursor, s_id)

        conn.commit()
    finally:
        conn.close()

    return jsonify({'success': True, 'article_id': article_id, 'is_read': is_read})

@app.route('/api/articles/<int:article_id>/open', methods=['POST'])
@login_required
def mark_article_opened(current_user, article_id):
    conn = get_db_connection()
    try:
        cursor = conn.cursor()

        cursor.execute("""
            SELECT a.id, a.source_id
            FROM articles a
            JOIN sources s ON a.source_id = s.id
            WHERE a.id = ? AND s.user_id = ?
        """, (article_id, current_user['id']))
        row = cursor.fetchone()
        if not row:
            return jsonify({'error': 'Artiklit ei leitud'}), 404

        cursor.execute("UPDATE articles SET is_read = 1 WHERE id = ?", (article_id,))
        try:
            s_id = row['source_id']
        except (TypeError, KeyError, IndexError):
            s_id = row[1]
        prune_unread_articles(cursor, s_id)

        conn.commit()
    finally:
        conn.close()

    return jsonify({'success': True, 'article_id': article_id, 'is_read': 1})

@app.route('/api/articles/read-batch', methods=['POST'])
@login_required
def mark_articles_batch(current_user):
    data = request.get_json(silent=True) or {}
    article_ids = data.get('article_ids') or data.get('ids', [])
    if not article_ids:
        return jsonify({'success': True, 'affected': 0})

    # Valideeri ID-d ja piira massiivi pikkust (SQLite SQLITE_MAX_VARIABLE_NUMBER kaitseks)
    valid_ids = []
    for aid in article_ids:
        try:
            valid_ids.append(int(aid))
        except (ValueError, TypeError):
            continue
    if not valid_ids:
        return jsonify({'success': True, 'affected': 0})
    valid_ids = valid_ids[:500]

    conn = get_db_connection()
    try:
        cursor = conn.cursor()
        placeholders = ','.join('?' for _ in valid_ids)

        # Leiame seotud allikad enne uuendamist
        cursor.execute(f"""
            SELECT DISTINCT source_id FROM articles
            WHERE id IN ({placeholders})
              AND is_read = 0
              AND source_id IN (SELECT id FROM sources WHERE user_id = ?)
        """, valid_ids + [current_user['id']])
        source_rows = cursor.fetchall()
        affected_source_ids = [
            r['source_id'] if hasattr(r, 'keys') else r[0]
            for r in source_rows
        ]

        cursor.execute(f"""
            UPDATE articles
            SET is_read = 1
            WHERE id IN ({placeholders})
              AND is_read = 0
              AND source_id IN (SELECT id FROM sources WHERE user_id = ?)
        """, valid_ids + [current_user['id']])
        affected = cursor.rowcount

        for s_id in affected_source_ids:
            prune_unread_articles(cursor, s_id)

        conn.commit()
    finally:
        conn.close()

    return jsonify({'success': True, 'affected': affected})

@app.route('/api/articles/read-all', methods=['POST'])
@login_required
def mark_all_read(current_user):
    source_id = request.args.get('source_id', type=int)
    tag = (request.args.get('tag') or '').strip().lower()
    read_later = request.args.get('read_later', '0') == '1'
    conn = get_db_connection()
    try:
        cursor = conn.cursor()

        if read_later:
            if source_id:
                cursor.execute("""
                    UPDATE articles
                    SET is_read = 1
                    WHERE source_id = ? AND is_read_later = 1 AND is_read = 0
                      AND source_id IN (SELECT id FROM sources WHERE user_id = ?)
                """, (source_id, current_user['id']))
            else:
                cursor.execute("""
                    UPDATE articles
                    SET is_read = 1
                    WHERE is_read_later = 1 AND is_read = 0
                      AND source_id IN (SELECT id FROM sources WHERE user_id = ?)
                """, (current_user['id'],))
        elif source_id:
            cursor.execute("""
                UPDATE articles
                SET is_read = 1
                WHERE source_id = ? AND is_read = 0
                  AND source_id IN (SELECT id FROM sources WHERE user_id = ?)
            """, (source_id, current_user['id']))
        elif tag:
            cursor.execute("""
                UPDATE articles
                SET is_read = 1
                WHERE is_read = 0
                  AND source_id IN (
                      SELECT id FROM sources
                      WHERE user_id = ? AND instr(',' || replace(tags, ' ', '') || ',', ',' || ? || ',') > 0
                  )
            """, (current_user['id'], tag.replace(' ', '')))
        else:
            cursor.execute("""
                UPDATE articles
                SET is_read = 1
                WHERE is_read = 0
                  AND source_id IN (SELECT id FROM sources WHERE user_id = ?)
            """, (current_user['id'],))
        affected = cursor.rowcount
        if affected > 0 and not read_later:
            # Kärbime loetud uudised (kuni MAX_READ_PER_SOURCE viimast allika kohta)
            if source_id:
                prune_unread_articles(cursor, source_id)
            elif tag:
                cursor.execute("""
                    SELECT id FROM sources
                    WHERE user_id = ? AND instr(',' || replace(tags, ' ', '') || ',', ',' || ? || ',') > 0
                """, (current_user['id'], tag.replace(' ', '')))
                for s_row in cursor.fetchall():
                    s_id = s_row['id'] if hasattr(s_row, 'keys') else s_row[0]
                    prune_unread_articles(cursor, s_id)
            else:
                cursor.execute("SELECT id FROM sources WHERE user_id = ?", (current_user['id'],))
                for s_row in cursor.fetchall():
                    s_id = s_row['id'] if hasattr(s_row, 'keys') else s_row[0]
                    prune_unread_articles(cursor, s_id)

        conn.commit()
    finally:
        conn.close()

    return jsonify({'success': True, 'affected': affected})

# ==============================================================================
# Uuendamise staatus ja käsitsi uuendamine
# ==============================================================================

@app.route('/api/refresh/status', methods=['GET'])
@login_required
def get_refresh_status(current_user):
    is_user_refreshing = (current_user['id'] in active_user_refreshes) or global_is_refreshing
    user_res = user_refresh_results.get(current_user['id'], global_refresh_result)
    return jsonify({
        'is_refreshing': is_user_refreshing,
        'last_result': user_res
    })

@app.route('/api/refresh', methods=['POST'])
@app.route('/api/refresh/', methods=['POST'])
@login_required
def manual_refresh(current_user):
    try:
        source_id = request.args.get('source_id', type=int)
        conn = get_db_connection()
        try:
            cursor = conn.cursor()
            if source_id:
                cursor.execute("SELECT COUNT(*) FROM sources WHERE id = ? AND user_id = ?", (source_id, current_user['id']))
            else:
                cursor.execute("SELECT COUNT(*) FROM sources WHERE user_id = ?", (current_user['id'],))
            row = cursor.fetchone()
            count_sources = row[0] if row else 0
        finally:
            conn.close()

        if count_sources == 0:
            return jsonify({
                'success': False,
                'no_sources': True,
                'message': 'Ühtegi allikat ei leitud',
                'new_articles': 0,
                'is_refreshing': False
            })

        with refresh_lock:
            if (current_user['id'] in active_user_refreshes) or global_is_refreshing:
                return jsonify({
                    'success': True,
                    'already_running': True,
                    'is_refreshing': True,
                    'message': 'Uudiste uuendamine juba käib taustal'
                })
            active_user_refreshes.add(current_user['id'])

        # Käivitame uuendamise taustalõimes selle kasutaja allikate jaoks
        try:
            t = threading.Thread(target=refresh_all_sources, args=(source_id, False, current_user['id']), daemon=True)
            t.start()
        except Exception:
            with refresh_lock:
                active_user_refreshes.discard(current_user['id'])
            raise

        return jsonify({
            'success': True,
            'started': True,
            'is_refreshing': True,
            'message': 'Uuendamine käivitati taustal'
        })
    except Exception as e:
        with refresh_lock:
            active_user_refreshes.discard(current_user['id'])
        app.logger.error(f"Viga /api/refresh käivitamisel: {e}", exc_info=True)
        return jsonify({
            'success': False,
            'message': 'Uudisvoogude värskendamine ebaõnnestus. Palun proovi uuesti.',
            'error': 'Värskendamine ebaõnnestus',
            'new_articles': 0,
            'is_refreshing': False
        }), 500

@app.errorhandler(500)
def handle_500_error(e):
    app.logger.error(f"Sisemine serveri viga (500): {e}", exc_info=True)
    if request.path.startswith('/api/'):
        return jsonify({
            'success': False,
            'message': 'Sisemine serveri viga. Palun proovi hiljem uuesti.'
        }), 500
    return render_template('index.html', user=None, user_initial=None, has_users=True), 500

@app.errorhandler(Exception)
def handle_general_exception(e):
    from werkzeug.exceptions import HTTPException
    if isinstance(e, HTTPException):
        return e
    app.logger.error(f"Käsitlemata serveri viga: {e}", exc_info=True)
    if request.path.startswith('/api/'):
        return jsonify({
            'success': False,
            'message': 'Serveri viga päringu töötlemisel.'
        }), 500
    raise e

# Registreeri MCP serveri blueprint
from mcp_server import mcp_bp
app.register_blueprint(mcp_bp)

# Taustalõime käivitamine
def start_background_thread():
    t = threading.Thread(target=background_scheduler, daemon=True)
    t.start()

# Initsialiseeri andmebaas
init_db()

# Käivita taustauuendaja
if not app.debug or os.environ.get('WERKZEUG_RUN_MAIN') == 'true':
    start_background_thread()

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5000))
    print(f"Lugeja rakendus käivitub aadressil http://127.0.0.1:{port}")
    app.run(host='0.0.0.0', port=port, debug=True)
