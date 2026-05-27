# spcs-caller-repro

Minimal reproduction for the `executeAsCaller` bug with `write_pandas` and `Registry.log_model`.

## Build and push

```bash
REGISTRY=sparebank1-sb1u-dataplattform-test.registry.snowflakecomputing.com
IMAGE=$REGISTRY/dataplattform/public/repro:latest

# Create the image repository in Snowflake (only needed once) Location should be somewhere mulitple roles have access to
# snow spcs image-repository create repro \
#   --database <database> \
#   --schema <schema>

# Build
docker build -t $IMAGE scripts/spcs-caller-repro/

dope login

# Login to Snowflake image registry
snow spcs image-registry login

# Push
docker push $IMAGE
```

## Deploy

```sql
CREATE SERVICE DATABASE.SCHEMA.SERVICE_NAME
  IN COMPUTE POOL <CUSTOM_COMPUTE_POOL>
  FROM SPECIFICATION $$
    spec:
      containers:
      - name: repro
        image: /<database>/schema/image:tag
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
Find endpoint:
```sql
SHOW ENDPOINTS IN SERVICE DATABASE.SCHEMA.SERVICE_NAME;
```


Open the public `api` endpoint URL in a browser while logged into Snowflake:

```
https://<ingress-url>/reproduce/log_model
https://<ingress-url>/reproduce/write_pandas

```

SPCS ingress injects `Sf-Context-Current-User-Token` automatically. The response shows which operations succeed and which fail.
