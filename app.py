"""
Minimal SPCS executeAsCaller reproduction.

Token construction is unchanged from the Snowflake documentation:
  https://docs.snowflake.com/en/developer-guide/snowpark-container-services/spcs-execute-sql

Endpoints:
  GET /reproduce/identity         - confirm caller identity and grants
  GET /reproduce/write_pandas     - FAILS: SNOWPARK_TEMP_TABLE_* requires CALLER OWNERSHIP
  GET /reproduce/log_model        - FAILS: bundle_module_code_* stage not authorized
  GET /reproduce/create_model     - FAILS: bundle_module_code_* stage not authorized (slow, wait for JSON)
  GET /reproduce/set_metric       - FAILS: restricted caller's rights on existing model
"""
import logging
import os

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
ML_DATABASE = os.environ["ML_DATABASE"]
ML_SCHEMA = os.environ["ML_SCHEMA"]

app = FastAPI()


def get_login_token() -> str:
    with open("/snowflake/session/token") as f:
        return f.read()


def get_connection_params(ingress_user_token: str | None = None) -> dict:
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


def _caller_session(user_token: str | None) -> Session:
    return Session.builder.configs(get_connection_params(user_token)).create()


def _identity(session: Session) -> dict:
    session.use_database(ML_DATABASE)
    session.use_schema(ML_SCHEMA)
    return {
        "current_user":   session.sql("SELECT CURRENT_USER()").collect()[0][0],
        "current_role":   session.sql("SELECT CURRENT_ROLE()").collect()[0][0],
        "current_db":     session.sql("SELECT CURRENT_DATABASE()").collect()[0][0],
        "current_schema": session.sql("SELECT CURRENT_SCHEMA()").collect()[0][0],
    }


def _make_classifier() -> tuple[pd.DataFrame, RandomForestClassifier]:
    X = pd.DataFrame({"f1": [1.0, 2.0, 3.0, 4.0], "f2": [0.1, 0.2, 0.3, 0.4]})
    y = pd.Series([0, 1, 0, 1])
    return X, RandomForestClassifier(n_estimators=3).fit(X, y)


def _try(label: str, fn) -> dict:
    try:
        fn()
        return {"step": label, "status": "OK"}
    except Exception as e:
        return {"step": label, "status": "FAILED", "error": str(e)}


# ── Endpoints ──────────────────────────────────────────────────────────────────

@app.get("/reproduce/identity")
def test_identity(request: Request):
    """Confirm caller identity and CALLER grants."""
    user_token = request.headers.get("Sf-Context-Current-User-Token")
    with _caller_session(user_token) as session:
        grants = session.sql("SHOW GRANTS ON ACCOUNT").collect()
        caller_grants = [
            f"{g['privilege']} on {g['granted_on']} -> {g['grantee_name']}"
            for g in grants if "CALLER" in str(g["privilege"])
        ]
        return {**_identity(session), "caller_grants": caller_grants}


@app.get("/reproduce/write_pandas")
def test_write_pandas(request: Request):
    """FAILS: write_pandas creates SNOWPARK_TEMP_TABLE_* which requires CALLER OWNERSHIP."""
    user_token = request.headers.get("Sf-Context-Current-User-Token")
    with _caller_session(user_token) as session:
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
    """FAILS: Registry.log_model creates bundle_module_code_* stage which is not authorized."""
    user_token = request.headers.get("Sf-Context-Current-User-Token")
    with _caller_session(user_token) as session:
        X, clf = _make_classifier()
        return {
            **_identity(session),
            **_try(
                "Registry.log_model",
                lambda: Registry(
                    session=session,
                    database_name=ML_DATABASE,
                    schema_name=ML_SCHEMA,
                ).log_model(
                    clf,
                    model_name="SPCS_CALLER_REPRO_MODEL",
                    version_name="V1",
                    sample_input_data=X,
                    conda_dependencies=["scikit-learn"],
                    options={"relax_version": False},
                ),
            ),
        }


@app.get("/reproduce/create_model")
def test_create_model(request: Request):
    """FAILS: CREATE MODEL FROM @stage creates bundle_module_code_* which is not authorized.

    Slow — serializes a real model bundle before hitting the SQL failure. Wait for the JSON response.
    """
    user_token = request.headers.get("Sf-Context-Current-User-Token")
    with _caller_session(user_token) as session:
        from snowflake.ml.model import type_hints as model_types
        from snowflake.ml.model._model_composer import model_composer

        X, clf = _make_classifier()
        stage = f"{ML_DATABASE}.{ML_SCHEMA}.repro_bundle"

        def _run():
            session.sql(f"CREATE STAGE IF NOT EXISTS {stage}").collect()
            mc = model_composer.ModelComposer(
                session=session,
                stage_path=f"@{stage}/repro",
                statement_params=None,
            )
            mc.save(
                name="SPCS_REPRO_MODEL",
                model=clf,
                sample_input_data=X,
                task=model_types.Task.UNKNOWN,
                options={"relax_version": False, "embed_local_ml_library": False},
            )
            session.sql(
                f"CREATE OR REPLACE MODEL {ML_DATABASE}.{ML_SCHEMA}.SPCS_CREATE_MODEL_REPRO "
                f"WITH VERSION V1 "
                f"FROM @{stage}/repro"
            ).collect()

        return {**_identity(session), **_try("CREATE MODEL FROM @stage", _run)}


MODEL_NAME = "SPCS_CALLER_REPRO_MODEL"
MODEL_VERSION = "V1"


@app.get("/reproduce/set_metric")
def test_set_metric(request: Request):
    """FAILS: set_metric raises restricted caller's rights on an existing model."""
    user_token = request.headers.get("Sf-Context-Current-User-Token")
    with _caller_session(user_token) as session:
        return {
            **_identity(session),
            **_try(
                "ModelVersion.set_metric",
                lambda: Registry(
                    session=session,
                    database_name=ML_DATABASE,
                    schema_name=ML_SCHEMA,
                ).get_model(MODEL_NAME).version(MODEL_VERSION).set_metric("diag_marker", 1.0),
            ),
        }


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8080)
