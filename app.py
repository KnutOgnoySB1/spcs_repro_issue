"""
Minimal SPCS executeAsCaller reproduction.

Token construction is unchanged from the Snowflake documentation:
  https://docs.snowflake.com/en/developer-guide/snowpark-container-services/spcs-execute-sql

Endpoints:
  GET /reproduce/identity         - confirm caller identity and grants
  GET /reproduce/write_pandas     - FAILS: SNOWPARK_TEMP_TABLE_* requires CALLER OWNERSHIP
  GET /reproduce/log_model        - FAILS: bundle_module_code_* stage not authorized
  GET /reproduce/create_model     - FAILS: bundle_module_code_* stage not authorized (direct SQL path)
"""
import logging
import os
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
import uvicorn
from fastapi import FastAPI, Request
from sklearn.ensemble import RandomForestClassifier
from snowflake.ml.registry import Registry
from snowflake.snowpark import Session

logger = logging.getLogger("uvicorn")

# Environment variables below will be automatically populated by Snowflake.
SNOWFLAKE_ACCOUNT = os.getenv("SNOWFLAKE_ACCOUNT")
SNOWFLAKE_HOST = os.getenv("SNOWFLAKE_HOST")
ML_DATABASE = "<ML_DATABASE>"
ML_SCHEMA = "<ML_SCHEMA>"


def get_login_token():
    with open("/snowflake/session/token", "r") as f:
        return f.read()


def get_connection_params(ingress_user_token=None):
    if ingress_user_token:
        logger.info("Creating a session on behalf of the current user.")
        token = get_login_token() + "." + ingress_user_token
    else:
        logger.info("Creating a session as the service user.")
        token = get_login_token()

    return {
        "account":       SNOWFLAKE_ACCOUNT,
        "host":          SNOWFLAKE_HOST,
        "authenticator": "oauth",
        "token":         token,
        "database":      ML_DATABASE,
        "schema":        ML_SCHEMA,
    }


def _try(label, fn):
    try:
        result = fn()
        return {"step": label, "status": "OK", **({"detail": result} if result else {})}
    except Exception as e:
        return {"step": label, "status": "FAILED", "error": str(e)}


def _identity(session):
    return {
        "current_user": session.sql("SELECT CURRENT_USER()").collect()[0][0],
        "current_role": session.sql("SELECT CURRENT_ROLE()").collect()[0][0],
        "current_db":   session.sql("SELECT CURRENT_DATABASE()").collect()[0][0],
        "current_schema": session.sql("SELECT CURRENT_SCHEMA()").collect()[0][0],
    }


app = FastAPI()


def _caller_session(user_token: str) -> Session:
    return Session.builder.configs(get_connection_params(user_token)).create()


@app.get("/reproduce/identity")
def test_identity(request: Request):
    """Confirm caller identity and CALLER grants — positive control."""
    ingress_user_token = request.headers.get("Sf-Context-Current-User-Token")
    with _caller_session(ingress_user_token) as session:
        grants = session.sql("SHOW GRANTS ON ACCOUNT").collect()
        caller_grants = [
            f"{g['privilege']} on {g['granted_on']} -> {g['grantee_name']}"
            for g in grants if "CALLER" in str(g["privilege"])
        ]
        return {**_identity(session), "caller_grants": caller_grants}



@app.get("/reproduce/write_pandas")
def test_write_pandas(request: Request):
    """FAILS: write_pandas internally creates SNOWPARK_TEMP_TABLE_* which requires CALLER OWNERSHIP.

    Expected error: Insufficient privileges to operate on table 'SNOWPARK_TEMP_TABLE_*'.
    This executable runs with restricted caller's rights.
    """
    ingress_user_token = request.headers.get("Sf-Context-Current-User-Token")
    with _caller_session(ingress_user_token) as session:
        return {
            **_identity(session),
            **_try(
                "session.write_pandas",
                lambda: session.write_pandas(
                    pd.DataFrame({"a": [1, 2, 3], "b": ["x", "y", "z"]}),
                    table_name="SPCS_CALLER_REPRO",
                    database=ML_DATABASE,
                    schema=ML_SCHEMA,
                    auto_create_table=True,
                    overwrite=True,
                ),
            ),
        }


@app.get("/reproduce/log_model")
def test_log_model(request: Request):
    """FAILS: Registry.log_model internally creates bundle_module_code_* stage which is not authorized.

    Expected error: Stage 'bundle_module_code_*' does not exist or operation not authorized.
    Uses conda_dependencies to skip network resolution — no internet access required.
    """
    ingress_user_token = request.headers.get("Sf-Context-Current-User-Token")
    with _caller_session(ingress_user_token) as session:
        X = pd.DataFrame({"f1": [1.0, 2.0, 3.0, 4.0], "f2": [0.1, 0.2, 0.3, 0.4]})
        y = pd.Series([0, 1, 0, 1])
        clf = RandomForestClassifier(n_estimators=3).fit(X, y)

        def _run():
            Registry(session=session, database_name=ML_DATABASE, schema_name=ML_SCHEMA).log_model(
                clf,
                model_name="SPCS_CALLER_REPRO_MODEL",
                version_name="V1",
                sample_input_data=X,
                conda_dependencies=["scikit-learn"],
                options={"relax_version": False},
            )

        return {**_identity(session), **_try("Registry.log_model", _run)}


@app.get("/reproduce/create_model")
def test_create_model(request: Request):
    """FAILS: CREATE MODEL FROM @stage internally creates bundle_module_code_* which is not authorized.

    This exercises the direct SQL path used by snowflake-ml internals, bypassing the Python SDK.
    Expected error: Stage 'bundle_module_code_*' does not exist or operation not authorized.
    """
    ingress_user_token = request.headers.get("Sf-Context-Current-User-Token")
    with _caller_session(ingress_user_token) as session:
        def _run():
            # Upload a minimal valid model bundle to a user-created temp stage first
            session.sql("CREATE OR REPLACE TEMPORARY STAGE create_model_repro_stage").collect()
            local = Path(tempfile.gettempdir()) / "MANIFEST.yml"
            local.write_text("manifest_version: 1\nname: repro\n")
            session.sql(f"PUT 'file://{local}' @create_model_repro_stage OVERWRITE=TRUE").collect()
            # This is where the internal bundle_module_code_* failure surfaces
            session.sql(
                f"CREATE OR REPLACE MODEL {ML_DATABASE}.{ML_SCHEMA}.SPCS_CREATE_MODEL_REPRO "
                f"WITH VERSION V1 "
                f"FROM @create_model_repro_stage"
            ).collect()

        return {**_identity(session), **_try("CREATE MODEL FROM @stage", _run)}


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8080)
