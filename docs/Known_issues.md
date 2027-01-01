# Known issues

Problems identified and known limitations of the project.

### Gaps in price history are not detected
A gap is a day on which the other tickers have a price and one ticker has none (the row
does not exist, so there is no NULL to look for). Weekends and market holidays are not
gaps: no ticker has a price on those days. Check 1 in sql/checks/step4_coherence.sql detects a wrong count; finding which ticker and day is manual

### Renamed tickers have to be manually updated in dim_asset
The machinery isn't built because for tickers from CAC 40, it's very rare and would take 2 single lines of UPDATE whenever it happens. 

### Every ticker in TICKER_LIST needs a valid reference row, except one at most
A ticker whose reference row is missing or rejected is loaded under the unknown member (asset_id = -1). If two such tickers have a price on the same day, they produce the same key (date_id, -1) and the fact load fails with "ON CONFLICT DO UPDATE command cannot affect row a second time". Today only CA (Carrefour, empty ticker in the reference file) is in this case. Fix: correct the reference file and rerun upsert_reference_assets.

### When running a check, we manually look for a correctly intercepted missing ticker in dim_asset
As said in the previous entry, we may have an unknown ticker with asset_id = -1. In step4_coherence.sql in checks, we check whether that unknown ticker has a rejected row in rejected_rows. However, that has to be done manually since we can't join on an unknown ticker (since a rejected row keeps its original values, its ticker can be empty or un-normalised, so it can't be joined to raw_prices). Furthermore, looking through it can get tricky if the table of rejected rows gets bigger over time, and because it also keeps old entries stored. A "last_update" field could be a first step towards fixing that issue.

### Adding or removing a ticker from the defined ticker_list causes check incoherence
For example, number_of_entries_in_fact_table check from step4_coherence.sql would be lower than expected, because we would have less entries for a new ticker, or not enough for a removed one. That gap has to be calculated beforehand in order to have the correct reading of the outputs of that test.

### Overview screen of Power BI is slightly misleading
Data is often misleading. Here, the "number of traded shares" is misleading because a company with cheap shares will register much more trades than a company with expensive shares, when both have the same total money value move. 
The "by sector" filter is also misleading because it's based on 10 poor tickers (even if that's a limitation due to the chosen portfolio, it's worth mentioning for the examples shown).