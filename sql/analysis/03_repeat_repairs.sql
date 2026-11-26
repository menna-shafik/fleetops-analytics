-- Q3  Which repairs came back?
--
-- The same component failing on the same unit within 30 days is either a
-- comeback on the shop's own work or a misdiagnosis.  Both are recoverable
-- under a parts-and-labour warranty, but only if someone finds them -- and
-- nothing in the invoice feed links a repair to the one before it.
WITH repairs AS (
    SELECT i.invoice_no,
           i.unit_no,
           i.component,
           d.date                AS repair_date,
           i.total_amount,
           s.shop_name
    FROM fact_invoice i
    JOIN dim_date d ON d.date_key = i.date_key
    JOIN dim_shop s ON s.shop_key = i.shop_key
    WHERE i.unit_no IS NOT NULL
      AND i.category IN ('Repair', 'Brakes', 'Roadside', 'Tires')
),
paired AS (
    SELECT r.unit_no,
           r.component,
           LAG(r.repair_date) OVER w  AS prior_date,
           LAG(r.invoice_no)  OVER w  AS prior_invoice,
           LAG(r.shop_name)   OVER w  AS prior_shop,
           LAG(r.total_amount) OVER w AS prior_amount,
           r.repair_date,
           r.invoice_no,
           r.shop_name,
           r.total_amount
    FROM repairs r
    WINDOW w AS (PARTITION BY r.unit_no, r.component ORDER BY r.repair_date)
)
SELECT unit_no,
       component,
       prior_date,
       repair_date,
       CAST(julianday(repair_date) - julianday(prior_date) AS INTEGER) AS days_between,
       prior_invoice,
       invoice_no      AS repeat_invoice,
       prior_shop,
       shop_name       AS repeat_shop,
       ROUND(prior_amount, 2) AS first_amount,
       ROUND(total_amount, 2) AS repeat_amount,
       CASE WHEN prior_shop = shop_name THEN 'same shop' ELSE 'different shop' END
           AS where_redone
FROM paired
WHERE prior_date IS NOT NULL
  AND julianday(repair_date) - julianday(prior_date) <= 30
ORDER BY days_between, unit_no;
