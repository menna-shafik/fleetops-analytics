-- Q5a  Which trailers are earning nothing?
--
-- A parked trailer still costs lease, insurance, registration and yard space
-- every day.  Idle days are therefore a capital question, not a logistics one:
-- a trailer idle most of the year is a candidate to sell or redeploy.
--
-- The denominator is deliberately *measured* days, not calendar days.  A
-- trailer whose tracker is dead has no status on any day, and dividing its
-- zero idle days by 365 would rank it as the hardest-working unit in the
-- fleet.  Its idle share is unknown, and the query says so by returning NULL
-- rather than a flattering zero.
SELECT t.trailer_unit,
       t.authority,
       t.tracker,
       t.age_years,
       COUNT(*)                                                   AS days,
       SUM(CASE WHEN f.status = 'OTR' THEN 1 ELSE 0 END)          AS otr_days,
       SUM(CASE WHEN f.status IN ('Yard', 'Parked', 'Stationary')
                THEN 1 ELSE 0 END)                                AS idle_days,
       SUM(CASE WHEN f.status = 'Maintenance' THEN 1 ELSE 0 END)  AS shop_days,
       SUM(CASE WHEN f.is_tracked = 0 THEN 1 ELSE 0 END)          AS untracked_days,
       SUM(CASE WHEN f.status IS NOT NULL THEN 1 ELSE 0 END)      AS measured_days,
       ROUND(100.0 * SUM(CASE WHEN f.status IN ('Yard', 'Parked', 'Stationary')
                              THEN 1 ELSE 0 END)
             / NULLIF(SUM(CASE WHEN f.status IS NOT NULL THEN 1 ELSE 0 END), 0),
             1)                                                   AS idle_pct,
       ROUND(SUM(CASE WHEN f.status IN ('Yard', 'Parked', 'Stationary')
                      THEN 1 ELSE 0 END)
             * (SELECT value FROM ref_assumption
                WHERE key = 'trailer_daily_holding_cost'), 2)     AS idle_holding_cost
FROM fact_trailer_day f
JOIN dim_trailer t ON t.trailer_unit = f.trailer_unit
GROUP BY t.trailer_unit, t.authority, t.tracker, t.age_years
ORDER BY idle_pct DESC NULLS LAST;
