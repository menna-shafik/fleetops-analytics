-- Q1  How concentrated is maintenance spend, and with whom?
--
-- A fleet that routes most of its work to one shop has no price benchmark and
-- no fallback if that shop raises rates, loses capacity or closes.  The
-- cumulative share column is what shows how few vendors it takes to cover the
-- majority of spend.
WITH spend AS (
    SELECT s.shop_name,
           s.shop_city || ', ' || s.shop_state AS location,
           s.shop_kind,
           COUNT(*)                            AS invoices,
           ROUND(SUM(i.total_amount), 2)       AS total_spend,
           ROUND(AVG(i.total_amount), 2)       AS avg_invoice
    FROM fact_invoice i
    JOIN dim_shop s ON s.shop_key = i.shop_key
    GROUP BY s.shop_name, location, s.shop_kind
)
SELECT shop_name,
       location,
       shop_kind,
       invoices,
       total_spend,
       avg_invoice,
       ROUND(100.0 * total_spend / SUM(total_spend) OVER (), 1) AS pct_of_spend,
       ROUND(100.0 * SUM(total_spend) OVER (ORDER BY total_spend DESC
                                            ROWS UNBOUNDED PRECEDING)
             / SUM(total_spend) OVER (), 1)                     AS cumulative_pct
FROM spend
ORDER BY total_spend DESC;
