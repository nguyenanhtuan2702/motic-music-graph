from infrastructure.play_one import build_query


def test_build_query_default_orders_by_recording_id():
    sql, params = build_query(None, False)
    assert "p.is_playable" in sql
    assert "ORDER BY r.recording_id" in sql
    assert sql.strip().endswith("LIMIT 1")
    assert params == ()


def test_build_query_specific_recording_is_parameterized():
    sql, params = build_query("mtg:1376256", False)
    assert "r.recording_id = %s" in sql
    assert "mtg:1376256" not in sql
    assert params == ("mtg:1376256",)


def test_build_query_random():
    sql, _ = build_query(None, True)
    assert "ORDER BY random()" in sql
