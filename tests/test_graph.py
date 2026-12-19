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


def test_tag_score_is_sum_of_path_weights_with_decay():
    # Mỗi đường User -LIKED-> bài -> tag <- ứng viên có 3 cạnh: w = trọng_số_loại × λ² (λ = 0,5)
    session = FakeSession(
        candidates=[cand("mtg:10"), cand("mtg:11"), cand("mtg:12")],
        likes=LIKES,
        tags=[
            # mtg:10 trùng genre rock với cả hai bài LIKE -> 2 đường đi
            {"candidate_id": "mtg:10", "rel": "HAS_GENRE", "value": "rock", "via_id": "mtg:1", "via_title": "Bread", "weight": 1.0},
            {"candidate_id": "mtg:10", "rel": "HAS_GENRE", "value": "rock", "via_id": "mtg:2", "via_title": "Jam", "weight": 1.0},
            # mtg:11 chỉ trùng mood với một bài -> 1 đường đi
            {"candidate_id": "mtg:11", "rel": "HAS_MOOD", "value": "calm", "via_id": "mtg:1", "via_title": "Bread", "weight": 1.0},
        ],
    )
    scores = graph_scores(session, "user_001")
    assert scores["mtg:10"]["raw"] == pytest.approx(0.6 * 2 * 0.25)
    assert scores["mtg:11"]["raw"] == pytest.approx(0.5 * 1 * 0.25)
    assert scores["mtg:12"]["raw"] == 0.0
    # Min–Max: mtg:12 (điểm 0) là thấp nhất, mtg:10 cao nhất
    assert scores["mtg:10"]["score"] == pytest.approx(1.0)
    assert scores["mtg:11"]["score"] == pytest.approx(0.125 / 0.3)
    assert scores["mtg:12"]["score"] == 0.0


def test_artist_signal_and_reason_text():
    session = FakeSession(
        candidates=[cand("mtg:10", artist="Band X"), cand("mtg:11")],
        likes=LIKES,
        artist=[{"candidate_id": "mtg:10", "value": "Band X", "via_id": "mtg:1", "via_title": "Bread", "weight": 1.0}],
    )
    scores = graph_scores(session, "user_001")
    assert scores["mtg:10"]["raw"] == pytest.approx(1.0 * 1 * 0.25)
    assert scores["mtg:10"]["reasons"] == ["Cùng nghệ sĩ «Band X» với bài «Bread»"]
    assert scores["mtg:10"]["has_graph_path"] is True
    assert scores["mtg:11"]["score"] == 0.0
    assert scores["mtg:11"]["reasons"] == []
    assert scores["mtg:11"]["has_graph_path"] is False


def test_prefers_only_gives_points_and_reason_without_liked_track():
    session = FakeSession(
        candidates=[cand("mtg:10")],
        likes=[],
        prefers=[{"candidate_id": "mtg:10", "rel": "HAS_GENRE", "value": "jazz"}],
    )
    scores = graph_scores(session, "user_005")
    # đường PREFERS có 2 cạnh: w = 0,6 × 1,0 × λ¹
    assert scores["mtg:10"]["raw"] == pytest.approx(0.6 * 1.0 * 0.5)
    assert scores["mtg:10"]["reasons"] == ["Hợp thể loại «jazz» bạn yêu thích"]
    # không có LIKE thì không gọi truy vấn đi qua bài đã LIKE
    called = [query for query, _ in session.calls]
    assert ARTIST_EVIDENCE_QUERY not in called and TAG_VIA_LIKES_QUERY not in called


def test_liked_and_preferred_tag_adds_up_and_reason_names_both_paths():
    # Đường PREFERS (0,5 × 0,5 = 0,25) nặng hơn đường qua bài LIKE (0,5 × 0,25 = 0,125), nên vế
    # PREFERS đứng trước; câu vẫn nêu bài LIKE để cụ thể.
    session = FakeSession(
        candidates=[cand("mtg:10")],
        likes=LIKES,
        tags=[{"candidate_id": "mtg:10", "rel": "HAS_MOOD", "value": "soft", "via_id": "mtg:2", "via_title": "Jam", "weight": 1.0}],
        prefers=[{"candidate_id": "mtg:10", "rel": "HAS_MOOD", "value": "soft"}],
    )
    scores = graph_scores(session, "user_003")
    assert scores["mtg:10"]["raw"] == pytest.approx(0.5 * (1 * 0.25 + 1.0 * 0.5))
    assert scores["mtg:10"]["reasons"] == ["Hợp tâm trạng «soft» bạn yêu thích, cùng tâm trạng với bài «Jam»"]


