"""Read-only Browserless smoke test for the public INAPROC dashboard.

This test uses Browserless /function only to open the ordinary dashboard URL
and report navigation status. It does not solve or bypass challenges, use
proxies, call internal INAPROC endpoints, or click export controls.
"""
from __future__ import annotations

import json
import os
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

DASHBOARD_URL = (
    "https://data.inaproc.id/realisasi"
    "?tahun=2026&jenis=4&instansi=D174"
)
BROWSERLESS_FUNCTION_URL = "https://production-sfo.browserless.io/function"

BROWSER_CODE = r"""
export default async ({ page }) => {
  let navigationResponse = null;
  let navigationError = null;

  try {
    navigationResponse = await page.goto(
      "https://data.inaproc.id/realisasi?tahun=2026&jenis=4&instansi=D174",
      { waitUntil: "domcontentloaded", timeout: 45000 }
    );
    await new Promise((resolve) => setTimeout(resolve, 1500));
  } catch (error) {
    navigationError = String(error).slice(0, 300);
  }

  const headers = navigationResponse
    ? navigationResponse.headers()
    : {};
  const title = await page.title().catch(() => "");
  const bodyText = await page
    .evaluate(() => document.body?.innerText || "")
    .catch(() => "");
  const preview = bodyText.replace(/\s+/g, " ").slice(0, 350);

  const cfMitigated = String(headers["cf-mitigated"] || "").toLowerCase();
  const pageText = title + " " + preview;
  const challengeText =
    /just a moment|checking your browser|verify you are human|attention required|enable javascript and cookies/i
      .test(pageText);
  const accessDeniedText =
    /akses ditolak|kami mengamankan situs ini|aktivitas yang tidak biasa|access denied|request blocked|you have been blocked/i
      .test(pageText);

  return {
    navigation_status: navigationResponse
      ? navigationResponse.status()
      : null,
    final_url: page.url(),
    page_title: title,
    server: headers["server"] || null,
    cf_ray: headers["cf-ray"] || null,
    cf_mitigated: headers["cf-mitigated"] || null,
    challenge_detected: cfMitigated === "challenge" || challengeText,
    access_denied_detected: accessDeniedText,
    navigation_error: navigationError,
    body_preview: preview
  };
};
"""


def main() -> int:
    token = os.environ.get("BROWSERLESS_TOKEN", "").strip()
    if not token:
        print(
            "BROWSERLESS_TOKEN belum tersedia. "
            "Tambahkan sebagai GitHub Actions Secret.",
            file=sys.stderr,
        )
        return 2

    url = f"{BROWSERLESS_FUNCTION_URL}?token={quote(token, safe='')}"
    request = Request(
        url,
        data=BROWSER_CODE.encode("utf-8"),
        headers={"Content-Type": "application/javascript"},
        method="POST",
    )

    try:
        with urlopen(request, timeout=110) as response:
            raw_body = response.read()
            browserless_status = response.status
    except HTTPError as exc:
        # Jangan cetak URL request karena URL memuat token.
        error_body = exc.read(1000).decode("utf-8", errors="replace")
        print(json.dumps({
            "status": "browserless_api_error",
            "browserless_http_status": exc.code,
            "body_preview": error_body[:500],
        }, ensure_ascii=False, indent=2))
        return 2
    except URLError as exc:
        print(json.dumps({
            "status": "network_error",
            "reason": str(exc.reason)[:300],
        }, ensure_ascii=False, indent=2))
        return 2
    except TimeoutError:
        print('{"status":"timeout","message":"Browserless request timed out."}')
        return 2

    try:
        result = json.loads(raw_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        print(json.dumps({
            "status": "unexpected_response",
            "browserless_http_status": browserless_status,
            "content_preview": raw_body[:500].decode(
                "utf-8", errors="replace"
            ),
        }, ensure_ascii=False, indent=2))
        return 2

    result["browserless_http_status"] = browserless_status
    result["dashboard_url"] = DASHBOARD_URL

    navigation_status = result.get("navigation_status")
    challenge_detected = bool(result.get("challenge_detected"))
    access_denied_detected = bool(result.get("access_denied_detected"))
    passed = (
        browserless_status == 200
        and navigation_status == 200
        and not challenge_detected
        and not access_denied_detected
        and not result.get("navigation_error")
    )
    if access_denied_detected or navigation_status == 403:
        result["status"] = "access_denied"
    elif challenge_detected:
        result["status"] = "challenge_detected"
    else:
        result["status"] = "passed" if passed else "stopped"
    print(json.dumps(result, ensure_ascii=False, indent=2))

    if access_denied_detected or navigation_status == 403:
        print(
            "INAPROC menolak akses dari Browserless (HTTP 403). "
            "Pengujian dihentikan; tidak ada upaya bypass.",
            file=sys.stderr,
        )
        return 1

    if challenge_detected:
        print(
            "Cloudflare/browser challenge terdeteksi. "
            "Pengujian dihentikan; tidak ada upaya bypass.",
            file=sys.stderr,
        )
        return 1

    if not passed:
        print(
            "Dashboard belum dapat diverifikasi berhasil dibuka secara normal.",
            file=sys.stderr,
        )
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
