"""Headless screenshots of the web app: a served build or a running app.

    uv run --with playwright python scripts/screenshots.py --url http://127.0.0.1:4173 --out docs/screenshots
"""

from __future__ import annotations

import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright

PAGES = [
    ("orders", "#/"),
    ("review", "#/orders/{order}"),
    ("settings-fields", "#/settings/fields"),
    ("settings-data", "#/settings/data"),
    ("settings-connectors", "#/settings/connectors"),
    ("settings-outputs", "#/settings/outputs"),
    ("notices", "#/notices"),
    ("results", "#/results"),
]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", required=True)
    parser.add_argument("--out", default="docs/screenshots")
    parser.add_argument("--order", default="o-1042")
    parser.add_argument("--hash", action="store_true", help="the build routes by hash (the static demo)")
    parser.add_argument("--dark", action="store_true")
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=2,
                                color_scheme="dark" if args.dark else "light")
        theme = "dark" if args.dark else "light"
        page.add_init_script(f"localStorage.setItem('sub-qperator-theme', '{theme}')")
        for name, path in PAGES:
            route = path.format(order=args.order)
            url = args.url.rstrip("/") + "/" + (route if args.hash else route.lstrip("#/"))
            page.goto(url, wait_until="networkidle")
            page.wait_for_timeout(600)
            target = out / f"{name}{'-dark' if args.dark else ''}.png"
            page.screenshot(path=str(target))
            print(target)
        browser.close()


if __name__ == "__main__":
    main()
