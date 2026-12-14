// Show a small, readable subgraph after the first successful synchronization.
MATCH (t:Track)
WITH t
ORDER BY t.recording_id
LIMIT 25
OPTIONAL MATCH (t)-[r]->(n)
RETURN t, r, n;
