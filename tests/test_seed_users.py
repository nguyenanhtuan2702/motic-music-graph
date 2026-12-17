from pathlib import Path
from unittest.mock import Mock

import pytest

from evaluation.seed_users_to_neo4j import (
    CREATE_USER_CONSTRAINT,
    DEFAULT_USERS_PATH,
    MissingGraphEntitiesError,
    PREFLIGHT_GENRES,
    PREFLIGHT_INSTRUMENTS,
    PREFLIGHT_MOODS,
    PREFLIGHT_TRACKS,
    UPSERT_GENRE_PREFERENCES,
    UPSERT_INSTRUMENT_PREFERENCES,
    UPSERT_LIKES,
    UPSERT_MOOD_PREFERENCES,
    UPSERT_USERS,
    graph_rows_from_payload,
    load_graph_rows,
    preflight_graph,
    run_seed,
)

PROJECT_ROOT = Path(__file__).resolve().parents[1]


class FakeTransaction:
    def __init__(self, missing=None):
        self.missing = missing or {}
        self.calls = []

    def run(self, query, **parameters):
        self.calls.append((query, parameters))
        if query in (PREFLIGHT_TRACKS, PREFLIGHT_GENRES, PREFLIGHT_MOODS, PREFLIGHT_INSTRUMENTS):
            key = "recording_ids" if query == PREFLIGHT_TRACKS else {
                PREFLIGHT_GENRES: "genres",
                PREFLIGHT_MOODS: "moods",
                PREFLIGHT_INSTRUMENTS: "instruments",
            }[query]
            return [{"missing": value} for value in self.missing.get(key, [])]
        return Mock(consume=Mock())


class FakeResult:
    def __init__(self, operations, error=None):
        self.operations = operations
        self.error = error

    def consume(self):
        if self.error is not None:
            self.operations.append("constraint_failed")
            raise self.error
        self.operations.append("constraint_completed")


class FakeSession:
    def __init__(self, tx, constraint_error=None):
        self.tx = tx
        self.constraint_error = constraint_error
        self.write_calls = 0
        self.operations = []

    def execute_read(self, callback, rows):
        self.operations.append("preflight")
        return callback(self.tx, rows)

    def run(self, query):
        assert query == CREATE_USER_CONSTRAINT
        self.operations.append("constraint_started")
        return FakeResult(self.operations, self.constraint_error)

    def execute_write(self, callback, rows):
        self.operations.append("write")
        self.write_calls += 1
        return callback(self.tx, rows)


def test_loads_current_users_json_without_changing_its_shape():
    rows = load_graph_rows(PROJECT_ROOT / "data" / "gd4_recordings_1000" / "users.json")

    assert DEFAULT_USERS_PATH == PROJECT_ROOT / "data" / "gd4_recordings_1000" / "users.json"
    assert len(rows["users"]) == 5
    assert len(rows["likes"]) == 23
    assert len({row["recording_id"] for row in rows["likes"]}) == 23
    assert sum(len(rows[field]) for field in ("genres", "moods", "instruments")) == 22
    assert rows["users"][0]["user_id"] == "user_001"
    assert rows["likes"][0] == {
        "user_id": "user_001",
        "event_id": "user_001_like_01",
        "recording_id": "mtg:1235818",
        "action": "LIKE",
        "weight": 1.0,
    }


def test_graph_rows_reject_duplicate_user_ids():
    user = {
        "user_id": "same",
        "display_name": "Name",
        "profile_type": "genre_focused",
        "profile_description": "Description",
        "preferences": {"genres": [], "moods": [], "instruments": []},
        "interactions": [],
    }

    with pytest.raises(ValueError, match="duplicate user_id"):
        graph_rows_from_payload({"users": [user, dict(user)]})


def test_preflight_returns_missing_recordings_and_tags_by_exact_type():
    rows = load_graph_rows(PROJECT_ROOT / "data" / "gd4_recordings_1000" / "users.json")
    tx = FakeTransaction(
        {
            "recording_ids": ["mtg:missing"],
            "genres": ["unknown-genre"],
            "moods": ["unknown-mood"],
            "instruments": ["unknown-instrument"],
        }
    )

    missing = preflight_graph(tx, rows)

    assert missing == {
        "recording_ids": ["mtg:missing"],
        "genres": ["unknown-genre"],
        "moods": ["unknown-mood"],
        "instruments": ["unknown-instrument"],
    }
    preflight_calls = tx.calls[:4]
    assert [query for query, _ in preflight_calls] == [
        PREFLIGHT_TRACKS,
        PREFLIGHT_GENRES,
        PREFLIGHT_MOODS,
        PREFLIGHT_INSTRUMENTS,
    ]
    assert all("$" in query for query, _ in preflight_calls)
    assert all(parameters for _, parameters in preflight_calls)


def test_dry_run_and_failed_preflight_never_write():
    rows = load_graph_rows(PROJECT_ROOT / "data" / "gd4_recordings_1000" / "users.json")
    tx = FakeTransaction()
    session = FakeSession(tx)

    counts = run_seed(session, rows, apply=False)

    assert counts == {"users": 5, "liked": 23, "prefers": 22}
    assert session.operations == ["preflight"]
    assert session.write_calls == 0

    missing_session = FakeSession(
        FakeTransaction(
            {
                "recording_ids": ["mtg:missing"],
                "genres": ["unknown-genre"],
            }
        )
    )
    with pytest.raises(MissingGraphEntitiesError) as error:
        run_seed(missing_session, rows, apply=True)
    assert error.value.missing["recording_ids"] == ["mtg:missing"]
    assert "genres: unknown-genre" in str(error.value)
    assert missing_session.operations == ["preflight"]
    assert missing_session.write_calls == 0


def test_constraint_failure_prevents_write_transaction():
    rows = load_graph_rows(PROJECT_ROOT / "data" / "gd4_recordings_1000" / "users.json")
    session = FakeSession(FakeTransaction(), constraint_error=RuntimeError("constraint failed"))

    with pytest.raises(RuntimeError, match="constraint failed"):
        run_seed(session, rows, apply=True)

    assert session.operations == ["preflight", "constraint_started", "constraint_failed"]
    assert session.write_calls == 0


def test_apply_merges_users_likes_preferences_in_one_write_transaction():
    rows = load_graph_rows(PROJECT_ROOT / "data" / "gd4_recordings_1000" / "users.json")
    tx = FakeTransaction()
    session = FakeSession(tx)

    run_seed(session, rows, apply=True)

    assert session.write_calls == 1
    assert session.operations == [
        "preflight",
        "constraint_started",
        "constraint_completed",
        "write",
    ]
    write_calls = tx.calls[4:]
    assert [query for query, _ in write_calls] == [
        UPSERT_USERS,
        UPSERT_LIKES,
        UPSERT_GENRE_PREFERENCES,
        UPSERT_MOOD_PREFERENCES,
        UPSERT_INSTRUMENT_PREFERENCES,
    ]
    assert all(
        parameters for _, parameters in write_calls
    )
    assert all(
        "$rows" in query
        for query, _ in write_calls
    )
