-- Q5b  Which tractors are running with nothing behind them?
--
-- A tractor on the road with no company trailer is either on a broker trailer
-- or deadheading.  Power-only tractors are excluded: they are meant to run
-- that way, and counting them would overstate the problem by a third.
--
-- The margin column is at the fleet's own average miles per running day and
-- the stated contribution per mile, so it reads as margin exposed rather than
-- a measured loss.
WITH rates AS (
    SELECT (SELECT value FROM ref_assumption WHERE key = 'contribution_per_mile')
               AS contrib_per_mile,
           (SELECT ROUND(SUM(miles) * 1.0
                         / SUM(CASE WHEN status = 'OTR' THEN 1 ELSE 0 END), 1)
            FROM fact_truck_day) AS miles_per_otr_day
)
SELECT a.truck_unit,
       t.authority,
       t.age_years,
       SUM(CASE WHEN a.truck_status = 'OTR' THEN 1 ELSE 0 END)     AS otr_days,
       SUM(CASE WHEN a.truck_status = 'OTR' AND a.trailer_unit IS NOT NULL
                THEN 1 ELSE 0 END)                                 AS otr_days_loaded,
       SUM(CASE WHEN a.truck_status = 'OTR' AND a.trailer_unit IS NULL
                THEN 1 ELSE 0 END)                                 AS otr_days_empty,
       ROUND(100.0 * SUM(CASE WHEN a.truck_status = 'OTR'
                                   AND a.trailer_unit IS NULL
                              THEN 1 ELSE 0 END)
             / NULLIF(SUM(CASE WHEN a.truck_status = 'OTR' THEN 1 ELSE 0 END), 0),
             1)                                                    AS empty_pct,
       ROUND(SUM(CASE WHEN a.truck_status = 'OTR' AND a.trailer_unit IS NULL
                      THEN 1 ELSE 0 END)
             * (SELECT miles_per_otr_day FROM rates)
             * (SELECT contrib_per_mile FROM rates), 2)             AS margin_exposed
FROM fact_assignment a
JOIN dim_truck t ON t.truck_unit = a.truck_unit
WHERE t.is_power_only = 0
GROUP BY a.truck_unit, t.authority, t.age_years
ORDER BY otr_days_empty DESC;