def test_reason_puts_liked_path_first_when_it_is_heavier():
    # LIKE nặng 3,0: đường LIKE = 0,6 × 3 × 0,25 = 0,45 > đường PREFERS = 0,6 × 0,5 = 0,30.
    session = FakeSession(
        candidates=[cand("mtg:10")],
        likes=LIKES,
        tags=[tag_row("mtg:10", "mtg:1", "Zulu", value="rock", weight=3.0)],
        prefers=[{"candidate_id": "mtg:10", "rel": "HAS_GENRE", "value": "rock"}],
    )
    reasons = graph_scores(session, "u")["mtg:10"]["reasons"]
    assert reasons == ["Cùng thể loại «rock» với bài «Zulu», cũng là thể loại bạn yêu thích"]


def test_reason_for_preferred_and_liked_instrument_and_artist():
    session = FakeSession(
        candidates=[cand("mtg:10", artist="Band X")],
        likes=LIKES,
        artist=[{"candidate_id": "mtg:10", "value": "Band X", "via_id": "mtg:1", "via_title": "Bread", "weight": 1.0}],
        tags=[tag_row("mtg:10", "mtg:1", "Bread", rel="FEATURES_INSTRUMENT", value="piano")],
        prefers=[
            {"candidate_id": "mtg:10", "rel": "PERFORMED_BY", "value": "Band X"},
            {"candidate_id": "mtg:10", "rel": "FEATURES_INSTRUMENT", "value": "piano"},
        ],
    )
    reasons = graph_scores(session, "u")["mtg:10"]["reasons"]
    assert reasons == [
        "Của nghệ sĩ «Band X» bạn yêu thích, cùng nghệ sĩ với bài «Bread»",
        "Hợp nhạc cụ «piano» bạn yêu thích, cũng có trong bài «Bread»",
    ]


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


def test_min_max_normalization_when_every_candidate_has_a_positive_score():
    session = FakeSession(
        candidates=[cand("mtg:10"), cand("mtg:11")],
        likes=LIKES,
        tags=[
            {"candidate_id": "mtg:10", "rel": "HAS_GENRE", "value": "rock", "via_id": "mtg:1", "via_title": "Bread", "weight": 1.0},
            {"candidate_id": "mtg:11", "rel": "HAS_MOOD", "value": "calm", "via_id": "mtg:1", "via_title": "Bread", "weight": 1.0},
        ],
    )
    scores = graph_scores(session, "u")
    # chia cho max sẽ cho mtg:11 ≈ 0,83; Min–Max (đúng báo cáo GĐ3) cho 0
    assert scores["mtg:10"]["score"] == pytest.approx(1.0)
    assert scores["mtg:11"]["score"] == pytest.approx(0.0)


def test_decay_parameter_changes_prefers_relative_to_liked_paths():
    base = dict(
        candidates=[cand("mtg:10"), cand("mtg:11")],
        likes=LIKES,
        tags=[{"candidate_id": "mtg:10", "rel": "HAS_GENRE", "value": "rock", "via_id": "mtg:1", "via_title": "Bread", "weight": 1.0}],
        prefers=[{"candidate_id": "mtg:11", "rel": "HAS_GENRE", "value": "jazz"}],
    )
    default = graph_scores(FakeSession(**base), "u")
    # λ = 0,5: đường PREFERS (2 cạnh) nặng gấp đôi một đường LIKE (3 cạnh)
    assert default["mtg:11"]["raw"] == pytest.approx(2 * default["mtg:10"]["raw"])
    no_decay = graph_scores(FakeSession(**base), "u", decay=1.0)
    assert no_decay["mtg:11"]["raw"] == pytest.approx(no_decay["mtg:10"]["raw"])


def tag_row(candidate_id, via_id, via_title, rel="HAS_GENRE", value="indie", weight=1.0):
    return {"candidate_id": candidate_id, "rel": rel, "value": value,
            "via_id": via_id, "via_title": via_title, "weight": weight}


def test_reason_names_both_liked_tracks_when_two_paths_share_a_tag():
    session = FakeSession(
        candidates=[cand("mtg:10")],
        likes=LIKES,
        tags=[tag_row("mtg:10", "mtg:2", "Jam"), tag_row("mtg:10", "mtg:1", "Bread")],
    )
    reasons = graph_scores(session, "u")["mtg:10"]["reasons"]
    assert reasons == ["Cùng thể loại «indie» với bài «Bread» và «Jam»"]


