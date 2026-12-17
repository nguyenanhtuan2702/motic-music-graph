import pytest

from recommender.graph import (
    ARTIST_EVIDENCE_QUERY,
    CANDIDATES_QUERY,
    LIKES_QUERY,
    TAG_VIA_LIKES_QUERY,
    TAG_VIA_PREFERS_QUERY,
    graph_scores,
    top_k,
)


class FakeSession:
    """Trả sẵn dòng kết quả theo từng truy vấn; không cần Neo4j."""

    def __init__(self, candidates, likes=(), artist=(), tags=(), prefers=()):
        self.rows = {
            CANDIDATES_QUERY: candidates,
            LIKES_QUERY: likes,
            ARTIST_EVIDENCE_QUERY: artist,
            TAG_VIA_LIKES_QUERY: tags,
            TAG_VIA_PREFERS_QUERY: prefers,
        }
        self.calls = []

    def run(self, query, **params):
        self.calls.append((query, params))
        return list(self.rows[query])


def cand(recording_id, title="T", artist="A", artist_key="a"):
    return {"candidate_id": recording_id, "title": title, "artist_name": artist, "artist_key": artist_key}


LIKES = [
    {"recording_id": "mtg:1", "title": "Bread", "weight": 1.0},
    {"recording_id": "mtg:2", "title": "Jam", "weight": 1.0},
]


def test_tag_score_is_share_of_liked_weight_times_signal_weight():
    session = FakeSession(
        candidates=[cand("mtg:10"), cand("mtg:11")],
        likes=LIKES,
        tags=[
            # mtg:10 trùng genre rock với cả hai bài LIKE -> affinity 1.0
            {"candidate_id": "mtg:10", "rel": "HAS_GENRE", "value": "rock", "via_id": "mtg:1", "via_title": "Bread", "weight": 1.0},
            {"candidate_id": "mtg:10", "rel": "HAS_GENRE", "value": "rock", "via_id": "mtg:2", "via_title": "Jam", "weight": 1.0},
            # mtg:11 chỉ trùng mood với một bài -> affinity 0.5
            {"candidate_id": "mtg:11", "rel": "HAS_MOOD", "value": "calm", "via_id": "mtg:1", "via_title": "Bread", "weight": 1.0},
        ],
    )
    scores = graph_scores(session, "user_001")
    assert scores["mtg:10"]["raw"] == pytest.approx(2.0 * 1.0)
    assert scores["mtg:11"]["raw"] == pytest.approx(1.5 * 0.5)
    assert scores["mtg:10"]["score"] == pytest.approx(1.0)
    assert scores["mtg:11"]["score"] == pytest.approx(0.75 / 2.0)


def test_artist_signal_and_reason_text():
    session = FakeSession(
        candidates=[cand("mtg:10", artist="Band X"), cand("mtg:11")],
        likes=LIKES,
        artist=[{"candidate_id": "mtg:10", "value": "Band X", "via_id": "mtg:1", "via_title": "Bread", "weight": 1.0}],
    )
    scores = graph_scores(session, "user_001")
    assert scores["mtg:10"]["raw"] == pytest.approx(3.0 * 0.5)
    assert scores["mtg:10"]["reasons"] == ["Cùng nghệ sĩ «Band X» với bài «Bread»"]
    assert scores["mtg:11"]["score"] == 0.0
    assert scores["mtg:11"]["reasons"] == []


def test_prefers_only_gives_points_and_reason_without_liked_track():
    session = FakeSession(
        candidates=[cand("mtg:10")],
        likes=[],
        prefers=[{"candidate_id": "mtg:10", "rel": "HAS_GENRE", "value": "jazz"}],
    )
    scores = graph_scores(session, "user_005")
    assert scores["mtg:10"]["raw"] == pytest.approx(2.0 * 1.0)
    assert scores["mtg:10"]["reasons"] == ["Hợp thể loại «jazz» bạn yêu thích"]
    # không có LIKE thì không gọi truy vấn đi qua bài đã LIKE
    called = [query for query, _ in session.calls]
    assert ARTIST_EVIDENCE_QUERY not in called and TAG_VIA_LIKES_QUERY not in called


