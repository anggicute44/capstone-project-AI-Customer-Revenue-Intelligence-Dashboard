-- V-TEKI Customer Intelligence and Customer 360
-- Customer-level joins are kept at their source grain. Transaction totals are
-- calculated from transaction headers before joining any line-item summaries.

-- KPI: Customer overview summary
SELECT
    (SELECT count(*) FROM crm_customers) AS total_customers,
    (
        SELECT count(*)
        FROM crm_customers
        WHERE membership_status = 'Active'
    ) AS active_membership_customers,
    (
        SELECT coalesce(sum(final_amount), 0)
        FROM transactions
        WHERE status = 'Completed'
    ) AS total_completed_customer_spending,
    (
        SELECT count(DISTINCT transaction_id)
        FROM transactions
        WHERE status = 'Completed'
    ) AS completed_transactions,
    (
        SELECT avg(CLV)
        FROM hasil_clv_per_pelanggan
    ) AS average_stored_clv,
    (
        SELECT sum(CLV)
        FROM hasil_clv_per_pelanggan
    ) AS total_stored_clv;

-- KPI: Customer new registration count
SELECT count(*) AS new_customers_in_period
FROM crm_customers
WHERE TRUE;

-- KPI: Customer membership distribution
SELECT
    membership_tier,
    membership_status,
    count(*) AS customers
FROM crm_customers
GROUP BY membership_tier, membership_status
ORDER BY membership_tier, membership_status;

-- KPI: Customer acquisition trend
SELECT
    date_trunc('month', registration_date)::DATE AS registration_month,
    count(*) AS new_customers
FROM crm_customers
GROUP BY date_trunc('month', registration_date)::DATE
ORDER BY registration_month;

-- KPI: Customer churn class distribution
SELECT
    churn_pred,
    count(*) AS scored_customers,
    avg(churn_prob) AS average_churn_probability
FROM dataset_churn_predicted
GROUP BY churn_pred
ORDER BY churn_pred;

-- KPI: Customer revenue contribution
WITH customer_spend AS (
    SELECT
        customer_id,
        count(DISTINCT transaction_id) AS completed_transactions,
        sum(final_amount) AS completed_spending
    FROM transactions
    WHERE status = 'Completed'
    GROUP BY customer_id
),
overall_spend AS (
    SELECT sum(final_amount) AS total_completed_spending
    FROM transactions
    WHERE status = 'Completed'
)
SELECT
    crm_customers.customer_id,
    crm_customers.full_name AS customer_name,
    customer_spend.completed_transactions,
    customer_spend.completed_spending,
    customer_spend.completed_spending::DOUBLE
        / NULLIF(overall_spend.total_completed_spending, 0) AS revenue_contribution
FROM customer_spend
JOIN crm_customers USING (customer_id)
CROSS JOIN overall_spend
ORDER BY completed_spending DESC, crm_customers.customer_id
LIMIT 10;

-- KPI: Customer transacting customers by branch
SELECT
    branches.branch_id,
    branches.branch_name,
    count(DISTINCT transactions.customer_id) AS transacting_customers
FROM transactions
JOIN branches USING (branch_id)
WHERE transactions.status = 'Completed'
GROUP BY branches.branch_id, branches.branch_name
ORDER BY transacting_customers DESC, branches.branch_id;

