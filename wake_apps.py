"""Streamlit Community Cloud wake-up checks with explicit outcome reporting.

Keep the original GitHub Actions schedule and dependencies unchanged.
"""
import json
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from selenium import webdriver
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait

IMPORTANT_APPS = [
    'https://pocragb4datav2.streamlit.app',
    'https://refact0redp0dcaster-2.streamlit.app',
    'https://signalfoundry.streamlit.app',
    'https://signalfoundryv2.streamlit.app',
    'https://multillmchats.streamlit.app',
    'https://pocragb4data.streamlit.app',
    'https://geospatialimpactmonitor.streamlit.app',
    'https://bulkapirunner.streamlit.app',
    'https://physm0deller.streamlit.app',
    'https://physm0d3113r.streamlit.app',
    'https://signalfoundryv3.streamlit.app',
    'https://liposter.streamlit.app',
    'https://testchatpoc.streamlit.app',
    'https://testqurade-n3x.streamlit.app',
    'https://multitaskingd0wnsides.streamlit.app',
    'https://notificationsfatigue.streamlit.app',
    'https://fra-maur0-research-viewer.streamlit.app',
    'https://crawlr-p9c2mhkpwnbwph9aexxrqr.streamlit.app',
    'https://signalfoundryv4.streamlit.app',
]

APP_SELECTORS = (
    "[data-testid='stAppViewContainer']",
    "[data-testid='stApp']",
    '.stApp',
)
ERROR_PHRASES = (
    'oh no. error running app',
    'error running your app',
    'this app has encountered an error',
)
SLEEP_PHRASES = (
    'this app has gone to sleep',
    'get this app back up',
)


def get_driver():
    options = Options()
    for argument in ('--headless=new', '--no-sandbox', '--disable-dev-shm-usage', '--disable-gpu'):
        options.add_argument(argument)
    options.add_argument('--window-size=1440,900')
    driver = webdriver.Chrome(options=options)
    driver.set_page_load_timeout(90)
    driver.set_script_timeout(30)
    return driver


def snapshot(driver):
    """Read rendered page evidence; a title alone is never considered success."""
    title = driver.title or ''
    body = driver.find_element(By.TAG_NAME, 'body').text
    lower = body.lower()
    asleep = any(marker in lower for marker in SLEEP_PHRASES)
    error = any(marker in lower for marker in ERROR_PHRASES)
    visible_shell = False
    matched_selector = None
    for selector in APP_SELECTORS:
        for element in driver.find_elements(By.CSS_SELECTOR, selector):
            if element.is_displayed():
                visible_shell = True
                matched_selector = selector
                break
        if visible_shell:
            break
    # WebSocket presence is additional evidence that Streamlit has connected.
    # Do not infer a live session merely from a title or an HTML shell.
    return {
        'title': title,
        'asleep': asleep,
        'error': error,
        'visible_shell': visible_shell,
        'selector': matched_selector,
        'body_preview': ' '.join(body.split())[:300],
    }


def click_wake_button(driver):
    """Only click a visible Streamlit wake button, without clicking app controls."""
    for button in driver.find_elements(By.TAG_NAME, 'button'):
        if button.is_displayed() and 'get this app back up' in button.text.lower():
            button.click()
            return True
    return False


def visit_app(driver, url, timeout=180):
    result = {
        'url': url, 'status': 'unverified', 'clicked_wake': False,
        'checked_at_utc': datetime.now(timezone.utc).isoformat(),
    }
    try:
        driver.get(url)
    except TimeoutException:
        print(f'[WARN] Navigation timeout for {url}; inspecting current page.')
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        state = snapshot(driver)
        last = state
        if state['error']:
            result['status'] = 'app_error'
            break
        if state['asleep']:
            if not result['clicked_wake']:
                result['clicked_wake'] = click_wake_button(driver)
                if result['clicked_wake']:
                    print(f'[INFO] Clicked wake button: {url}')
            # Sleep screen may persist while the app resumes.
        elif state['visible_shell']:
            # Require stability across multiple polls to avoid transient rendering.
            time.sleep(5)
            again = snapshot(driver)
            if again['visible_shell'] and not again['asleep'] and not again['error']:
                result['status'] = 'woken' if result['clicked_wake'] else 'awake'
                last = again
                break
        time.sleep(5)
    result['evidence'] = last
    if result['status'] in ('awake', 'woken'):
        # Leave a real browser session open briefly; do not fake mouse events.
        time.sleep(30)
        final = snapshot(driver)
        result['evidence'] = final
        if final['error']:
            result['status'] = 'app_error'
        elif final['asleep'] or not final['visible_shell']:
            result['status'] = 'unverified'
    return result


def wake_up(max_apps_per_run: Optional[int] = None):
    apps = list(dict.fromkeys(IMPORTANT_APPS))
    random.shuffle(apps)
    if max_apps_per_run is not None and max_apps_per_run > 0:
        apps = apps[:max_apps_per_run]
    print(f'[INFO] Starting verification of {len(apps)} Streamlit apps.', flush=True)
    results = []
    driver = None
    try:
        driver = get_driver()
        for i, url in enumerate(apps, 1):
            print(f'[INFO] [{i}/{len(apps)}] Visiting {url}', flush=True)
            try:
                result = visit_app(driver, url)
            except WebDriverException as exc:
                result = {'url': url, 'status': 'browser_error', 'error': str(exc)[:500]}
                try:
                    driver.quit()
                except Exception:
                    pass
                driver = None
                try:
                    driver = get_driver()
                except Exception as restart_exc:
                    print(f'[ERROR] Could not restart browser: {restart_exc}')
            except Exception as exc:
                result = {'url': url, 'status': 'error', 'error': repr(exc)[:500]}
            results.append(result)
            print(f"[RESULT] {url}: {result['status']} (clicked_wake={result.get('clicked_wake', False)})", flush=True)
            if driver is None:
                for remaining in apps[i:]:
                    results.append({'url': remaining, 'status': 'not_visited'})
                break
            time.sleep(random.uniform(5, 10))
    except Exception as exc:
        print(f'[ERROR] Browser setup failed: {exc}', flush=True)
        for url in apps:
            results.append({'url': url, 'status': 'not_visited', 'error': str(exc)[:500]})
    finally:
        if driver is not None:
            try:
                driver.quit()
            except Exception:
                pass
        report = {'generated_at_utc': datetime.now(timezone.utc).isoformat(), 'results': results}
        Path('wake_report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
        counts = {status: sum(r['status'] == status for r in results) for status in sorted({r['status'] for r in results})}
        print(f'[SUMMARY] {json.dumps(counts, sort_keys=True)}', flush=True)
        print('[INFO] Wrote wake_report.json', flush=True)
    # Do not report a green GitHub job if some apps failed verification.
    return 0 if results and all(r['status'] in ('awake', 'woken') for r in results) else 1


if __name__ == '__main__':
    sys.exit(wake_up())
