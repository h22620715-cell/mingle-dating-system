-- Mingle: 可直接使用 DB Browser 的 Execute SQL 執行。示範會員 ID=1。
-- 01 會員基本資料（不顯示密碼與性傾向）
SELECT u.id,p.nickname,p.gender,p.city,p.intent FROM users u JOIN profiles p ON p.user_id=u.id;
-- 02 多對多：每名會員的興趣
SELECT p.nickname,t.category,t.label FROM profiles p JOIN profile_tags pt ON p.user_id=pt.user_id JOIN tags t ON pt.tag_id=t.id ORDER BY p.nickname,t.category;
-- 03 我希望對方具備的興趣
SELECT t.category,t.label FROM preference_tags pt JOIN tags t ON t.id=pt.tag_id WHERE pt.user_id=1;
-- 04 共同興趣
SELECT p.nickname,t.label FROM profile_tags a JOIN profile_tags b ON a.tag_id=b.tag_id AND a.user_id<>b.user_id JOIN profiles p ON p.user_id=b.user_id JOIN tags t ON t.id=a.tag_id WHERE a.user_id=1 ORDER BY p.nickname;
-- 05 興趣共通數排序（VIEW）
SELECT p.nickname,v.shared_count FROM v_shared_interests v JOIN profiles p ON p.user_id=CASE WHEN v.user_a=1 THEN v.user_b ELSE v.user_a END WHERE 1 IN (v.user_a,v.user_b) ORDER BY v.shared_count DESC;
-- 06 熱門興趣（LEFT JOIN、GROUP BY）
SELECT * FROM v_tag_popularity ORDER BY member_count DESC;
-- 07 至少三位會員喜歡的興趣（HAVING）
SELECT t.label,COUNT(*) AS n FROM tags t JOIN profile_tags pt ON t.id=pt.tag_id GROUP BY t.id HAVING COUNT(*)>=3 ORDER BY n DESC;
-- 08 各城市會員數
SELECT city,COUNT(*) AS members FROM profiles GROUP BY city;
-- 09 會員偏好性別（可多選）
SELECT p.nickname,g.gender FROM preferred_genders g JOIN profiles p ON p.user_id=g.user_id ORDER BY p.nickname;
-- 10 雙向年齡、性別、地點、目的條件（先排除封鎖、已決策、既有配對）
WITH aged AS (SELECT p.*, CAST(strftime('%Y','now') AS INTEGER)-CAST(strftime('%Y',birth_date) AS INTEGER)-(strftime('%m-%d','now')<strftime('%m-%d',birth_date)) AS age FROM profiles p)
SELECT b.nickname,b.age,b.gender,b.city FROM aged a JOIN aged b ON a.user_id<>b.user_id JOIN preferences pa ON pa.user_id=a.user_id JOIN preferences pb ON pb.user_id=b.user_id
WHERE a.user_id=1 AND a.age BETWEEN 18 AND 100 AND b.age BETWEEN 18 AND 100
AND (pa.age_strict=0 OR b.age BETWEEN pa.min_age AND pa.max_age) AND (pb.age_strict=0 OR a.age BETWEEN pb.min_age AND pb.max_age)
AND EXISTS(SELECT 1 FROM preferred_genders WHERE user_id=a.user_id AND gender=b.gender)
AND EXISTS(SELECT 1 FROM preferred_genders WHERE user_id=b.user_id AND gender=a.gender)
AND (pa.city_strict=0 OR pa.city='' OR pa.city=b.city) AND (pb.city_strict=0 OR pb.city='' OR pb.city=a.city)
AND (pa.intent_strict=0 OR pa.intent='' OR pa.intent=b.intent) AND (pb.intent_strict=0 OR pb.intent='' OR pb.intent=a.intent)
AND NOT EXISTS(SELECT 1 FROM blocks WHERE (blocker_id=a.user_id AND blocked_id=b.user_id) OR (blocker_id=b.user_id AND blocked_id=a.user_id))
AND NOT EXISTS(SELECT 1 FROM decisions WHERE actor_id=a.user_id AND target_id=b.user_id)
AND NOT EXISTS(SELECT 1 FROM matches WHERE (user_a=a.user_id AND user_b=b.user_id) OR (user_b=a.user_id AND user_a=b.user_id));
-- 11 互相喜歡（self JOIN）
SELECT a.actor_id,a.target_id FROM decisions a JOIN decisions b ON a.actor_id=b.target_id AND a.target_id=b.actor_id WHERE a.action='like' AND b.action='like' AND a.actor_id<a.target_id;
-- 12 已成立配對
SELECT m.id,a.nickname AS member_a,b.nickname AS member_b,m.status FROM matches m JOIN profiles a ON a.user_id=m.user_a JOIN profiles b ON b.user_id=m.user_b;
-- 13 聊天紀錄（僅展示帳號 1 的有效配對；正式網站另外做權限檢查）
SELECT msg.id,p.nickname,msg.kind,msg.body,msg.created_at FROM messages msg JOIN matches m ON m.id=msg.match_id JOIN profiles p ON p.user_id=msg.sender_id WHERE 1 IN(m.user_a,m.user_b) AND m.status='active' ORDER BY msg.id;
-- 14 每個配對的訊息數（含零筆）
SELECT m.id,COUNT(msg.id) AS message_count FROM matches m LEFT JOIN messages msg ON m.id=msg.match_id GROUP BY m.id;
-- 15 尚未作出選擇的會員（NOT EXISTS）
SELECT nickname FROM profiles p WHERE p.user_id<>1 AND NOT EXISTS(SELECT 1 FROM decisions d WHERE d.actor_id=1 AND d.target_id=p.user_id);
-- 16 檢舉案件狀態
SELECT status,COUNT(*) AS n FROM reports GROUP BY status;
-- 17 CRUD + Transaction 演示（ROLLBACK 不留下修改）
BEGIN;
INSERT INTO decisions(actor_id,target_id,action) VALUES(1,3,'pass') ON CONFLICT(actor_id,target_id) DO NOTHING;
UPDATE decisions SET action='pass' WHERE actor_id=1 AND target_id=3;
SELECT * FROM decisions WHERE actor_id=1 AND target_id=3;
DELETE FROM decisions WHERE actor_id=1 AND target_id=3;
ROLLBACK;
-- 18 檢查資料庫
PRAGMA foreign_key_check;
PRAGMA integrity_check;

