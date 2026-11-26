-- Q9  What does shop time cost beyond the invoice?
--
-- The invoice is the visible cost of a breakdown.  The larger cost is the
-- revenue the tractor did not earn while it sat in the shop.  Both columns
-- below rest on stated assumptions in `ref_assumption`, so the figure is an
-- order of magnitude on margin forgone rather than a measured loss.
WITH rates AS (
    SELECT (SELECT value FROM ref_assumption WHERE key = 'contribution_per_mile')
               AS contrib_per_mile
),
daily AS (
    SELECT ROUND(SUM(miles) * 1.0
                 / SUM(CASE WHEN status = 'OTR' THEN 1 ELSE 0 END), 1)
               AS miles_per_otr_day
    FROM fact_truck_day
),
downtime AS (
    SELECT f.truck_unit,
           SUM(CASE WHEN f.status = 'Maintenance' THEN 1 ELSE 0 END) AS shop_days,
           SUM(CASE WHEN f.status = 'OTR' THEN 1 ELSE 0 END)         AS otr_days
    FROM fact_truck_day f
    GROUP BY f.truck_unit
),
spend AS (
    SELECT unit_no AS truck_unit, ROUND(SUM(total_amount), 2) AS invoice_spend
    FROM fact_invoice
    WHERE asset_type = 'truck' AND unit_no IS NOT NULL
    GROUP BY unit_no
)
SELECT d.truck_unit,
       t.age_years,
       d.shop_days,
       d.otr_days,
       ROUND(100.0 * d.shop_days / (d.shop_days + d.otr_days), 1) AS shop_day_pct,
       COALESCE(s.invoice_spend, 0)                               AS invoice_spend,
       ROUND(d.shop_days * (SELECT miles_per_otr_day FROM daily)
             * (SELECT contrib_per_mile FROM rates), 2)           AS margin_forgone,
       ROUND(COALESCE(s.invoice_spend, 0)
             + d.shop_days * (SELECT miles_per_otr_day FROM daily)
             * (SELECT contrib_per_mile FROM rates), 2)           AS total_cost_of_downtime
FROM downtime d
JOIN dim_truck t ON t.truck_unit = d.truck_unit
LEFT JOIN spend s ON s.truck_unit = d.truck_unit
ORDER BY total_cost_of_downtime DESC;
