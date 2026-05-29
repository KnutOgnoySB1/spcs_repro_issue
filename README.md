# SPCS executeAsCaller Reproduction

Reproduces the bug where `session.write_pandas`, `Registry.log_model`, and `CREATE MODEL FROM @stage`
fail under `executeAsCaller: true` due to Snowflake-internal runtime objects (`SNOWPARK_TEMP_TABLE_*`,
`bundle_module_code_*`) requiring CALLER OWNERSHIP that cannot be pre-granted.

## Configure

Set `ML_DATABASE` and `ML_SCHEMA` in the service spec env (see Deploy section) to point at a database
and schema your role has access to.

Read worksheet.sql to see which grants are needed.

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
| `https://<ingress-url>/reproduce/identity` | OK — caller identity + CALLER grants |
| `https://<ingress-url>/reproduce/write_pandas` | FAILS — `SNOWPARK_TEMP_TABLE_*` requires CALLER OWNERSHIP |
| `https://<ingress-url>/reproduce/log_model` | FAILS — `bundle_module_code_*` stage not authorized |
| `https://<ingress-url>/reproduce/create_model` | FAILS — `bundle_module_code_*` stage not authorized (slow, wait for response) |
| `https://<ingress-url>/reproduce/set_metric` | FAILS — `restricted caller's rights` on existing model |

> **Note for `/reproduce/set_metric`:** the endpoint targets model `SPCS_CALLER_REPRO_MODEL / V1`.
> Log it first (e.g. via `/reproduce/log_model` from outside SPCS, or manually) before hitting this endpoint.
