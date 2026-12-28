"""The questions and audit results are stored in a schema of their own, repeatably (skipped without a reachable Postgres)."""

import json
import uuid

import pytest

from filing_analyst import store

QUESTIONS = [
    {"id": "q1", "question": "What new risks did Apple add?", "route": "risk", "ticker": "AAPL", "mode": "changes",
     "labels": ["new"], "topic": [], "source": "assistant", "split": "test", "note": "kept"},
    {"id": "q2", "question": "Apple's revenue?", "route": "figures", "split": "dev"},
]


@pytest.fixture()
def conn(monkeypatch):
    try:
        from filing_analyst.sources import risk_connection
        c = risk_connection()
    except Exception as exc:
        pytest.skip(f"no usable Postgres: {exc.__class__.__name__}")
    schema = "fa_test_" + uuid.uuid4().hex[:8]
    monkeypatch.setattr(store, "SCHEMA", schema)
    monkeypatch.setattr(store, "DDL", store.DDL.replace("filing_analyst", schema))
    store.ensure_schema(c)
    c.commit()
    yield c
    c.rollback()
    c.execute(f"DROP SCHEMA {schema} CASCADE")
    c.commit()
    c.close()


def project(tmp_path):
    (tmp_path / "eval").mkdir()
    (tmp_path / "out").mkdir()
    (tmp_path / "eval" / "questions.jsonl").write_text("\n".join(json.dumps(q) for q in QUESTIONS), encoding="utf-8")
    (tmp_path / "eval" / "RESULTS.md").write_text("# results", encoding="utf-8")
    (tmp_path / "out" / "audit.json").write_text(json.dumps([{"x": 1}]), encoding="utf-8")
    (tmp_path / "out" / "audit.py").write_text("not stored", encoding="utf-8")
    return tmp_path


def test_questions_and_results_are_stored_and_a_second_run_changes_nothing(conn, tmp_path):
    root = project(tmp_path)
    first = store.store_all(conn, root)
    assert first["questions"] == 2 and set(first["results"].values()) == {"loaded"}
    assert sorted(first["results"]) == ["eval/RESULTS.md", "out/audit.json"]
    assert conn.execute(f"SELECT split, extra->>'note', labels FROM {store.SCHEMA}.eval_questions WHERE id = 'q1'").fetchone() == ("test", "kept", ["new"])
    again = store.store_all(conn, root)
    assert set(again["results"].values()) == {"unchanged"}
    assert conn.execute(f"SELECT count(*) FROM {store.SCHEMA}.eval_questions").fetchone()[0] == 2
    (root / "out" / "audit.json").write_text(json.dumps([{"x": 2}]), encoding="utf-8")
    assert store.store_all(conn, root)["results"]["out/audit.json"] == "replaced"
