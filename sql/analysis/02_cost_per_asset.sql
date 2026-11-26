-- Q2  What does each tractor actually cost to keep running, per mile?
--
-- Total spend ranks the hardest-worked tractors; cost per mile ranks the
-- genuinely expensive ones.  The two lists are not the same, and replacement
-- decisions belong to the second.
WITH miles AS (
    SELECT truck_unit,
           SUM(COALESCE(miles, 0))                      AS miles_run,
           SUM(CASE WHEN status = 'OTR' THEN 1 ELSE 0 END) AS otr_days,
           SUM(CASE WHEN status = 'Maintenance' THEN 1 ELSE 0 END) AS shop_days
    FROM fact_truck_day
    GROUP BY truck_unit
),
cost AS (
    SELECT unit_no AS truck_unit,
           COUNT(*)                      AS invoices,
           ROUND(SUM(total_amount), 2)   AS total_spend,
           ROUND(SUM(CASE WHEN category IN ('PM check', 'Inspection')
                          THEN total_amount ELSE 0 END), 2) AS planned_spend,
           ROUND(SUM(CASE WHEN category NOT IN ('PM check', 'Inspection')
                          THEN total_amount ELSE 0 END), 2) AS unplanned_spend
    FROM fact_invoice
    WHERE asset_type = 'truck' AND unit_no IS NOT NULL
    GROUP BY unit_no
)
SELECT t.truck_unit,
       t.authority,
       t.model_year,
       t.age_years,
       m.miles_run,
       m.otr_days,
       m.shop_days,
       COALESCE(c.invoices, 0)       AS invoices,
       COALESCE(c.total_spend, 0)    AS total_spend,
       COALESCE(c.planned_spend, 0)  AS planned_spend,
       COALESCE(c.unplanned_spend, 0) AS unplanned_spend,
       ROUND(COALESCE(c.total_spend, 0) / NULLIF(m.miles_run, 0), 4) AS cost_per_mile,
       RANK() OVER (ORDER BY COALESCE(c.total_spend, 0)
                             / NULLIF(m.miles_run, 0) DESC) AS cpm_rank
FROM dim_truck t
JOIN miles m ON m.truck_unit = t.truck_unit
LEFT JOIN cost c ON c.truck_unit = t.truck_unit
ORDER BY cost_per_mile DESC;
