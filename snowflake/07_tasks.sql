-- 07_tasks.sql: weekly refresh, one hour after the GitHub Action
-- (.github/workflows/weekly_ingest.yml runs Monday 05:17 UTC).
--
--   T_LOAD_RAW (Mon 07:00 UTC)  ->  T_BUILD_MARTS (after load)
--
-- Notes:
--   * Tasks are created SUSPENDED. Nothing runs until you RESUME them (below).
--   * Serverless tasks: no WAREHOUSE parameter, Snowflake supplies the compute.
--     USER_TASK_MANAGED_INITIAL_WAREHOUSE_SIZE = 'XSMALL' keeps the first runs small.
--     Runs still use credits (serverless rate), also on a trial account.
--   * All tasks in one graph must live in the same database and schema, so both are in ANALYTICS.
--   * Owner role needs EXECUTE TASK and EXECUTE MANAGED TASK (granted in 01_setup.sql).
--   * CRON is in UTC: 07:00 every Monday.
--   * STAGING is views, so it is always fresh; only RAW (COPY) and ANALYTICS (rebuild) need tasks.
--   * Alternative: Snowpipe with AUTO_INGEST = TRUE and an S3 event notification to the
--     pipe's SQS queue loads files as soon as they land. Not used here to keep setup small.

USE ROLE SYSADMIN;
USE WAREHOUSE FLOOD_WH;
USE SCHEMA FLOOD_SENTINEL.ANALYTICS;

CREATE OR REPLACE TASK ANALYTICS.T_LOAD_RAW
  USER_TASK_MANAGED_INITIAL_WAREHOUSE_SIZE = 'XSMALL'
  SCHEDULE = 'USING CRON 0 7 * * 1 UTC'
  COMMENT = 'Weekly COPY INTO RAW tables from S3'
AS
  CALL FLOOD_SENTINEL.RAW.SP_LOAD_RAW();

CREATE OR REPLACE TASK ANALYTICS.T_BUILD_MARTS
  USER_TASK_MANAGED_INITIAL_WAREHOUSE_SIZE = 'XSMALL'
  COMMENT = 'Rebuild ANALYTICS star schema after raw load'
  AFTER ANALYTICS.T_LOAD_RAW
AS
  CALL FLOOD_SENTINEL.ANALYTICS.SP_BUILD_MARTS();

-- Turn on: resume the child first, then the root (a root must be suspended while
-- its graph is changed, and children that are not resumed do not run).
-- One-call alternative: SELECT SYSTEM$TASK_DEPENDENTS_ENABLE('FLOOD_SENTINEL.ANALYTICS.T_LOAD_RAW');
ALTER TASK ANALYTICS.T_BUILD_MARTS RESUME;
ALTER TASK ANALYTICS.T_LOAD_RAW RESUME;

-- Run once now without waiting for Monday:
-- EXECUTE TASK ANALYTICS.T_LOAD_RAW;

-- Check runs:
-- SELECT NAME, STATE, SCHEDULED_TIME, COMPLETED_TIME, ERROR_MESSAGE
-- FROM TABLE(FLOOD_SENTINEL.INFORMATION_SCHEMA.TASK_HISTORY()) ORDER BY SCHEDULED_TIME DESC LIMIT 20;

-- Turn off (do this when the semester ends to stop spending credits). Root first:
-- ALTER TASK ANALYTICS.T_LOAD_RAW SUSPEND;
-- ALTER TASK ANALYTICS.T_BUILD_MARTS SUSPEND;
