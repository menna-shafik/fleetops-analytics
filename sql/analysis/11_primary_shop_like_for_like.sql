-- Q11  Is the primary shop actually cheaper, like for like?
--
-- The primary shop's average invoice is lower than everyone else's, but that
-- is a mix effect: it does most of the small routine work, and strangers get
-- the breakdowns.  Comparing within the same work category is the only way to
-- read the price difference, and it is the comparison that decides whether
-- concentration is costing money or merely risking it.
WITH tagged AS (
    SELECT i.category,
           CASE WHEN s.shop_kind = 'primary' THEN 'primary' ELSE 'other' END AS venue,
           i.total_amount
    FROM fact_invoice i
    JOIN dim_shop s ON s.shop_key = i.shop_key
),
pivoted AS (
    SELECT category,
           SUM(CASE WHEN venue = 'primary' THEN 1 ELSE 0 END)   AS n_primary,
           SUM(CASE WHEN venue = 'other'   THEN 1 ELSE 0 END)   AS n_other,
           ROUND(AVG(CASE WHEN venue = 'primary' THEN total_amount END), 2)
               AS avg_primary,
           ROUND(AVG(CASE WHEN venue = 'other'   THEN total_amount END), 2)
               AS avg_other
    FROM tagged
    GROUP BY category
)
SELECT category, n_primary, n_other, avg_primary, avg_other,
       ROUND(avg_primary - avg_other, 2)                        AS diff,
       ROUND(100.0 * (avg_primary - avg_other) / avg_other, 1)  AS pct_vs_other
FROM pivoted
WHERE n_primary >= 5 AND n_other >= 5
ORDER BY pct_vs_other DESC;
