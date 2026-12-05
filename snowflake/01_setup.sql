-- 01_setup.sql: warehouse, database, schemas, S3 storage integration, stage, file formats.
-- Part 1 runs as ACCOUNTADMIN (storage integration and account grants need it).
-- Part 2 runs as SYSADMIN, so SYSADMIN owns the warehouse, database and every object
-- below it (objects created by ACCOUNTADMIN would not be usable by SYSADMIN).
-- Replace every <placeholder>.

-- ---------------------------------------------------------------------------
-- Part 1: ACCOUNTADMIN
-- ---------------------------------------------------------------------------
USE ROLE ACCOUNTADMIN;

-- S3 access through an IAM role (no keys stored in Snowflake).
CREATE STORAGE INTEGRATION IF NOT EXISTS S3_RAW_INT
  TYPE = EXTERNAL_STAGE
  STORAGE_PROVIDER = 'S3'
  ENABLED = TRUE
  STORAGE_AWS_ROLE_ARN = 'arn:aws:iam::<aws_account_id>:role/<snowflake_s3_role>'
  STORAGE_ALLOWED_LOCATIONS = ('s3://<bucket>/raw/');

-- Copy STORAGE_AWS_IAM_USER_ARN and STORAGE_AWS_EXTERNAL_ID into the IAM role trust policy.
DESC INTEGRATION S3_RAW_INT;

GRANT USAGE ON INTEGRATION S3_RAW_INT TO ROLE SYSADMIN;
GRANT EXECUTE TASK ON ACCOUNT TO ROLE SYSADMIN;          -- needed for 07_tasks.sql
GRANT EXECUTE MANAGED TASK ON ACCOUNT TO ROLE SYSADMIN;  -- serverless tasks (no warehouse)

-- ---------------------------------------------------------------------------
-- Part 2: SYSADMIN
-- ---------------------------------------------------------------------------
USE ROLE SYSADMIN;

CREATE WAREHOUSE IF NOT EXISTS FLOOD_WH
  WAREHOUSE_SIZE = 'XSMALL'
  AUTO_SUSPEND = 60
  AUTO_RESUME = TRUE
  INITIALLY_SUSPENDED = TRUE;

CREATE DATABASE IF NOT EXISTS FLOOD_SENTINEL;
CREATE SCHEMA IF NOT EXISTS FLOOD_SENTINEL.RAW;        -- files as loaded, all VARCHAR
CREATE SCHEMA IF NOT EXISTS FLOOD_SENTINEL.STAGING;    -- typed, cleaned, standardised views
CREATE SCHEMA IF NOT EXISTS FLOOD_SENTINEL.ANALYTICS;  -- star schema marts + KPI views

USE WAREHOUSE FLOOD_WH;
USE SCHEMA FLOOD_SENTINEL.RAW;

-- CSV with header parsing so COPY INTO can MATCH_BY_COLUMN_NAME.
-- PARSE_HEADER = TRUE cannot be combined with SKIP_HEADER (the header is read, not skipped).
-- ERROR_ON_COLUMN_COUNT_MISMATCH = FALSE is required for COPY with INCLUDE_METADATA.
CREATE OR REPLACE FILE FORMAT RAW.FF_CSV_HEADER
  TYPE = CSV
  PARSE_HEADER = TRUE
  FIELD_OPTIONALLY_ENCLOSED_BY = '"'
  TRIM_SPACE = TRUE
  NULL_IF = ('', 'NA', 'NaN', 'null')
  EMPTY_FIELD_AS_NULL = TRUE
  ERROR_ON_COLUMN_COUNT_MISMATCH = FALSE
  ENCODING = 'UTF8';

-- Kept for optional Parquet exports.
CREATE OR REPLACE FILE FORMAT RAW.FF_PARQUET TYPE = PARQUET;

CREATE OR REPLACE STAGE RAW.S3_RAW_STAGE
  STORAGE_INTEGRATION = S3_RAW_INT
  URL = 's3://<bucket>/raw/'
  FILE_FORMAT = RAW.FF_CSV_HEADER;

-- Sanity check: should list pakdata/*.csv and idsr/csv/*.csv
LIST @RAW.S3_RAW_STAGE;
