# Mingle 資料庫設計說明

## 資料表（13 張）
|資料表|主鍵|外鍵|用途|
|---|---|---|---|
|users|id|—|登入、密碼雜湊、角色|
|profiles|user_id|users.id|暱稱、生日、性別、性傾向、城市、自介、頭像|
|preferences|user_id|users.id|期望年齡範圍、城市、目的及三個必要／加分開關|
|preferred_genders|user_id, gender|preferences.user_id|多選偏好性別|
|tags|id|—|興趣類別及標籤名稱|
|profile_tags|user_id, tag_id|profiles.user_id、tags.id|會員和興趣多對多|
|preference_tags|user_id, tag_id|preferences.user_id、tags.id|期望興趣多對多|
|decisions|actor_id, target_id|users.id × 2|喜歡與略過|
|matches|id|users.id × 2|兩位會員的唯一配對與狀態|
|messages|id|matches.id、users.id|文字、照片、IG 訊息|
|blocks|blocker_id, blocked_id|users.id × 2|封鎖關係|
|reports|id|users.id × 2|檢舉、審閱狀態|
|sessions|token_hash|users.id|登入驗證與 CSRF token|

## ER 與 Schema
- ER_All.png：全系統 Chen 圖（矩形、橢圓、菱形），非主鍵外鍵由關係表示。
- ER_Matching.png、ER_Safety.png：將完整 ER 分成主要配對與安全模組，簡報可分頁展示。
- Schema_Horizontal.png：橫列欄位式 Schema，箭頭由 FK 指向 PK，欄位依 SQLite metadata 生成。
- Schema_All.png、Schema_Matching.png、Schema_Safety.png：另一種表格排版，可分頁展示。
- SVG 可放入支援 SVG 的簡報軟體放大；DOT 是 Graphviz 原始碼。圖表生成器不是執行網站的必要套件。

## 關鍵資料庫設計
1. 會員與興趣是 M:N，透過 profile_tags 解決；理想興趣則用 preference_tags，避免用逗號存清單。
2. 同一個 users 可同時作為 actor 與 target，利用兩個 FK 定義自我參照關係。decisions 的複合 PK 避免同一對象被重複新增選擇紀錄。
3. matches 使用 (user_a,user_b) UNIQUE 及 user_a<user_b，避免 A-B 與 B-A 被建立成兩筆。交易以 BEGIN IMMEDIATE 序列化寫入，trigger 驗證雙方互相喜歡且未封鎖。
4. messages 的 match_id FK 連結對應配對，sender_id FK 連結傳送者；trigger 檢查傳送者是有效配對成員。照片以 BLOB 存於 SQLite，非外部網址。
5. 封鎖新增後 trigger 終止相關配對；網站再驗證讀取權限，避免未配對者讀取聊天照片。
6. 生日存 DATE 字串，年齡在執行時算，不重複儲存；配對分數也依當前標籤計算。

## 簡報展示流程
登入 demo → 查詢 profile_tags → 對 Alex 按喜歡 → 查詢 decisions 和 matches → 開啟聊天室 → 無痕視窗登入 Alex → 發送文字或 IG → 查詢 messages → 封鎖 → matches.status 改變，聊天室無法讀取。

此版本為本機示範，非正式交友服務；資料庫檔案內含個人資料與未加密訊息，不應使用真實敏感資料。

## V4 變更
preferences 新增 age_strict、city_strict、intent_strict：INTEGER NOT NULL DEFAULT 1 CHECK (值為 0 或 1)。1 代表必要條件；0 代表加分條件。原 13 個實體及 PK/FK 不變，現有資料庫由 core.migrate() 自動升級。誰喜歡我透過 decisions.target_id 查詢，不需要另存一張表。

## V5 更新
沿用 V4 全部 13 張資料表與既有 PK/FK。分層排序、遞補、近七日加入及興趣探索以查詢及 Python 運算實現，無新增資料庫欄位。

## V6 滑動配對
前端只呈現原有候選人資料，透過 POST /api/swipe 傳送 target 與 action；伺服器以登入 session 取得 actor_id，不信任前端提交的身分或配對分數。交易中驗證雙向必要條件、封鎖、既有 decisions 及 matches，成功後寫入 decisions；互相 like 時新增 matches，返回 match_id 供開啟原聊天頁。照片讀取 profiles.avatar。資料庫結構與 V5 一致，沿用 13 張表及原 ER/Schema 圖。

## V7
自動輪播只改變前端展示索引，不寫入資料庫。使用者主動喜歡或略過仍走原 API 和 decisions / matches。13 張表及 ER / Schema 不變。
