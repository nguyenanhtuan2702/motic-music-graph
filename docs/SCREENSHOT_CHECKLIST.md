# Evidence checklist — Tuấn

- [ ] `docker compose ps` shows PostgreSQL and Neo4j healthy.
- [ ] `python -m infrastructure.smoke_test` succeeds.
- [ ] `python -m infrastructure.validate_recordings` output is saved.
- [ ] A small sample dry-run succeeds.
- [ ] 50-row sync succeeds and graph appears in Neo4j Browser.
- [ ] Full sync count is recorded.
- [ ] Jamendo 50-track sample CSV exists.
- [ ] Remaining unchecked tracks are checked (if the group has time/credentials).
- [ ] Playability summary JSON exists.
- [ ] Real Neo4j Browser graph screenshot is saved by the group.
- [ ] CSV, screenshots and logs are copied to the group report evidence folder; secrets are removed.
