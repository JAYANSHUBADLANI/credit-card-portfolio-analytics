-- Cards that started (or restarted) drawing with no campaign on record, and what they were
-- worth over the next 12 months. First such event per card inside the window.
WITH lagged AS (
    SELECT card_id, month, drawn, months_on_file,
           CASE WHEN LAG(month) OVER w = month - 1 THEN LAG(state) OVER w END AS state_before
    FROM card_month
    WINDOW w AS (PARTITION BY card_id ORDER BY month)
),
event AS (
    SELECT card_id,
           CASE state_before WHEN 'not_activated' THEN 'activate' ELSE 'reactivate' END AS play,
           MIN(month) AS t0
    FROM lagged
    WHERE drawn > 0 AND month BETWEEN {first} AND {last}
      AND ((state_before = 'not_activated' AND months_on_file >= 3) OR state_before = 'dormant')
    GROUP BY 1, 2
)
SELECT e.play, e.card_id,
       SUM(COALESCE(m.implied_charge, 0))     AS charges,
       SUM(COALESCE(m.implied_charge_alt, 0)) AS charges_alt,
       SUM(m.drawn_pos)                       AS drawn_pos,
       SUM(GREATEST(m.balance, 0))            AS balance_months,
       SUM(m.balance_at_first_90dpd)          AS balance_90dpd,
       COALESCE(MAX(CASE WHEN m.month = e.t0 + 11 THEN m.state END), 'no_record') AS state_12m
FROM event e JOIN card_month m ON m.card_id = e.card_id AND m.month BETWEEN e.t0 AND e.t0 + 11
GROUP BY e.play, e.card_id
