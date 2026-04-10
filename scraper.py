"""
E-Jagriti Web Scraper
Exact selectors from live HTML inspection.
"""

import asyncio
import argparse
import re
import logging
import os
from datetime import datetime

from playwright.async_api import async_playwright
from db_pipeline import upsert_cases

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger(__name__)

TARGET_URL = "https://e-jagriti.gov.in/advance-case-search"


def parse_date(raw):
    if not raw or raw.strip().upper() in ("N/A", "NA", ""):
        return None
    for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(raw.strip(), fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def clean_text(raw):
    if not raw:
        return None
    return re.sub(r"\s+", " ", raw.strip()) or None


async def parse_grid_rows(page):
    """MUI DataGrid rows — data-field attributes se exact columns."""
    rows = await page.query_selector_all("div[role='row'][data-rowindex]")
    records = []
    for row in rows:
        async def get_field(f):
            cell = await row.query_selector(f"div[data-field='{f}'] .MuiDataGrid-cellContent")
            if cell:
                return clean_text(await cell.get_attribute("title") or await cell.inner_text())
            return None

        case_no      = await get_field("case_number")
        complainant  = await get_field("complainant_name")
        respondent   = await get_field("respondent_name")
        stage        = await get_field("case_stage_name")
        filing_date  = parse_date(await get_field("case_filing_date"))
        hearing_date = parse_date(await get_field("date_of_hearing"))
        next_hearing = parse_date(await get_field("date_of_next_hearing"))

        if case_no:
            records.append({
                "case_no":       case_no,
                "complainant":   complainant,
                "respondent":    respondent,
                "stage":         stage,
                "filing_date":   filing_date,
                "first_hearing": hearing_date,
                "next_hearing":  next_hearing,
                "scraped_at":    datetime.utcnow().isoformat(),
            })
    return records


async def handle_captcha(page):
    """ddddocr se auto-solve, fallback manual."""
    import ddddocr
    try:
        captcha_img = await page.query_selector("img[alt='Enter the characters shown']")
        if captcha_img:
            img_bytes = await captcha_img.screenshot()
            ocr = ddddocr.DdddOcr(show_ad=False)
            result = ocr.classification(img_bytes).strip()
            log.info("CAPTCHA auto-solved: [%s]", result)
            return result
    except Exception as e:
        log.warning("Auto CAPTCHA failed: %s — manual fallback", e)

    log.info("Browser mein CAPTCHA dekho aur type karo:")
    return input("CAPTCHA > ").strip()


async def scrape(
    commission="NCDRC",
    from_date="14/01/2025",
    to_date="21/10/2025",
    query="SHARMA",
    headless=False,
    save_to_db=True,
):
    commission_map = {"NCDRC": "1", "SCDRC": "2", "DCDRC": "3"}
    commission_value = commission_map.get(commission, "1")
    all_records = []

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(headless=headless)
        context = await browser.new_context(
            viewport={"width": 1280, "height": 900},
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124.0.0.0 Safari/537.36",
        )
        page = await context.new_page()

        # 1. Open page
        log.info("Opening advance search page...")
        await page.goto(TARGET_URL, wait_until="commit", timeout=120000)
        await asyncio.sleep(8)

        # 2. Commission radio
        try:
            await page.click(f"input[name='commission'][value='{commission_value}']")
            log.info("Commission selected: %s (value=%s)", commission, commission_value)
        except Exception as e:
            log.warning("Commission select failed: %s", e)

        await asyncio.sleep(1)

        # 3. From Date
        try:
            await page.locator("input[placeholder='DD/MM/YYYY']").first.click()
            await page.keyboard.press("Control+a")
            await page.locator("input[placeholder='DD/MM/YYYY']").first.type(from_date)
            log.info("From date: %s", from_date)
        except Exception as e:
            log.warning("From date failed: %s", e)

        await asyncio.sleep(1)

        # 4. To Date
        try:
            await page.locator("input[placeholder='DD/MM/YYYY']").nth(1).click()
            await page.keyboard.press("Control+a")
            await page.locator("input[placeholder='DD/MM/YYYY']").nth(1).type(to_date)
            log.info("To date: %s", to_date)
        except Exception as e:
            log.warning("To date failed: %s", e)

        await asyncio.sleep(1)

        # 5. Free text search
        try:
            await page.fill("input#SearchByComplainantRespondentName", query)
            log.info("Query filled: %s", query)
        except Exception as e:
            log.warning("Query fill failed: %s", e)

        await asyncio.sleep(2)

        # 6. CAPTCHA
        captcha_value = await handle_captcha(page)
        try:
            await page.fill("input#captcha", captcha_value)
            log.info("CAPTCHA filled: [%s]", captcha_value)
        except Exception as e:
            log.warning("CAPTCHA fill failed: %s", e)

        await asyncio.sleep(1)

        # 7. Submit
        try:
            await page.wait_for_selector("button[type='submit']:not([disabled])", timeout=20000)
            await page.click("button[type='submit']")
            log.info("Form submitted.")
        except Exception as e:
            log.warning("Submit failed: %s", e)

        await asyncio.sleep(5)

        # 8. Scrape all pages
        page_num = 1
        while True:
            log.info("Scraping page %d...", page_num)
            records = await parse_grid_rows(page)
            log.info("  -> %d records found", len(records))
            all_records.extend(records)

            try:
                next_btn = await page.query_selector(
                    "button[aria-label='Go to next page']:not([disabled])"
                )
                if not next_btn:
                    log.info("No more pages.")
                    break
                await next_btn.click()
                await asyncio.sleep(3)
                page_num += 1
            except Exception:
                break

        await browser.close()

    log.info("Total records scraped: %d", len(all_records))
    if save_to_db and all_records:
        upsert_cases(all_records)
    return all_records


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="E-Jagriti Scraper")
    parser.add_argument("--commission", default="NCDRC", choices=["NCDRC", "SCDRC", "DCDRC"])
    parser.add_argument("--from-date", default="14/01/2025")
    parser.add_argument("--to-date",   default="21/10/2025")
    parser.add_argument("--query",     default="SHARMA")
    parser.add_argument("--headless",  action="store_true")
    parser.add_argument("--no-db",     action="store_true")
    args = parser.parse_args()

    asyncio.run(scrape(
        commission=args.commission,
        from_date=args.from_date,
        to_date=args.to_date,
        query=args.query,
        headless=args.headless,
        save_to_db=not args.no_db,
    ))