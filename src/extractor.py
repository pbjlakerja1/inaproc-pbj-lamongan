"""Download the INAPROC CSV through the public dashboard UI only.

This module deliberately does not call internal dashboard export endpoints,
reconstruct request signatures, or inject browser credentials.
"""
from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import urlencode

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

DASHBOARD_URL = "https://data.inaproc.id/realisasi"


def build_dashboard_url(year: int, agency_type: str, agency_code: str) -> str:
    """Build the dashboard URL using its visible page filter parameters."""
    query = urlencode(
        {
            "tahun": str(year),
            "jenis": str(agency_type),
            "instansi": str(agency_code),
        }
    )
    return f"{DASHBOARD_URL}?{query}"


def _find_download_control(page):
    """Find a visible Download CSV control using accessible UI locators."""
    name = re.compile(r"download\s*csv", re.IGNORECASE)
    candidates = (
        page.get_by_role("button", name=name),
        page.get_by_role("link", name=name),
        page.get_by_role("menuitem", name=name),
        page.get_by_text("Download CSV", exact=True),
    )

    for locator in candidates:
        try:
            locator.first.wait_for(state="visible", timeout=8_000)
            return locator.first
        except PlaywrightTimeoutError:
            continue

    try:
        button_labels = page.get_by_role("button").all_text_contents(timeout=5_000)
    except Exception:
        button_labels = []

    labels = [" ".join(label.split())[:80] for label in button_labels[:20]]
    raise RuntimeError(
        "Kontrol 'Download CSV' tidak ditemukan. "
        f"Judul halaman: {page.title()!r}. "
        f"Label tombol yang terlihat: {labels!r}"
    )


def download_realisasi_csv(
    *,
    year: int,
    agency_type: str,
    agency_code: str,
    output_path: Path,
    headless: bool = True,
) -> Path:
    """Download a CSV by navigating and clicking the dashboard UI.

    No API request signing, cookies, tokens, or credentials are fabricated.
    """
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    url = build_dashboard_url(year, agency_type, agency_code)

    browser = None
    context = None
    page = None

    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=headless)
            context = browser.new_context(
                accept_downloads=True,
                locale="id-ID",
                timezone_id="Asia/Jakarta",
            )
            page = context.new_page()
            response = page.goto(
                url,
                wait_until="domcontentloaded",
                timeout=60_000,
            )

            if response is not None and response.status >= 400:
                raise RuntimeError(
                    f"Dashboard mengembalikan HTTP {response.status}."
                )

            control = _find_download_control(page)
            with page.expect_download(timeout=90_000) as download_info:
                control.click(timeout=20_000)

            download = download_info.value
            failure = download.failure()
            if failure:
                raise RuntimeError(
                    f"Browser melaporkan kegagalan unduhan: {failure}"
                )

            download.save_as(str(output_path))

        if not output_path.exists() or output_path.stat().st_size == 0:
            raise RuntimeError(
                "Unduhan selesai tetapi file CSV tidak ditemukan atau kosong."
            )

        return output_path

    except Exception as exc:
        page_title = "unknown"
        final_url = url
        if page is not None:
            try:
                page_title = page.title()
                final_url = page.url
            except Exception:
                pass

        raise RuntimeError(
            "Ekstraksi melalui UI INAPROC gagal.\\n"
            f"URL awal: {url!r}\\n"
            f"URL akhir: {final_url!r}\\n"
            f"Judul halaman: {page_title!r}\\n"
            f"Penyebab: {exc}"
        ) from exc

    finally:
        if context is not None:
            try:
                context.close()
            except Exception:
                pass
        if browser is not None:
            try:
                browser.close()
            except Exception:
                pass
