"""
db_pipeline.py
==============
Connects to PostgreSQL and upserts scraped e-Jagriti case records.

Env vars required:
    DB_HOST, DB_PORT, DB_NAME, DB_USER, DB_PASSWORD
"""

import os
import logging
from dotenv import load_dotenv
load_dotenv()
from typing import Any
import psycopg2
from psycopg2.extras import execute_values

log = logging.getLogger(__name__)


def _get_conn():
    return psycopg2.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=int(os.getenv("DB_PORT", 5432)),
        dbname=os.getenv("DB_NAME", "ejagriti"),
        user=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASSWORD", "postgres"),
    )


def upsert_cases(records: list[dict[str, Any]]) -> int:
    """
    Upsert a list of case dicts into e_jagriti_cases.
    Returns the number of rows affected.
    """
    if not records:
        return 0

    # Deduplicate by case_no — last occurrence wins
    seen = {}
    for r in records:
        if r.get("case_no"):
            seen[r["case_no"]] = r
    records = list(seen.values())

    sql = """
        INSERT INTO e_jagriti_cases
            (case_no, complainant, respondent, filing_date,
             first_hearing, next_hearing, stage, scraped_at)
        VALUES %s
        ON CONFLICT (case_no) DO UPDATE SET
            complainant   = EXCLUDED.complainant,
            respondent    = EXCLUDED.respondent,
            filing_date   = EXCLUDED.filing_date,
            first_hearing = EXCLUDED.first_hearing,
            next_hearing  = EXCLUDED.next_hearing,
            stage         = EXCLUDED.stage,
            scraped_at    = EXCLUDED.scraped_at;
    """

    rows = [
        (
            r.get("case_no"),
            r.get("complainant"),
            r.get("respondent"),
            r.get("filing_date") or None,
            r.get("first_hearing") or None,
            r.get("next_hearing") or None,
            r.get("stage"),
            r.get("scraped_at"),
        )
        for r in records
        if r.get("case_no")
    ]

    conn = _get_conn()
    try:
        with conn:
            with conn.cursor() as cur:
                execute_values(cur, sql, rows)
        log.info("Upserted %d records into e_jagriti_cases.", len(rows))
        return len(rows)
    finally:
        conn.close()