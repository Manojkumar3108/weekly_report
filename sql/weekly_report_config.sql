-- ============================================================================
-- weekly_report_config : settings of the weekly report, one row per line.
-- Create it in EVERY customer database (caspro_sandman, Munjalkiriu_sandman, tmljsr_sandman, ...).
-- Everything else (groups, names, optimum, customer) is read from the existing SandMan tables.
-- ============================================================================
CREATE TABLE IF NOT EXISTS weekly_report_config (
  pkey                     INT AUTO_INCREMENT PRIMARY KEY,
  customer_pkey            INT NOT NULL,           -- customers.pkey (central database)
  foundry_line_id          INT NOT NULL,           -- foundry_line.pkey
  group_for_analysis       VARCHAR(255) NOT NULL,  -- foundry_line_group.name (= models.component_id)
  baseline_start           DATE NOT NULL,
  baseline_end             DATE NOT NULL,
  monthwise_start          DATE NOT NULL,
  monthwise_end            DATE NOT NULL,
  recycle_sand_capacity    DOUBLE NOT NULL,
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
  is_active                TINYINT(1) NOT NULL DEFAULT 1,
  deleted                  TINYINT(1) NOT NULL DEFAULT 0,
  created_on               DATETIME DEFAULT CURRENT_TIMESTAMP,
  last_updated_on          DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  UNIQUE KEY uq_weekly_report_config (customer_pkey, foundry_line_id)
);