-- 05 | Read-only checks. REVIEW flags exceptions for investigation.
-- Missing reviews, untranslated categories or payment differences can be legitimate.
-- Key checks count groups. Row checks count records. Reconciliation checks flag 0 or 1.
WITH checks(label,issues) AS (
    SELECT 'Missing core tables (empty)',count(*) FROM (VALUES
        (NOT EXISTS(SELECT FROM raw.orders)),(NOT EXISTS(SELECT FROM raw.order_items)),
        (NOT EXISTS(SELECT FROM raw.customers)),(NOT EXISTS(SELECT FROM raw.sellers)),
        (NOT EXISTS(SELECT FROM raw.products)),(NOT EXISTS(SELECT FROM raw.order_reviews)),
        (NOT EXISTS(SELECT FROM raw.order_payments)),(NOT EXISTS(SELECT FROM raw.product_category_name_translation))
    ) AS empty_tables(is_empty) WHERE is_empty
    UNION ALL SELECT 'Invalid order keys',count(*) FROM
        (SELECT order_id FROM raw.orders GROUP BY 1 HAVING count(*)>1 OR nullif(trim(order_id),'') IS NULL) q
    UNION ALL SELECT 'Invalid item keys',count(*) FROM
        (SELECT order_id,order_item_id FROM raw.order_items GROUP BY 1,2
         HAVING count(*)>1 OR order_id IS NULL OR order_item_id IS NULL) q
    UNION ALL SELECT 'Invalid customer keys',count(*) FROM
        (SELECT customer_id FROM raw.customers GROUP BY 1 HAVING count(*)>1 OR customer_id IS NULL) q
    UNION ALL SELECT 'Invalid product keys',count(*) FROM
        (SELECT product_id FROM raw.products GROUP BY 1 HAVING count(*)>1 OR product_id IS NULL) q
    UNION ALL SELECT 'Invalid seller keys',count(*) FROM
        (SELECT seller_id FROM raw.sellers GROUP BY 1 HAVING count(*)>1 OR seller_id IS NULL) q
    UNION ALL SELECT 'Repeated payment sequence',count(*) FROM
        (SELECT order_id,payment_sequential FROM raw.order_payments GROUP BY 1,2 HAVING count(*)>1) q
    UNION ALL SELECT 'Repeated category translation',count(*) FROM
        (SELECT product_category_name FROM raw.product_category_name_translation GROUP BY 1 HAVING count(*)>1) q
    UNION ALL SELECT 'Missing buyer identity',count(*) FROM raw.customers WHERE nullif(trim(customer_unique_id),'') IS NULL
    UNION ALL SELECT 'Order without customer',count(*) FROM raw.orders o WHERE NOT EXISTS
        (SELECT FROM raw.customers c WHERE c.customer_id=o.customer_id)
    UNION ALL SELECT 'Item without order',count(*) FROM raw.order_items i WHERE NOT EXISTS
        (SELECT FROM raw.orders o WHERE o.order_id=i.order_id)
    UNION ALL SELECT 'Item without product',count(*) FROM raw.order_items i WHERE NOT EXISTS
        (SELECT FROM raw.products p WHERE p.product_id=i.product_id)
    UNION ALL SELECT 'Item without seller',count(*) FROM raw.order_items i WHERE NOT EXISTS
        (SELECT FROM raw.sellers s WHERE s.seller_id=i.seller_id)
    UNION ALL SELECT 'Review without order',count(*) FROM raw.order_reviews r WHERE NOT EXISTS
        (SELECT FROM raw.orders o WHERE o.order_id=r.order_id)
    UNION ALL SELECT 'Payment without order',count(*) FROM raw.order_payments p WHERE NOT EXISTS
        (SELECT FROM raw.orders o WHERE o.order_id=p.order_id)
    UNION ALL SELECT 'Invalid price or freight',count(*) FROM raw.order_items
        WHERE price<0 OR freight_value<0 OR price IS NULL OR freight_value IS NULL
    UNION ALL SELECT 'Invalid payment',count(*) FROM raw.order_payments WHERE payment_value<0 OR payment_value IS NULL
    UNION ALL SELECT 'Invalid review score',count(*) FROM raw.order_reviews WHERE review_score NOT IN (1,2,3,4,5) OR review_score IS NULL
    UNION ALL SELECT 'Missing or malformed purchase timestamp',count(*) FROM staging.orders WHERE purchase_time IS NULL
    UNION ALL SELECT 'Delivered but missing dates',count(*) FROM staging.orders
        WHERE order_status='delivered' AND (delivered_at IS NULL OR promised_date IS NULL)
    UNION ALL SELECT 'Delivery or promise before purchase',count(*) FROM staging.orders
        WHERE delivered_at<purchase_time OR promised_date<purchase_time::date
    UNION ALL SELECT 'Delivered without items',count(*) FROM analytics.order_summary
        WHERE order_status='delivered' AND total_items IS NULL
    UNION ALL SELECT 'Delivered without payment',count(*) FROM analytics.order_summary
        WHERE order_status='delivered' AND total_payment IS NULL
    UNION ALL SELECT 'Delivered payment mismatch over BRL 0.01',count(*) FROM analytics.order_summary
        WHERE order_status='delivered' AND abs(round((total_payment-product_revenue-total_freight)::numeric,2))>0.01
    UNION ALL SELECT 'Order summary row count changed',
        ((SELECT count(*) FROM analytics.order_summary)<>(SELECT count(*) FROM raw.orders))::int
    UNION ALL SELECT 'Item detail row count changed',
        ((SELECT count(*) FROM analytics.item_details)<>(SELECT count(*) FROM raw.order_items))::int
    UNION ALL SELECT 'Delivered category sales differ from order sales',
        (round((SELECT sum(sales_brl) FROM analytics.category_performance)::numeric,2)
         IS DISTINCT FROM round((SELECT sum(product_revenue) FROM analytics.order_summary WHERE order_status='delivered')::numeric,2))::int
)
SELECT label AS check_name,issues,CASE WHEN issues=0 THEN 'PASS' ELSE 'REVIEW' END AS status
FROM checks ORDER BY issues DESC,label;
