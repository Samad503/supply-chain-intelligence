-- 04 | Run one selected query at a time in pgAdmin to see its result grid.
-- Sales are delivered item prices excluding freight. Money is BRL.
-- Columns ending in _pct use 0 to 100. View columns ending in _rate use 0 to 1.

-- 1. Executive KPIs
SELECT count(*) AS orders, count(*) FILTER(WHERE order_status='delivered') AS delivered,
       round(sum(product_revenue)::numeric,2) AS sales_brl,
       round(avg(product_revenue)::numeric,2) AS avg_order_brl
FROM (SELECT order_status,CASE WHEN order_status='delivered' THEN product_revenue END AS product_revenue
      FROM analytics.order_summary) AS revenue;

-- 2. Monthly growth. Suppress comparisons across missing months.
WITH months AS (
    SELECT m.*,lag(sales_brl) OVER w AS previous_sales,lag(purchase_month) OVER w AS previous_month
    FROM analytics.monthly_performance m WINDOW w AS (ORDER BY purchase_month)
)
SELECT purchase_month,sales_brl,delivered_orders,
       CASE WHEN purchase_month=previous_month+interval '1 month'
            THEN round(100*(sales_brl-previous_sales)::numeric/nullif(previous_sales::numeric,0),2)
       END AS growth_pct
FROM months ORDER BY purchase_month;

-- 3. Logistics cards. The average delay considers late orders only.
SELECT round(avg(elapsed_days)::numeric,2) AS avg_delivery_days,
       count(sql_is_late) AS eligible_deliveries,count(*) FILTER(WHERE sql_is_late=1) AS late_orders,
       round(100*avg(sql_is_late),2) AS late_pct,round(100*(1-avg(sql_is_late)),2) AS on_time_pct,
       round(avg(delay_days) FILTER(WHERE sql_is_late=1),2) AS avg_days_late,
       round(avg(total_freight)::numeric,2) AS avg_freight_brl
FROM analytics.order_summary WHERE order_status='delivered';

-- 4. Calendar-day histogram with 0–4, 5–9, ... and 30+ bins
WITH bins AS (
    SELECT least(30,5*((delivered_at::date-purchase_time::date)/5)) AS first_day
    FROM analytics.order_summary WHERE elapsed_days IS NOT NULL
)
SELECT CASE WHEN first_day=30 THEN '30+' ELSE first_day||'-'||(first_day+4) END AS duration_days,
       count(*) AS orders FROM bins GROUP BY first_day ORDER BY first_day;

-- 5. States by delay rate. Inspect sample sizes before comparing states.
SELECT * FROM analytics.state_performance ORDER BY late_rate DESC NULLS LAST,eligible_orders DESC;

-- 6. Repeat buyers among customers with at least one delivered order
SELECT count(*) AS buyers,count(*) FILTER(WHERE is_repeat_customer) AS repeat_buyers,
       round(100*avg(is_repeat_customer::int),2) AS repeat_pct FROM analytics.customer_summary;

-- 7. Distribution of individual reviews on delivered orders
SELECT r.review_score,count(*) AS reviews
FROM staging.order_reviews r JOIN staging.orders o USING(order_id)
WHERE o.order_status='delivered' AND r.review_score IS NOT NULL GROUP BY 1 ORDER BY 1;

-- 8. Compare order-level review scores with your Welch test in Python.
-- One vote per reviewed order. The t-test itself runs in notebook 04.
SELECT CASE WHEN sql_is_late=1 THEN 'Late' ELSE 'On time' END AS delivery_group,
       count(*) AS reviewed_orders,avg(review_score) AS mean_rating,stddev_samp(review_score) AS rating_sd
FROM analytics.order_summary WHERE sql_is_late IS NOT NULL AND review_score IS NOT NULL GROUP BY 1;

-- 9. Rating gap. Negative means late orders scored lower.
SELECT round(avg(review_score) FILTER(WHERE sql_is_late=1)
             -avg(review_score) FILTER(WHERE sql_is_late=0),3) AS late_minus_on_time
FROM analytics.order_summary;

-- 10. Category ranking. Denominator includes categories beyond the top ten.
SELECT product_category_name_english,units_sold,orders,sales_brl,
       round(100*sales_brl::numeric/nullif((sum(sales_brl) OVER())::numeric,0),2) AS sales_share_pct
FROM analytics.category_performance ORDER BY sales_brl DESC NULLS LAST LIMIT 10;

-- 11. Best sellers by sales
SELECT * FROM analytics.seller_performance ORDER BY sales_rank,seller_id LIMIT 10;

-- 12. Highest delay rates among sellers with 100+ eligible orders
SELECT seller_id,eligible_orders,late_orders,round(late_rate*100,2) AS late_pct
FROM analytics.seller_performance WHERE eligible_orders>=100 ORDER BY late_rate DESC LIMIT 10;

-- 13. Smallest number of sellers reaching 80% of delivered sales
WITH ranked AS (
    SELECT row_number() OVER w AS position,count(*) OVER() AS sellers,
           sum(sales_brl) OVER w AS running_sales,sum(sales_brl) OVER() AS all_sales
    FROM analytics.seller_performance WHERE sales_brl IS NOT NULL
    WINDOW w AS (ORDER BY sales_brl DESC,seller_id ROWS UNBOUNDED PRECEDING)
)
SELECT position AS sellers_to_reach_80_pct,sellers,round(100.0*position/sellers,2) AS seller_share_pct
FROM ranked WHERE all_sales>0 AND running_sales>=0.8*all_sales ORDER BY position LIMIT 1;

-- 14. Shipping charge vs delivery duration. Correlation does not establish cause.
SELECT corr(total_freight::float8,elapsed_days::float8) AS freight_delivery_corr
FROM analytics.order_summary WHERE elapsed_days IS NOT NULL;

-- 15. Cancellation trends
SELECT purchase_month,orders,round(cancellation_rate*100,2) AS cancellation_pct
FROM analytics.monthly_performance ORDER BY purchase_month;

-- 16. Payment mix by value. A split payment can involve multiple methods.
SELECT p.payment_type,count(DISTINCT p.order_id) AS orders_using_method,sum(p.payment_value) AS paid_brl
FROM staging.order_payments p JOIN staging.orders o USING(order_id)
WHERE o.order_status='delivered' GROUP BY 1 ORDER BY 3 DESC;

-- 17. Freight amount as a percentage of product sales by category
SELECT product_category_name_english,round(100*freight_brl::numeric/nullif(sales_brl::numeric,0),2) AS freight_pct
FROM analytics.category_performance ORDER BY sales_brl DESC NULLS LAST;

-- 18. Fulfillment time and time in transit for chronologically valid handoffs
SELECT round(avg(extract(epoch FROM carrier_at-purchase_time)/86400)::numeric,2) AS days_before_handoff,
       round(avg(extract(epoch FROM delivered_at-carrier_at)/86400)::numeric,2) AS days_in_transit
FROM analytics.order_summary WHERE order_status='delivered' AND carrier_at BETWEEN purchase_time AND delivered_at;