-- KPI: Customer directory
WITH ranked_features AS (
    SELECT
        customer_id,
        recency,
        frequency,
        monetary,
        ntile(5) OVER (ORDER BY recency DESC, customer_id) AS recency_rank,
        ntile(5) OVER (ORDER BY frequency, customer_id) AS frequency_rank,
        ntile(5) OVER (ORDER BY monetary, customer_id) AS monetary_rank
    FROM dataset_churn_features
    WHERE recency IS NOT NULL
      AND frequency IS NOT NULL
      AND monetary IS NOT NULL
),
descriptive_rfm AS (
    SELECT
        customer_id,
        recency,
        frequency,
        monetary,
        recency_rank + frequency_rank + monetary_rank AS descriptive_rfm_score
    FROM ranked_features
),
transaction_summary AS (
    SELECT
        customer_id,
        count(DISTINCT transaction_id) AS completed_transactions,
        sum(final_amount) AS completed_spending,
        max(transaction_date) AS last_transaction_date
    FROM transactions
    WHERE status = 'Completed'
    GROUP BY customer_id
),
last_transaction AS (
    SELECT customer_id, branch_id, branch_name
    FROM (
        SELECT
            transactions.customer_id,
            transactions.branch_id,
            branches.branch_name,
            row_number() OVER (
                PARTITION BY transactions.customer_id
                ORDER BY transactions.transaction_date DESC, transactions.transaction_id DESC
            ) AS row_number
        FROM transactions
        LEFT JOIN branches USING (branch_id)
        WHERE transactions.status = 'Completed'
    ) ranked
    WHERE row_number = 1
)
SELECT
    crm_customers.customer_id,
    crm_customers.full_name AS customer_name,
    crm_customers.membership_tier,
    crm_customers.membership_status,
    crm_customers.registration_date AS customer_since,
    last_transaction.branch_id AS last_transaction_branch_id,
    last_transaction.branch_name AS last_transaction_branch,
    transaction_summary.completed_transactions,
    transaction_summary.completed_spending AS historical_spending,
    transaction_summary.last_transaction_date,
    hasil_clv_per_pelanggan.CLV AS stored_clv,
    descriptive_rfm.recency AS stored_recency,
    descriptive_rfm.frequency AS stored_frequency,
    descriptive_rfm.monetary AS stored_monetary,
    descriptive_rfm.descriptive_rfm_score,
    dataset_churn_predicted.churn_pred,
    dataset_churn_predicted.churn_prob
FROM crm_customers
LEFT JOIN transaction_summary USING (customer_id)
LEFT JOIN last_transaction USING (customer_id)
LEFT JOIN hasil_clv_per_pelanggan USING (customer_id)
LEFT JOIN descriptive_rfm USING (customer_id)
LEFT JOIN dataset_churn_predicted USING (customer_id);

-- KPI: Customer profile summary
WITH customer_spend AS (
    SELECT
        customer_id,
        count(DISTINCT transaction_id) AS completed_transactions,
        sum(final_amount) AS historical_spending,
        avg(final_amount) AS average_transaction_value,
        max(transaction_date) AS last_transaction_date
    FROM transactions
    WHERE status = 'Completed'
    GROUP BY customer_id
),
last_transaction AS (
    SELECT customer_id, branch_id, branch_name
    FROM (
        SELECT
            transactions.customer_id,
            transactions.branch_id,
            branches.branch_name,
            row_number() OVER (
                PARTITION BY transactions.customer_id
                ORDER BY transactions.transaction_date DESC, transactions.transaction_id DESC
            ) AS row_number
        FROM transactions
        LEFT JOIN branches USING (branch_id)
        WHERE transactions.status = 'Completed'
    ) ranked
    WHERE row_number = 1
),
overall_spend AS (
    SELECT sum(final_amount) AS total_completed_spending
    FROM transactions
    WHERE status = 'Completed'
)
SELECT
    crm_customers.customer_id,
    crm_customers.full_name AS customer_name,
    crm_customers.membership_tier,
    crm_customers.membership_status,
    crm_customers.registration_date AS customer_since,
    crm_customers.total_spend AS crm_recorded_total_spend,
    crm_customers.loyalty_points,
    crm_customers.validity_rule,
    crm_customers.tier_note,
    last_transaction.branch_id AS last_transaction_branch_id,
    last_transaction.branch_name AS last_transaction_branch,
    customer_spend.completed_transactions,
    customer_spend.historical_spending,
    customer_spend.average_transaction_value,
    customer_spend.last_transaction_date,
    hasil_clv_per_pelanggan.CLV AS stored_clv,
    customer_spend.historical_spending::DOUBLE
        / NULLIF(overall_spend.total_completed_spending, 0) AS revenue_contribution,
    dataset_churn_features.recency AS stored_recency,
    dataset_churn_features.frequency AS stored_frequency,
    dataset_churn_features.monetary AS stored_monetary,
    dataset_churn_predicted.churn_pred,
    dataset_churn_predicted.churn_prob
