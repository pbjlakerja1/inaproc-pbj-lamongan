""""Compatibility smoke test for CloakBrowser on GitHub Actions.

This test only opens example.com. It does not access INAPROC or attempt to
bypass any site's access controls.
"""
from __future__ import annotations

import json
import os
import sys
from importlib.metadata import PackageNotFoundError, version


def main() -> int:
    if not os.environ.get("CLOAKBROWSER_LICENSE_KEY", "").strip():
        print(
            "CLOAKBROWSER_LICENSE_KEY belum tersedia. "
            "Tambahkan free license key sebagai GitHub Actions Secret.",
            file=sys.stderr,
        )
        return 2

    try:
        package_version = version("cloakbrowser")
    except PackageNotFoundError:
        package_version = "unknown"

    try:
        from cloakbrowser import launch
    except Exception as exc:
        print(json.dumps({
            "status": "import_error",
            "cloakbrowser_version": package_version,
            "error": f"{type(exc).__name__}: {str(exc)[:300]}",
        }, ensure_ascii=False, indent=2))
        return 2

    browser = None
    try:
        browser = launch()
        page = browser.new_page()
        response = page.goto(
            "https://example.com",
            wait_until="domcontentloaded",
            timeout=30000,
        )
        result = {
            "status": "passed" if response and response.status == 200 else "failed",
            "cloakbrowser_version": package_version,
            "http_status": response.status if response else None,
            "page_title": page.title(),
            "final_url": page.url,
            "test_target": "https://example.com",
            "note": "Compatibility test only; no INAPROC access was attempted.",
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["status"] == "passed" else 1
    except Exception as exc:
        print(json.dumps({
            "status": "browser_error",
            "cloakbrowser_version": package_version,
            "error": f"{type(exc).__name__}: {str(exc)[:500]}",
            "note": "No INAPROC access was attempted.",
        }, ensure_ascii=False, indent=2))
        return 1
    finally:
        if browser is not None:
            try:
                browser.close()
            except Exception:
                pass


if __name__ == "__main__":
    raise SystemExit(main())
