// Node counts by label.
MATCH (n)
UNWIND labels(n) AS label
RETURN label, count(*) AS node_count
ORDER BY label;

// Relationship counts by type.
MATCH ()-[r]->()
RETURN type(r) AS relationship_type, count(*) AS relationship_count
ORDER BY relationship_type;

// Playability summary (only available after check_playable.py has run).
MATCH (t:Track)
RETURN
    count(t) AS total_tracks,
    count(CASE WHEN t.is_playable = true THEN 1 END) AS playable_tracks,
    count(CASE WHEN t.is_playable = false THEN 1 END) AS not_playable_or_not_checked;
