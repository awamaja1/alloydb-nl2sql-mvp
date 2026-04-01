# AlloyDB NL2SQL MVP (Track 3)

This project delivers a practical NL-to-SQL web app on AlloyDB for Track 3 submission.
It is designed for rapid implementation from Google Cloud Console and Cloud Shell.

## What this MVP proves

1. Custom dataset is stored in AlloyDB (not default lab dataset).
2. Custom schema is created with three business tables: customers, products, orders.
3. Natural-language questions are converted to SQL using AlloyDB AI integration.
4. Generated SQL is validated as read-only before execution.
5. SQL is executed against AlloyDB and results are returned in UI and API.
6. The app is deployable to Cloud Run with private connectivity to AlloyDB.

## Current workspace structure

- app/main.py: FastAPI app, NL2SQL service, SQL safety guard, DB connection lifecycle.
- app/templates/index.html: Web UI for asking NL questions and showing SQL/results.
- app/static/style.css: UI styling.
- sql/schema.sql: Schema creation script.
- sql/seed.sql: Seed data script.
- Dockerfile: Container build and runtime command.
- Procfile: Process entry for uvicorn.
- .env: Environment configuration used in this workspace.
- docs/IMPLEMENTATION-GCP-CONSOLE-2H.md: Full step-by-step Console + Cloud Shell runbook.
- docs/IMPLEMENTATION-2H.md: Additional implementation guide.

## Runtime behavior (aligned with code)

Based on app/main.py:

1. App exposes:
   - GET /health
   - POST /query
   - GET / (simple web UI)

2. NL2SQL generation:
   - Uses NL2SQL_SQL_TEMPLATE from environment.
   - Supports template placeholders with $1 and $2, internally converted to named parameters.
   - Default schema context is available and can be overridden by SCHEMA_CONTEXT.

3. SQL safety:
   - Only single read-only SELECT or WITH statements are allowed.
   - Non-read-only statements are blocked.
   - LIMIT is enforced automatically if missing.

4. Database connectivity:
   - Preferred: AlloyDB Connector via INSTANCE_URI.
   - Fallback: direct private IP via DB_HOST and DB_PORT.

## Environment variables

Minimum required:

- DB_USER
- DB_PASSWORD
- DB_NAME

Recommended for this workspace:

- PROJECT_ID
- REGION
- CLUSTER_NAME
- INSTANCE_NAME
- CLOUD_RUN_SERVICE
- VPC_CONNECTOR
- DB_SSLMODE
- DB_PORT
- DEFAULT_LIMIT
- INSTANCE_URI
- NL2SQL_SQL_TEMPLATE
- SCHEMA_CONTEXT

Optional:

- USE_MOCK_NL2SQL=true for mock SQL generation (without AlloyDB AI call)

Example values are already present in .env.

## Database setup

Run the SQL scripts on AlloyDB (in order):

```sql
\i sql/schema.sql
\i sql/seed.sql
```

Manual validation queries:

```sql
SELECT c.region, SUM(o.total_amount) AS revenue
FROM orders o
JOIN customers c ON c.customer_id = o.customer_id
GROUP BY c.region
ORDER BY revenue DESC;

SELECT c.customer_name, SUM(o.total_amount) AS total_spend
FROM orders o
JOIN customers c ON c.customer_id = o.customer_id
GROUP BY c.customer_name
ORDER BY total_spend DESC;
```

## NL2SQL configuration

This project expects the template query to return one row and one generated SQL column.

Template currently used in workspace:

```text
SELECT app_generate_sql($1, $2) AS generated_sql
```

You can keep this in NL2SQL_SQL_TEMPLATE, and the app will bind:

- $1 -> question
- $2 -> schema_context

## Run locally (quick test)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Get-Content .env | ForEach-Object {
  if ($_ -match '^(.*?)=(.*)$') {
    [System.Environment]::SetEnvironmentVariable($matches[1], $matches[2])
  }
}
uvicorn app.main:app --reload --host 0.0.0.0 --port 8080
```

Open:

- http://localhost:8080

## Deploy to Cloud Run

```powershell
gcloud config set project YOUR_PROJECT_ID
gcloud run deploy alloydb-nl2sql-mvp `
  --source . `
  --region us-central1 `
  --allow-unauthenticated `
  --vpc-connector YOUR_VPC_CONNECTOR `
  --vpc-egress private-ranges-only `
  --set-env-vars DB_USER=postgres,DB_PASSWORD=YOUR_PASSWORD,DB_NAME=postgres,DB_PORT=5432,DB_SSLMODE=require,DEFAULT_LIMIT=20,INSTANCE_URI=projects/YOUR_PROJECT/locations/us-central1/clusters/YOUR_CLUSTER/instances/YOUR_INSTANCE,NL2SQL_SQL_TEMPLATE="SELECT app_generate_sql($1, $2) AS generated_sql",SCHEMA_CONTEXT="tables: customers(customer_id, customer_name, region, segment); products(product_id, product_name, category, unit_price); orders(order_id, customer_id, product_id, order_date, quantity, total_amount, status)"
```

Smoke test:

```powershell
curl https://YOUR_SERVICE_URL/health
curl -X POST https://YOUR_SERVICE_URL/query -H "Content-Type: application/json" -d '{"question":"Top customers by total spend"}'
```

## Submission checklist

1. Public Cloud Run URL is accessible.
2. At least one end-to-end NL -> SQL -> result demo works.
3. Evidence of custom schema and custom dataset is shown.
4. Deck includes idea, build criteria mapping, opportunities/USP, features, flow diagram, technologies, and live URL.

## Note for evaluators

NL2SQL_SQL_TEMPLATE is intentionally configurable to adapt to AlloyDB AI capabilities available in each environment/version.