def test_liked_and_preferred_tag_adds_up_and_keeps_concrete_reason():
    session = FakeSession(
        candidates=[cand("mtg:10")],
        likes=LIKES,
        tags=[{"candidate_id": "mtg:10", "rel": "HAS_MOOD", "value": "soft", "via_id": "mtg:2", "via_title": "Jam", "weight": 1.0}],
        prefers=[{"candidate_id": "mtg:10", "rel": "HAS_MOOD", "value": "soft"}],
    )
    scores = graph_scores(session, "user_003")
    assert scores["mtg:10"]["raw"] == pytest.approx(1.5 * (0.5 + 1.0))
    assert scores["mtg:10"]["reasons"] == ["Cùng tâm trạng «soft» với bài «Jam»"]


def test_all_zero_scores_do_not_divide_by_zero():
    session = FakeSession(candidates=[cand("mtg:10"), cand("mtg:11")], likes=LIKES)
    scores = graph_scores(session, "user_001")
    assert {info["score"] for info in scores.values()} == {0.0}


def test_custom_weights_change_ranking():
    base = dict(
        candidates=[cand("mtg:10"), cand("mtg:11")],
        likes=LIKES,
        tags=[
            {"candidate_id": "mtg:10", "rel": "HAS_GENRE", "value": "rock", "via_id": "mtg:1", "via_title": "Bread", "weight": 1.0},
            {"candidate_id": "mtg:11", "rel": "HAS_MOOD", "value": "calm", "via_id": "mtg:1", "via_title": "Bread", "weight": 1.0},
        ],
    )
    default = graph_scores(FakeSession(**base), "u")
    assert default["mtg:10"]["score"] > default["mtg:11"]["score"]
    flipped = graph_scores(FakeSession(**base), "u", weights={"genre": 1.0, "mood": 5.0})
    assert flipped["mtg:11"]["score"] > flipped["mtg:10"]["score"]


def test_max_reasons_limits_and_orders_by_contribution():
    session = FakeSession(
        candidates=[cand("mtg:10")],
        likes=LIKES,
        tags=[
            {"candidate_id": "mtg:10", "rel": "FEATURES_INSTRUMENT", "value": "piano", "via_id": "mtg:1", "via_title": "Bread", "weight": 1.0},
            {"candidate_id": "mtg:10", "rel": "HAS_GENRE", "value": "rock", "via_id": "mtg:1", "via_title": "Bread", "weight": 1.0},
            {"candidate_id": "mtg:10", "rel": "HAS_MOOD", "value": "calm", "via_id": "mtg:1", "via_title": "Bread", "weight": 1.0},
        ],
    )
    reasons = graph_scores(session, "u", max_reasons=2)["mtg:10"]["reasons"]
    assert reasons == ["Cùng thể loại «rock» với bài «Bread»", "Cùng tâm trạng «calm» với bài «Bread»"]


def test_require_playable_flag_is_passed_to_queries():
    session = FakeSession(candidates=[cand("mtg:10")], likes=LIKES)
    graph_scores(session, "u", require_playable=False)
    assert all(params.get("require_playable") is False for query, params in session.calls if query != LIKES_QUERY)


def test_top_k_limits_tracks_per_artist():
    scores = {
        "mtg:1": {"score": 1.0, "artist_key": "a"},
        "mtg:2": {"score": 0.9, "artist_key": "a"},
        "mtg:3": {"score": 0.8, "artist_key": "a"},
        "mtg:4": {"score": 0.7, "artist_key": "b"},
    }
    assert [rid for rid, _ in top_k(scores, k=3, max_per_artist=2)] == ["mtg:1", "mtg:2", "mtg:4"]
    assert [rid for rid, _ in top_k(scores, k=3, max_per_artist=None)] == ["mtg:1", "mtg:2", "mtg:3"]
