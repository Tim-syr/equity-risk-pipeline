import config
import extract
import validate
import load
import reconcile
from pathlib import Path
import logging
import transform
import sys

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)


def call_pipeline(ticker_list: list):
    """
    takes a list of strings as an argument, representing ticker names. Calls them on the .PA market. 
    rest will be written as the function will expand.
    """
    logger.info("call_pipeline initiated")
    dataframe, failed_ticker_list, errored_ticker_list = extract.get_dataframe(ticker_list)
    raw_prices_list, rejected_list = validate.validate(dataframe)
    load.load_data(raw_prices_list, rejected_list, failed_ticker_list, errored_ticker_list)
    logger.info("call_pipeline ended")
    return failed_ticker_list, errored_ticker_list

def upsert_reference_assets():
    """
    Takes the reference_assets.csv file and upserts the company_information table.
    Assumes we replace the file whenever we want new information.
    """
    logger.info("upsert of reference_assets initiated")
    dataframe = reconcile.get_dataframe_from_csv(Path(__file__).resolve().parent.parent / "data" / "reference_assets.csv")
    clean_dataframe = reconcile.normalise_dataframe(dataframe)
    accepted_data_list, rejected_data_list = reconcile.split_dataframes(clean_dataframe, dataframe)
    load.load_company_information_data(accepted_data_list, rejected_data_list)
    load.load_dim_asset()
    logger.info("upsert of reference_assets ended")

def call_daily_metrics_pipeline():
    """
    Calls the functions necessary for extracting raw_prices, adding the metrics, and upserting them.
    """
    logger.info("call_daily_metrics_pipeline initiated")
    dataframe = extract.get_raw_prices_dataframe()
    dataframe = transform.add_daily_metrics(dataframe)
    dataframe = transform.nan_to_null(dataframe)

    load.load_daily_metrics(dataframe.to_dict(orient="records"))
    logger.info("call_daily_metrics_pipeline ended")
    


if __name__ == "__main__":
    failed_ticker_list, errored_ticker_list = call_pipeline(config.TICKER_LIST)
    call_daily_metrics_pipeline()
    load.load_fact_daily_prices()
    # run all three stages, then ::warning:: per errored ticker, ::error:: per failed ticker, and sys.exit(1) if any ticker failed
    for ticker, message in errored_ticker_list:
        print(f"::warning:: {ticker}: yfinance request failed: {message}")

    for ticker in failed_ticker_list:
        print(f"::error:: {ticker} was not found and could not be included in the dataframe.")
    if (len(failed_ticker_list) != 0):
        sys.exit(1)