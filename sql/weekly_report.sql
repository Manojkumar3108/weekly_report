-- ============================================================================
-- weekly_report : settings of the weekly report. A change (e.g. new baseline / monthwise dates from the UI)
-- is a NEW row; the API uses the latest row (highest pkey) of customer_pkey + foundry_line_id.
-- Create it in EVERY customer database (caspro_sandman, Munjalkiriu_sandman, tmljsr_sandman, ...).
-- Everything else (groups, names, optimum, customer) is read from the existing SandMan tables.
-- ============================================================================
CREATE TABLE IF NOT EXISTS weekly_report (
  pkey                     INT AUTO_INCREMENT PRIMARY KEY,
  customer_pkey            INT NOT NULL,           -- customers.pkey (central database)
  foundry_line_id          INT NOT NULL,           -- foundry_line.pkey
  baseline_start           DATE NOT NULL,
  baseline_end             DATE NOT NULL,
  monthwise_start          DATE NOT NULL,
  monthwise_end            DATE NOT NULL,
  baseline_bentonite       DOUBLE NULL,            -- kg/batch
  baseline_lca             DOUBLE NULL,            -- kg/batch;  NULL = no LCA plot (e.g. RBA)
  baseline_fss             DOUBLE NULL,            -- kg/batch
  baseline_core_sand       DOUBLE NULL,            -- MT/shift
  baseline_sand_rejection  DOUBLE NULL,            -- %;  NULL = no rejection data / charts (e.g. TML)
  baseline_total_rejection DOUBLE NULL,            -- %
  sand_fusion_optimum      DOUBLE NULL,            -- NULL = no sand fusion chart
  hide_outliers            VARCHAR(255) NULL,      -- boxplots drawn without outliers: bentonite,lca,freshsilicasand,core_sand
  optimum_json             TEXT NULL,              -- only for a line with no model in "models" (e.g. TML): {"Moisture (%)": 3.3, ...}
  pdf_file_name            VARCHAR(255) NULL,      -- e.g. GPI_SAVELLI
  rejection_from           VARCHAR(20) NULL,       -- Report layout tab: 'rejection' | 'sand_fusion' (TML); NULL = by the baselines
  hidden_sections          TEXT NULL,              -- Report layout tab, Show unticked: chart keys, comma-separated; NULL = all shown
  is_active                TINYINT(1) NOT NULL DEFAULT 1,
  deleted                  TINYINT(1) NOT NULL DEFAULT 0,
  created_on               DATETIME DEFAULT CURRENT_TIMESTAMP,
  last_updated_on          DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  KEY ix_weekly_report_line (customer_pkey, foundry_line_id)
);

-- table already created without rejection_from? run once:
--   ALTER TABLE weekly_report ADD COLUMN rejection_from VARCHAR(20) NULL AFTER pdf_file_name;
-- table already created without hidden_sections? run once:
--   ALTER TABLE weekly_report ADD COLUMN hidden_sections TEXT NULL AFTER rejection_from;
-- the group for analysis is not stored here: the UI sends it in the request ("group").
-- table already created with group_for_analysis? run once:
--   ALTER TABLE weekly_report DROP COLUMN group_for_analysis;
-- table already created with the old UNIQUE KEY? run once:
--   ALTER TABLE weekly_report DROP INDEX uq_weekly_report, ADD KEY ix_weekly_report_line (customer_pkey, foundry_line_id);

-- GPI SAVELLI  (customer 64, line 1)  -> run in caspro_sandman
INSERT INTO weekly_report (customer_pkey, foundry_line_id, baseline_start, baseline_end,
  monthwise_start, monthwise_end, baseline_bentonite, baseline_lca, baseline_fss, baseline_core_sand,
  baseline_sand_rejection, baseline_total_rejection, sand_fusion_optimum, hide_outliers, optimum_json, pdf_file_name)
VALUES (64, 1, '2025-01-01', '2025-09-30', '2026-01-01', '2026-12-31', 63.22, 28.08, 70.13, 75.39, 1.9, 4.52, NULL, 'bentonite,lca', NULL, 'GPI_SAVELLI');

-- Munjal Kiriu Line 1  (customer 52, line 1)  -> run in Munjalkiriu_sandman
INSERT INTO weekly_report (customer_pkey, foundry_line_id, baseline_start, baseline_end,
  monthwise_start, monthwise_end, baseline_bentonite, baseline_lca, baseline_fss, baseline_core_sand,
  baseline_sand_rejection, baseline_total_rejection, sand_fusion_optimum, hide_outliers, optimum_json, pdf_file_name)