def test_reason_counts_liked_tracks_and_sorts_titles_ignoring_case():
    # Trước đây chọn tên lớn nhất theo mã ký tự nên «bread and jam» (chữ thường) luôn được nêu.
    session = FakeSession(
        candidates=[cand("mtg:10")],
        likes=LIKES,
        tags=[
            tag_row("mtg:10", "mtg:1", "bread and jam"),
            tag_row("mtg:10", "mtg:2", "Good Morning"),
            tag_row("mtg:10", "mtg:3", "Let Me Down"),
        ],
    )
    reasons = graph_scores(session, "u")["mtg:10"]["reasons"]
    assert reasons == ["Cùng thể loại «indie» với 3 bài bạn thích (ví dụ «bread and jam», «Good Morning»)"]


def test_reason_lists_heavier_liked_track_first():
    session = FakeSession(
        candidates=[cand("mtg:10")],
        likes=LIKES,
        tags=[tag_row("mtg:10", "mtg:1", "Alpha", weight=1.0), tag_row("mtg:10", "mtg:2", "Zulu", weight=2.0)],
    )
    reasons = graph_scores(session, "u")["mtg:10"]["reasons"]
    assert reasons == ["Cùng thể loại «indie» với bài «Zulu» và «Alpha»"]


def test_tracks_with_same_paths_get_exactly_equal_scores():
    # Cùng 3 đường đi (0,15 + 0,15 + 0,125) nhưng cộng theo thứ tự khác nhau:
    # (0,15 + 0,15) + 0,125 = 0.425, còn (0,125 + 0,15) + 0,15 = 0.42500000000000004.
    rock = dict(rel="HAS_GENRE", value="rock")
    indie = dict(rel="HAS_GENRE", value="indie")
    calm = dict(rel="HAS_MOOD", value="calm")
    session = FakeSession(
        candidates=[cand("mtg:10"), cand("mtg:11"), cand("mtg:12")],
        likes=LIKES,
        tags=[
            tag_row("mtg:10", "mtg:1", "Bread", **rock),
            tag_row("mtg:10", "mtg:1", "Bread", **indie),
            tag_row("mtg:10", "mtg:1", "Bread", **calm),
            tag_row("mtg:11", "mtg:1", "Bread", **calm),
            tag_row("mtg:11", "mtg:1", "Bread", **rock),
            tag_row("mtg:11", "mtg:1", "Bread", **indie),
        ],
    )
    scores = graph_scores(session, "u")
    assert scores["mtg:10"]["raw"] == scores["mtg:11"]["raw"]
    assert scores["mtg:10"]["score"] == scores["mtg:11"]["score"] == 1.0


def test_instrument_reason_uses_report_template():
    session = FakeSession(
        candidates=[cand("mtg:10")],
        likes=LIKES,
        tags=[tag_row("mtg:10", "mtg:1", "Bread", rel="FEATURES_INSTRUMENT", value="piano")],
    )
    assert graph_scores(session, "u")["mtg:10"]["reasons"] == ["Cũng có tiếng «piano» như bài «Bread»"]


def test_preferred_artist_gives_artist_weight_and_reason():
    # Báo cáo GĐ3 VI.3.3: "Nghệ sĩ yêu thích (PREFERS) 1,0" -> "Của nghệ sĩ Y bạn yêu thích"
    session = FakeSession(
        candidates=[cand("mtg:10", artist="Band X"), cand("mtg:11")],
        likes=[],
        prefers=[{"candidate_id": "mtg:10", "rel": "PERFORMED_BY", "value": "Band X", "weight": 1.0}],
    )
    scores = graph_scores(session, "u")
    assert scores["mtg:10"]["raw"] == pytest.approx(1.0 * 1.0 * 0.5)
    assert scores["mtg:10"]["reasons"] == ["Của nghệ sĩ «Band X» bạn yêu thích"]


def test_prefers_edge_weight_scales_the_path():
    session = FakeSession(
        candidates=[cand("mtg:10"), cand("mtg:11")],
        likes=[],
        prefers=[
            {"candidate_id": "mtg:10", "rel": "HAS_GENRE", "value": "jazz", "weight": 0.5},
            {"candidate_id": "mtg:11", "rel": "HAS_GENRE", "value": "funk"},  # thiếu weight -> 1,0
        ],
    )
    scores = graph_scores(session, "u")
    assert scores["mtg:10"]["raw"] == pytest.approx(0.6 * 0.5 * 0.5)
    assert scores["mtg:11"]["raw"] == pytest.approx(0.6 * 1.0 * 0.5)


