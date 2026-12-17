// Truy vấn Graph mẫu cho GD4 — chạy trong Neo4j Browser (http://localhost:7474).
// Bản chạy thật nằm trong recommender/graph.py (cùng các truy vấn "bằng chứng" bên dưới).
//
// Đặt tham số một lần trước khi chạy từng truy vấn:
//   :param user_id => 'user_001'
//   :param require_playable => true

// ---------------------------------------------------------------------------
// 1) Cùng nghệ sĩ: ứng viên có cùng nghệ sĩ với một bài user đã LIKE.
// ---------------------------------------------------------------------------
MATCH (u:User {user_id: $user_id})-[lk:LIKED]->(l:Track)
      -[:PERFORMED_BY]->(a:Artist)<-[:PERFORMED_BY]-(c:Track)
WHERE (NOT $require_playable OR c.is_playable = true)
  AND NOT (u)-[:LIKED]->(c)
RETURN c.recording_id AS candidate_id, c.title AS title, a.name AS artist,
       l.title AS liked_track, coalesce(lk.weight, 1.0) AS weight
ORDER BY candidate_id;

// ---------------------------------------------------------------------------
// 2) Cùng thể loại / tâm trạng / nhạc cụ với bài đã LIKE.
//    type(r) cho biết tín hiệu: HAS_GENRE, HAS_MOOD hoặc FEATURES_INSTRUMENT.
// ---------------------------------------------------------------------------
MATCH (u:User {user_id: $user_id})-[lk:LIKED]->(l:Track)
      -[r:HAS_GENRE|HAS_MOOD|FEATURES_INSTRUMENT]->(tag)
      <-[:HAS_GENRE|HAS_MOOD|FEATURES_INSTRUMENT]-(c:Track)
WHERE (NOT $require_playable OR c.is_playable = true)
  AND NOT (u)-[:LIKED]->(c)
RETURN c.recording_id AS candidate_id, c.title AS title, type(r) AS signal,
       tag.name AS tag, l.title AS liked_track, coalesce(lk.weight, 1.0) AS weight
ORDER BY candidate_id, signal, tag;

// ---------------------------------------------------------------------------
// 3) Hợp gu user khai báo (cạnh PREFERS tới Genre/Mood/Instrument).
// ---------------------------------------------------------------------------
MATCH (u:User {user_id: $user_id})-[:PREFERS]->(tag)
      <-[r:HAS_GENRE|HAS_MOOD|FEATURES_INSTRUMENT]-(c:Track)
WHERE (NOT $require_playable OR c.is_playable = true)
  AND NOT (u)-[:LIKED]->(c)
RETURN c.recording_id AS candidate_id, c.title AS title, type(r) AS signal, tag.name AS tag
ORDER BY candidate_id, signal, tag;

// ---------------------------------------------------------------------------
// 4) Điểm Graph thô rút gọn bằng Cypher thuần (chỉ tín hiệu 2; chưa có artist/PREFERS).
//    Trọng số: genre 2.0, mood 1.5, instrument 1.0. Điểm tag = tỷ lệ trọng số LIKE có tag đó.
//    Bản đầy đủ + chuẩn hóa 0-1 + câu lý do: python -m recommender.graph
// ---------------------------------------------------------------------------
MATCH (u:User {user_id: $user_id})-[lk:LIKED]->(:Track)
WITH u, sum(coalesce(lk.weight, 1.0)) AS total_w
MATCH (u)-[lk2:LIKED]->(l:Track)-[r:HAS_GENRE|HAS_MOOD|FEATURES_INSTRUMENT]->(tag)
      <-[:HAS_GENRE|HAS_MOOD|FEATURES_INSTRUMENT]-(c:Track)
WHERE (NOT $require_playable OR c.is_playable = true)
  AND NOT (u)-[:LIKED]->(c)
WITH c, tag, type(r) AS rel, total_w, sum(coalesce(lk2.weight, 1.0)) AS tag_w
WITH c, sum(
       (CASE rel WHEN 'HAS_GENRE' THEN 2.0 WHEN 'HAS_MOOD' THEN 1.5 ELSE 1.0 END)
       * tag_w / total_w
     ) AS raw_score
RETURN c.recording_id AS candidate_id, c.title AS title, round(raw_score, 3) AS raw_score
ORDER BY raw_score DESC, candidate_id
LIMIT 10;

// ---------------------------------------------------------------------------
// 5) Ảnh minh họa cho báo cáo: đường đi User -> bài đã LIKE -> tag -> bài gợi ý.
//    Đổi recording_id thành bài gợi ý muốn minh họa (vd. top-1 của user_001).
// ---------------------------------------------------------------------------
MATCH p = (u:User {user_id: $user_id})-[:LIKED]->(:Track)
          -[:HAS_GENRE|HAS_MOOD|FEATURES_INSTRUMENT|PERFORMED_BY]->()
          <-[:HAS_GENRE|HAS_MOOD|FEATURES_INSTRUMENT|PERFORMED_BY]-(c:Track {recording_id: 'mtg:1065654'})
RETURN p
LIMIT 10;
