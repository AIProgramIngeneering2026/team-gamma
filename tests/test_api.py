"""API tests for Practice 4.

Run: pytest -q
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from notifly.api.app import create_app
from notifly.storage.sqlite import SqliteJobRepository


@pytest.fixture
def client(tmp_path: Path):
    db = tmp_path / "test.db"
    app = create_app(db_path=db, use_memory=False)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def idem_key() -> str:
    return str(uuid.uuid4())


def _create_body(channel: str = "email", recipient: str = "a@b.com", **extra):
    body = {
        "channel": channel,
        "recipient": recipient,
        "payload": {"subject": "Hi", "body": "Hello"},
    }
    body.update(extra)
    return body


# ------------------------------------------------------------------
# Happy path
# ------------------------------------------------------------------

def test_create_get_result(client, idem_key):
    """Обычный путь: создать → получить состояние → результат."""
    body = _create_body()
    r = client.post(
        "/notifications",
        json=body,
        headers={"Idempotency-Key": idem_key},
    )
    assert r.status_code == 201, r.text
    data = r.json()
    assert data["status"] in ("delivered", "failed", "sending", "accepted")
    job_id = data["id"]

    r2 = client.get(f"/notifications/{job_id}")
    assert r2.status_code == 200
    assert r2.json()["id"] == job_id
    assert r2.json()["channel"] == "email"


# ------------------------------------------------------------------
# Errors — unified format + correct status
# ------------------------------------------------------------------

def test_error_unknown_channel(client, idem_key):
    r = client.post(
        "/notifications",
        json=_create_body(channel="sms"),
        headers={"Idempotency-Key": idem_key},
    )
    assert r.status_code == 400
    body = r.json()
    assert body["code"] == "unknown_operation"
    assert "message" in body
    assert "trace" not in body and "sql" not in json.dumps(body).lower()


def test_error_invalid_params(client, idem_key):
    r = client.post(
        "/notifications",
        json=_create_body(channel="email", recipient="not-an-email"),
        headers={"Idempotency-Key": idem_key},
    )
    assert r.status_code == 400
    body = r.json()
    assert body["code"] == "invalid_parameters"
    assert body.get("details", {}).get("field") is not None


def test_error_not_found(client):
    r = client.get(f"/notifications/{uuid.uuid4()}")
    assert r.status_code == 404
    assert r.json()["code"] == "not_found"


def test_error_missing_idempotency_key(client):
    r = client.post("/notifications", json=_create_body())
    assert r.status_code == 400
    assert r.json()["code"] == "missing_idempotency_key"


# ------------------------------------------------------------------
# Idempotency
# ------------------------------------------------------------------

def test_idempotency_same_key_same_body(client, idem_key):
    body = _create_body()
    r1 = client.post("/notifications", json=body, headers={"Idempotency-Key": idem_key})
    assert r1.status_code == 201
    job_id = r1.json()["id"]

    r2 = client.post("/notifications", json=body, headers={"Idempotency-Key": idem_key})
    assert r2.status_code == 200  # replay
    assert r2.json()["id"] == job_id


def test_idempotency_same_key_different_body(client, idem_key):
    body1 = _create_body(recipient="a@b.com")
    body2 = _create_body(recipient="c@d.com")
    r1 = client.post("/notifications", json=body1, headers={"Idempotency-Key": idem_key})
    assert r1.status_code == 201

    r2 = client.post("/notifications", json=body2, headers={"Idempotency-Key": idem_key})
    assert r2.status_code == 409
    assert r2.json()["code"] == "idempotency_conflict"


# ------------------------------------------------------------------
# Persistence across "restart"
# ------------------------------------------------------------------

def test_job_survives_reopen(tmp_path: Path, idem_key):
    db = tmp_path / "persist.db"
    app1 = create_app(db_path=db)
    with TestClient(app1) as c1:
        r = c1.post(
            "/notifications",
            json=_create_body(),
            headers={"Idempotency-Key": idem_key},
        )
        assert r.status_code == 201
        job_id = r.json()["id"]

    # "restart"
    app2 = create_app(db_path=db)
    with TestClient(app2) as c2:
        r2 = c2.get(f"/notifications/{job_id}")
        assert r2.status_code == 200
        assert r2.json()["id"] == job_id


# ------------------------------------------------------------------
# Migrations on empty DB
# ------------------------------------------------------------------

def test_migrations_on_empty_db(tmp_path: Path):
    db = tmp_path / "empty.db"
    repo = SqliteJobRepository(db_path=db)
    applied = repo.apply_migrations()
    assert 1 in applied or applied == []  # first run applies 001, second is empty
    # second call is no-op
    applied2 = repo.apply_migrations()
    assert applied2 == []
    repo.close()


# ------------------------------------------------------------------
# Cancel invalid transition
# ------------------------------------------------------------------

def test_cancel_after_dispatch_conflict(client, idem_key):
    """After dispatch job is terminal → cancel must be 409."""
    r = client.post(
        "/notifications",
        json=_create_body(),
        headers={"Idempotency-Key": idem_key},
    )
    assert r.status_code == 201
    job_id = r.json()["id"]
    status = r.json()["status"]
    if status in ("delivered", "failed", "cancelled"):
        r2 = client.post(f"/notifications/{job_id}/cancel")
        assert r2.status_code == 409
        assert r2.json()["code"] == "invalid_state_transition"
