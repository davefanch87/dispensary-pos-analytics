"""Snowflake connection from environment (.env), key-pair auth."""

from __future__ import annotations

import os

import snowflake.connector
from dotenv import find_dotenv, load_dotenv
from snowflake.connector import SnowflakeConnection


def connect(query_tag: str = "pos_loader") -> SnowflakeConnection:
    load_dotenv(find_dotenv(usecwd=True))
    return snowflake.connector.connect(
        account=os.environ["SNOWFLAKE_ACCOUNT"],
        user=os.environ["SNOWFLAKE_USER"],
        authenticator="SNOWFLAKE_JWT",
        private_key_file=os.environ["SNOWFLAKE_PRIVATE_KEY_PATH"],
        role=os.environ["SNOWFLAKE_ROLE"],
        warehouse=os.environ["SNOWFLAKE_WAREHOUSE"],
        database=os.environ["SNOWFLAKE_DATABASE"],
        schema=os.environ.get("SNOWFLAKE_SCHEMA", "RAW"),
        session_parameters={"QUERY_TAG": query_tag},
        # Short-lived batch sessions: always log out on close.
        enable_server_session_keep_alive_auto_detection=False,
    )
