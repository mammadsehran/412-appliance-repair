"""SQLite access. One connection per request (flask.g), autocommit, rows as dicts."""
import json
import os
import sqlite3

from flask import g

from . import config
from .permissions import DEFAULT_ROLES

SCHEMA = """
CREATE TABLE IF NOT EXISTS roles (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, description TEXT NOT NULL DEFAULT '',
  permissions TEXT NOT NULL DEFAULT '[]', is_system INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE COLLATE NOCASE, name TEXT NOT NULL,
  password_hash TEXT NOT NULL, role_id INTEGER NOT NULL REFERENCES roles(id),
  totp_secret TEXT, totp_enabled INTEGER NOT NULL DEFAULT 0, totp_last_step INTEGER NOT NULL DEFAULT 0,
  must_change_password INTEGER NOT NULL DEFAULT 0, failed_attempts INTEGER NOT NULL DEFAULT 0,
  locked_until INTEGER NOT NULL DEFAULT 0, disabled INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT (datetime('now')), last_login_at TEXT);
CREATE TABLE IF NOT EXISTS sessions (
  id TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  csrf TEXT NOT NULL, stage TEXT NOT NULL DEFAULT 'full', created_at INTEGER NOT NULL,
  last_seen INTEGER NOT NULL, expires_at INTEGER NOT NULL, ip TEXT, ua TEXT);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions(user_id);
CREATE TABLE IF NOT EXISTS requests (
  id INTEGER PRIMARY KEY, ref TEXT NOT NULL UNIQUE, name TEXT NOT NULL, phone TEXT NOT NULL, email TEXT,
  appliance TEXT NOT NULL, brand TEXT, problem TEXT NOT NULL, zip TEXT NOT NULL, preferred_time TEXT,
  status TEXT NOT NULL DEFAULT 'new', assigned_to INTEGER REFERENCES users(id) ON DELETE SET NULL,
  source_page TEXT, ip_hash TEXT, created_at TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at TEXT NOT NULL DEFAULT (datetime('now')));
CREATE INDEX IF NOT EXISTS idx_requests_status ON requests(status);
CREATE INDEX IF NOT EXISTS idx_requests_created ON requests(created_at);
CREATE TABLE IF NOT EXISTS request_notes (
  id INTEGER PRIMARY KEY, request_id INTEGER NOT NULL REFERENCES requests(id) ON DELETE CASCADE,
  user_id INTEGER REFERENCES users(id) ON DELETE SET NULL, note TEXT NOT NULL,
  created_at TEXT NOT NULL DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS reviews (
  id INTEGER PRIMARY KEY, author TEXT NOT NULL, rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
  body TEXT NOT NULL, service TEXT, city TEXT, source TEXT NOT NULL DEFAULT 'website',
  status TEXT NOT NULL DEFAULT 'pending', reply TEXT, ip_hash TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now')));
CREATE TABLE IF NOT EXISTS pageviews (
  id INTEGER PRIMARY KEY, day TEXT NOT NULL, ts INTEGER NOT NULL, path TEXT NOT NULL,
  referrer TEXT, device TEXT, visitor TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS idx_pv_day ON pageviews(day);
CREATE TABLE IF NOT EXISTS audit_log (
  id INTEGER PRIMARY KEY, ts TEXT NOT NULL DEFAULT (datetime('now')), user_id INTEGER, user_email TEXT,
  action TEXT NOT NULL, target TEXT, detail TEXT, ip TEXT);
CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_log(ts);
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
-- multi-process safe helpers (PythonAnywhere runs several worker processes)
CREATE TABLE IF NOT EXISTS ratelimit (k TEXT PRIMARY KEY, window_start INTEGER NOT NULL, hits INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS flashes (session_id TEXT PRIMARY KEY, type TEXT NOT NULL, text TEXT NOT NULL, ts INTEGER NOT NULL);
"""


def _dict_factory(cur, row):
    return {d[0]: row[i] for i, d in enumerate(cur.description)}


def connect(path=None):
    path = path or config.DB_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    con = sqlite3.connect(path, timeout=10, isolation_level=None)
    con.row_factory = _dict_factory
    con.execute('PRAGMA foreign_keys = ON')
    con.execute('PRAGMA busy_timeout = 8000')
    con.execute('PRAGMA secure_delete = ON')
    return con


class DB:
    def __init__(self, con):
        self.con = con

    def one(self, sql, *args):
        return self.con.execute(sql, args).fetchone()

    def all(self, sql, *args):
        return self.con.execute(sql, args).fetchall()

    def run(self, sql, *args):
        return self.con.execute(sql, args)

    def val(self, sql, *args):
        r = self.con.execute(sql, args).fetchone()
        return next(iter(r.values())) if r else None


def init_db(path=None):
    con = connect(path)
    try:
        con.execute('PRAGMA journal_mode = %s' % config.DB_JOURNAL)
    except sqlite3.DatabaseError:
        pass
    con.executescript(SCHEMA)
    try:  # js=1 marks views confirmed by the in-browser beacon (older rows were server-side, unfiltered)
        con.execute('ALTER TABLE pageviews ADD COLUMN js INTEGER NOT NULL DEFAULT 0')
    except sqlite3.OperationalError:
        pass
    if con.execute('SELECT COUNT(*) AS c FROM roles').fetchone()['c'] == 0:
        for r in DEFAULT_ROLES:
            con.execute('INSERT INTO roles (name, description, permissions, is_system) VALUES (?,?,?,?)',
                        (r['name'], r['description'], json.dumps(r['permissions']), r['is_system']))
    con.close()


def get_db():
    if 'db' not in g:
        g.db = DB(connect())
    return g.db


def close_db(exc=None):
    d = g.pop('db', None)
    if d is not None:
        d.con.close()


def standalone():
    """A DB handle outside of a request (scripts, bootstrap)."""
    return DB(connect())
