# Analytics and attribution

The dashboard exposes today, 7-day, 30-day, and lifetime posts, impressions,
clicks, CTR, conversions, conversion rate, affiliate revenue, AI/operating/ad
costs, gross profit, ROAS, profit per post, earnings per click, and revenue per
1,000 impressions.

Pinterest organic analytics can be added through the official Pin analytics
endpoints after app access. Pinterest currently documents a 90-day lookback,
lifetime reporting for most Pins, and batch analytics for up to 100 Pin IDs; see
[Organic reporting](https://developers.pinterest.com/docs/analytics-and-reports/organic-reporting/).

Attribution priority is exact content ID, then campaign, then product. Never claim
precision unavailable from the affiliate program. Distinguish API-imported actual
revenue from projections and manual inputs.

The unit-economics calculator models impressions → clicks → conversions →
commission revenue, subtracts advertising/AI/infrastructure costs, and returns
gross profit, cost per conversion, break-even CPC/CPM, ROAS, and profit margin.

Daily strategy snapshots retain evidence and scoring weights. Weight shifts are
recommendations only, limited to 5% until enough conversion data supports a
proper model. Upgrade to a contextual bandit after several hundred conversions,
stable attribution, and guardrail monitoring—not merely after high view counts.


## Reproduce a paid campaign

Open Analytics with the sample inputs and calculate. With 100,000 impressions at
1.8% CTR, the model expects 1,800 clicks. At 3.5% conversion, 63 orders of $65
at 6% commission earn $245.70. Subtracting $60 in operating costs leaves $185.70.

Change Ad CPC to 0.15 and calculate again. Ad spend is now $270, so the result
is a loss of $84.30. Previously, a successful React form action reset the
inputs to their defaults and left that loss beside a zero cost per click.
The form now retains the submitted values. Editing a value clears the result
and invalidates any pending request before another calculation can appear.

Run `npm run test:web` for the DOM and out-of-order response tests. Run
`pytest tests/test_economics.py` to check the same scenario against the
FastAPI route, including rejection of a negative cost. The API test uses
synthetic inputs and makes no ad purchases.
