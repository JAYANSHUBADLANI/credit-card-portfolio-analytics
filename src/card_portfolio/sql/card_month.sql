-- One row per card and month, with what the card did recently and a usage state.
-- Windows are RANGE on the month number, so a missing month is not silently skipped over.
WITH history AS (
    SELECT
        *,
        MIN(month) OVER card                                   AS first_month,
        MAX(CASE WHEN drawn > 0 THEN 1 ELSE 0 END) OVER last3  AS drew_l3m,
        SUM(CASE WHEN drawn > 0 THEN 1 ELSE 0 END) OVER last3  AS draw_months_l3m,
        MAX(CASE WHEN drawn > 0 OR balance > 0 THEN 1 ELSE 0 END) OVER to_date AS used_to_date,
        MAX(balance) OVER prior_month                          AS prev_balance,
        MAX(CASE WHEN dpd >= 90 THEN 1 ELSE 0 END) OVER to_date AS ever_90dpd,
        MAX(CASE WHEN dpd >= 90 THEN 1 ELSE 0 END) OVER before AS ever_90dpd_before
    FROM card_month_clean
    WINDOW
        card        AS (PARTITION BY card_id),
        last3       AS (PARTITION BY card_id ORDER BY month RANGE BETWEEN 2 PRECEDING AND CURRENT ROW),
        prior_month AS (PARTITION BY card_id ORDER BY month RANGE BETWEEN 1 PRECEDING AND 1 PRECEDING),
        to_date     AS (PARTITION BY card_id ORDER BY month RANGE BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW),
        before      AS (PARTITION BY card_id ORDER BY month RANGE BETWEEN UNBOUNDED PRECEDING AND 1 PRECEDING)
)
SELECT
    card_id, customer_id, month, status, balance, prev_balance, credit_limit,
    drawn, drawn_atm, drawn_pos, drawn_other, drawings, paid, paid_alt, min_due, dpd,
    draw_months_l3m,
    first_month,
    month - first_month                       AS months_on_file,
    first_month = {oldest_month}              AS history_cut,
    -- Balance growth that drawings and payments do not explain: interest, fees, insurance.
    -- Null when the previous month is missing. Zero when there was nothing to charge for:
    -- the file reports some payments on cards with no balance and no drawings.
    CASE WHEN prev_balance <= 0 AND balance <= 0 AND drawn = 0 THEN 0
         ELSE balance - prev_balance - drawn + paid END     AS implied_charge,
    CASE WHEN prev_balance <= 0 AND balance <= 0 AND drawn = 0 THEN 0
         ELSE balance - prev_balance - drawn + paid_alt END AS implied_charge_alt,
    CASE WHEN ever_90dpd = 1 AND COALESCE(ever_90dpd_before, 0) = 0
         THEN GREATEST(balance, 0) ELSE 0 END AS balance_at_first_90dpd,
    CASE
        WHEN status NOT IN ('Active', 'Signed') OR credit_limit <= 0 THEN 'closed'
        -- A card whose history starts at the edge of the file may have been used earlier.
        WHEN used_to_date = 0 AND first_month > {oldest_month}       THEN 'not_activated'
        WHEN drew_l3m = 0 AND balance <= 0                           THEN 'dormant'
        WHEN drew_l3m = 0                                            THEN 'paying_down'
        WHEN balance <= 0 OR (prev_balance > 0 AND paid >= prev_balance) THEN 'transactor'
        ELSE 'revolver'
    END AS state
FROM history
