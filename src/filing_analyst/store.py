"""Keep this project's own data in Postgres: the labelled routing questions and the results of its audits.

It lives in a schema of its own, ``filing_analyst``, inside the risk database, so it never touches sec-risk-diff's tables:

* ``eval_questions``: the labelled questions of eval/questions.jsonl, one row each (route, mode, topic words, split);
* ``stored_results``: the files the audits wrote (out/*.json) and eval/RESULTS.md, one row each with its SHA-256, so
  a file that has not changed is not loaded again.

    filing-analyst store
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from psycopg.types.json import Jsonb

SCHEMA = "filing_analyst"

DDL = f"""
CREATE SCHEMA IF NOT EXISTS {SCHEMA};
CREATE TABLE IF NOT EXISTS {SCHEMA}.eval_questions (
    id        TEXT PRIMARY KEY,
    question  TEXT NOT NULL,
    route     TEXT NOT NULL,      -- risk | figures | both | neither
    ticker    TEXT,
    mode      TEXT,               -- changes | topic, for the risk part
    labels    JSONB NOT NULL DEFAULT '[]'::jsonb,
    topic     JSONB NOT NULL DEFAULT '[]'::jsonb,
    source    TEXT,
    split     TEXT NOT NULL,      -- dev | test
    extra     JSONB NOT NULL DEFAULT '{{}}'::jsonb
);
CREATE TABLE IF NOT EXISTS {SCHEMA}.stored_results (
    name          TEXT PRIMARY KEY,
    kind          TEXT NOT NULL,      -- json | markdown
    sha256        TEXT NOT NULL,
    size_bytes    INTEGER NOT NULL,
    content_json  JSONB,
    content_text  TEXT,
    loaded_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    CHECK ((content_json IS NOT NULL) <> (content_text IS NOT NULL))
);
"""

_KNOWN = {"id", "question", "route", "ticker", "mode", "labels", "topic", "source", "split"}


def ensure_schema(conn) -> None:
    conn.execute(DDL)


def load_questions(conn, path: Path) -> int:
    """Replace the stored questions with the file's. Returns how many are stored."""
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    with conn.transaction():
        conn.execute(f"DELETE FROM {SCHEMA}.eval_questions")
        with conn.cursor() as cur:
            cur.executemany(
                f"INSERT INTO {SCHEMA}.eval_questions (id, question, route, ticker, mode, labels, topic, source, split, extra)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                [(r["id"], r["question"], r["route"], r.get("ticker"), r.get("mode"), Jsonb(r.get("labels") or []),
                  Jsonb(r.get("topic") or []), r.get("source"), r["split"], Jsonb({k: v for k, v in r.items() if k not in _KNOWN}))
                 for r in rows])
    return len(rows)


def load_results(conn, files: list[Path]) -> dict[str, str]:
    """Store each existing JSON or Markdown file; skip one whose SHA-256 is already stored."""
    known = dict(conn.execute(f"SELECT name, sha256 FROM {SCHEMA}.stored_results").fetchall())
    done: dict[str, str] = {}
    with conn.transaction():
        for path in files:
            if not path.is_file() or path.suffix not in (".json", ".md"):
                continue
            raw = path.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            name = f"{path.parent.name}/{path.name}"
            if known.get(name) == digest:
                done[name] = "unchanged"
                continue
            done[name] = "replaced" if name in known else "loaded"
            text = raw.decode("utf-8")
            as_json = Jsonb(json.loads(text)) if path.suffix == ".json" else None
            conn.execute(
                f"INSERT INTO {SCHEMA}.stored_results (name, kind, sha256, size_bytes, content_json, content_text)"
                " VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT (name) DO UPDATE SET kind = EXCLUDED.kind,"
                " sha256 = EXCLUDED.sha256, size_bytes = EXCLUDED.size_bytes, content_json = EXCLUDED.content_json,"
                " content_text = EXCLUDED.content_text, loaded_at = now()",
                (name, "json" if as_json is not None else "markdown", digest, len(raw), as_json,
                 None if as_json is not None else text))
    return done


def store_all(conn, root: Path) -> dict:
    ensure_schema(conn)
    questions = load_questions(conn, root / "eval" / "questions.jsonl")
    files = sorted((root / "out").glob("*.json")) + [root / "eval" / "RESULTS.md"]
    return {"questions": questions, "results": load_results(conn, files)}
