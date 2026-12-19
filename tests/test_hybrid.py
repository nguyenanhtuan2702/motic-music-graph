import pytest

from recommender.graph import top_k
from recommender.hybrid import rank_recommendations


def test_uniform_hybrid_weights_keep_graph_and_cosine_endpoints():
    graph = {
        "min_graph": {
            "score": 0.0, "raw": 0.25, "has_graph_path": True, "reasons": ["Cùng thể loại"],
        },
        "no_path": {
            "score": 0.0, "raw": 0.0, "has_graph_path": False, "reasons": [],
        },
        "max_graph": {
            "score": 1.0, "raw": 1.0, "has_graph_path": True, "reasons": ["Cùng nghệ sĩ"],
        },
    }
    for track, info in graph.items():
        info.update(title=track, artist_name=track, artist_key=track)
    vectors = {
        "liked": [1, 0],
        "min_graph": [1, 0],
        "no_path": [1, 0],
        "max_graph": [0, 1],
    }
    likes = {"liked": 1.0}
    rankings = rank_recommendations(graph, vectors, likes, set(), alpha=0.6)
    hybrid = dict(rankings["HYBRID"])
    assert hybrid["min_graph"]["score"] == pytest.approx(0.6)
    assert hybrid["min_graph"]["reason"] == "Cùng thể loại"
    assert hybrid["no_path"]["score"] == pytest.approx(0.6)
    assert "âm thanh" in hybrid["no_path"]["reason"]
    assert hybrid["max_graph"]["score"] == pytest.approx(0.4)

    graph_only = rank_recommendations(graph, vectors, likes, set(), alpha=0)["HYBRID"]
    assert [(rid, info["score"]) for rid, info in graph_only] == [
        (rid, info["score"]) for rid, info in top_k(graph)
    ]
    cosine_only = rank_recommendations(graph, vectors, likes, set(), alpha=1)
    assert [(rid, info["score"]) for rid, info in cosine_only["HYBRID"]] == [
        (rid, info["score"]) for rid, info in cosine_only["COSINE"]
    ]
