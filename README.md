# E-Jagriti Data Pipeline & API

A full-stack solution to scrape consumer case data from the [e-Jagriti portal](https://e-jagriti.gov.in/advance-case-search), persist it in PostgreSQL, and expose it via a FastAPI REST API.

---

## Project Structure

```
Legstify/
├── scraper.py          # Playwright-based web scraper with CAPTCHA handling
├── db_pipeline.py      # PostgreSQL upsert logic (psycopg2)
├── main.py             # FastAPI application (3 endpoints)
├── requirements.txt    # Python dependencies
├── .env                # Environment variables (DB credentials)
└── README.md
```

---

## Prerequisites

| Tool | Version |
|------|---------|
| Python | 3.11+ |
| PostgreSQL | 14+ |
| pip | latest |

---

## Setup

### 1. Clone & create virtual environment

```bash
git clone https://github.com/Ajitsingh4362/ejagriti-scraper.git
cd ejagriti-scraper
python -m venv venv
venv\Scripts\activate         # Windows
# source venv/bin/activate    # Linux/Mac
pip install -r requirements.txt
playwright install chromium
```

### 2. Configure environment variables

Create a `.env` file in the project root:

```env
DB_HOST=localhost
DB_PORT=5432
DB_NAME=ejagriti
DB_USER=postgres
DB_PASSWORD=your_password_here
```

| Variable | Description | Default |
|----------|-------------|---------|
| `DB_HOST` | PostgreSQL host | `localhost` |
| `DB_PORT` | PostgreSQL port | `5432` |
| `DB_NAME` | Database name | `ejagriti` |
| `DB_USER` | DB username | `postgres` |
| `DB_PASSWORD` | DB password | — |

### 3. Create the database and table

Open pgAdmin or psql and run:

```sql
CREATE DATABASE ejagriti;

CREATE TABLE IF NOT EXISTS e_jagriti_cases (
    case_no        VARCHAR(255) PRIMARY KEY,
    complainant    TEXT,
    respondent     TEXT,
    filing_date    DATE,
    first_hearing  DATE,
    next_hearing   DATE,
    stage          VARCHAR(100),
    scraped_at     TIMESTAMPTZ
);
```

---

## Running the Scraper

```bash
python scraper.py \
  --commission NCDRC \
  --from-date 14/01/2025 \
  --to-date 21/10/2025 \
  --query "SHARMA"
```

### CLI Arguments

| Argument | Default | Description |
|----------|---------|-------------|
| `--commission` | `NCDRC` | Commission to search (`NCDRC`, `SCDRC`, `DCDRC`) |
| `--from-date` | `14/01/2025` | Start filing date (DD/MM/YYYY) |
| `--to-date` | `21/10/2025` | End filing date (DD/MM/YYYY) |
| `--query` | `SHARMA` | Free-text search term (complainant/respondent) |

---

## CAPTCHA Handling

The e-Jagriti portal uses a **text-based image CAPTCHA** on the advance search form. Two strategies are implemented:

### Strategy 1 — Auto-solve via ddddocr (default)

- The scraper takes a screenshot of the CAPTCHA image.
- `ddddocr` (an OCR library) automatically reads and fills the CAPTCHA value.
- Works reliably for simple alphanumeric CAPTCHAs.
- No external API or cost required.

### Strategy 2 — Manual Fallback

If `ddddocr` fails to solve the CAPTCHA automatically:
1. The terminal pauses and prompts:
   ```
   CAPTCHA > _
   ```
2. The browser window remains open (headless mode is off by default).
3. The operator reads the CAPTCHA from the browser and types it in the terminal.
4. The scraper fills the CAPTCHA field and submits the form.

### Why not a paid CAPTCHA service?

The CAPTCHA here is a simple alphanumeric text image (not reCAPTCHA / hCaptcha), so `ddddocr` handles it automatically in most cases. For fully automated large-scale scraping, you can integrate [2captcha](https://2captcha.com/) by replacing the `handle_captcha()` function in `scraper.py`.

---

## Running the API Server

```bash
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

Interactive API docs available at: **http://localhost:8000/docs**

---

## API Endpoints

### 1. List All Cases

```
GET /api/v1/cases?limit=30&offset=0
```

Returns a paginated list of all cases ordered by filing date (descending).

**Example:**
```bash
curl "http://localhost:8000/api/v1/cases?limit=10&offset=0"
```

**Response:**
```json
{
  "total": 722,
  "limit": 10,
  "offset": 0,
  "results": [
    {
      "case_no": "NC/RP/148/2025",
      "complainant": "PREETI SHARMA",
      "respondent": "G.K. RAWAT",
      "filing_date": "2025-01-14",
      "first_hearing": "2025-02-25",
      "next_hearing": null,
      "stage": "DISPOSED OFF",
      "scraped_at": "2026-04-10T08:30:00+00:00"
    }
  ]
}
```

---

### 2. Get Case by Case Number

```
GET /api/v1/cases/case_no/{case_no}
```

Returns a single case record by its unique case number.

**Example:**
```bash
curl "http://localhost:8000/api/v1/cases/case_no/NC%2FRP%2F148%2F2025"
```

**Response (200):**
```json
{
  "case_no": "NC/RP/148/2025",
  "complainant": "PREETI SHARMA",
  "respondent": "G.K. RAWAT",
  "filing_date": "2025-01-14",
  "first_hearing": "2025-02-25",
  "next_hearing": null,
  "stage": "DISPOSED OFF",
  "scraped_at": "2026-04-10T08:30:00+00:00"
}
```

**Response (404):**
```json
{ "detail": "Case 'NC/RP/999/2025' not found." }
```

---

### 3. Search Cases

```
GET /api/v1/cases/search?q={term}&limit=30&offset=0
```

Case-insensitive partial match against both `complainant` and `respondent` columns.

**Example:**
```bash
curl "http://localhost:8000/api/v1/cases/search?q=sharma&limit=5"
```

**Response:**
```json
{
  "total": 722,
  "limit": 5,
  "offset": 0,
  "results": [ ... ]
}
```

---

## HTTP Status Codes

| Code | Meaning |
|------|---------|
| 200 | Success |
| 400 | Bad request (invalid query params) |
| 404 | Case not found |
| 500 | Internal server error |

---

## Data Pipeline Logic

- **New record**: If `case_no` doesn't exist → `INSERT`
- **Existing record**: If `case_no` already exists → `UPDATE` all mutable fields (`complainant`, `respondent`, `filing_date`, `first_hearing`, `next_hearing`, `stage`, `scraped_at`)
- Implemented using PostgreSQL `INSERT ... ON CONFLICT (case_no) DO UPDATE`
- Duplicate records within the same scrape batch are deduplicated before insertion.

---

## Tech Stack

| Component | Technology |
|-----------|------------|
| Scraper | Python, Playwright |
| CAPTCHA | ddddocr (OCR) |
| Database | PostgreSQL, psycopg2 |
| API | FastAPI, asyncpg, SQLAlchemy Core |
| Server | Uvicorn |