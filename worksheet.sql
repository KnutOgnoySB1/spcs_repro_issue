-- Caller's Rights:
GRANT ALL INHERITED CALLER PRIVILEGES ON ALL DATABASES IN ACCOUNT TO ROLE public;                                                                                        
GRANT ALL INHERITED CALLER PRIVILEGES ON ALL SCHEMAS IN ACCOUNT TO ROLE public;                                                                                          
GRANT ALL INHERITED CALLER PRIVILEGES ON ALL TABLES IN ACCOUNT TO ROLE public;  

GRANT ALL INHERITED CALLER PRIVILEGES ON ALL VIEWS IN ACCOUNT TO ROLE public;                                                                                            
GRANT ALL INHERITED CALLER PRIVILEGES ON ALL FUNCTIONS IN ACCOUNT TO ROLE public;                                                                                        
GRANT ALL INHERITED CALLER PRIVILEGES ON ALL PROCEDURES IN ACCOUNT TO ROLE public;                                                                                       
GRANT ALL INHERITED CALLER PRIVILEGES ON ALL WAREHOUSES IN ACCOUNT TO ROLE public;  

GRANT ALL INHERITED CALLER PRIVILEGES

GRANT ALL CALLER PRIVILEGES ON WAREHOUSE COMPUTE_WH TO ROLE public;

GRANT ALL INHERITED CALLER PRIVILEGES ON ALL STAGES IN ACCOUNT TO ROLE PUBLIC;

GRANT ALL INHERITED CALLER PRIVILEGES ON ALL MODELS IN ACCOUNT TO ROLE PUBLIC;


-- Service
CREATE SERVICE DATAPLATTFORM.PUBLIC.SPCS_CALLER_REPRO
  IN COMPUTE POOL KERNEL_COMPUTE_POOL
  FROM SPECIFICATION $$
    spec:
      containers:
      - name: repro
        image: /dataplattform/public/repro:latest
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


SHOW ENDPOINTS IN SERVICE DATAPLATTFORM.PUBLIC.SPCS_CALLER_REPRO;
