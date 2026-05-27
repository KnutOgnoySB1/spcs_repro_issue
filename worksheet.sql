-- ============================================================
-- SPCS executeAsCaller Reproduction — Setup Worksheet
--
-- Replace all <placeholders> before running.
-- ============================================================

-- ── 1. Caller's rights grants ────────────────────────────────
-- Grant the calling role inherited caller privileges so token
-- plumbing is confirmed correct before testing the failing ops.

GRANT ALL INHERITED CALLER PRIVILEGES ON ALL DATABASES  IN ACCOUNT TO ROLE <your_role>;
GRANT ALL INHERITED CALLER PRIVILEGES ON ALL SCHEMAS    IN ACCOUNT TO ROLE <your_role>;
GRANT ALL INHERITED CALLER PRIVILEGES ON ALL TABLES     IN ACCOUNT TO ROLE <your_role>;
GRANT ALL INHERITED CALLER PRIVILEGES ON ALL VIEWS      IN ACCOUNT TO ROLE <your_role>;
GRANT ALL INHERITED CALLER PRIVILEGES ON ALL STAGES     IN ACCOUNT TO ROLE <your_role>;
GRANT ALL INHERITED CALLER PRIVILEGES ON ALL MODELS     IN ACCOUNT TO ROLE <your_role>;
GRANT ALL INHERITED CALLER PRIVILEGES ON ALL WAREHOUSES IN ACCOUNT TO ROLE <your_role>;

-- ── 2. Deploy service ────────────────────────────────────────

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

-- ── 3. Get ingress URL ───────────────────────────────────────

SHOW ENDPOINTS IN SERVICE <database>.<schema>.SPCS_CALLER_REPRO;

-- ── 4. Check service logs (if needed) ───────────────────────

CALL SYSTEM$GET_SERVICE_LOGS('<database>.<schema>.SPCS_CALLER_REPRO', 0, 'repro', 100);

-- ── 5. Tear down ─────────────────────────────────────────────

DROP SERVICE IF EXISTS <database>.<schema>.SPCS_CALLER_REPRO;
