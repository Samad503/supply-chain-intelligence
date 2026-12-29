-- 03 | Reporting views. BRL amounts. Run 02 first.
-- The first nine columns preserve the original analytics.order_summary view.
-- sql_is_late avoids a name collision with the existing Power BI is_late column.
BEGIN;
CREATE OR REPLACE VIEW analytics.order_summary AS
WITH items AS (
    SELECT order_id, count(*) AS total_items, sum(price) AS product_revenue,
           sum(freight_value) AS total_freight, count(DISTINCT seller_id) AS seller_count
    FROM staging.order_items GROUP BY order_id
), payments AS (
    SELECT order_id, sum(payment_value) AS total_payment
    FROM staging.order_payments GROUP BY order_id
), reviews AS (
    SELECT order_id, avg(review_score::numeric) AS review_score,
           count(review_score) AS review_count FROM staging.order_reviews GROUP BY order_id
), delivery AS (
    SELECT o.*,
           CASE WHEN order_status='delivered' AND delivered_at>=purchase_time
                THEN extract(epoch FROM delivered_at-purchase_time)/86400.0 END AS elapsed_days,
           CASE WHEN order_status='delivered'
                 AND (purchase_time IS NULL OR delivered_at>=purchase_time)
                THEN delivered_at::date-promised_date END AS delay_days
    FROM staging.orders o
)
SELECT o.order_id,o.customer_id,o.order_status,o.purchase_time,o.delivered_at,o.promised_date,
       i.total_items,i.product_revenue,i.total_freight,p.total_payment,
       o.approved_at,o.carrier_at,i.seller_count,r.review_score,coalesce(r.review_count,0) AS review_count,
       o.elapsed_days,o.delay_days,(o.delay_days>0)::integer AS sql_is_late,
       date_trunc('month',o.purchase_time)::date AS purchase_month
FROM delivery o LEFT JOIN items i USING(order_id)
LEFT JOIN payments p USING(order_id) LEFT JOIN reviews r USING(order_id);

-- Use item price for category/seller revenue. Never sum order totals after joining items.
CREATE OR REPLACE VIEW analytics.item_details AS
SELECT i.order_id,i.order_item_id,i.product_id,i.seller_id,i.price,i.freight_value,
       p.product_weight_g,p.volume_cm3,coalesce(p.product_category_name_english,'Unknown') AS product_category_name_english,
       s.seller_state,c.customer_state,o.order_status,o.purchase_time,
       CASE WHEN o.order_status='delivered' AND (o.purchase_time IS NULL OR o.delivered_at>=o.purchase_time)
            THEN (o.delivered_at::date > o.promised_date)::integer END AS sql_is_late
FROM staging.order_items i
LEFT JOIN staging.orders o USING(order_id)
LEFT JOIN staging.customers c USING(customer_id)
LEFT JOIN staging.products p USING(product_id)
LEFT JOIN staging.sellers s USING(seller_id);

CREATE OR REPLACE VIEW analytics.customer_summary AS
SELECT c.customer_unique_id,count(*) AS delivered_orders,
       sum(o.product_revenue) AS sales_brl,min(o.purchase_time) AS first_purchase,
       max(o.purchase_time) AS last_purchase,count(*)>1 AS is_repeat_customer
FROM analytics.order_summary o JOIN staging.customers c USING(customer_id)
WHERE o.order_status='delivered' AND nullif(trim(c.customer_unique_id),'') IS NOT NULL
GROUP BY c.customer_unique_id;

CREATE OR REPLACE VIEW analytics.category_performance AS
SELECT product_category_name_english,count(*) AS units_sold,
       count(DISTINCT order_id) AS orders,sum(price) AS sales_brl,sum(freight_value) AS freight_brl
FROM analytics.item_details WHERE order_status='delivered' GROUP BY 1;

-- Count a multi-seller order once per participating seller. Delay attribution is descriptive.
CREATE OR REPLACE VIEW analytics.seller_performance AS
WITH by_order AS (
    SELECT seller_id,order_id,max(seller_state) AS seller_state,sum(price) AS sales_brl,
           max(sql_is_late) AS late_flag
    FROM analytics.item_details WHERE order_status='delivered' AND seller_id IS NOT NULL
    GROUP BY seller_id,order_id
)
SELECT seller_id,max(seller_state) AS seller_state,count(*) AS orders,sum(sales_brl) AS sales_brl,
       count(late_flag) AS eligible_orders,count(*) FILTER(WHERE late_flag=1) AS late_orders,
       avg(late_flag) AS late_rate,dense_rank() OVER(ORDER BY sum(sales_brl) DESC NULLS LAST) AS sales_rank
FROM by_order GROUP BY seller_id;

CREATE OR REPLACE VIEW analytics.monthly_performance AS
SELECT purchase_month,count(*) AS orders,
       count(*) FILTER(WHERE order_status='delivered') AS delivered_orders,
       sum(product_revenue) FILTER(WHERE order_status='delivered') AS sales_brl,
       avg(product_revenue) FILTER(WHERE order_status='delivered') AS avg_order_brl,
       avg(elapsed_days) AS avg_delivery_days,avg(sql_is_late) AS late_rate,
       avg((order_status='canceled')::int) AS cancellation_rate
FROM analytics.order_summary WHERE purchase_month IS NOT NULL GROUP BY 1;

CREATE OR REPLACE VIEW analytics.state_performance AS
SELECT c.customer_state,count(*) AS delivered_orders,count(DISTINCT c.customer_unique_id) AS customers,
       count(o.sql_is_late) AS eligible_orders,avg(o.sql_is_late) AS late_rate,
       avg(o.elapsed_days) AS avg_delivery_days,avg(o.total_freight) AS avg_freight_brl,
       sum(o.product_revenue) AS sales_brl
FROM analytics.order_summary o LEFT JOIN staging.customers c USING(customer_id)
WHERE o.order_status='delivered' GROUP BY c.customer_state;
COMMIT;
SELECT * FROM analytics.order_summary LIMIT 5;
