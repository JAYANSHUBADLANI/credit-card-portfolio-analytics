-- First drawing by months on file (Kaplan-Meier). Cards still unused when their history
-- ends, or when they close, leave the risk set instead of counting as failures.
-- A card already carrying a balance on its first row was used before we first saw it, so it is out.
WITH eligible AS (
    SELECT card_id FROM card_month
    WHERE months_on_file = 0 AND NOT history_cut AND (balance <= 0 OR drawn > 0)
),
card AS (
    SELECT m.card_id,
           MIN(CASE WHEN m.drawn > 0 THEN m.months_on_file END) AS first_draw,
           MIN(CASE WHEN m.state = 'closed' THEN m.months_on_file END) AS closed_at,
           MAX(m.months_on_file) + 1 AS last_seen
    FROM card_month m JOIN eligible USING (card_id)
    WHERE m.month <= {snapshot}
    GROUP BY m.card_id
),
spell AS (
    SELECT card_id,
           COALESCE(first_draw, LEAST(COALESCE(closed_at, last_seen), last_seen)) AS t,
           CASE WHEN first_draw IS NOT NULL
                 AND first_draw <= COALESCE(closed_at, first_draw) THEN 1 ELSE 0 END AS event
    FROM card
),
grid AS (SELECT EXPLODE(SEQUENCE(0, 24)) AS k)
SELECT
    k AS months_on_file,
    SUM(CASE WHEN t > k OR (t = k AND event = 1) THEN 1 ELSE 0 END) AS at_risk,
    SUM(CASE WHEN t = k AND event = 1 THEN 1 ELSE 0 END)            AS first_draws
FROM grid CROSS JOIN spell
GROUP BY k
ORDER BY k
