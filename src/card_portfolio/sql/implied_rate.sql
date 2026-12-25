-- Is the implied charge a believable monthly rate? Checked where it should be cleanest:
-- a carried balance, no new drawings, not past due.
SELECT
    CASE WHEN prev_balance < 50000 THEN '1. 10k to 50k'
         WHEN prev_balance < 150000 THEN '2. 50k to 150k'
         WHEN prev_balance < 300000 THEN '3. 150k to 300k'
         ELSE '4. over 300k' END                                      AS balance_band,
    COUNT(*)                                                          AS card_months,
    PERCENTILE(implied_charge / prev_balance, 0.25)                   AS rate_p25,
    PERCENTILE(implied_charge / prev_balance, 0.50)                   AS rate_median,
    PERCENTILE(implied_charge / prev_balance, 0.75)                   AS rate_p75,
    SUM(implied_charge) / SUM(prev_balance)                           AS rate_pooled,
    SUM(implied_charge_alt) / SUM(prev_balance)                       AS rate_pooled_alt
FROM card_month
WHERE prev_balance >= 10000 AND drawn = 0 AND dpd = 0 AND month <= {snapshot}
GROUP BY 1 ORDER BY 1