VALUES (52, 1, '2022-10-01', '2023-05-31', '2026-01-01', '2026-12-31', 18.75, 3.98, 15.62, 0.632, 2.63, 3.28, NULL, NULL, NULL, 'Munjal_Line-1');

-- Munjal Kiriu Line 2  (customer 52, line 2)  -> run in Munjalkiriu_sandman
INSERT INTO weekly_report (customer_pkey, foundry_line_id, baseline_start, baseline_end,
  monthwise_start, monthwise_end, baseline_bentonite, baseline_lca, baseline_fss, baseline_core_sand,
  baseline_sand_rejection, baseline_total_rejection, sand_fusion_optimum, hide_outliers, optimum_json, pdf_file_name)
VALUES (52, 2, '2022-10-01', '2023-09-30', '2026-01-01', '2026-12-31', 16.46, 3.55, 12.79, 3.26, 2.32, 2.65, NULL, NULL, NULL, 'Munjal_Line-2');

-- AIW KW  (customer 56, line 1)  -> run in <its database>
INSERT INTO weekly_report (customer_pkey, foundry_line_id, baseline_start, baseline_end,
  monthwise_start, monthwise_end, baseline_bentonite, baseline_lca, baseline_fss, baseline_core_sand,
  baseline_sand_rejection, baseline_total_rejection, sand_fusion_optimum, hide_outliers, optimum_json, pdf_file_name)
VALUES (56, 1, '2021-03-01', '2022-02-28', '2026-01-01', '2026-12-31', 40.05, 23.2, 27.96, 66.2, 3.36, 9.58, NULL, NULL, NULL, 'AIW_KW');

-- TML HPML  (customer 29, line 49)  -> run in tmljsr_sandman
INSERT INTO weekly_report (customer_pkey, foundry_line_id, baseline_start, baseline_end,
  monthwise_start, monthwise_end, baseline_bentonite, baseline_lca, baseline_fss, baseline_core_sand,
  baseline_sand_rejection, baseline_total_rejection, sand_fusion_optimum, hide_outliers, optimum_json, pdf_file_name, rejection_from)
VALUES (29, 49, '2021-12-01', '2022-11-30', '2026-01-01', '2026-12-31', 49.78, 18.41, 48.71, 32.02, NULL, NULL, 7.5, NULL, '{"Permeability (no)": 144, "Moisture (%)": 3.85, "Shatter Index No. (No)": 76.32, "Compactability (%)": 37.12, "Split Strength (psi)": 3.55, "Temp. of Sand before mix.(C)": 39.41, "GCS (psi)": 23.49, "Volatile Matter (%)": 3.3, "LOI (%)": 5.13, "Wet Tensile Strength (gm/cm2)": 21.0, "Active Clay (%)": 8.09}', 'TML', 'sand_fusion');

-- MCIE  (customer 62, line 1)  -> run in <its database>
INSERT INTO weekly_report (customer_pkey, foundry_line_id, baseline_start, baseline_end,
  monthwise_start, monthwise_end, baseline_bentonite, baseline_lca, baseline_fss, baseline_core_sand,
  baseline_sand_rejection, baseline_total_rejection, sand_fusion_optimum, hide_outliers, optimum_json, pdf_file_name)
VALUES (62, 1, '2022-07-01', '2023-06-30', '2026-01-01', '2026-12-31', 16.0, 4.0, 8.0, 5.305, 4.69, 6.29, NULL, NULL, NULL, 'MCIE');

-- RBA  (customer 79, line 1)  -> run in <its database>
INSERT INTO weekly_report (customer_pkey, foundry_line_id, baseline_start, baseline_end,
  monthwise_start, monthwise_end, baseline_bentonite, baseline_lca, baseline_fss, baseline_core_sand,
  baseline_sand_rejection, baseline_total_rejection, sand_fusion_optimum, hide_outliers, optimum_json, pdf_file_name)
VALUES (79, 1, '2025-12-01', '2026-06-30', '2026-01-01', '2026-12-31', 7.0, NULL, 28.0, 0.26, 3.74, 6.17, NULL, NULL, NULL, 'RBA');
