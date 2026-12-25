# Credit card portfolio analytics

[![tests](https://github.com/JAYANSHUBADLANI/credit-card-portfolio-analytics/actions/workflows/tests.yml/badge.svg)](https://github.com/JAYANSHUBADLANI/credit-card-portfolio-analytics/actions/workflows/tests.yml)

A card book has a limited budget for contacting customers. Should it go to people who never used
their card, people who stopped, or people who are about to stop? I worked that out on a real panel
of 104,307 cards and 3.84 million card-months, using PySpark, SQL and a lapse model.

**Answer: go after never used cards first.** At the same response rate, one contact is worth 2.4
times as much there as on an active card at risk of lapsing. The order of the three actions holds
in all three scenarios I ran. The amounts move a lot and rest on assumptions, listed below.

![Share of cards and charges by state](reports/figures/states.png)

## What the portfolio looks like

Of 100,355 cards at the snapshot month, 72,288 are open. Among the open ones:

- **48% are idle.** 32% were never used and 16% were used once but are now dormant. The never used
  cards hold 27% of all open credit limit.
- **Income is concentrated.** The top 20% of open cards bring in 76% of the last 12 months of charges.
- **It is mostly a cash card.** Over the full history 65% of the amount drawn came from ATMs and 32%
  from purchases. The ATM share is falling: 57% to 47% over the last 12 months of the panel.
- **First use happens early or not at all.** 58% of cards are used within three months of appearing,
  and only 72% within 25 months.

![Activation curve](reports/figures/activation.png)

Never used cards do not wake up by themselves often. Over any three months, 9% start drawing and 86%
stay unused. For dormant cards it is 7% and 85%.

## Finding the charges

The file has no interest or fee column. It does have balances, drawings and payments, so charges can
be recovered as the part of balance growth that nothing else explains:

```
implied charge = balance - previous balance - drawings + payments
```

On cards carrying a balance of 10,000 or more, with no new drawings and nothing past due, the median comes out
between 3.4% and 4.4% a month across four balance bands. This covers interest, fees and insurance
together, so it is not an interest rate.

There are two payment columns and they disagree. My first version used `AMT_PAYMENT_TOTAL_CURRENT`,
and the lowest tenth of cards ended up with negative yearly charges worth 7% of the total. Following
single cards month by month showed that column leaves out part of each payment. With
`AMT_PAYMENT_CURRENT` the balances add up and the leftover drops to 1%. The other column stays in the
code as the low case.

## Which cards are about to lapse

Lapse means a card that drew in the last three months makes no drawing in the next three. The model
trains on 71,319 observations from 70% of customers and is tested on 9,220 cards belonging to the
other customers, at a later month. 19.4% of the test cards lapsed.

| Score | AUC | Lapsing cards found in the top 20% |
|---|---|---|
| Rule: longest since last drawing, then fewest drawing months | 0.724 | 43.4% |
| Logistic regression | 0.750 | 44.7% |
| Gradient boosted trees | **0.787** | **48.2%** |

![Model comparison](reports/figures/model.png)

The tree model beats the rule by 4.8 points of capture (95% interval 2.9 to 6.8). Logistic regression
does not clearly beat it (1.2 points, interval -0.4 to 2.9). So the gain is real but modest, and the
one line rule is a fair starting point for a team with no model. In the riskiest tenth the model is
overconfident: it predicts 65% and 55% lapse.

## Where to spend first

| Action | Cards | Value of one success, 12 months | Break-even cost per contact (low / base / high) |
|---|---|---|---|
| Activate never used cards | 20,298 | 59,861 | 82 / **599** / 3,248 |
| Reactivate dormant cards | 11,582 | 38,813 | 59 / **388** / 2,095 |
| Retain the top 20% at risk | 5,890 | 25,056 | 34 / **251** / 1,370 |

Amounts are in the file's own currency units. The data does not name the currency, so compare the rows
with each other and not with a real budget. For scale, the median open card has a limit of 180,000.

![Break-even cost per contact](reports/figures/sizing.png)

- **Activate and reactivate** values come from 2,463 and 3,250 cards that started or restarted drawing
  with no campaign on record, followed for 12 months.
- **Retain** compares 12,896 cards that kept drawing with 3,974 that lapsed, matched on state, activity,
  utilisation and limit. Without matching, the gap looks 50% larger (37,583).

The data holds no campaign, so nothing here predicts how one would perform. These inputs are my
assumptions, set in `config/config.yaml`:

| Assumption | Low | Base | High |
|---|---|---|---|
| Interchange on purchases | 0.5% | 1.0% | 1.5% |
| Yearly funding cost | 12% | 8% | 5% |
| Loss on balances reaching 90 days past due | 100% | 80% | 60% |
| Share of observed value credited to a campaign | 25% | 50% | 100% |
| Extra customers who respond | 1% | 2% | 5% |

The last two drive almost everything. Funding, interchange and loss together matter far less. The
first thing I would do with a real budget is run a small randomised test to replace those two numbers.

**One caution on the recommendation.** Twelve months after first use, 62% of activated cards are
carrying a balance, and most of the value comes from charges on it. A bank should set affordability
rules before running this. I left cards that are paying down debt out of the target list for the same reason.

## Limits

- **Credit losses look far too low.** Everyone in this file came back later to apply for a loan, so
  people who defaulted badly are probably missing. In the base case, yearly losses of about 40% of the
  average balance would wipe out the value of any of the three actions.
- **No calendar.** Months count back from that loan application. Trends here are "closer to the
  application", not seasons or years, and the later test month is later only in that sense.
- **Natural activation is not campaign activation.** People who start by themselves are probably worth
  more than people who are nudged. The 25% to 100% range is a guess at how much more.
- **The same response rate is applied to all three actions.** If at risk customers respond 2.4 times as
  often as never used ones, the first and last rows tie.

## How it works

```
credit_card_balance.csv
  -> panel    typed read, checks, exclusion ledger, one usage state per card and month
  -> kpis     portfolio tables from the .sql files
  -> model    features, rule vs logistic vs trees, customer level holdout
  -> sizing   value per success, scenarios, one-at-a-time sensitivity
  -> figures  charts drawn from reports/tables
```

SQL lives in `src/card_portfolio/sql`, one file per question. The run stops if a card and month
repeat, if the exclusion ledger does not match the raw row count, or if a drawing has no ATM/purchase
split. 539 of 3,840,312 rows are dropped: 535 describe cards not opened yet and 4 have negative drawings.

## Run it

You need Python 3.12 and Java 17. Accept the rules of the
[Home Credit Default Risk](https://www.kaggle.com/competitions/home-credit-default-risk/data)
competition on Kaggle first.

```bash
kaggle competitions download -c home-credit-default-risk -f credit_card_balance.csv -p data/raw
unzip data/raw/credit_card_balance.csv.zip -d data/raw   # only if it arrives zipped
make setup
make all      # set JAVA_HOME=... if Java 17 is not in the Homebrew location
make test     # uses small made-up cards, no download needed
```

The competition rules allow non-commercial use and forbid redistribution, so the repository contains
only aggregate tables, never card level rows.
