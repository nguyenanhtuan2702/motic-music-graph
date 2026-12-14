"""Shared configuration and database helpers for GD4 infrastructure."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(PROJECT_ROOT / ".env", override=False)


def env_bool(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "y", "on"}


def env_float(name: str, default: float, minimum: float = 0.0) -> float:
    raw = os.getenv(name)
    try:
        value = default if raw is None else float(raw)
    except ValueError as exc:
        raise ValueError(f"Biến {name} phải là số, nhận được {raw!r}") from exc
    if value < minimum:
        raise ValueError(f"Biến {name} phải >= {minimum}")
    return value


def get_postgres_connection():
    """Create a PostgreSQL connection; imported lazily for lightweight unit tests."""
    import psycopg

    return psycopg.connect(
        host=os.getenv("POSTGRES_HOST", "127.0.0.1"),
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        dbname=os.getenv("POSTGRES_DB", "music_graph"),
        user=os.getenv("POSTGRES_USER", "music_user"),
        password=os.getenv("POSTGRES_PASSWORD", ""),
        connect_timeout=10,
    )


def get_neo4j_driver():
    from neo4j import GraphDatabase

    uri = os.getenv("NEO4J_URI", "bolt://127.0.0.1:7687")
    user = os.getenv("NEO4J_USER", "neo4j")
    password = os.getenv("NEO4J_PASSWORD", "")
    if not password:
        raise ValueError("Thiếu NEO4J_PASSWORD trong file .env")
    return GraphDatabase.driver(uri, auth=(user, password))


def safe_table_name(value: str) -> str:
    """Validate and quote a schema-qualified SQL identifier."""
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)?", value):
        raise ValueError(f"Tên bảng không hợp lệ: {value!r}")
    return ".".join(f'"{part}"' for part in value.split("."))


def split_table_name(value: str) -> tuple[str, str]:
    parts = value.split(".")
    if len(parts) == 1:
        return "public", parts[0]
    return parts[0], parts[1]


def normalized_tags(value: Any) -> list[str]:
    """Normalize PostgreSQL arrays, JSON arrays, or simple delimited text."""
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        raw_items = list(value)
    elif isinstance(value, str):
        text = value.strip()
        if not text:
            return []
        if text.startswith("[") and text.endswith("]"):
            try:
                parsed = json.loads(text)
                raw_items = parsed if isinstance(parsed, list) else [text]
            except json.JSONDecodeError:
                raw_items = re.split(r"[,;|]", text.strip("[]"))
        else:
            raw_items = re.split(r"[,;|]", text)
    else:
        raw_items = [value]

    result: list[str] = []
    seen: set[str] = set()
    for item in raw_items:
        if item is None:
            continue
        tag = str(item).strip().strip("'\"")
        key = tag.casefold()
        if tag and key not in seen:
            seen.add(key)
            result.append(tag)
    return result


def vector_to_float_list(value: Any) -> list[float] | None:
    if value is None:
        return None
    if hasattr(value, "tolist"):
        value = value.tolist()
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError as exc:
            raise ValueError("feature_vector phải là array số hoặc JSON array") from exc
    if not isinstance(value, (list, tuple)):
        raise ValueError("feature_vector phải là array số")
    try:
        result = [float(item) for item in value]
    except (TypeError, ValueError) as exc:
        raise ValueError("feature_vector chứa phần tử không phải số") from exc
    if any(not __import__("math").isfinite(item) for item in result):
        raise ValueError("feature_vector không được chứa NaN hoặc Infinity")
    return result


def stable_entity_key(entity_id: Any, entity_name: Any) -> str | None:
    if entity_id is not None and str(entity_id).strip():
        return str(entity_id).strip()
    if entity_name is not None and str(entity_name).strip():
        return "name:" + " ".join(str(entity_name).strip().casefold().split())
    return None
