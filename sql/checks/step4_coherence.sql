SELECT COUNT(*) AS entries_without_date
FROM fact_daily_prices
LEFT JOIN dim_date ON fact_daily_prices.date_id = dim_date.date_id
WHERE dim_date.date_id IS NULL;
-- expected result: 0 (there shouldn't be a date registered to an entry that doesn't have a match in dim_date)



SELECT COUNT(*) AS number_of_entries_of_an_unknown_company
FROM fact_daily_prices
WHERE asset_id = -1;
-- expected: 0, or the number of days of the tickers whose reference row was rejected (CA today)



SELECT raw_prices.ticker, COUNT(*) AS number_of_entries
FROM raw_prices
LEFT JOIN dim_asset ON dim_asset.ticker = raw_prices.ticker
WHERE dim_asset.ticker IS NULL
GROUP BY raw_prices.ticker;
-- expected any output if result above isn't 0, should be the ticker name who's asset doesn't exist

-- we now look for its associated error in rejected_rows (by hand, reference sheet shouldn't generate too many entries)
SELECT raw_data, rejection_reason
FROM rejected_rows
WHERE source = 'reference_assets';



SELECT COUNT(*) AS number_of_entries_in_fact_table
FROM fact_daily_prices;
SELECT (SELECT COUNT(DISTINCT asset_id) FROM fact_daily_prices) * 
(SELECT COUNT(DISTINCT date_id) FROM dim_date WHERE is_trading_day AND date_id BETWEEN (SELECT MIN(date_id) FROM fact_daily_prices) AND (SELECT MAX(date_id) FROM fact_daily_prices)) 
AS expected_number_of_entries_in_fact_table;
-- expected the same number twice. 
-- A lower actual number of entries means that some days are skipped. It can be an issue or an added ticker in the process (see Known_issues.md)
-- A higher actual number means prices on closed days.