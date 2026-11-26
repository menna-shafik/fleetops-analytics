-- Q8  Can each tracker vendor's data be relied on?
--
-- The trailer fleet is split across two tracking vendors and one trailer with
-- no working tracker at all.  Measuring the feeds separately turns "the
-- tracking is unreliable" into a specific, per-vendor number that can be put
-- in front of that vendor -- and shows how much of the fleet is invisible on
-- any given day.
SELECT COALESCE(t.tracker, 'NONE')                                 AS tracker,
       COUNT(DISTINCT t.trailer_unit)                              AS trailers,
       COUNT(*)                                                    AS trailer_days,
       SUM(CASE WHEN f.is_tracked = 0 THEN 1 ELSE 0 END)           AS days_absent,
       SUM(CASE WHEN f.gps_age_days > 3 THEN 1 ELSE 0 END)         AS days_stale_3d,
       SUM(CASE WHEN f.position_trusted = 0 THEN 1 ELSE 0 END)     AS days_unusable,
       ROUND(100.0 * SUM(CASE WHEN f.position_trusted = 1 THEN 1 ELSE 0 END)
             / COUNT(*), 1)                                        AS usable_pct,
       ROUND(100.0 * SUM(CASE WHEN f.position_trusted = 0 THEN 1 ELSE 0 END)
             / COUNT(*), 1)                                        AS blind_pct
FROM fact_trailer_day f
JOIN dim_trailer t ON t.trailer_unit = f.trailer_unit
GROUP BY COALESCE(t.tracker, 'NONE')

UNION ALL

SELECT 'ALL', COUNT(DISTINCT trailer_unit), COUNT(*),
       SUM(CASE WHEN is_tracked = 0 THEN 1 ELSE 0 END),
       SUM(CASE WHEN gps_age_days > 3 THEN 1 ELSE 0 END),
       SUM(CASE WHEN position_trusted = 0 THEN 1 ELSE 0 END),
       ROUND(100.0 * SUM(CASE WHEN position_trusted = 1 THEN 1 ELSE 0 END)
             / COUNT(*), 1),
       ROUND(100.0 * SUM(CASE WHEN position_trusted = 0 THEN 1 ELSE 0 END)
             / COUNT(*), 1)
FROM fact_trailer_day
ORDER BY trailer_days DESC;
