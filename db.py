"""
db.py — Módulo de persistência (SQLite)
Armazena: watchlist, snapshots de empresas, última revisão
"""

import sqlite3
import json
import os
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


# Init on import
init_db()
