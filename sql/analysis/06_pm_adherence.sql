-- Q6  Is preventive maintenance actually happening on schedule?
--
-- PM invoices carry an odometer reading, so the real interval between services
-- can be measured per tractor rather than assumed.  An interval well over
-- target means the service was late, and late PM is what turns a $300 service
-- into a $3,000 repair -- which is why this query sits next to the
-- planned-versus-unplanned spend split below it.
WITH pm AS (
    SELECT i.unit_no,
           d.date        AS service_date,
           i.odometer,
           i.total_amount,
           LAG(i.odometer) OVER (PARTITION BY i.unit_no ORDER BY i.odometer)
               AS prev_odometer
    FROM fact_invoice i
    JOIN dim_date d ON d.date_key = i.date_key
    WHERE i.category = 'PM check'
      AND i.asset_type = 'truck'
      AND i.odometer IS NOT NULL
      AND i.unit_no IS NOT NULL   -- an entry with no unit number cannot be
                                  -- attributed to a tractor's PM history
),
intervals AS (
    SELECT unit_no, service_date, odometer,
           odometer - prev_odometer AS interval_miles
    FROM pm
    WHERE prev_odometer IS NOT NULL
),
target AS (
    SELECT (SELECT value FROM ref_assumption WHERE key = 'pm_interval_miles')     AS tgt,
           (SELECT value FROM ref_assumption WHERE key = 'pm_interval_tolerance') AS tol
)
SELECT i.unit_no,
       COUNT(*)                                AS intervals_measured,
       ROUND(AVG(i.interval_miles))             AS avg_interval_miles,
       MAX(i.interval_miles)                    AS worst_interval_miles,
       (SELECT tgt FROM target)                 AS target_interval_miles,
       SUM(CASE WHEN i.interval_miles >
                     (SELECT tgt * (1 + tol) FROM target)
                THEN 1 ELSE 0 END)              AS intervals_overdue,
       ROUND(100.0 * SUM(CASE WHEN i.interval_miles <=
                                   (SELECT tgt * (1 + tol) FROM target)
                              THEN 1 ELSE 0 END) / COUNT(*), 1) AS compliance_pct
FROM intervals i
GROUP BY i.unit_no
ORDER BY compliance_pct, avg_interval_miles DESC;
