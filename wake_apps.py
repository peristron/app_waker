"""Visit Streamlit Community Cloud apps and record evidence without false failures.

Keep existing GitHub Actions schedule, Python dependencies, and app inventory.
A browser visit cannot guarantee that Streamlit will suppress future hibernation.
"""
import json
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from selenium import webdriver
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.by import By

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

SLEEP_MARKERS = ('this app has gone to sleep', 'get this app back up', 'this app is asleep')
ERROR_MARKERS = ('oh no. error running app', 'error running your app',
                 'this app has encountered an error')
APP_SELECTORS = ("[data-testid='stAppViewContainer']", "[data-testid='stApp']", '.stApp')


def now():
    return datetime.now(timezone.utc).isoformat()


def driver_new():
    options = Options()
    for arg in ('--headless=new', '--no-sandbox', '--disable-dev-shm-usage',
                '--disable-gpu', '--window-size=1440,900'):
        options.add_argument(arg)
    driver = webdriver.Chrome(options=options)
    driver.set_page_load_timeout(60)
    driver.set_script_timeout(15)
    return driver


def inspect(driver):
    """Return observable signals, not a claim about server-side session state."""
    title = driver.title or ''
    body = driver.find_element(By.TAG_NAME, 'body').text
    lower = body.lower()
    sleeping = any(x in lower for x in SLEEP_MARKERS)
    error = any(x in lower for x in ERROR_MARKERS)
    shell = []
    for selector in APP_SELECTORS:
        try:
            if any(el.is_displayed() for el in driver.find_elements(By.CSS_SELECTOR, selector)):
                shell.append(selector)
        except WebDriverException:
            pass
    return {'title': title[:160], 'sleeping': sleeping, 'app_error': error,
            'visible_shell_selectors': shell,
            'body_preview': ' '.join(body.split())[:220],
            'url': driver.current_url}


def wake_button(driver):
    for button in driver.find_elements(By.TAG_NAME, 'button'):
        try:
            if button.is_displayed() and 'get this app back up' in button.text.lower():
                button.click()
                return True
        except WebDriverException:
            continue
    return False


def gentle_interaction(driver):
    """Keep the browser tab engaged; do not click arbitrary app controls."""
    try:
        ActionChains(driver).move_by_offset(random.randint(1, 6), random.randint(1, 6)).perform()
    except WebDriverException:
        pass
    try:
        driver.execute_script('window.scrollBy(0, 100)')
        time.sleep(0.3)
        driver.execute_script('window.scrollBy(0, -100)')
    except WebDriverException:
        pass


def visit(driver, url, max_seconds=165):
    result = {'url': url, 'started_at_utc': now(), 'clicked_wake': False,
              'status': 'unverified', 'observations': []}
    try:
        driver.get(url)
    except TimeoutException:
        print(f'[WARN] Navigation timed out; inspecting page: {url}', flush=True)
    deadline = time.monotonic() + max_seconds
    saw_nonsleep = False
    saw_shell = False
    saw_title = False
    while time.monotonic() < deadline:
        state = inspect(driver)
        if state['app_error']:
            result['status'] = 'app_error'
            result['evidence'] = state
            break
        if state['sleeping']:
            if not result['clicked_wake'] and wake_button(driver):
                result['clicked_wake'] = True
                print(f'[INFO] Clicked wake button: {url}', flush=True)
        else:
            saw_nonsleep = True
            saw_shell |= bool(state['visible_shell_selectors'])
            saw_title |= bool(state['title'] and state['title'].lower() != 'streamlit'
                              and 'streamlit' in state['title'].lower())
        # A title is suggestive but not sufficient. Continue observing the page.
        result['evidence'] = state
        if saw_nonsleep and (saw_shell or saw_title):
            result['status'] = 'page_loaded_unconfirmed_session'
            break
        time.sleep(5)
    # Restore the original idea of a sustained, lightly interactive browser visit.
    # This is not proof that Streamlit counts the traffic as user activity.
    if result['status'] != 'app_error':
        hold_for = random.uniform(45, 70)
        print(f'[INFO] Holding browser visit for {hold_for:.0f}s: {url}', flush=True)
        until = time.monotonic() + hold_for
        interactions = 0
        while time.monotonic() < until:
            gentle_interaction(driver)
            interactions += 1
            time.sleep(min(10, max(0, until - time.monotonic())))
        result['interactions'] = interactions
        final = inspect(driver)
        result['evidence'] = final
        if final['app_error']:
            result['status'] = 'app_error'
        elif final['sleeping']:
            result['status'] = 'still_sleeping'
        elif final['visible_shell_selectors']:
            result['status'] = 'page_loaded_unconfirmed_session'
        elif final['title'] and final['title'].lower() != 'streamlit':
            result['status'] = 'page_visible_unconfirmed_session'
        else:
            result['status'] = 'unverified'
    result['finished_at_utc'] = now()
    return result


def main():
    apps = list(dict.fromkeys(IMPORTANT_APPS))
    random.shuffle(apps)
    results = []
    driver = None
    fatal = False
    print(f'[INFO] Visiting {len(apps)} Streamlit apps.', flush=True)
    try:
        driver = driver_new()
        for index, url in enumerate(apps, 1):
            print(f'[INFO] [{index}/{len(apps)}] Visiting {url}', flush=True)
            try:
                result = visit(driver, url)
            except WebDriverException as exc:
                result = {'url': url, 'status': 'browser_error', 'error': str(exc)[:400]}
                try:
                    driver.quit()
                except Exception:
                    pass
                driver = None
                try:
                    driver = driver_new()
                except Exception as restart_exc:
                    print(f'[ERROR] Browser restart failed: {restart_exc}', flush=True)
                    fatal = True
            except Exception as exc:
                result = {'url': url, 'status': 'unexpected_error', 'error': repr(exc)[:400]}
            results.append(result)
            print(f"[RESULT] {url}: {result['status']} "
                  f"(clicked_wake={result.get('clicked_wake', False)})", flush=True)
            if fatal:
                for remaining in apps[index:]:
                    results.append({'url': remaining, 'status': 'not_visited'})
                break
            time.sleep(random.uniform(5, 10))
    except Exception as exc:
        fatal = True
        print(f'[ERROR] Browser setup failed: {exc}', flush=True)
        for url in apps[len(results):]:
            results.append({'url': url, 'status': 'not_visited'})
    finally:
        if driver:
            try:
                driver.quit()
            except Exception:
                pass
        report = {'generated_at_utc': now(), 'results': results}
        Path('wake_report.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
        counts = {s: sum(x['status'] == s for x in results)
                  for s in sorted(set(x['status'] for x in results))}
        print('[SUMMARY] ' + json.dumps(counts, sort_keys=True), flush=True)
        print('[INFO] Wrote wake_report.json', flush=True)
    # Inconclusive UI verification is not a workflow failure. Genuine app errors
    # are reported but do not fail the entire batch. Infrastructure failure does.
    return 1 if fatal or any(x['status'] in ('browser_error', 'unexpected_error', 'not_visited')
                             for x in results) else 0


if __name__ == '__main__':
    sys.exit(main())
