"""Smoke test: confirm key-pair auth and grants work for the pipeline user."""

import os

import snowflake.connector
from dotenv import load_dotenv

load_dotenv()

conn = snowflake.connector.connect(
    account=os.environ["SNOWFLAKE_ACCOUNT"],
    user=os.environ["SNOWFLAKE_USER"],
    authenticator="SNOWFLAKE_JWT",
    private_key_file=os.environ["SNOWFLAKE_PRIVATE_KEY_PATH"],
    role=os.environ["SNOWFLAKE_ROLE"],
    warehouse=os.environ["SNOWFLAKE_WAREHOUSE"],
    database=os.environ["SNOWFLAKE_DATABASE"],
    schema=os.environ["SNOWFLAKE_SCHEMA"],
)

with conn.cursor() as cur:
    cur.execute(
        "select current_user(), current_role(), current_warehouse(), "
        "current_database(), current_schema(), current_version()"
    )
    user, role, wh, db, schema, version = cur.fetchone()

conn.close()

print(f"Connected as {user} | role={role} | wh={wh} | {db}.{schema} | v{version}")
