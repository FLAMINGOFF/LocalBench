"""Optional T12 browser integration. Supply a Chromium executable and a local report."""
import argparse
from pathlib import Path

from playwright.sync_api import sync_playwright


def inspect_report(path, browser_path, screenshot):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=browser_path)
        page = browser.new_page(viewport={"width": 1400, "height": 980})
        requests = []
        page.on("request", lambda request: requests.append(request.url))
        html = path.read_text(encoding="utf8")
        page.set_content(html, wait_until="networkidle")
        assert not requests, requests
        assert page.locator("script,iframe,object,embed").count() == 0
        assert page.locator("details").count() > 0
        if screenshot:
            page.screenshot(path=screenshot)
        for width in (1400, 390):
            page.set_viewport_size({"width": width, "height": 900})
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth"), width
        page.context.set_offline(True)
        page.set_content(html, wait_until="networkidle")
        assert page.locator("body").inner_text().strip()
        assert not requests, requests
        browser.close()
    print("PASS · online/offline · no external requests · no scripts · 390/1400 px")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("file", type=Path)
    parser.add_argument("--chromium")
    parser.add_argument("--screenshot")
    args = parser.parse_args()
    inspect_report(args.file, args.chromium, args.screenshot)
