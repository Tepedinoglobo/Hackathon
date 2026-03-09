"""
db.py — Módulo de persistência (SQLite)
Armazena: watchlist, snapshots de empresas, última revisão
"""

import sqlite3
import json
import os
import re
from datetime import datetime

DB_PATH = os.path.join(os.path.dirname(__file__), "dashboard.db")


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Cria tabelas se não existirem."""
    conn = get_conn()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS watchlist (
            ticker TEXT PRIMARY KEY,
            added_at TEXT DEFAULT CURRENT_TIMESTAMP,
            sector TEXT,
            company_name TEXT
        );
        
        CREATE TABLE IF NOT EXISTS snapshots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticker TEXT NOT NULL,
            snapshot_date TEXT NOT NULL,
            price REAL,
            price_change_pct REAL,
            pe_ratio REAL,
            forward_pe REAL,
            ev_ebitda REAL,
            market_cap REAL,
            summary TEXT,
            raw_data TEXT,  -- JSON com todos os dados
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        
        CREATE INDEX IF NOT EXISTS idx_snapshots_ticker 
        ON snapshots(ticker, snapshot_date DESC);

        CREATE TABLE IF NOT EXISTS news_sources (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_name TEXT NOT NULL,
            domain TEXT NOT NULL UNIQUE,
            priority INTEGER DEFAULT 5,
            username TEXT,
            password TEXT,
            is_active INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS app_credentials (
            service TEXT PRIMARY KEY,
            username TEXT,
            password TEXT,
            extra_json TEXT,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS portfolio (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ticker TEXT NOT NULL UNIQUE,
            shares REAL NOT NULL,
            avg_cost REAL NOT NULL,
            currency TEXT DEFAULT 'USD',
            notes TEXT,
            added_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
    """)
    conn.commit()
    conn.close()


# ─── WATCHLIST ───

def add_to_watchlist(ticker: str, company_name: str = "", sector: str = ""):
    conn = get_conn()
    conn.execute(
        "INSERT OR REPLACE INTO watchlist (ticker, company_name, sector) VALUES (?, ?, ?)",
        (ticker.upper(), company_name, sector)
    )
    conn.commit()
    conn.close()


def remove_from_watchlist(ticker: str):
    conn = get_conn()
    conn.execute("DELETE FROM watchlist WHERE ticker = ?", (ticker.upper(),))
    conn.commit()
    conn.close()


def get_watchlist() -> list[dict]:
    conn = get_conn()
    rows = conn.execute("SELECT * FROM watchlist ORDER BY ticker").fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ─── SNAPSHOTS ───

def save_snapshot(ticker: str, market_data: dict, summary: str):
    """Salva um snapshot dos dados atuais de uma empresa."""
    conn = get_conn()
    conn.execute(
        """INSERT INTO snapshots (ticker, snapshot_date, price, price_change_pct, 
           pe_ratio, forward_pe, ev_ebitda, market_cap, summary, raw_data)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            ticker.upper(),
            datetime.now().strftime("%Y-%m-%d %H:%M"),
            market_data.get("current_price"),
            market_data.get("price_change_pct"),
            market_data.get("pe_ratio"),
            market_data.get("forward_pe"),
            market_data.get("ev_ebitda"),
            market_data.get("market_cap"),
            summary,
            json.dumps(market_data, default=str)
        )
    )
    conn.commit()
    conn.close()


def get_latest_snapshot(ticker: str) -> dict | None:
    """Retorna o snapshot mais recente de um ticker."""
    conn = get_conn()
    row = conn.execute(
        "SELECT * FROM snapshots WHERE ticker = ? ORDER BY created_at DESC LIMIT 1",
        (ticker.upper(),)
    ).fetchone()
    conn.close()
    return dict(row) if row else None


def get_previous_snapshot(ticker: str) -> dict | None:
    """Retorna o penúltimo snapshot (para comparação 'o que mudou')."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM snapshots WHERE ticker = ? ORDER BY created_at DESC LIMIT 2",
        (ticker.upper(),)
    ).fetchall()
    conn.close()
    if len(rows) >= 2:
        return dict(rows[1])
    return None


