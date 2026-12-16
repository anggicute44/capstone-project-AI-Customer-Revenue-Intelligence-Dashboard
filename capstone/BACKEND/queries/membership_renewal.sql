-- Membership and renewal reporting uses source membership attributes only.
-- No expiry, renewal eligibility, propensity, value, or decision threshold is
-- inferred from churn, spend, membership status, or consent.

-- KPI: Membership renewal summary
SELECT
    (SELECT count(*) FROM crm_customers) AS total_customers,
    (
        SELECT count(*) FROM crm_customers
        WHERE membership_status = 'Active'
    ) AS active_memberships,
    (
        SELECT count(*) FROM crm_customers
        WHERE membership_status = 'Inactive'
    ) AS inactive_memberships,
    (SELECT count(*) FROM membership_history) AS membership_history_records,
    (
        SELECT count(*) FROM membership_history
        WHERE is_current IS TRUE
    ) AS current_membership_records,
    (
        SELECT count(*) FROM membership_history
        WHERE is_current IS TRUE AND end_date IS NOT NULL
    ) AS current_records_with_expiry,
    (
        SELECT count(*) FROM membership_history
        WHERE is_current IS TRUE AND end_date IS NULL
    ) AS current_records_without_expiry,
    (
        SELECT count(*) FROM membership_history
        WHERE is_current IS TRUE AND end_date < CURRENT_DATE
    ) AS expired_current_memberships,
    (
        SELECT count(*) FROM membership_history
        WHERE is_current IS TRUE AND end_date >= CURRENT_DATE
    ) AS upcoming_current_memberships;

-- API query: Membership and renewal directory
WITH current_membership AS (
    SELECT
        customer_id,
        count(*) AS current_record_count,
        CASE WHEN count(*) = 1 THEN max(membership_tier) END
            AS current_membership_tier,
        CASE WHEN count(*) = 1 THEN max(effective_date) END
            AS membership_start_date,
        CASE WHEN count(*) = 1 THEN max(end_date) END
            AS membership_expiry_date
    FROM membership_history
    WHERE is_current IS TRUE
    GROUP BY customer_id
),
consent_summary AS (
    SELECT
        customer_id,
        count(*) AS consent_record_count,
        CASE WHEN count(*) = 1
            THEN bool_and(consent_email) END AS consent_email,
        CASE WHEN count(*) = 1
            THEN bool_and(consent_sms) END AS consent_sms,
        CASE WHEN count(*) = 1
            THEN bool_and(consent_whatsapp) END AS consent_whatsapp,
        CASE WHEN count(*) = 1
            THEN bool_and(consent_push) END AS consent_push,
        CASE WHEN count(*) = 1
            THEN bool_and(consent_personalization) END
            AS consent_personalization
    FROM customer_consents
    GROUP BY customer_id
)
SELECT
    customers.customer_id,
    customers.full_name AS customer_name,
    customers.membership_status,
    customers.membership_tier AS crm_membership_tier,
    current_membership.current_record_count,
    current_membership.current_membership_tier,
    current_membership.membership_start_date,
    current_membership.membership_expiry_date AS expiry_date,
    CASE
        WHEN current_membership.current_record_count IS DISTINCT FROM 1
            OR current_membership.membership_expiry_date IS NULL
            THEN 'NOT_AVAILABLE'
        WHEN current_membership.membership_expiry_date < CURRENT_DATE
            THEN 'EXPIRED'
        ELSE 'UPCOMING'
    END AS expiry_status,
    CASE
        WHEN consent_summary.consent_record_count = 1 THEN 'AVAILABLE'
        WHEN consent_summary.consent_record_count > 1 THEN 'AMBIGUOUS'
        ELSE 'NOT_AVAILABLE'
    END AS consent_record_status,
    consent_summary.consent_email,
    consent_summary.consent_sms,
    consent_summary.consent_whatsapp,
    consent_summary.consent_push,
    consent_summary.consent_personalization
FROM crm_customers AS customers
LEFT JOIN current_membership USING (customer_id)
LEFT JOIN consent_summary USING (customer_id)
WHERE TRUE;

-- API query: Membership history
SELECT
    history.customer_id,
    customers.full_name AS customer_name,
    history.membership_tier,
    history.effective_date,
    history.end_date,
    history.is_current,
    history.change_reason
FROM membership_history AS history
JOIN crm_customers AS customers USING (customer_id)
WHERE TRUE;
