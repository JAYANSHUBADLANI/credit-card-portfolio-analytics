SELECT
    month,
    COUNT(*)                                                       AS open_cards,
    AVG(CASE WHEN drawn > 0 THEN 1.0 ELSE 0 END)                   AS drawing_rate,
    AVG(CASE WHEN state IN ('dormant', 'not_activated') THEN 1.0 ELSE 0 END) AS idle_rate,
    SUM(balance) / SUM(credit_limit)                               AS utilisation,
    SUM(drawn_atm) / SUM(drawn)                                    AS atm_share,
    AVG(CASE WHEN dpd >= 30 THEN 1.0 ELSE 0 END)                   AS dpd30_rate
FROM card_month
WHERE state <> 'closed' AND month <= {snapshot}
GROUP BY month
ORDER BY month
