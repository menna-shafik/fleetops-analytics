-- Q7  How much of the maintenance budget is chosen, and how much is forced?
--
-- Planned work (PM and inspections) is scheduled at a known price.  Unplanned
-- work is bought under pressure, often away from the primary shop and at a
-- roadside premium.  The ratio between them, month by month, is the clearest
-- single measure of whether a maintenance programme is in control.
SELECT d.year_month,
       COUNT(*)                                                      AS invoices,
       ROUND(SUM(CASE WHEN i.category IN ('PM check', 'Inspection')
                      THEN i.total_amount ELSE 0 END), 2)            AS planned,
       ROUND(SUM(CASE WHEN i.category NOT IN ('PM check', 'Inspection')
                      THEN i.total_amount ELSE 0 END), 2)            AS unplanned,
       ROUND(SUM(CASE WHEN s.shop_kind = 'roadside'
                      THEN i.total_amount ELSE 0 END), 2)            AS roadside,
       ROUND(SUM(i.total_amount), 2)                                 AS total,
       ROUND(100.0 * SUM(CASE WHEN i.category NOT IN ('PM check', 'Inspection')
                              THEN i.total_amount ELSE 0 END)
             / SUM(i.total_amount), 1)                               AS unplanned_pct
FROM fact_invoice i
JOIN dim_date d ON d.date_key = i.date_key
JOIN dim_shop s ON s.shop_key = i.shop_key
GROUP BY d.year_month
ORDER BY d.year_month;
