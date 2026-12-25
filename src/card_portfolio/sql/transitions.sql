-- Where a card is three months later. "no_record" keeps cards that drop out of the file.
WITH moves AS (
    SELECT a.state AS from_state, COALESCE(b.state, 'no_record') AS to_state
    FROM card_month a
    LEFT JOIN card_month b ON b.card_id = a.card_id AND b.month = a.month + 3
    WHERE a.month BETWEEN {first} AND {last} AND a.state <> 'closed'
)
SELECT from_state, to_state, COUNT(*) AS card_months,
       COUNT(*) / SUM(COUNT(*)) OVER (PARTITION BY from_state) AS share
FROM moves
GROUP BY from_state, to_state
ORDER BY from_state, share DESC
