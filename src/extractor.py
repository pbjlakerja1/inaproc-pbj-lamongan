"""Download the INAPROC CSV through the public dashboard UI only.

This module deliberately does not call internal dashboard export endpoints,
reconstruct request signatures, or inject browser credentials.
"""
from __future__ import annotations

import os
import re
from pathlib import Path
from urllib.parse import urlencode

from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright

DASHBOARD_URL = "https://data.inaproc.id/realisasi"


def _http_error_diagnostics(response) -> str:
    """Return a short, sanitized summary of an HTTP error response."""
    headers = response.headers
    safe_header_names = (
        "server",
        "content-type",
        "content-length",
        "date",
        "via",
        "cf-ray",
        "cf-mitigated",
        "x-request-id",
        "x-correlation-id",
        "x-cache",
        "x-azure-ref",
        "x-amzn-trace-id",
    )
    safe_headers = {
        name: headers[name]
        for name in safe_header_names
        if name in headers
    }

    body_preview = "(body preview unavailable)"
    try:
        content_length = int(headers.get("content-length", "0") or "0")
        if content_length <= 65536:
            body_preview = " ".join(response.text().split())[:1200]
        else:
            body_preview = "(response body larger than 64 KiB; omitted)"
    except Exception:
        pass

    return (
        f"status={response.status}; "
        f"method={response.request.method}; "
        f"url={response.url!r}; "
        f"safe_headers={safe_headers!r}; "
        f"body_preview={body_preview!r}"
    )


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
    Set PLAYWRIGHT_BROWSER_CHANNEL=chrome to use installed Google Chrome.
    """
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    url = build_dashboard_url(year, agency_type, agency_code)

    browser = None
    context = None
    page = None

    try:
        with sync_playwright() as playwright:
            launch_options: dict[str, object] = {"headless": headless}
            browser_channel = os.getenv("PLAYWRIGHT_BROWSER_CHANNEL", "").strip()
            if browser_channel:
                launch_options["channel"] = browser_channel

            browser = playwright.chromium.launch(**launch_options)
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
                    "Dashboard menolak request. "
                    + _http_error_diagnostics(response)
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

        details = [
            "Ekstraksi melalui UI INAPROC gagal.",
            f"URL awal: {url!r}",
            f"URL akhir: {final_url!r}",
            f"Judul halaman: {page_title!r}",
            f"Penyebab: {exc}",
        ]
        raise RuntimeError("\n".join(details)) from exc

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



def build_rup_dashboard_url(year: int, agency_type: str, agency_code: str) -> str:
    """Build the public RUP dashboard URL using its visible filter parameters."""
    query = urlencode(
        {
            "tahun": str(year),
            "jenis_klpd": str(agency_type),
            "instansi": str(agency_code),
        }
    )
    return f"https://data.inaproc.id/rup?{query}"


def download_rup_csv(
    *,
    year: int,
    agency_type: str,
    agency_code: str,
    output_path: Path,
    headless: bool = True,
) -> Path:
    """Download the RUP CSV through the visible dashboard UI only."""
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    url = build_rup_dashboard_url(year, agency_type, agency_code)

    browser = None
    context = None
    page = None
    try:
        with sync_playwright() as playwright:
            launch_options: dict[str, object] = {"headless": headless}
            browser_channel = os.getenv("PLAYWRIGHT_BROWSER_CHANNEL", "").strip()
            if browser_channel:
                launch_options["channel"] = browser_channel

            browser = playwright.chromium.launch(**launch_options)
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
                    "Dashboard RUP menolak request. "
                    + _http_error_diagnostics(response)
                )

            control = _find_download_control(page)
            with page.expect_download(timeout=90_000) as download_info:
                control.click(timeout=20_000)
            download = download_info.value
            failure = download.failure()
            if failure:
                raise RuntimeError(
                    f"Browser melaporkan kegagalan unduhan RUP: {failure}"
                )
            download.save_as(str(output_path))

        if not output_path.exists() or output_path.stat().st_size == 0:
            raise RuntimeError(
                "Unduhan RUP selesai tetapi file CSV tidak ditemukan atau kosong."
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
            "Ekstraksi CSV RUP melalui UI INAPROC gagal. "
            f"URL awal: {url!r}; URL akhir: {final_url!r}; "
            f"Judul halaman: {page_title!r}; Penyebab: {exc}"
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
