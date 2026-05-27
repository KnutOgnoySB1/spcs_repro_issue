# SPCS executeAsCaller Reproduction

Reproduces the bug where `session.write_pandas`, `Registry.log_model`, and `CREATE MODEL FROM @stage`
fail under `executeAsCaller: true` due to Snowflake-internal runtime objects (`SNOWPARK_TEMP_TABLE_*`,
`bundle_module_code_*`) requiring CALLER OWNERSHIP that cannot be pre-granted.

## Prerequisites

- Docker
- [Snowflake CLI](https://docs.snowflake.com/en/developer-guide/snowflake-cli/index) (`snow`)
- An SPCS compute pool
- `ML_DATABASE` and `ML_SCHEMA` set in `app.py` (the database/schema where models and tables will be written)

## Configure

Edit `app.py` and set:

```python
ML_DATABASE = "<your database>"
ML_SCHEMA   = "<your schema>"
```

## Build and push

```bash
REGISTRY=<account>.registry.snowflakecomputing.com
IMAGE=$REGISTRY/<database>/<schema>/repro:latest

# Create the image repository in Snowflake (only needed once)
snow spcs image-repository create repro \
  --database <database> \
  --schema <schema>

# Build
docker build -t $IMAGE .

# Login to Snowflake image registry
snow spcs image-registry login

# Push
docker push $IMAGE
```

## Deploy

```sql
CREATE SERVICE <database>.<schema>.SPCS_CALLER_REPRO
  IN COMPUTE POOL <your_compute_pool>
  FROM SPECIFICATION $$
    spec:
      containers:
      - name: repro
        image: /<database>/<schema>/repro:latest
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
```

## Reproduce

Find the ingress URL:

```sql
SHOW ENDPOINTS IN SERVICE <database>.<schema>.SPCS_CALLER_REPRO;
```

Open each URL in a browser **while logged into Snowflake** — SPCS ingress injects
`Sf-Context-Current-User-Token` automatically.

| Endpoint | Expected result |
|----------|----------------|
| `https://<ingress-url>/reproduce/identity` | OK — confirms caller identity and grants |
| `https://<ingress-url>/reproduce/write_pandas` | FAILS — `SNOWPARK_TEMP_TABLE_*` requires CALLER OWNERSHIP |
| `https://<ingress-url>/reproduce/log_model` | FAILS — `bundle_module_code_*` stage not authorized |
| `https://<ingress-url>/reproduce/create_model` | FAILS — `bundle_module_code_*` stage not authorized (direct SQL path) |