FROM crm_customers
LEFT JOIN customer_spend USING (customer_id)
LEFT JOIN last_transaction USING (customer_id)
LEFT JOIN overall_spend ON TRUE
LEFT JOIN hasil_clv_per_pelanggan USING (customer_id)
LEFT JOIN dataset_churn_features USING (customer_id)
LEFT JOIN dataset_churn_predicted USING (customer_id)
WHERE crm_customers.customer_id = ?;

-- KPI: Customer membership history
SELECT
    membership_tier,
    effective_date AS membership_start,
    end_date AS membership_end,
    is_current,
    change_reason
FROM membership_history
WHERE customer_id = ?
ORDER BY effective_date DESC NULLS LAST, is_current DESC NULLS LAST,
         membership_tier, end_date DESC NULLS LAST, change_reason;

-- KPI: Customer profile location
WITH ranked_transactions AS (
    SELECT
        branch_id,
        row_number() OVER (
            ORDER BY transaction_date DESC, transaction_id DESC
        ) AS row_number
    FROM transactions
    WHERE customer_id = ?
      AND status = 'Completed'
)
SELECT
    ranked_transactions.branch_id,
    branches.branch_name,
    branches.city,
    branches.region,
    branches.address
FROM ranked_transactions
LEFT JOIN branches USING (branch_id)
WHERE ranked_transactions.row_number = 1;

-- KPI: Customer transactions
WITH item_totals AS (
    SELECT
        transaction_id,
        sum(quantity) AS number_of_items
    FROM transaction_items
    GROUP BY transaction_id
)
SELECT
    transactions.transaction_id,
    transactions.transaction_date,
    transactions.branch_id,
    branches.branch_name,
    transactions.status AS transaction_status,
    transactions.total_amount,
    transactions.discount_amount,
    transactions.final_amount,
    coalesce(item_totals.number_of_items, 0) AS number_of_items
FROM transactions
LEFT JOIN branches USING (branch_id)
LEFT JOIN item_totals USING (transaction_id)
WHERE transactions.customer_id = ?
ORDER BY transactions.transaction_date DESC, transactions.transaction_id DESC;

-- KPI: Customer transaction items
SELECT
    transaction_items.item_type,
    transaction_items.item_code,
    transaction_items.item_name,
    CASE
        WHEN upper(transaction_items.item_type) = 'PRODUCT' THEN products.category
        WHEN upper(transaction_items.item_type) = 'SERVICE' THEN services.category
        ELSE NULL
    END AS category,
    transaction_items.quantity,
    transaction_items.unit_price,
    transaction_items.subtotal
FROM transactions
JOIN transaction_items USING (transaction_id)
LEFT JOIN products
  ON upper(transaction_items.item_type) = 'PRODUCT'
 AND products.product_id = transaction_items.item_code
LEFT JOIN services
  ON upper(transaction_items.item_type) = 'SERVICE'
 AND services.service_id = transaction_items.item_code
WHERE transactions.customer_id = ?
  AND transactions.transaction_id = ?
ORDER BY transaction_items.item_type, transaction_items.item_code, transaction_items.item_name;

-- API query: Customer transaction history headers
SELECT
    transaction_id,
    customer_id AS source_customer_id,
    transaction_date,
    branch_id,
    channel,
    payment_method,
    total_amount AS gross_amount,
    discount_amount,
    final_amount AS net_amount,
    status AS transaction_status
FROM transactions
WHERE customer_id = ?;

-- API query: Customer transaction history summary
SELECT
    count(*) AS total_transactions,
    count(*) FILTER (WHERE status = 'Completed') AS completed_transactions,
    sum(final_amount) FILTER (WHERE status = 'Completed') AS total_spending,
    avg(final_amount) FILTER (WHERE status = 'Completed') AS average_transaction_value,
    min(transaction_date) FILTER (WHERE status = 'Completed') AS first_transaction_date,
    max(transaction_date) FILTER (WHERE status = 'Completed') AS last_transaction_date
FROM transactions
WHERE customer_id = ?;

-- API query: Customer transaction status options
SELECT DISTINCT status
FROM transactions
WHERE customer_id = ?
ORDER BY status;

