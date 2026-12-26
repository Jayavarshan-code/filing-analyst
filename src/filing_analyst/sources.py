"""Connections to the two projects. Each keeps its own database URL in its own .env; nothing is copied or printed here."""

from __future__ import annotations

import os
from pathlib import Path

import psycopg
from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]
_HERE = ROOT.parent


def _home(name: str, default: str) -> Path:
    local = dotenv_values(ROOT / ".env")
    return Path(os.environ.get(name) or local.get(name) or _HERE / default)


def risk_home() -> Path:
    return _home("SEC_RISK_DIFF_HOME", "sec-risk-diff")


def facts_home() -> Path:
    return _home("FIN_TABLE_RAG_HOME", "fin-table-rag")


def risk_connection() -> psycopg.Connection:
    """sec-risk-diff's Postgres (companies, filings, risks)."""
    from sec_risk_diff import db

    return db.connect(db.database_url(risk_home() / ".env"))


def facts_connection():
    """fin-table-rag's fact store (Postgres when its .env configures one, else its SQLite file)."""
    from fin_table_rag import db

    db.load_env(facts_home() / ".env")
    sqlite_path = facts_home() / db.DEFAULT_SQLITE
    return db.open_facts(None if db.url() else sqlite_path)
