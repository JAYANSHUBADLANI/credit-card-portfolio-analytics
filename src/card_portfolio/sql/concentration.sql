-- How much of the last 12 months of charges comes from the top cards.
WITH card AS (
    SELECT card_id, SUM(COALESCE(implied_charge, 0)) AS charges
    FROM card_month
    WHERE month BETWEEN {snapshot} - 11 AND {snapshot}
      AND card_id IN (SELECT card_id FROM card_month WHERE month = {snapshot} AND state <> 'closed')
    GROUP BY card_id
),
ranked AS (SELECT *, NTILE(10) OVER (ORDER BY charges DESC, card_id) AS decile FROM card)
SELECT decile, COUNT(*) AS cards, SUM(charges) AS charges_12m,
       SUM(charges) / SUM(SUM(charges)) OVER () AS charge_share
FROM ranked GROUP BY decile ORDER BY decile