-- API query: Customer transaction branch options
SELECT DISTINCT transactions.branch_id, branches.branch_name
FROM transactions
LEFT JOIN branches USING (branch_id)
WHERE transactions.customer_id = ?
ORDER BY branches.branch_name NULLS LAST, transactions.branch_id;

-- API query: Customer transaction detail
SELECT
    transaction_id,
    customer_id AS original_customer_id,
    transaction_date,
    branch_id,
    branches.branch_name,
    transactions.channel,
    transactions.payment_method,
    transactions.total_amount AS gross_amount,
    transactions.discount_amount,
    transactions.final_amount AS net_amount,
    transactions.status AS transaction_status
FROM transactions
LEFT JOIN branches USING (branch_id)
WHERE customer_id = ? AND transaction_id = ?;

-- API query: Customer transaction detail items
SELECT
    transaction_items.item_type,
    transaction_items.item_code,
    transaction_items.item_name AS product_service_name,
    CASE
        WHEN upper(transaction_items.item_type) = 'PRODUCT' THEN products.category
        WHEN upper(transaction_items.item_type) = 'SERVICE' THEN services.category
        ELSE NULL
    END AS category,
    transaction_items.quantity,
    transaction_items.unit_price,
    transaction_items.subtotal AS item_subtotal
FROM transaction_items
LEFT JOIN products
  ON upper(transaction_items.item_type) = 'PRODUCT'
 AND products.product_id = transaction_items.item_code
LEFT JOIN services
  ON upper(transaction_items.item_type) = 'SERVICE'
 AND services.service_id = transaction_items.item_code
WHERE transaction_items.transaction_id = ?
ORDER BY transaction_items.item_type, transaction_items.item_code,
         transaction_items.item_name, transaction_items.quantity,
         transaction_items.unit_price, transaction_items.subtotal;

-- API query: Customer purchase history
SELECT
    upper(transaction_items.item_type) AS item_type,
    transaction_items.item_code,
    transaction_items.item_name AS product_service_name,
    CASE
        WHEN upper(transaction_items.item_type) = 'PRODUCT' THEN products.category
        WHEN upper(transaction_items.item_type) = 'SERVICE' THEN services.category
        ELSE NULL
    END AS category,
    sum(transaction_items.quantity) AS total_quantity_purchased,
    count(DISTINCT transactions.transaction_id) AS purchase_frequency,
    sum(transaction_items.subtotal) AS total_item_subtotal,
    max(transactions.transaction_date) AS last_purchase_date
FROM transactions
JOIN transaction_items USING (transaction_id)
LEFT JOIN products
  ON upper(transaction_items.item_type) = 'PRODUCT'
 AND products.product_id = transaction_items.item_code
LEFT JOIN services
  ON upper(transaction_items.item_type) = 'SERVICE'
 AND services.service_id = transaction_items.item_code
WHERE transactions.customer_id = ?
  AND transactions.status = 'Completed'
GROUP BY upper(transaction_items.item_type), transaction_items.item_code,
         transaction_items.item_name,
         CASE
             WHEN upper(transaction_items.item_type) = 'PRODUCT' THEN products.category
             WHEN upper(transaction_items.item_type) = 'SERVICE' THEN services.category
             ELSE NULL
         END;

-- API query: Customer monthly spending trend
WITH monthly AS (
    SELECT
        date_trunc('month', transaction_date)::DATE AS period_start,
        sum(final_amount) AS monthly_spending,
        count(*) AS monthly_transaction_count,
        avg(final_amount) AS average_transaction_value
    FROM transactions
    WHERE customer_id = ?
      AND status = 'Completed'
      AND TRUE
    GROUP BY date_trunc('month', transaction_date)::DATE
),
with_previous AS (
    SELECT
        monthly.*,
        lag(period_start) OVER (ORDER BY period_start) AS previous_period,
        lag(monthly_spending) OVER (ORDER BY period_start) AS previous_spending
    FROM monthly
)
SELECT
    period_start,
    monthly_spending,
    monthly_transaction_count,
    average_transaction_value,
    CASE
        WHEN period_start = previous_period + INTERVAL '1 month'
         AND previous_spending <> 0
        THEN (monthly_spending - previous_spending) / previous_spending
        ELSE NULL
    END AS spending_growth
