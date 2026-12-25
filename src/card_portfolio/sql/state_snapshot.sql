-- Portfolio at the snapshot month, with the 12 months ending there.
WITH snap AS (
    SELECT card_id, state, balance, credit_limit FROM card_month WHERE month = {snapshot}
),
year AS (
    SELECT card_id,
           SUM(implied_charge) AS charges, SUM(implied_charge_alt) AS charges_alt,
           SUM(drawn) AS drawn, SUM(drawn_atm) AS drawn_atm, SUM(drawn_pos) AS drawn_pos
    FROM card_month WHERE month BETWEEN {snapshot} - 11 AND {snapshot}
    GROUP BY card_id
)
SELECT
    s.state,
    COUNT(*)                                             AS cards,
    COUNT(*) / SUM(COUNT(*)) OVER ()                     AS card_share,
    SUM(s.credit_limit)                                  AS credit_limit,
    SUM(s.balance)                                       AS balance,
    SUM(s.balance) / NULLIF(SUM(s.credit_limit), 0)      AS utilisation,
    SUM(y.drawn)                                         AS drawn_12m,
    SUM(y.drawn_atm) / NULLIF(SUM(y.drawn), 0)           AS atm_share,
    SUM(y.drawn_pos) / NULLIF(SUM(y.drawn), 0)           AS pos_share,
    SUM(y.charges)                                       AS charges_12m,
    SUM(y.charges_alt)                                   AS charges_alt_12m,
    SUM(y.charges) / SUM(SUM(y.charges)) OVER ()         AS charge_share
FROM snap s JOIN year y USING (card_id)
GROUP BY s.state
ORDER BY cards DESC