def get_snapshot_history(ticker: str, limit: int = 10) -> list[dict]:
    """Retorna histórico de snapshots de um ticker."""
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM snapshots WHERE ticker = ? ORDER BY created_at DESC LIMIT ?",
        (ticker.upper(), limit)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_snapshots_since(ticker: str, days: int = 7, limit: int = 50) -> list[dict]:
    """Retorna snapshots de um ticker nos últimos N dias."""
    conn = get_conn()
    rows = conn.execute(
        """SELECT * FROM snapshots
           WHERE ticker = ?
             AND datetime(created_at) >= datetime('now', ?)
           ORDER BY created_at DESC
           LIMIT ?""",
        (ticker.upper(), f"-{days} days", limit),
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_latest_snapshot_for_ticker(ticker: str) -> dict | None:
    """Alias explícito para o snapshot mais recente por ticker."""
    return get_latest_snapshot(ticker)


def upsert_news_source(
    source_name: str,
    domain: str,
    priority: int = 5,
    username: str = "",
    password: str = "",
    is_active: bool = True,
):
    """Cria/atualiza uma fonte de notícias prioritária."""
    domain_clean = _normalize_domain(domain)
    if not domain_clean:
        raise ValueError("Invalid domain")
    conn = get_conn()
    conn.execute(
        """INSERT INTO news_sources (source_name, domain, priority, username, password, is_active, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
           ON CONFLICT(domain) DO UPDATE SET
             source_name=excluded.source_name,
             priority=excluded.priority,
             username=excluded.username,
             password=excluded.password,
             is_active=excluded.is_active,
             updated_at=CURRENT_TIMESTAMP
        """,
        (source_name.strip(), domain_clean, int(priority), username.strip(), password, 1 if is_active else 0),
    )
    conn.commit()
    conn.close()


def get_news_sources(active_only: bool = False) -> list[dict]:
    """Lista fontes de notícias configuradas."""
    conn = get_conn()
    if active_only:
        rows = conn.execute(
            "SELECT * FROM news_sources WHERE is_active = 1 ORDER BY priority DESC, source_name"
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM news_sources ORDER BY is_active DESC, priority DESC, source_name"
        ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def delete_news_source(domain: str):
    """Remove uma fonte de notícias pelo domínio."""
    domain_clean = _normalize_domain(domain)
    conn = get_conn()
    conn.execute("DELETE FROM news_sources WHERE domain = ?", (domain_clean,))
    conn.commit()
    conn.close()


def set_app_credential(service: str, username: str, password: str, extra: dict | None = None):
    """Armazena credencial por serviço (ex.: capital_iq)."""
    conn = get_conn()
    conn.execute(
        """INSERT INTO app_credentials (service, username, password, extra_json, updated_at)
           VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
           ON CONFLICT(service) DO UPDATE SET
             username=excluded.username,
             password=excluded.password,
             extra_json=excluded.extra_json,
             updated_at=CURRENT_TIMESTAMP
        """,
        (service, username.strip(), password, json.dumps(extra or {})),
    )
    conn.commit()
    conn.close()


def get_app_credential(service: str) -> dict | None:
    """Retorna credencial de um serviço."""
    conn = get_conn()
    row = conn.execute(
        "SELECT * FROM app_credentials WHERE service = ?",
        (service,),
    ).fetchone()
    conn.close()
    return dict(row) if row else None


# ─── PORTFOLIO ───

def get_portfolio() -> list[dict]:
    conn = get_conn()
    rows = conn.execute("SELECT * FROM portfolio ORDER BY ticker").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def add_to_portfolio(ticker: str, shares: float, avg_cost: float, currency: str = "USD", notes: str = ""):
    conn = get_conn()
    conn.execute(
        """INSERT INTO portfolio (ticker, shares, avg_cost, currency, notes, updated_at)
           VALUES (?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
           ON CONFLICT(ticker) DO UPDATE SET
             shares=excluded.shares,
             avg_cost=excluded.avg_cost,
             currency=excluded.currency,
             notes=excluded.notes,
             updated_at=CURRENT_TIMESTAMP""",
        (ticker.upper(), shares, avg_cost, currency, notes)
    )
    conn.commit()
    conn.close()


def remove_from_portfolio(ticker: str):
    conn = get_conn()
    conn.execute("DELETE FROM portfolio WHERE ticker = ?", (ticker.upper(),))
    conn.commit()
    conn.close()


def _normalize_domain(domain: str) -> str:
    d = (domain or "").strip().lower()
    d = re.sub(r"^https?://", "", d)
    d = d.strip("/")
    d = re.sub(r"^www\.", "", d)
    return d


# Init on import
init_db()
