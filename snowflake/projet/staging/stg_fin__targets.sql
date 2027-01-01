-- Objectifs mensuels saisis dans Excel : on ne garde que les lignes « mois aaaa »,
-- on convertit les kƒ en ƒ et on écarte la ligne Total.
WITH cells AS (
  SELECT
    *
  FROM {{ source('fin', 'targets') }}
  QUALIFY
    _batch_id = MAX(_batch_id) OVER ()
), lignes AS (
  SELECT
    LOWER(TRIM(A)) AS label,
    REGEXP_SUBSTR(LOWER(TRIM(A)), '^(\\S+)\\s+(\\d{4})$', 1, 1, 'c', 1) AS month_name,
    REGEXP_SUBSTR(LOWER(TRIM(A)), '^(\\S+)\\s+(\\d{4})$', 1, 1, 'c', 2) AS year_txt,
    B,
    C,
    D,
    E,
    F,
    excel_row,
    _source_file
  FROM cells
)
SELECT
  TO_DATE(
    CONCAT(
      CAST(CAST(r.year_txt AS INT) AS VARCHAR),
      '-',
      LPAD(CAST(m.month_num AS VARCHAR), 2, '0'),
      '-01'
    ),
    'YYYY-MM-DD'
  ) AS month_start,
  CAST(r.B AS DOUBLE) * 1000 AS revenue_target, /* saisi en kƒ */
  CAST(r.C AS DOUBLE) AS orders_target,
  CAST(r.D AS DOUBLE) AS otd_target,
  CAST(r.E AS DOUBLE) AS op_margin_target,
  CAST(r.F AS DOUBLE) AS stock_days_max,
  r.excel_row,
  r._source_file
FROM lignes AS r
JOIN {{ ref('map_months_fr') }} AS m
  ON m.month_name = r.month_name
WHERE
  r.year_txt <> ''
