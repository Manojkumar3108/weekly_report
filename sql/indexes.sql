-- Indexes for the weekly report queries (run once on the SandMan database).
-- 1. Check what exists first; skip a line if an index with the same columns in the same order is already there:
--      SHOW INDEX FROM preparedsand;   SHOW INDEX FROM consumption;   SHOW INDEX FROM consumption_component;   
--      SHOW INDEX FROM rejections;     SHOW INDEX FROM sand_fusion;   SHOW INDEX FROM components;
-- 2. ALGORITHM=INPLACE, LOCK=NONE keeps the tables usable while the index is built (run off-shift on big tables).

CREATE INDEX idx_ps_line_date   ON preparedsand        (foundry_line_id, date)            ALGORITHM=INPLACE, LOCK=NONE;
CREATE INDEX idx_cons_line_date ON consumption         (foundry_line_id, date)            ALGORITHM=INPLACE, LOCK=NONE;
CREATE INDEX idx_cc_consumption ON consumption_component (consumption_pkey)        ALGORITHM=INPLACE, LOCK=NONE;
CREATE INDEX idx_rej_line_date  ON rejections          (foundry_line_id, date)            ALGORITHM=INPLACE, LOCK=NONE;
CREATE INDEX idx_sf_line_date   ON sand_fusion         (foundry_line_id, date)            ALGORITHM=INPLACE, LOCK=NONE;
CREATE INDEX idx_comp_line      ON components          (foundry_line_id, component_id)    ALGORITHM=INPLACE, LOCK=NONE;

-- 3. Check a query uses its index: "key" must show the index name and "type" must be range (not ALL)
EXPLAIN SELECT date, moisture FROM preparedsand
WHERE foundry_line_id = 1 AND date >= '2022-10-01' AND date < '2027-01-01' AND deleted = 0;
