#!/usr/bin/env python3
"""Check PostgreSQL and Neo4j reachability before running the pipeline."""
from __future__ import annotations

import logging
import os
import sys

from infrastructure.common import get_neo4j_driver, get_postgres_connection, safe_table_name

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO").upper(), format="%(levelname)s | %(message)s")
LOGGER = logging.getLogger("smoke_test")


def main() -> int:
    success = True
    recordings_table = safe_table_name(os.getenv("POSTGRES_RECORDINGS_TABLE", "public.recordings"))
    results_table = safe_table_name(os.getenv("POSTGRES_PLAYABILITY_TABLE", "public.playability_checks"))

    try:
        with get_postgres_connection() as conn:
            recordings = conn.execute(f"SELECT COUNT(*) FROM {recordings_table}").fetchone()[0]
            conn.execute(f"SELECT COUNT(*) FROM {results_table}").fetchone()
        LOGGER.info("PASS PostgreSQL: kết nối được; recordings=%s", recordings)
    except Exception as exc:
        success = False
        LOGGER.error("FAIL PostgreSQL: %s", exc)

    try:
        with get_neo4j_driver() as driver:
            driver.verify_connectivity()
            record = driver.execute_query(
                "RETURN 1 AS ok",
                database_=os.getenv("NEO4J_DATABASE", "neo4j"),
            ).records[0]
            if record["ok"] != 1:
                raise RuntimeError("Neo4j trả kết quả kiểm tra không hợp lệ")
        LOGGER.info("PASS Neo4j: kết nối Bolt thành công")
    except Exception as exc:
        success = False
        LOGGER.error("FAIL Neo4j: %s", exc)

    if success:
        LOGGER.info("SMOKE TEST PASS: cả PostgreSQL và Neo4j đều truy cập được")
        return 0
    LOGGER.error("SMOKE TEST FAIL: xử lý lỗi trên trước khi chạy pipeline")
    return 1


if __name__ == "__main__":
    sys.exit(main())
