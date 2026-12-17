"""Score music candidates by similarity to a weighted mean of liked tracks."""

from __future__ import annotations

import math
import os
from collections.abc import Iterable, Mapping, Sequence

from infrastructure.common import safe_table_name, vector_to_float_list

FEATURE_DIMENSIONS = 26


def load_feature_vectors(connection, recording_ids: Iterable[str]) -> dict[str, list[float]]:
    """Load feature vectors by recording_id and check the GD4 vector contract."""
    requested = sorted(set(recording_ids))
    if not requested:
        return {}

    table = safe_table_name(os.getenv("POSTGRES_RECORDINGS_TABLE", "public.recordings"))
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT recording_id, feature_vector FROM {table} WHERE recording_id = ANY(%s)",
            (requested,),
        )
        rows = cursor.fetchall()

    vectors = {}
    for recording_id, value in rows:
        try:
            vector = vector_to_float_list(value)
        except ValueError as exc:
            raise ValueError(f"{recording_id}: {exc}") from exc
        if vector is None or len(vector) != FEATURE_DIMENSIONS:
            raise ValueError(f"{recording_id}: cần feature_vector {FEATURE_DIMENSIONS} chiều")
        vectors[recording_id] = vector

    missing = sorted(set(requested) - vectors.keys())
    if missing:
        raise ValueError(f"PostgreSQL thiếu {len(missing)} bài, ví dụ: {', '.join(missing[:5])}")
    return vectors


def unit_vector(vector: Sequence[float]) -> tuple[float, ...]:
    length = math.hypot(*vector)
    if length == 0:
        raise ValueError("Không thể tính Cosine với vector có độ dài bằng 0")
    return tuple(value / length for value in vector)


def cosine_scores(
    vectors: Mapping[str, Sequence[float]],
    likes: Mapping[str, float],
    candidate_ids: Iterable[str],
) -> dict[str, float]:
    """Return raw Cosine scores for the supplied candidate IDs."""
    if not likes or any(not math.isfinite(weight) or weight <= 0 for weight in likes.values()):
        raise ValueError("Cần ít nhất một bài LIKE và mỗi trọng số LIKE phải dương, hữu hạn")

    total_weight = math.fsum(likes.values())
    liked_vectors = [vectors[recording_id] for recording_id in likes]
    user_vector = unit_vector([
        math.fsum(value * weight / total_weight for value, weight in zip(column, likes.values()))
        for column in zip(*liked_vectors, strict=True)
    ])

    scores = {}
    for recording_id in candidate_ids:
        candidate = unit_vector(vectors[recording_id])
        score = math.fsum(a * b for a, b in zip(user_vector, candidate, strict=True))
        scores[recording_id] = min(1.0, max(-1.0, score))
    return scores


def min_max_normalize(scores: Mapping[str, float]) -> dict[str, float]:
    if not scores:
        return {}
    lowest, highest = min(scores.values()), max(scores.values())
    if lowest == highest:
        return dict.fromkeys(scores, 0.0)
    return {
        recording_id: (score - lowest) / (highest - lowest)
        for recording_id, score in scores.items()
    }
