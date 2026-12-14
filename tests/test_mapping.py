import math

import pytest

from infrastructure.common import (
    normalized_tags,
    safe_table_name,
    stable_entity_key,
    vector_to_float_list,
)
from infrastructure.sync_to_neo4j import MANAGED_RELATIONSHIPS, to_graph_row


def test_normalized_tags_from_list_deduplicates_case_insensitively():
    assert normalized_tags(["rock", "Jazz", "rock", None, " jazz "]) == ["rock", "Jazz"]


def test_normalized_tags_from_delimited_text():
    assert normalized_tags("rock|pop;ambient") == ["rock", "pop", "ambient"]


def test_normalized_tags_from_json_array():
    assert normalized_tags('["rock", "ambient"]') == ["rock", "ambient"]


def test_vector_to_float_list_accepts_numeric_array():
    assert vector_to_float_list([1, 2.5, 3]) == [1.0, 2.5, 3.0]


def test_vector_rejects_non_finite_numbers():
    with pytest.raises(ValueError, match="NaN hoặc Infinity"):
        vector_to_float_list([1, math.nan])


def test_stable_entity_key_prefers_source_id():
    assert stable_entity_key(17, "Artist") == "17"
    assert stable_entity_key(None, "Some Artist") == "name:some artist"


def test_safe_table_name_quotes_valid_schema_and_table():
    assert safe_table_name("public.recordings") == '"public"."recordings"'


def test_safe_table_name_rejects_sql_injection():
    with pytest.raises(ValueError):
        safe_table_name("recordings; DROP TABLE users")


def test_to_graph_row_maps_expected_postgres_contract():
    row = to_graph_row({
        "recording_id": "mtg:1376256",
        "jamendo_id": 1376256,
        "title": "Test Track",
        "artist_id": 490499,
        "artist_name": "Test Artist",
        "album_id": 161779,
        "album_name": "Test Album",
        "genres": ["rock", "pop"],
        "moods": ["happy"],
        "instruments": ["guitar"],
        "feature_vector": [0.1, 0.2],
        "source_path": "56/1376256.mp3",
    })
    assert row["recording_id"] == "mtg:1376256"
    assert row["jamendo_id"] == 1376256
    assert row["artist_key"] == "490499"
    assert row["album_key"] == "161779"
    assert row["genres"] == ["rock", "pop"]
    assert row["feature_vector"] == [0.1, 0.2]


def test_to_graph_row_rejects_missing_title():
    with pytest.raises(ValueError, match="thiếu title"):
        to_graph_row({"recording_id": "r1", "title": " "})


def test_to_graph_row_rejects_non_positive_jamendo_id():
    with pytest.raises(ValueError, match="số nguyên dương"):
        to_graph_row({"recording_id": "r1", "title": "Track", "jamendo_id": 0})


def test_sync_only_replaces_relationships_owned_by_this_module():
    assert set(MANAGED_RELATIONSHIPS) == {
        "PERFORMED_BY", "IN_ALBUM", "HAS_GENRE", "HAS_MOOD", "FEATURES_INSTRUMENT"
    }
