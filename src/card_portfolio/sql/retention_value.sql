-- Spending cards 15 months back: 12 month value of those that lapsed in the first 3 months
-- against those that kept drawing.
WITH outcome AS (
    SELECT o.card_id, o.month AS t, o.state, o.draw_months_l3m, o.balance / o.credit_limit AS utilisation,
           o.credit_limit,
           COUNT(CASE WHEN m.month <= o.month + 3 THEN 1 END) AS seen,
           MAX(CASE WHEN m.month <= o.month + 3 AND m.drawn > 0 THEN 1 ELSE 0 END) AS kept_drawing,
           SUM(COALESCE(m.implied_charge, 0))     AS charges,
           SUM(COALESCE(m.implied_charge_alt, 0)) AS charges_alt,
           SUM(m.drawn_pos)                       AS drawn_pos,
           SUM(GREATEST(m.balance, 0))            AS balance_months,
           SUM(m.balance_at_first_90dpd)          AS balance_90dpd
    FROM card_month o JOIN card_month m ON m.card_id = o.card_id AND m.month BETWEEN o.month + 1 AND o.month + 12
    WHERE o.month = {observe} AND o.state IN ('revolver', 'transactor')
    GROUP BY 1, 2, 3, 4, 5, 6
)
SELECT * FROM outcome WHERE seen = 3
