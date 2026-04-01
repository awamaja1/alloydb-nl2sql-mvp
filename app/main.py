import os
import re
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

import sqlalchemy
from sqlalchemy import text
from google.cloud.alloydb.connector import Connector, IPTypes
import pg8000


def get_env(name: str, default: str | None = None, required: bool = False) -> str:
    value = os.getenv(name, default)
    if value:
        value = value.strip().replace('"', '').replace("'", "")  # Bersihkan spasi & kutip
    if required and not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value or ""


def is_read_only_sql(sql: str) -> bool:
    candidate = sql.strip().rstrip(";").strip()
    if not candidate:
        return False
    if ";" in candidate:
        return False

    starts_ok = candidate.lower().startswith("select") or candidate.lower().startswith("with")
    if not starts_ok:
        return False

    blocked = [
        " insert ", " update ", " delete ", " drop ", " alter ", 
        " create ", " truncate ", " grant ", " revoke ", " comment ", 
        " copy ", " call ", " do ",
    ]
    padded = f" {candidate.lower()} "
    return not any(keyword in padded for keyword in blocked)


def enforce_limit(sql: str, default_limit: int) -> str:
    candidate = sql.strip().rstrip(";").strip()
    if re.search(r"\blimit\s+\d+\b", candidate, flags=re.IGNORECASE):
        return candidate
    return f"{candidate} LIMIT {default_limit}"


class QueryRequest(BaseModel):
    question: str


class NL2SQLService:
    def __init__(self, engine: sqlalchemy.engine.Engine) -> None:
        self.engine = engine
        self.use_mock = get_env("USE_MOCK_NL2SQL", "false").lower() == "true"
        self.template_sql = get_env(
            "NL2SQL_SQL_TEMPLATE",
            "SELECT app_generate_sql(:question, :schema_context) AS generated_sql",
        )
        self.schema_context = get_env(
            "SCHEMA_CONTEXT",
            "tables: customers(customer_id, customer_name, region, segment); "
            "products(product_id, product_name, category, unit_price); "
            "orders(order_id, customer_id, product_id, order_date, quantity, total_amount, status)",
        )

    def generate_sql(self, question: str) -> str:
        if self.use_mock:
            return self._mock_generate_sql(question)

        # Adaptasi config lama ($1, $2) agar kompatibel dengan parameter binding SQLAlchemy
        query_template = self.template_sql.replace("$1", ":question").replace("$2", ":schema_context")

        try:
            with self.engine.connect() as conn:
                stmt = text(query_template)
                result = conn.execute(stmt, {"question": question, "schema_context": self.schema_context})
                row = result.fetchone()

                if not row or not row[0]:
                    raise HTTPException(status_code=500, detail="NL2SQL returned empty SQL.")
                return str(row[0])
        except Exception as exc:
            raise HTTPException(
                status_code=500,
                detail=(
                    "Failed to call NL2SQL template query. "
                    "Set NL2SQL_SQL_TEMPLATE to your AlloyDB AI query/function. "
                    f"Root error: {exc}"
                ),
            ) from exc

    @staticmethod
    def _mock_generate_sql(question: str) -> str:
        q = question.lower()
        if "top" in q and "customer" in q:
            return "SELECT c.customer_name, SUM(o.total_amount) AS total_spend FROM orders o JOIN customers c ON o.customer_id = c.customer_id GROUP BY c.customer_name ORDER BY total_spend DESC"
        if "region" in q and ("revenue" in q or "sales" in q):
            return "SELECT c.region, SUM(o.total_amount) AS revenue FROM orders o JOIN customers c ON o.customer_id = c.customer_id GROUP BY c.region ORDER BY revenue DESC"
        if "status" in q:
            return "SELECT status, COUNT(*) AS total_orders FROM orders GROUP BY status ORDER BY total_orders DESC"
        return "SELECT order_id, order_date, total_amount, status FROM orders ORDER BY order_date DESC"


@asynccontextmanager
async def lifespan(app: FastAPI):
    user = get_env("DB_USER", required=True)
    password = get_env("DB_PASSWORD", required=True)
    dbname = get_env("DB_NAME", required=True)
    
    # Deteksi apakah menggunakan URI dari Connector atau IP Private langsung
    instance_uri = get_env("INSTANCE_URI") # Format: projects/PROJ/locations/REG/clusters/CLUS/instances/INST
    host = get_env("DB_HOST")
    port = int(get_env("DB_PORT", "5432"))

    connector = Connector()

    def getconn() -> pg8000.Connection:
        if instance_uri:
            # Menggunakan AlloyDB Connector (Best Practice di GCP)
            return connector.connect(
                instance_uri,
                "pg8000",
                user=user,
                password=password,
                db=dbname,
                enable_iam_auth=False,
                ip_type=IPTypes.PRIVATE
            )
        else:
            # Fallback otomatis menggunakan pg8000 biasa dengan Private IP
            return pg8000.connect(
                user=user,
                password=password,
                database=dbname,
                host=host,
                port=port
            )

    try:
        # Konfigurasi SQLAlchemy Engine dengan Pooling yang tangguh
        engine = sqlalchemy.create_engine(
            "postgresql+pg8000://",
            creator=getconn,
            pool_pre_ping=True,   # Otomatis cek koneksi mati sebelum mengeksekusi query
            pool_size=5,
            max_overflow=2,
            pool_timeout=30,
        )
        app.state.engine = engine
        app.state.nl2sql_service = NL2SQLService(engine)
        app.state.connector = connector
        print("Database engine initialized successfully.")
    except Exception as e:
        print(f"FAILED TO INITIALIZE POOL: {e}")
        app.state.engine = None
        app.state.connector = connector

    try:
        yield
    finally:
        # Bersihkan resource saat aplikasi mati
        if getattr(app.state, "engine", None):
            app.state.engine.dispose()
        if getattr(app.state, "connector", None):
            app.state.connector.close()


app = FastAPI(title="AlloyDB NL2SQL MVP", lifespan=lifespan)
app.mount("/static", StaticFiles(directory="app/static"), name="static")
templates = Jinja2Templates(directory="app/templates")


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    return templates.TemplateResponse("index.html", {"request": request})


@app.get("/health")
def health() -> dict[str, Any]:
    if not app.state.engine:
        raise HTTPException(status_code=500, detail="Database engine not initialized")
    
    try:
        with app.state.engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ok"}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Database health check failed: {exc}") from exc


@app.post("/query")
def query(payload: QueryRequest) -> dict[str, Any]:
    if not app.state.engine:
        raise HTTPException(status_code=500, detail="Database engine is offline")

    question = payload.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    # 1. Generate SQL
    generated_sql = app.state.nl2sql_service.generate_sql(question)

    if not is_read_only_sql(generated_sql):
        raise HTTPException(
            status_code=400,
            detail=f"Generated SQL is not read-only and was blocked: {generated_sql}",
        )

    safe_sql = enforce_limit(generated_sql, default_limit=int(get_env("DEFAULT_LIMIT", "20")))

    # 2. Execute SQL
    try:
        with app.state.engine.connect() as conn:
            result = conn.execute(text(safe_sql))
            # Mengambil baris data dan mengubahnya menjadi dictionary menggunakan SQLAlchemy mappings
            rows = result.mappings().all()
            result_rows = [dict(row) for row in rows]
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Query execution failed: {exc}") from exc

    return {
        "question": question,
        "generated_sql": safe_sql,
        "row_count": len(result_rows),
        "rows": result_rows,
    }