-- Q4  Where does fleet time actually go, month by month?
--
-- Utilisation is the share of available tractor-days spent running.  Reading
-- it by month is what separates a seasonal dip from a worsening trend.
SELECT d.year_month,
       COUNT(*)                                                   AS tractor_days,
       SUM(CASE WHEN f.status = 'OTR'         THEN 1 ELSE 0 END)   AS otr,
       SUM(CASE WHEN f.status = 'Yard'        THEN 1 ELSE 0 END)   AS yard,
       SUM(CASE WHEN f.status = 'Maintenance' THEN 1 ELSE 0 END)   AS maintenance,
       SUM(CASE WHEN f.status = 'Off'         THEN 1 ELSE 0 END)   AS off_duty,
       ROUND(100.0 * SUM(CASE WHEN f.status = 'OTR' THEN 1 ELSE 0 END)
             / COUNT(*), 1)                                       AS utilisation_pct,
       ROUND(100.0 * SUM(CASE WHEN f.status = 'Maintenance' THEN 1 ELSE 0 END)
             / COUNT(*), 1)                                       AS downtime_pct,
       ROUND(SUM(COALESCE(f.miles, 0)))                           AS miles_run
FROM fact_truck_day f
JOIN dim_date d ON d.date_key = f.date_key
GROUP BY d.year_month
ORDER BY d.year_month;