FROM with_previous
ORDER BY period_start;

-- API query: Customer purchase behavior distribution
SELECT
    upper(transaction_items.item_type) AS item_type,
    count(*) AS line_item_count,
    count(DISTINCT transaction_items.transaction_id) AS transaction_count,
    sum(transaction_items.quantity) AS total_quantity,
    sum(transaction_items.subtotal) AS total_item_subtotal
FROM transactions
JOIN transaction_items USING (transaction_id)
WHERE transactions.customer_id = ?
  AND transactions.status = 'Completed'
GROUP BY upper(transaction_items.item_type)
ORDER BY upper(transaction_items.item_type);

-- API query: Customer purchase branch frequency
SELECT
    transactions.branch_id,
    branches.branch_name,
    count(*) AS completed_transaction_count
FROM transactions
LEFT JOIN branches USING (branch_id)
WHERE transactions.customer_id = ?
  AND transactions.status = 'Completed'
GROUP BY transactions.branch_id, branches.branch_name
ORDER BY completed_transaction_count DESC, branches.branch_name NULLS LAST,
         transactions.branch_id;

-- API query: Customer intelligence source values
WITH ranked_features AS (
    SELECT
        customer_id,
        recency,
        frequency,
        monetary,
        ntile(5) OVER (
            ORDER BY recency DESC, customer_id
        ) AS recency_quintile,
        ntile(5) OVER (
            ORDER BY frequency, customer_id
        ) AS frequency_quintile,
        ntile(5) OVER (
            ORDER BY monetary, customer_id
        ) AS monetary_quintile
    FROM dataset_churn_features
    WHERE recency IS NOT NULL
      AND frequency IS NOT NULL
      AND monetary IS NOT NULL
),
historical AS (
    SELECT
        customer_id,
        count(DISTINCT transaction_id) AS completed_transactions,
        sum(final_amount) AS historical_spending,
        avg(final_amount) AS average_transaction_value,
        min(transaction_date) AS first_transaction_date,
        max(transaction_date) AS last_transaction_date
    FROM transactions
    WHERE status = 'Completed'
    GROUP BY customer_id
),
cutoff AS (
    SELECT max(transaction_date) AS observation_cutoff
    FROM transactions
),
churn AS (
    SELECT
        customer_id,
        churn_prob,
        churn_pred
    FROM dataset_churn_predicted
)
SELECT
    historical.completed_transactions,
    historical.historical_spending,
    historical.average_transaction_value,
    historical.first_transaction_date,
    historical.last_transaction_date,
    cutoff.observation_cutoff,
    ranked_features.recency,
    ranked_features.frequency,
    ranked_features.monetary,
    ranked_features.recency_quintile,
    ranked_features.frequency_quintile,
    ranked_features.monetary_quintile,
    ranked_features.recency_quintile
        + ranked_features.frequency_quintile
        + ranked_features.monetary_quintile AS descriptive_rfm_score,
    churn.churn_prob,
    churn.churn_pred,
    hasil_clv_per_pelanggan.CLV AS stored_clv,
    hasil_clv_per_pelanggan.last_trx,
    hasil_clv_per_pelanggan.first_trx,
    hasil_clv_per_pelanggan.frequency AS clv_source_frequency,
    hasil_clv_per_pelanggan.monetary AS clv_source_monetary,
    hasil_clv_per_pelanggan.unique_products,
    hasil_clv_per_pelanggan.tenure_days,
    hasil_clv_per_pelanggan.avg_order_value,
    hasil_clv_per_pelanggan.AOV,
    hasil_clv_per_pelanggan.tenure_years,
    hasil_clv_per_pelanggan.freq_per_year
FROM crm_customers
LEFT JOIN historical USING (customer_id)
CROSS JOIN cutoff
LEFT JOIN ranked_features USING (customer_id)
LEFT JOIN churn USING (customer_id)
LEFT JOIN hasil_clv_per_pelanggan USING (customer_id)
WHERE crm_customers.customer_id = ?;