def test_prefers_query_reads_artist_and_edge_weight():
    assert "PERFORMED_BY" in TAG_VIA_PREFERS_QUERY
    assert "coalesce(p.weight, 1.0) AS weight" in TAG_VIA_PREFERS_QUERY


def test_tag_query_requires_both_edges_to_have_the_same_type():
    assert "type(r2) = type(r)" in TAG_VIA_LIKES_QUERY


def test_reason_picks_heaviest_single_path_not_heaviest_tag_total():
    # VI.3.6: chọn ĐƯỜNG ĐI đóng góp lớn nhất. Thể loại «indie» có 3 đường (tổng 3 × 0,15 = 0,45)
    # nhưng mỗi đường chỉ 0,15; một đường cùng nghệ sĩ nặng 0,25 nên phải đứng trước.
    session = FakeSession(
        candidates=[cand("mtg:10", artist="Band X")],
        likes=LIKES,
        artist=[{"candidate_id": "mtg:10", "value": "Band X", "via_id": "mtg:1", "via_title": "Bread", "weight": 1.0}],
        tags=[tag_row("mtg:10", "mtg:1", "Bread"), tag_row("mtg:10", "mtg:2", "Jam"), tag_row("mtg:10", "mtg:3", "Toast")],
    )
    info = graph_scores(session, "u")["mtg:10"]
    assert info["raw"] == pytest.approx(0.25 + 0.45)  # điểm vẫn cộng mọi đường đi
    assert info["reasons"][0] == "Cùng nghệ sĩ «Band X» với bài «Bread»"


def test_reason_tie_prefers_heavier_link_type():
    # Đường LIKE cùng nghệ sĩ (1,0 × 0,25) hòa đường PREFERS tâm trạng (0,5 × 0,5): nghệ sĩ trước.
    session = FakeSession(
        candidates=[cand("mtg:10", artist="Band X")],
        likes=LIKES,
        artist=[{"candidate_id": "mtg:10", "value": "Band X", "via_id": "mtg:1", "via_title": "Bread", "weight": 1.0}],
        tags=[tag_row("mtg:10", "mtg:1", "Bread", rel="HAS_MOOD", value="energetic"),
              tag_row("mtg:10", "mtg:2", "Jam", rel="HAS_MOOD", value="energetic")],
        prefers=[{"candidate_id": "mtg:10", "rel": "HAS_MOOD", "value": "energetic"}],
    )
    reasons = graph_scores(session, "u")["mtg:10"]["reasons"]
    assert reasons == ["Cùng nghệ sĩ «Band X» với bài «Bread»",
                       "Hợp tâm trạng «energetic» bạn yêu thích, cùng tâm trạng với bài «Bread» và «Jam»"]


def test_reason_preferred_genre_path_beats_liked_artist_path():
    # Đường PREFERS 2 cạnh tới thể loại (0,6 × 0,5 = 0,3) nặng hơn đường cùng nghệ sĩ 3 cạnh (0,25).
    session = FakeSession(
        candidates=[cand("mtg:10", artist="Band X")],
        likes=LIKES,
        artist=[{"candidate_id": "mtg:10", "value": "Band X", "via_id": "mtg:1", "via_title": "Bread", "weight": 1.0}],
        prefers=[{"candidate_id": "mtg:10", "rel": "HAS_GENRE", "value": "jazz"}],
    )
    reasons = graph_scores(session, "u")["mtg:10"]["reasons"]
    assert reasons == ["Hợp thể loại «jazz» bạn yêu thích", "Cùng nghệ sĩ «Band X» với bài «Bread»"]


def test_top_k_limits_tracks_per_artist():
    scores = {
        "mtg:1": {"score": 1.0, "artist_key": "a"},
        "mtg:2": {"score": 0.9, "artist_key": "a"},
        "mtg:3": {"score": 0.8, "artist_key": "a"},
        "mtg:4": {"score": 0.7, "artist_key": "b"},
    }
    assert [rid for rid, _ in top_k(scores, k=3, max_per_artist=2)] == ["mtg:1", "mtg:2", "mtg:4"]
    assert [rid for rid, _ in top_k(scores, k=3, max_per_artist=None)] == ["mtg:1", "mtg:2", "mtg:3"]
