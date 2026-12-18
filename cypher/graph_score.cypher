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
      <-[r2:HAS_GENRE|HAS_MOOD|FEATURES_INSTRUMENT]-(c:Track)
WHERE type(r2) = type(r)
  AND (NOT $require_playable OR c.is_playable = true)
  AND NOT (u)-[:LIKED]->(c)
RETURN c.recording_id AS candidate_id, c.title AS title, type(r) AS signal,
       tag.name AS tag, l.title AS liked_track, coalesce(lk.weight, 1.0) AS weight
ORDER BY candidate_id, signal, tag;

// ---------------------------------------------------------------------------
// 3) Hợp gu user khai báo: cạnh PREFERS tới Genre/Mood/Instrument, hoặc tới Artist
//    (nghệ sĩ yêu thích, báo cáo GĐ3 mục VI.3.3). Dữ liệu GĐ4 hiện chỉ có PREFERS tới tag.
// ---------------------------------------------------------------------------
MATCH (u:User {user_id: $user_id})-[p:PREFERS]->(tag)
      <-[r:HAS_GENRE|HAS_MOOD|FEATURES_INSTRUMENT|PERFORMED_BY]-(c:Track)
WHERE (NOT $require_playable OR c.is_playable = true)
  AND NOT (u)-[:LIKED]->(c)
RETURN c.recording_id AS candidate_id, c.title AS title, type(r) AS signal, tag.name AS tag,
       coalesce(p.weight, 1.0) AS prefer_weight
ORDER BY candidate_id, signal, tag;

// ---------------------------------------------------------------------------
// 4) Điểm Graph ĐẦY ĐỦ bằng Cypher thuần (cùng công thức với recommender/graph.py).
//    Theo báo cáo GĐ3: GraphScore = Σ w(p), w(p) = trọng_số_loại × λ^(số cạnh − 1), λ = 0,5.
//      - Đường qua bài đã LIKE (3 cạnh, λ² = 0,25):
//          User -LIKED-> bài -PERFORMED_BY|HAS_GENRE|HAS_MOOD|FEATURES_INSTRUMENT-> nút chung <- ứng viên
//          w = trọng_số_LIKE × trọng_số_loại × 0,25
//      - Đường PREFERS (2 cạnh, λ¹ = 0,5): User -PREFERS-> tag hoặc nghệ sĩ <- ứng viên
//          w = trọng_số_PREFERS (thiếu thì 1,0) × trọng_số_loại × 0,5
//    "Loại liên kết" là cả cặp cạnh qua nút chung, nên trọng số loại nhân một lần mỗi đường.
//    Trọng số loại: nghệ sĩ 1,0; thể loại 0,6; tâm trạng 0,5; nhạc cụ 0,3.
//    Sau đó Min–Max trên mọi ứng viên của user về [0, 1] (mọi điểm bằng nhau thì tất cả = 0).
//    Đã đối chiếu 18/12: điểm thô khớp graph.py ở cả 5 user (995–996 ứng viên mỗi user).
//    Cần Neo4j 5.23+ (cú pháp CALL (u, c) { ... }); docker-compose dùng 5.26.
// ---------------------------------------------------------------------------
MATCH (u:User {user_id: $user_id})
MATCH (c:Track)
WHERE (NOT $require_playable OR c.is_playable = true)
  AND NOT (u)-[:LIKED]->(c)
CALL (u, c) {
  OPTIONAL MATCH (u)-[lk:LIKED]->(:Track)-[r]->(shared)<-[r2]-(c)
  WHERE type(r2) = type(r)
    AND type(r) IN ['PERFORMED_BY', 'HAS_GENRE', 'HAS_MOOD', 'FEATURES_INSTRUMENT']
  RETURN sum(
           (CASE type(r) WHEN 'PERFORMED_BY' THEN 1.0 WHEN 'HAS_GENRE' THEN 0.6
                         WHEN 'HAS_MOOD' THEN 0.5 WHEN 'FEATURES_INSTRUMENT' THEN 0.3 ELSE 0.0 END)
           * coalesce(lk.weight, 1.0) * 0.25
         ) AS like_score
}
CALL (u, c) {
  OPTIONAL MATCH (u)-[p:PREFERS]->(tag)<-[r]-(c)
  WHERE type(r) IN ['PERFORMED_BY', 'HAS_GENRE', 'HAS_MOOD', 'FEATURES_INSTRUMENT']
  RETURN sum(
           (CASE type(r) WHEN 'PERFORMED_BY' THEN 1.0 WHEN 'HAS_GENRE' THEN 0.6
                         WHEN 'HAS_MOOD' THEN 0.5 WHEN 'FEATURES_INSTRUMENT' THEN 0.3 ELSE 0.0 END)
           * coalesce(p.weight, 1.0) * 0.5
         ) AS prefer_score
}
WITH c, round(like_score + prefer_score, 9) AS raw_score
WITH collect({c: c, raw: raw_score}) AS rows,
     min(raw_score) AS lowest, max(raw_score) AS highest
UNWIND rows AS row
WITH row.c AS c, row.raw AS raw_score,
     CASE WHEN highest = lowest THEN 0.0
          ELSE (row.raw - lowest) / (highest - lowest) END AS graph_score
RETURN c.recording_id AS candidate_id, c.title AS title,
       round(raw_score, 4) AS raw_score, round(graph_score, 4) AS graph_score
ORDER BY graph_score DESC, candidate_id
LIMIT 10;

// ---------------------------------------------------------------------------
// 5) Ảnh minh họa cho báo cáo: MỌI đường đi graph.py dùng để tính điểm và dựng lý do:
//      - đường qua bài đã LIKE: User -> bài đã LIKE -> tag/nghệ sĩ <- bài gợi ý (3 cạnh)
//      - đường PREFERS:         User -> tag/nghệ sĩ khai báo <- bài gợi ý      (2 cạnh)
//    Câu lý do nêu cả hai loại khi cùng đi qua một nút (vd. «alternative» của user_001),
//    nên ảnh phải có cả cạnh PREFERS.
//    Đổi recording_id thành bài gợi ý muốn minh họa (vd. top-1 của user_001).
// ---------------------------------------------------------------------------
MATCH p = (u:User {user_id: $user_id})-[:LIKED]->(:Track)-[r]->()<-[r2]-(c:Track {recording_id: 'mtg:1065654'})
WHERE type(r2) = type(r)
  AND type(r) IN ['HAS_GENRE', 'HAS_MOOD', 'FEATURES_INSTRUMENT', 'PERFORMED_BY']
RETURN p
UNION
MATCH p = (u:User {user_id: $user_id})-[:PREFERS]->()
          <-[:HAS_GENRE|HAS_MOOD|FEATURES_INSTRUMENT|PERFORMED_BY]-(c:Track {recording_id: 'mtg:1065654'})
RETURN p;
