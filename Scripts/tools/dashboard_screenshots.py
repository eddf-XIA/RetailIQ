"""Render every dashboard page in headless Chrome, fail on Streamlit exceptions, save screenshots.

    python Scripts/tools/dashboard_screenshots.py [base_url] [out_dir]

Used for visual inspection and as a smoke test (CI runs it against the dashboard container).
Exit code 1 if any page shows a Streamlit exception or error element.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.common.by import By

PAGES = ["overview", "demand-inventory", "stores-products", "forecasts", "inventory-risk", "data-quality"]


def wait_rendered(driver: webdriver.Chrome, timeout: float = 60) -> None:
    deadline = time.time() + timeout
    time.sleep(2)
    while time.time() < deadline:
        running = driver.find_elements(By.CSS_SELECTOR, '[data-testid="stStatusWidget"]')
        skeleton = driver.find_elements(By.CSS_SELECTOR, '[data-testid="stSkeleton"]')
        charts = driver.find_elements(By.CSS_SELECTOR, ".js-plotly-plot, [data-testid='stDataFrame']")
        if not running and not skeleton and charts:
            time.sleep(2.5)  # let Plotly finish drawing
            return
        time.sleep(0.5)


def main(base: str, out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    opts = webdriver.ChromeOptions()
    for arg in (
        "--headless=new",
        "--window-size=1600,1000",
        "--hide-scrollbars",
        "--force-device-scale-factor=1",
        "--no-sandbox",
        "--disable-dev-shm-usage",
    ):
        opts.add_argument(arg)
    driver = webdriver.Chrome(options=opts)
    failures = []
    try:
        for page in PAGES:
            # The default page is served at the root URL.
            driver.get(f"{base.rstrip('/')}/" + ("" if page == "overview" else page))
            wait_rendered(driver)
            errors = driver.find_elements(
                By.CSS_SELECTOR, '[data-testid="stException"], [data-testid="stAlertContentError"]'
            )
            if errors:
                failures.append((page, errors[0].text[:500]))
            height = driver.execute_script(
                "const m = document.querySelector('[data-testid=\"stMain\"]') || document.body;"
                "return Math.max(m.scrollHeight, document.body.scrollHeight);"
            )
            driver.set_window_size(1600, min(int(height) + 120, 9000))
            time.sleep(1.5)
            driver.save_screenshot(str(out / f"{page}.png"))
            driver.set_window_size(1600, 1000)
            print(f"{page}: {'ERROR' if errors else 'ok'} (height {height}px)")
    finally:
        driver.quit()
    for page, text in failures:
        print(f"--- {page} error ---\n{text}")
    return 1 if failures else 0


if __name__ == "__main__":
    base_url = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8501"
    target = Path(sys.argv[2]) if len(sys.argv) > 2 else Path("Docs/generated/dashboard")
    sys.exit(main(base_url, target))