-- API query: Customer intelligence consistency
WITH actual_rfm AS (
    SELECT
        customer_id,
        date_diff(
            'day',
            max(transaction_date),
            (SELECT max(transaction_date) FROM transactions)
        ) AS recency,
        count(DISTINCT transaction_id) AS frequency,
        sum(final_amount) AS monetary
    FROM transactions
    WHERE status = 'Completed'
    GROUP BY customer_id
)
SELECT
    (SELECT count(*) FROM actual_rfm) AS customers_with_actual_rfm,
    (SELECT count(*) FROM dataset_churn_features) AS customers_with_stored_features,
    (SELECT count(*) FROM dataset_churn_predicted) AS customers_with_churn_predictions,
    (SELECT count(*) FROM hasil_clv_per_pelanggan) AS customers_with_stored_clv,
    count(*) FILTER (
        WHERE actual_rfm.recency <> features.recency
           OR actual_rfm.frequency <> features.frequency
           OR actual_rfm.monetary <> features.monetary
    ) AS rfm_mismatches,
    count(*) FILTER (
        WHERE predicted.churn_prob IS NULL
           OR predicted.churn_pred IS NULL
    ) AS churn_output_incomplete,
    count(*) FILTER (
        WHERE abs(features.churn_probability - predicted.churn_prob) > 1e-12
    ) AS churn_feature_prediction_mismatches,
    count(*) FILTER (
        WHERE features.churn_prediction IS DISTINCT FROM predicted.churn_pred
    ) AS churn_class_mismatches,
    count(*) FILTER (
        WHERE clv.CLV IS NULL
    ) AS clv_missing
FROM actual_rfm
LEFT JOIN dataset_churn_features features USING (customer_id)
LEFT JOIN dataset_churn_predicted predicted USING (customer_id)
LEFT JOIN hasil_clv_per_pelanggan clv USING (customer_id);

-- KPI: Customer purchased products
SELECT
    products.product_id,
    products.product_name,
    products.category,
    sum(transaction_items.quantity) AS quantity_purchased,
    sum(transaction_items.subtotal) AS total_spending,
    max(transactions.transaction_date) AS last_purchased
FROM transactions
JOIN transaction_items USING (transaction_id)
JOIN products
  ON products.product_id = transaction_items.item_code
WHERE transactions.customer_id = ?
  AND transactions.status = 'Completed'
  AND upper(transaction_items.item_type) = 'PRODUCT'
GROUP BY products.product_id, products.product_name, products.category
ORDER BY total_spending DESC, products.product_id;

-- KPI: Customer interactions
SELECT
    'CAMPAIGN' AS interaction_type,
    campaign_history.exposure_date AS interaction_date,
    campaign_history.campaign_name AS activity,
    campaign_history.channel,
    campaign_history.responded,
    campaign_history.converted
FROM campaign_history
WHERE campaign_history.customer_id = ?
UNION ALL
SELECT
    'DIGITAL' AS interaction_type,
    digital_interactions.activity_date AS interaction_date,
    digital_interactions.activity_type AS activity,
    digital_interactions.channel,
    NULL::BOOLEAN AS responded,
    NULL::BOOLEAN AS converted
FROM digital_interactions
WHERE digital_interactions.customer_id = ?
ORDER BY interaction_date DESC, interaction_type, channel;

-- KPI: CRM customer private profile
SELECT
    crm_customers.customer_id,
    crm_customers.phone,
    crm_customers.email,
    crm_customers.birth_date,
    crm_customers.gender,
    crm_customers.city
FROM crm_customers
WHERE crm_customers.customer_id = ?;

-- KPI: CRM customer consent
SELECT
    consent_email,
    consent_sms,
    consent_whatsapp,
    consent_push,
    consent_personalization
FROM customer_consents
WHERE customer_id = ?;

-- KPI: CRM customer complaints
SELECT
    ticket_id,
    category,
    opened_date,
    resolved_date,
    status,
    priority
FROM complaints
WHERE customer_id = ?
ORDER BY opened_date DESC, ticket_id;

-- KPI: CRM customer source identities
SELECT source_system, source_id, registered_at
FROM customer_identities
WHERE customer_id = ?
ORDER BY source_system, source_id;
