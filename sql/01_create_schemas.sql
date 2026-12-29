-- 01 | Connect to supply_chain_db before running. No database or data is dropped.
-- Run 01, load the nine Olist CSVs into raw, then run 02 through 05.
-- Existing pandas-created tables are kept. For pgAdmin import use UTF-8,
-- CSV, comma delimiter, header on and double quotes for quote and escape.
-- Tables below follow the original CSV column order. ZIP prefixes are text.
BEGIN;
CREATE SCHEMA IF NOT EXISTS raw;
CREATE SCHEMA IF NOT EXISTS staging;
CREATE SCHEMA IF NOT EXISTS analytics;
CREATE SCHEMA IF NOT EXISTS ml;

-- olist_orders_dataset.csv
CREATE TABLE IF NOT EXISTS raw.orders (
    order_id text, customer_id text, order_status text,
    order_purchase_timestamp text, order_approved_at text,
    order_delivered_carrier_date text, order_delivered_customer_date text,
    order_estimated_delivery_date text
);
-- olist_order_items_dataset.csv
CREATE TABLE IF NOT EXISTS raw.order_items (
    order_id text, order_item_id integer, product_id text, seller_id text,
    shipping_limit_date text, price numeric(16,2), freight_value numeric(16,2)
);
-- olist_customers_dataset.csv
CREATE TABLE IF NOT EXISTS raw.customers (
    customer_id text, customer_unique_id text, customer_zip_code_prefix text,
    customer_city text, customer_state text
);
-- olist_products_dataset.csv. Olist spells these two fields "lenght".
CREATE TABLE IF NOT EXISTS raw.products (
    product_id text, product_category_name text, product_name_lenght numeric,
    product_description_lenght numeric, product_photos_qty numeric,
    product_weight_g numeric, product_length_cm numeric,
    product_height_cm numeric, product_width_cm numeric
);
-- olist_sellers_dataset.csv
CREATE TABLE IF NOT EXISTS raw.sellers (
    seller_id text, seller_zip_code_prefix text, seller_city text, seller_state text
);
-- olist_order_payments_dataset.csv
CREATE TABLE IF NOT EXISTS raw.order_payments (
    order_id text, payment_sequential integer, payment_type text,
    payment_installments integer, payment_value numeric(16,2)
);
-- olist_order_reviews_dataset.csv
CREATE TABLE IF NOT EXISTS raw.order_reviews (
    review_id text, order_id text, review_score integer, review_comment_title text,
    review_comment_message text, review_creation_date text, review_answer_timestamp text
);
-- olist_geolocation_dataset.csv
CREATE TABLE IF NOT EXISTS raw.geolocation (
    geolocation_zip_code_prefix text, geolocation_lat double precision,
    geolocation_lng double precision, geolocation_city text, geolocation_state text
);
-- product_category_name_translation.csv
CREATE TABLE IF NOT EXISTS raw.product_category_name_translation (
    product_category_name text, product_category_name_english text
);
COMMIT;

-- Once views exist, refresh the raw rows in place. pandas if_exists='replace'
-- tries to drop tables and will conflict with dependent views.
SELECT table_name FROM information_schema.tables
WHERE table_schema='raw' ORDER BY table_name;
