-- =============================================================
-- E-Jagriti Cases Table DDL
-- PostgreSQL 14+
-- =============================================================

CREATE TABLE IF NOT EXISTS e_jagriti_cases (
    case_no        VARCHAR(255)             NOT NULL,
    complainant    TEXT,
    respondent     TEXT,
    filing_date    DATE,
    first_hearing  DATE,
    next_hearing   DATE,
    stage          VARCHAR(100),
    scraped_at     TIMESTAMP WITH TIME ZONE DEFAULT NOW(),

    CONSTRAINT pk_e_jagriti_cases PRIMARY KEY (case_no)
);

-- Index for full-text search on complainant / respondent
CREATE INDEX IF NOT EXISTS idx_ejagriti_complainant
    ON e_jagriti_cases USING gin(to_tsvector('english', coalesce(complainant, '')));

CREATE INDEX IF NOT EXISTS idx_ejagriti_respondent
    ON e_jagriti_cases USING gin(to_tsvector('english', coalesce(respondent, '')));

-- Index for stage-based filters
CREATE INDEX IF NOT EXISTS idx_ejagriti_stage ON e_jagriti_cases (stage);

-- Index for date-range queries
CREATE INDEX IF NOT EXISTS idx_ejagriti_filing_date ON e_jagriti_cases (filing_date);
