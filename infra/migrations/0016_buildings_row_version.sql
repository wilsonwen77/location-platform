-- PLATFORM-FAST-FACTORY-BUILDINGS-CRUD：大樓樂觀鎖版本。
-- 每次 PATCH 成功後 +1，用 If-Match 避免兩人同時修改時互相覆蓋。
ALTER TABLE buildings
  ADD COLUMN row_version integer NOT NULL DEFAULT 1 CHECK (row_version >= 1);
