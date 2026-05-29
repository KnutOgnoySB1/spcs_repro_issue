-- ============================================================
-- SPCS executeAsCaller Reproduction — Setup Worksheet
--
-- Replace all <placeholders> before running.
-- Run as ACCOUNTADMIN or a role with MANAGE GRANTS.
-- ============================================================

-- ── 1. Infrastructure grants ─────────────────────────────────
-- Required to build, push, and deploy the service.

-- Allow the role to create a service in the target schema.
GRANT CREATE SERVICE ON SCHEMA <database>.<schema> TO ROLE <your_role>;

-- Allow the role to use the compute pool the service runs on.
GRANT USAGE ON COMPUTE POOL <your_compute_pool> TO ROLE <your_role>;

-- Required for public: true endpoints (ingress).
GRANT BIND SERVICE ENDPOINT ON ACCOUNT TO ROLE <your_role>;

-- Warehouse used by the caller session inside the service.
GRANT USAGE ON WAREHOUSE <your_warehouse> TO ROLE <your_role>;

-- Allow the role to read/push to the image repository.
GRANT READ ON IMAGE REPOSITORY <database>.<schema>.<your_image_repo> TO ROLE <your_role>;

-- ── 2. Caller's rights grants ────────────────────────────────
-- These allow the service, when running as caller, to inherit
-- the caller's existing privileges on the objects below.
-- They do NOT grant new object privileges to the caller role.

GRANT ALL INHERITED CALLER PRIVILEGES ON ALL DATABASES  IN ACCOUNT TO ROLE <your_role>;
GRANT ALL INHERITED CALLER PRIVILEGES ON ALL SCHEMAS    IN ACCOUNT TO ROLE <your_role>;
GRANT ALL INHERITED CALLER PRIVILEGES ON ALL TABLES     IN ACCOUNT TO ROLE <your_role>;
GRANT ALL INHERITED CALLER PRIVILEGES ON ALL VIEWS      IN ACCOUNT TO ROLE <your_role>;
GRANT ALL INHERITED CALLER PRIVILEGES ON ALL STAGES     IN ACCOUNT TO ROLE <your_role>;
GRANT ALL INHERITED CALLER PRIVILEGES ON ALL MODELS     IN ACCOUNT TO ROLE <your_role>;
GRANT ALL INHERITED CALLER PRIVILEGES ON ALL WAREHOUSES IN ACCOUNT TO ROLE <your_role>;

-- ── 3. Model privilege for set_metric repro ──────────────────
-- set_metric requires MODIFY on the model version. Without this
-- the endpoint fails for the wrong reason (missing object priv,
-- not the caller-rights engine bug). Grant MODIFY so the test
-- isolates the executeAsCaller restriction specifically.
--
-- IMPORTANT: even with MODIFY granted here and INHERITED CALLER
-- PRIVILEGES ON ALL MODELS granted above, set_metric still fails
-- under executeAsCaller. That is the bug being reproduced.

GRANT MODIFY ON MODEL <database>.<schema>.SPCS_CALLER_REPRO_MODEL TO ROLE <your_role>;

-- ── 4. Deploy service ────────────────────────────────────────

CREATE SERVICE <database>.<schema>.SPCS_CALLER_REPRO
  IN COMPUTE POOL <your_compute_pool>
  FROM SPECIFICATION $$
    spec:
      containers:
      - name: repro
        image: /<database>/<schema>/repro:latest
        env:
          ML_DATABASE: "<your_database>"
          ML_SCHEMA: "<your_schema>"
        endpoints:
        - name: api
          port: 8080
          public: true
    capabilities:
      securityContext:
        executeAsCaller: true
  $$
  MIN_INSTANCES = 1
  MAX_INSTANCES = 1;

-- ── 5. Get ingress URL ───────────────────────────────────────

SHOW ENDPOINTS IN SERVICE <database>.<schema>.SPCS_CALLER_REPRO;

-- ── 6. Pre-create model for set_metric repro ─────────────────
-- set_metric requires an existing model version owned by the calling role.
-- Run this once from outside SPCS (direct session) to seed it.
--
-- Or hit /reproduce/log_model from outside SPCS — it logs SPCS_CALLER_REPRO_MODEL/V1.

-- ── 7. Check service logs (if needed) ───────────────────────

CALL SYSTEM$GET_SERVICE_LOGS('<database>.<schema>.SPCS_CALLER_REPRO', 0, 'repro', 100);

-- ── 8. Tear down ─────────────────────────────────────────────

DROP SERVICE IF EXISTS <database>.<schema>.SPCS_CALLER_REPRO;
