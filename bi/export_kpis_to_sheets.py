"""Copy Snowflake KPI views into a Google Sheet for Looker Studio.

Why: the Snowflake trial lasts 30 days, and Looker Studio's Snowflake connector can be
flaky. A Google Sheet keeps the report working after the trial ends.

Needs (env vars or .env):
    SNOWFLAKE_ACCOUNT, SNOWFLAKE_USER, SNOWFLAKE_ROLE, SNOWFLAKE_WAREHOUSE, SNOWFLAKE_DATABASE
    and either SNOWFLAKE_PRIVATE_KEY_FILE (key-pair login, preferred) or SNOWFLAKE_PASSWORD.
    Use the read-only LOOKER_READER role from snowflake/06_kpi_views.sql, not SYSADMIN.
    GOOGLE_SHEET_ID                id from the sheet's URL
    GOOGLE_SERVICE_ACCOUNT_JSON    path to a service-account key file; share the sheet with
                                   that service account's email as Editor
Install: pip install snowflake-connector-python gspread pandas python-dotenv

Each view becomes one tab with the same name. Tabs are fully replaced on each run.
"""
import logging
import os

import gspread
import pandas as pd
import snowflake.connector
from dotenv import load_dotenv

log = logging.getLogger(__name__)

VIEWS = [
    "ANALYTICS.KPI_WEEKLY_PROVINCE",
    "ANALYTICS.KPI_DISTRICT_CHANGE",
    "ANALYTICS.KPI_HOTSPOTS",
    "ANALYTICS.KPI_PEAK_WEEK",
    "ANALYTICS.KPI_REPORTING_COMPLETENESS",
]


def main():
    load_dotenv()
    auth = ({"private_key_file": os.environ["SNOWFLAKE_PRIVATE_KEY_FILE"]}
            if os.getenv("SNOWFLAKE_PRIVATE_KEY_FILE")
            else {"password": os.environ["SNOWFLAKE_PASSWORD"]})
    con = snowflake.connector.connect(
        account=os.environ["SNOWFLAKE_ACCOUNT"],
        user=os.environ["SNOWFLAKE_USER"],
        role=os.environ.get("SNOWFLAKE_ROLE"),
        warehouse=os.environ.get("SNOWFLAKE_WAREHOUSE"),
        database=os.environ["SNOWFLAKE_DATABASE"],
        **auth,
    )
    gc = gspread.service_account(filename=os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"])
    book = gc.open_by_key(os.environ["GOOGLE_SHEET_ID"])

    for view in VIEWS:
        df = pd.read_sql(f"SELECT * FROM {view}", con)
        df = df.astype(object).where(df.notna(), "")  # Sheets has no NULL
        # dates, timestamps and Decimals are not JSON serialisable for the Sheets API
        df = df.map(lambda v: v.isoformat() if hasattr(v, "isoformat")
                    else float(v) if type(v).__name__ == "Decimal" else v)
        tab = view.split(".")[-1].lower()
        try:
            ws = book.worksheet(tab)
            ws.clear()
        except gspread.WorksheetNotFound:
            ws = book.add_worksheet(tab, rows=max(len(df) + 10, 100), cols=max(len(df.columns), 5))
        ws.update([list(df.columns)] + df.values.tolist(), value_input_option="USER_ENTERED")
        log.info("%s: %d rows", tab, len(df))
    con.close()
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    raise SystemExit(main())