-- 19 單向喜歡尚未回應（候選清單；網站另用 eligible 驗證雙向必要條件）
SELECT p.nickname,d.created_at FROM decisions d JOIN profiles p ON p.user_id=d.actor_id WHERE d.target_id=1 AND d.action='like' AND NOT EXISTS(SELECT 1 FROM decisions mine WHERE mine.actor_id=1 AND mine.target_id=d.actor_id) AND NOT EXISTS(SELECT 1 FROM matches m WHERE m.user_a=min(1,d.actor_id) AND m.user_b=max(1,d.actor_id)) AND NOT EXISTS(SELECT 1 FROM blocks b WHERE (b.blocker_id=1 AND b.blocked_id=d.actor_id) OR (b.blocked_id=1 AND b.blocker_id=d.actor_id));
-- 20 偏好彈性設定
SELECT p.nickname,pr.min_age,pr.max_age,pr.city,pr.intent,pr.age_strict,pr.city_strict,pr.intent_strict FROM profiles p JOIN preferences pr ON p.user_id=pr.user_id;

-- 21 遞補候選人：LEFT JOIN 保留共同興趣為零的合格會員（依共同興趣數排序示例）
WITH aged AS (SELECT p.*, CAST(strftime('%Y','now') AS INTEGER)-CAST(strftime('%Y',birth_date) AS INTEGER)-(strftime('%m-%d','now')<strftime('%m-%d',birth_date)) AS age FROM profiles p),
eligible_pool AS (
SELECT b.user_id,b.nickname,b.age,b.gender,b.city FROM aged a JOIN aged b ON a.user_id<>b.user_id JOIN preferences pa ON pa.user_id=a.user_id JOIN preferences pb ON pb.user_id=b.user_id
WHERE a.user_id=1 AND a.age BETWEEN 18 AND 100 AND b.age BETWEEN 18 AND 100
AND (pa.age_strict=0 OR b.age BETWEEN pa.min_age AND pa.max_age) AND (pb.age_strict=0 OR a.age BETWEEN pb.min_age AND pb.max_age)
AND EXISTS(SELECT 1 FROM preferred_genders WHERE user_id=a.user_id AND gender=b.gender)
AND EXISTS(SELECT 1 FROM preferred_genders WHERE user_id=b.user_id AND gender=a.gender)
AND (pa.city_strict=0 OR pa.city='' OR pa.city=b.city) AND (pb.city_strict=0 OR pb.city='' OR pb.city=a.city)
AND (pa.intent_strict=0 OR pa.intent='' OR pa.intent=b.intent) AND (pb.intent_strict=0 OR pb.intent='' OR pb.intent=a.intent)
AND NOT EXISTS(SELECT 1 FROM blocks WHERE (blocker_id=a.user_id AND blocked_id=b.user_id) OR (blocker_id=b.user_id AND blocked_id=a.user_id))
AND NOT EXISTS(SELECT 1 FROM decisions WHERE actor_id=a.user_id AND target_id=b.user_id)
AND NOT EXISTS(SELECT 1 FROM matches WHERE (user_a=a.user_id AND user_b=b.user_id) OR (user_b=a.user_id AND user_a=b.user_id)))
SELECT p.user_id,p.nickname,COALESCE(v.shared_count,0) AS shared_count
FROM eligible_pool p LEFT JOIN v_shared_interests v ON v.user_a=min(1,p.user_id) AND v.user_b=max(1,p.user_id)
ORDER BY shared_count DESC,p.user_id;
-- 22 近七天加入的雙向合格會員
WITH aged AS (SELECT p.*, CAST(strftime('%Y','now') AS INTEGER)-CAST(strftime('%Y',birth_date) AS INTEGER)-(strftime('%m-%d','now')<strftime('%m-%d',birth_date)) AS age FROM profiles p),
eligible_pool AS (
SELECT b.user_id,b.nickname,b.age,b.gender,b.city FROM aged a JOIN aged b ON a.user_id<>b.user_id JOIN preferences pa ON pa.user_id=a.user_id JOIN preferences pb ON pb.user_id=b.user_id
WHERE a.user_id=1 AND a.age BETWEEN 18 AND 100 AND b.age BETWEEN 18 AND 100
AND (pa.age_strict=0 OR b.age BETWEEN pa.min_age AND pa.max_age) AND (pb.age_strict=0 OR a.age BETWEEN pb.min_age AND pb.max_age)
AND EXISTS(SELECT 1 FROM preferred_genders WHERE user_id=a.user_id AND gender=b.gender)
AND EXISTS(SELECT 1 FROM preferred_genders WHERE user_id=b.user_id AND gender=a.gender)
AND (pa.city_strict=0 OR pa.city='' OR pa.city=b.city) AND (pb.city_strict=0 OR pb.city='' OR pb.city=a.city)
AND (pa.intent_strict=0 OR pa.intent='' OR pa.intent=b.intent) AND (pb.intent_strict=0 OR pb.intent='' OR pb.intent=a.intent)
AND NOT EXISTS(SELECT 1 FROM blocks WHERE (blocker_id=a.user_id AND blocked_id=b.user_id) OR (blocker_id=b.user_id AND blocked_id=a.user_id))
AND NOT EXISTS(SELECT 1 FROM decisions WHERE actor_id=a.user_id AND target_id=b.user_id)
AND NOT EXISTS(SELECT 1 FROM matches WHERE (user_a=a.user_id AND user_b=b.user_id) OR (user_b=a.user_id AND user_a=b.user_id)))
SELECT p.nickname,u.created_at FROM eligible_pool p JOIN users u ON u.id=p.user_id
WHERE u.created_at>=datetime('now','-7 days') ORDER BY u.created_at DESC;
-- 23 興趣探索：即使本人沒有該興趣，也可搜尋合格會員（咖啡為例）
WITH aged AS (SELECT p.*, CAST(strftime('%Y','now') AS INTEGER)-CAST(strftime('%Y',birth_date) AS INTEGER)-(strftime('%m-%d','now')<strftime('%m-%d',birth_date)) AS age FROM profiles p),
eligible_pool AS (
SELECT b.user_id,b.nickname,b.age,b.gender,b.city FROM aged a JOIN aged b ON a.user_id<>b.user_id JOIN preferences pa ON pa.user_id=a.user_id JOIN preferences pb ON pb.user_id=b.user_id
WHERE a.user_id=1 AND a.age BETWEEN 18 AND 100 AND b.age BETWEEN 18 AND 100
AND (pa.age_strict=0 OR b.age BETWEEN pa.min_age AND pa.max_age) AND (pb.age_strict=0 OR a.age BETWEEN pb.min_age AND pb.max_age)
AND EXISTS(SELECT 1 FROM preferred_genders WHERE user_id=a.user_id AND gender=b.gender)
AND EXISTS(SELECT 1 FROM preferred_genders WHERE user_id=b.user_id AND gender=a.gender)
AND (pa.city_strict=0 OR pa.city='' OR pa.city=b.city) AND (pb.city_strict=0 OR pb.city='' OR pb.city=a.city)
AND (pa.intent_strict=0 OR pa.intent='' OR pa.intent=b.intent) AND (pb.intent_strict=0 OR pb.intent='' OR pb.intent=a.intent)
AND NOT EXISTS(SELECT 1 FROM blocks WHERE (blocker_id=a.user_id AND blocked_id=b.user_id) OR (blocker_id=b.user_id AND blocked_id=a.user_id))
AND NOT EXISTS(SELECT 1 FROM decisions WHERE actor_id=a.user_id AND target_id=b.user_id)
AND NOT EXISTS(SELECT 1 FROM matches WHERE (user_a=a.user_id AND user_b=b.user_id) OR (user_b=a.user_id AND user_a=b.user_id)))
SELECT DISTINCT p.nickname,t.label FROM eligible_pool p JOIN profile_tags pt ON pt.user_id=p.user_id JOIN tags t ON t.id=pt.tag_id WHERE t.label='咖啡' ORDER BY p.nickname;
