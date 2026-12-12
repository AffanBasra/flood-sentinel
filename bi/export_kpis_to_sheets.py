"""Copy the Athena KPI views into a Google Sheet for Looker Studio.

Why: Looker Studio has no free built-in Athena connector, but it reads Google Sheets.
This copies the views the dashboard needs into one Sheet, one tab per view.

Source: the flood_sentinel views in Athena (athena/03_kpi_views.sql). Needs AWS
credentials with the athena policy from infra/lake.yaml, and AWS_REGION.
Also:
    GOOGLE_SHEET_ID                id from the sheet's URL
    GOOGLE_SERVICE_ACCOUNT_JSON    path to a service-account key file; share the sheet with
                                   that service account's email as Editor

Each view becomes one tab with the same name. Tabs are fully replaced on each run.
"""
import logging
import os

import boto3
import gspread
from dotenv import load_dotenv

from athena import run as athena_run

log = logging.getLogger(__name__)

# The five KPI views, plus the rain-vs-cases view for the dashboard's "Rain vs cases" page.
VIEWS = [*athena_run.KPI_VIEWS, "v_rain_vs_cases"]


def main():
    load_dotenv()
    athena = boto3.client("athena", region_name=os.getenv("AWS_REGION"))
    log.info("reading %d views from Athena", len(VIEWS))
    gc = gspread.service_account(filename=os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"])
    book = gc.open_by_key(os.environ["GOOGLE_SHEET_ID"])

    for view in VIEWS:
        df = athena_run.query(athena, f"SELECT * FROM {view}")
        # Athena returns every value as text; USER_ENTERED lets Sheets read numbers and dates.
        df = df.astype(object).where(df.notna(), "")  # Sheets has no NULL
        try:
            ws = book.worksheet(view)
            ws.clear()
        except gspread.WorksheetNotFound:
            ws = book.add_worksheet(view, rows=max(len(df) + 10, 100), cols=max(len(df.columns), 5))
        ws.update([list(df.columns)] + df.values.tolist(), value_input_option="USER_ENTERED")
        log.info("%s: %d rows", view, len(df))
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    raise SystemExit(main())
