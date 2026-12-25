-- One row per spending card and observation month. Features look back from the observation
-- month, the outcome looks only forward.
WITH base AS (
    SELECT
        card_id, customer_id, month, state, months_on_file, history_cut, credit_limit, balance,
        draw_months_l3m,
        SUM(CASE WHEN drawn > 0 THEN 1 ELSE 0 END) OVER l6   AS draw_months_l6m,
        SUM(CASE WHEN drawn > 0 THEN 1 ELSE 0 END) OVER l12  AS draw_months_l12m,
        month - MAX(CASE WHEN drawn > 0 THEN month END) OVER l3 AS months_since_draw,
        SUM(drawn) OVER l3                                   AS drawn_l3m,
        SUM(drawn) OVER l12                                  AS drawn_l12m,
        SUM(drawings) OVER l3                                AS drawings_l3m,
        SUM(drawn_atm) OVER l6 / SUM(drawn) OVER l6          AS atm_share_l6m,
        SUM(paid) OVER l3                                    AS paid_l3m,
        SUM(min_due) OVER l3                                 AS min_due_l3m,
        MAX(dpd) OVER l6                                     AS max_dpd_l6m,
        AVG(balance) OVER l6                                 AS avg_balance_l6m,
        MIN(credit_limit) OVER l6                            AS min_limit_l6m,
        COUNT(*) OVER ahead                                  AS months_ahead,
        SUM(CASE WHEN drawn > 0 THEN 1 ELSE 0 END) OVER ahead AS draw_months_ahead,
        MAX(CASE WHEN state = 'closed' THEN 1 ELSE 0 END) OVER ahead AS closes_ahead
    FROM card_month
    WINDOW
        l3    AS (PARTITION BY card_id ORDER BY month RANGE BETWEEN 2 PRECEDING AND CURRENT ROW),
        l6    AS (PARTITION BY card_id ORDER BY month RANGE BETWEEN 5 PRECEDING AND CURRENT ROW),
        l12   AS (PARTITION BY card_id ORDER BY month RANGE BETWEEN 11 PRECEDING AND CURRENT ROW),
        ahead AS (PARTITION BY card_id ORDER BY month RANGE BETWEEN 1 FOLLOWING AND {outcome} FOLLOWING)
)
SELECT
    card_id, customer_id, month, state, closes_ahead, months_ahead, balance, draw_months_l3m,
    CASE WHEN draw_months_ahead = 0 THEN 1D ELSE 0D END        AS lapsed,
    CAST(draw_months_l3m AS DOUBLE)                              AS f_draw_months_l3m,
    CAST(draw_months_l6m AS DOUBLE)                              AS f_draw_months_l6m,
    CAST(draw_months_l12m AS DOUBLE)                             AS f_draw_months_l12m,
    CAST(months_since_draw AS DOUBLE)                            AS f_months_since_draw,
    LN(1 + drawn_l3m)                                            AS f_log_drawn_l3m,
    drawn_l3m / NULLIF(drawn_l12m, 0)                            AS f_recent_draw_share,
    LN(1 + drawings_l3m)                                         AS f_log_drawings_l3m,
    COALESCE(atm_share_l6m, 0)                                   AS f_atm_share_l6m,
    LEAST(GREATEST(balance / credit_limit, 0), 2)                AS f_utilisation,
    LEAST(GREATEST((balance - avg_balance_l6m) / credit_limit, -2), 2) AS f_utilisation_change,
    LN(credit_limit)                                             AS f_log_limit,
    CASE WHEN min_limit_l6m < credit_limit THEN 1D ELSE 0D END AS f_limit_raised_l6m,
    LEAST(paid_l3m / GREATEST(min_due_l3m, 1), 20)               AS f_paid_to_min_due,
    LN(1 + GREATEST(max_dpd_l6m, 0))                             AS f_log_max_dpd_l6m,
    LN(1 + months_on_file)                                       AS f_log_months_on_file,
    CASE WHEN history_cut THEN 1D ELSE 0D END                  AS f_history_cut,
    CASE WHEN state = 'revolver' THEN 1D ELSE 0D END           AS f_revolver
FROM base
WHERE state IN ('revolver', 'transactor') AND draw_months_l3m > 0 AND month IN ({months})
