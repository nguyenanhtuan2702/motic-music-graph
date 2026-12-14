from pathlib import Path

import yaml


def test_docker_compose_is_valid_yaml():
    project_root = Path(__file__).resolve().parents[1]
    with (project_root / "docker-compose.yml").open(encoding="utf-8") as handle:
        compose = yaml.safe_load(handle)
    assert set(compose["services"]) == {"postgres", "neo4j"}
    assert "postgres_data" in compose["volumes"]
    assert "neo4j_data" in compose["volumes"]
