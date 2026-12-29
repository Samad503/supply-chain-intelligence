-- 02 | Live staging views. Raw rows stay intact and updates flow through.
-- Blank or malformed timestamps become NULL. Inputs are local timestamps.
BEGIN;
CREATE OR REPLACE FUNCTION staging.as_time(s text)
RETURNS timestamp LANGUAGE plpgsql STABLE STRICT AS $$
BEGIN
    IF trim(s) !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}([ T][0-9]{2}:[0-9]{2}(:[0-9]{2}([.][0-9]+)?)?)?$' THEN
        RETURN NULL;
    END IF;
    RETURN trim(s)::timestamp;
EXCEPTION WHEN invalid_datetime_format OR datetime_field_overflow THEN
    RETURN NULL;
END;
$$;

CREATE OR REPLACE FUNCTION staging.zip5(s text)
RETURNS text LANGUAGE sql IMMUTABLE STRICT AS $$
    SELECT CASE WHEN trim(s) ~ '^[0-9]{1,5}$' THEN lpad(trim(s),5,'0') END
$$;

CREATE OR REPLACE VIEW staging.orders AS
SELECT order_id, customer_id, lower(trim(order_status)) AS order_status,
       staging.as_time(order_purchase_timestamp::text) AS purchase_time,
       staging.as_time(order_approved_at::text) AS approved_at,
       staging.as_time(order_delivered_carrier_date::text) AS carrier_at,
       staging.as_time(order_delivered_customer_date::text) AS delivered_at,
       staging.as_time(order_estimated_delivery_date::text)::date AS promised_date
FROM raw.orders;

CREATE OR REPLACE VIEW staging.customers AS
SELECT customer_id, customer_unique_id, staging.zip5(customer_zip_code_prefix::text) AS zip_prefix,
       trim(customer_city) AS customer_city, upper(trim(customer_state)) AS customer_state
FROM raw.customers;

CREATE OR REPLACE VIEW staging.sellers AS
SELECT seller_id, staging.zip5(seller_zip_code_prefix::text) AS zip_prefix,
       trim(seller_city) AS seller_city, upper(trim(seller_state)) AS seller_state
FROM raw.sellers;

CREATE OR REPLACE VIEW staging.categories AS
SELECT product_category_name, min(nullif(trim(product_category_name_english),'')) AS english
FROM raw.product_category_name_translation GROUP BY product_category_name;

CREATE OR REPLACE VIEW staging.products AS
SELECT p.product_id, p.product_category_name,
       coalesce(t.english,nullif(trim(p.product_category_name),''),'Unknown') AS product_category_name_english,
       p.product_weight_g, p.product_length_cm * p.product_height_cm * p.product_width_cm AS volume_cm3
FROM raw.products p LEFT JOIN staging.categories t USING(product_category_name);

CREATE OR REPLACE VIEW staging.order_items AS
SELECT order_id, order_item_id, product_id, seller_id,
       staging.as_time(shipping_limit_date::text) AS shipping_limit,
       price, freight_value
FROM raw.order_items;

CREATE OR REPLACE VIEW staging.order_payments AS
SELECT order_id, payment_sequential, lower(trim(payment_type)) AS payment_type,
       payment_installments, payment_value FROM raw.order_payments;

CREATE OR REPLACE VIEW staging.order_reviews AS
SELECT review_id, order_id, CASE WHEN review_score BETWEEN 1 AND 5 THEN review_score END AS review_score,
       staging.as_time(review_creation_date::text) AS created_at
FROM raw.order_reviews;

-- ZIP codes repeat. Aggregate before joining to avoid multiplying sales rows.
CREATE OR REPLACE VIEW staging.geolocation AS
SELECT staging.zip5(geolocation_zip_code_prefix::text) AS zip_prefix,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY geolocation_lat) AS latitude,
       percentile_cont(0.5) WITHIN GROUP (ORDER BY geolocation_lng) AS longitude
FROM raw.geolocation
WHERE geolocation_lat BETWEEN -90 AND 90 AND geolocation_lng BETWEEN -180 AND 180
  AND staging.zip5(geolocation_zip_code_prefix::text) IS NOT NULL
GROUP BY 1;
COMMIT;
SELECT order_status, count(*) AS orders FROM staging.orders GROUP BY 1 ORDER BY 2 DESC;
