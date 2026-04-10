"""
main.py  –  E-Jagriti FastAPI Application
==========================================
Run:
    uvicorn api.main:app --host 0.0.0.0 --port 8000 --reload
"""

import os
from contextlib import asynccontextmanager
from dotenv import load_dotenv
load_dotenv()
from typing import Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse
import databases
import sqlalchemy
from pydantic import BaseModel
from datetime import date, datetime


# ──────────────────────────────────────────────
# DATABASE SETUP (async via `databases` library)
# ──────────────────────────────────────────────
DB_HOST     = os.getenv("DB_HOST",     "localhost")
DB_PORT     = os.getenv("DB_PORT",     "5432")
DB_NAME     = os.getenv("DB_NAME",     "ejagriti")
DB_USER     = os.getenv("DB_USER",     "postgres")
DB_PASSWORD = os.getenv("DB_PASSWORD", "postgres")

DATABASE_URL = "postgresql+asyncpg://postgres:postgres123@localhost:5432/ejagriti"

database = databases.Database(DATABASE_URL)

metadata = sqlalchemy.MetaData()

cases_table = sqlalchemy.Table(
    "e_jagriti_cases",
    metadata,
    sqlalchemy.Column("case_no",        sqlalchemy.String(255), primary_key=True),
    sqlalchemy.Column("complainant",    sqlalchemy.Text),
    sqlalchemy.Column("respondent",     sqlalchemy.Text),
    sqlalchemy.Column("filing_date",    sqlalchemy.Date),
    sqlalchemy.Column("first_hearing",  sqlalchemy.Date),
    sqlalchemy.Column("next_hearing",   sqlalchemy.Date),
    sqlalchemy.Column("stage",          sqlalchemy.String(100)),
    sqlalchemy.Column("scraped_at",     sqlalchemy.DateTime(timezone=True)),
)


# ──────────────────────────────────────────────
# PYDANTIC MODELS
# ──────────────────────────────────────────────
class CaseOut(BaseModel):
    case_no:       str
    complainant:   Optional[str] = None
    respondent:    Optional[str] = None
    filing_date:   Optional[date] = None
    first_hearing: Optional[date] = None
    next_hearing:  Optional[date] = None
    stage:         Optional[str] = None
    scraped_at:    Optional[datetime] = None

    class Config:
        from_attributes = True


class PaginatedCases(BaseModel):
    total:   int
    limit:   int
    offset:  int
    results: list[CaseOut]


# ──────────────────────────────────────────────
# APP LIFESPAN
# ──────────────────────────────────────────────
@asynccontextmanager
async def lifespan(app: FastAPI):
    await database.connect()
    yield
    await database.disconnect()


# ──────────────────────────────────────────────
# APP INIT
# ──────────────────────────────────────────────
app = FastAPI(
    title="E-Jagriti Cases API",
    version="1.0.0",
    description="Query scraped consumer case data from the e-Jagriti portal.",
    lifespan=lifespan,
)


# ──────────────────────────────────────────────
# HEALTH CHECK
# ──────────────────────────────────────────────
@app.get("/health", tags=["Health"])
async def health():
    return {"status": "ok"}


# ──────────────────────────────────────────────
# ENDPOINT 1 — List Cases (paginated)
# ──────────────────────────────────────────────
@app.get(
    "/api/v1/cases",
    response_model=PaginatedCases,
    summary="List all cases with pagination",
    tags=["Cases"],
)
async def list_cases(
    limit:  int = Query(default=30, ge=1, le=200, description="Number of results per page"),
    offset: int = Query(default=0,  ge=0,          description="Number of results to skip"),
):
    count_query = sqlalchemy.select(sqlalchemy.func.count()).select_from(cases_table)
    total = await database.fetch_val(count_query)

    query = (
        cases_table.select()
        .order_by(cases_table.c.filing_date.desc().nullslast())
        .limit(limit)
        .offset(offset)
    )
    rows = await database.fetch_all(query)

    return PaginatedCases(
        total=total,
        limit=limit,
        offset=offset,
        results=[CaseOut(**dict(r)) for r in rows],
    )


# ──────────────────────────────────────────────
# ENDPOINT 2 — Get Case by case_no
# ──────────────────────────────────────────────
@app.get(
    "/api/v1/cases/case_no/{case_no}",
    response_model=CaseOut,
    summary="Retrieve a single case by its Case Number",
    tags=["Cases"],
)
async def get_case_by_id(case_no: str):
    query = cases_table.select().where(cases_table.c.case_no == case_no)
    row = await database.fetch_one(query)
    if not row:
        raise HTTPException(status_code=404, detail=f"Case '{case_no}' not found.")
    return CaseOut(**dict(row))


# ──────────────────────────────────────────────
# ENDPOINT 3 — Search Cases
# ──────────────────────────────────────────────
@app.get(
    "/api/v1/cases/search",
    response_model=PaginatedCases,
    summary="Search cases by complainant or respondent (case-insensitive partial match)",
    tags=["Cases"],
)
async def search_cases(
    q:      str = Query(..., min_length=1, description="Search term for complainant/respondent"),
    limit:  int = Query(default=30, ge=1, le=200),
    offset: int = Query(default=0,  ge=0),
):
    term = f"%{q.lower()}%"
    condition = sqlalchemy.or_(
        sqlalchemy.func.lower(cases_table.c.complainant).like(term),
        sqlalchemy.func.lower(cases_table.c.respondent).like(term),
    )

    count_query = (
        sqlalchemy.select(sqlalchemy.func.count())
        .select_from(cases_table)
        .where(condition)
    )
    total = await database.fetch_val(count_query)

    query = (
        cases_table.select()
        .where(condition)
        .order_by(cases_table.c.filing_date.desc().nullslast())
        .limit(limit)
        .offset(offset)
    )
    rows = await database.fetch_all(query)

    return PaginatedCases(
        total=total,
        limit=limit,
        offset=offset,
        results=[CaseOut(**dict(r)) for r in rows],
    )


# ──────────────────────────────────────────────
# GLOBAL EXCEPTION HANDLER
# ──────────────────────────────────────────────
@app.exception_handler(Exception)
async def global_exception_handler(request, exc):
    return JSONResponse(
        status_code=500,
        content={"detail": "Internal server error.", "error": str(exc)},
    )
