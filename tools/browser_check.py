"""Run local Chrome QA. Own the loopback server so offline checks really stop it."""
import argparse
import base64
import sys
import tempfile
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.action_chains import ActionChains
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support.ui import WebDriverWait

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tests import qa_pdfs as q
from tests.qa_server import local_server

SHOTS = ROOT / "screenshots" / "qa"
WIDTHS = (360, 768, 1440)


def chrome(args, directory):
    options = webdriver.ChromeOptions()
    if args.chrome:
        options.binary_location = args.chrome
    options.add_argument("--headless=new")
    options.set_capability("goog:loggingPrefs", {"browser": "ALL"})
    options.add_experimental_option("prefs", {"download.default_directory": str(directory),
                                              "download.prompt_for_download": False})
    service = Service(args.driver, service_args=["--disable-build-check"])
    return webdriver.Chrome(service=service, options=options)


def element(d, selector):
    return d.find_element(By.CSS_SELECTOR, selector)


def until(d, predicate):
    return WebDriverWait(d, 8, poll_frequency=.08).until(predicate)


def viewport(d, width):
    d.execute_cdp_cmd("Emulation.setDeviceMetricsOverride", {
        "width": width, "height": 840, "deviceScaleFactor": 1, "mobile": False,
    })
    until(d, lambda browser: browser.execute_script("return innerWidth") == width)


def fits(d):
    sizes = d.execute_script("return [document.documentElement.scrollWidth,document.documentElement.clientWidth]")
    assert sizes[0] <= sizes[1], sizes


def no_errors(d):
    errors = [e for e in d.get_log("browser") if e["level"] == "SEVERE"]
    assert not errors, errors


def capture(d, name):
    metrics = d.execute_cdp_cmd("Page.getLayoutMetrics", {})
    size, view = metrics["cssContentSize"], metrics["cssLayoutViewport"]
    # Capturing beyond the viewport briefly resizes the page. On the result screen that leaves the
    # preview iframe's mouse routing stale in Chrome, so later clicks inside it land on the wrong
    # link. Only use it when the page is taller than the window.
    beyond = size["height"] > view["clientHeight"] or size["width"] > view["clientWidth"]
    shot = d.execute_cdp_cmd("Page.captureScreenshot", {
        "captureBeyondViewport": beyond, "clip": {**size, "scale": 1},
    })
    (SHOTS / f"{name}.png").write_bytes(base64.b64decode(shot["data"]))


def wait_ready(d):
    until(d, lambda b: element(b, "#result").is_displayed())
    assert d.switch_to.active_element.get_attribute("id") == "download"


def reset(d):
    element(d, "#reset").send_keys(Keys.ENTER)
    until(d, lambda b: element(b, "#choose").is_enabled())
    assert element(d, "#welcome").is_displayed()
    assert not element(d, "#preview").get_dom_attribute("src")
    assert not element(d, "#preview").get_dom_attribute("srcdoc")
    assert not element(d, "#download").get_dom_attribute("href")
    assert d.switch_to.active_element.get_attribute("id") == "choose"


def check_races(d, url, path):
    """Delay delivery of a real response, then release it after another upload."""
    d.get(url)
    d.execute_script("""
      const send = window.fetch.bind(window);
      window.calls = [];
      window.fetch = async (url, options) => {
        calls.push([url, options?.method || 'GET', options?.body?.get('file')?.size]);
        if (window.failOnce) {
          window.failOnce = false;
          throw new TypeError('Simulated network interruption');
        }
        const response = await send(url, options);
        if (url.endsWith('.pdf')) window.sampleBytes = await response.clone().arrayBuffer();
        if (options?.method === 'POST' && !window.release) {
          const sent = new Uint8Array(await options.body.get('file').arrayBuffer());
          const fetched = new Uint8Array(window.sampleBytes);
          window.samePDF = sent.length === fetched.length && sent.every((x,i) => x === fetched[i]);
          // Clone without depending on the state of the aborted request.
          const body = await response.text();
          await new Promise(resolve => window.release = resolve);
          window.released = true;
          return new Response(body, {status:response.status});
        }
        return response;
      };
      document.querySelector('#sample').click();
      document.querySelector('#sample').click();
    """)
    until(d, lambda b: b.execute_script("return !!window.release"))
    calls = d.execute_script("return window.calls")
    assert len(calls) == 2 and calls[0][0].endswith(".pdf") and calls[0][1] == "GET", calls
    assert calls[1][:2] == ["/api/portfolio", "POST"] and calls[1][2] > 0
    assert d.execute_script("return window.samePDF")
    assert not element(d, "#choose").is_enabled() and not element(d, "#sample").is_enabled()
    assert not element(d, "#retry").is_enabled()
    assert element(d, "#reset").is_displayed(), "Start over unavailable while loading"
    reset(d)
    d.execute_script("window.failOnce = true")
    element(d, "#file").send_keys(str(path))
    until(d, lambda b: element(b, "#retry").is_displayed())
    assert element(d, "#status").text
    d.execute_script("const retry = document.getElementById('retry'); retry.click(); retry.click()")
    wait_ready(d)
    assert d.execute_script("return calls.slice(2)") == [["/api/portfolio", "POST", path.stat().st_size]] * 2
    old = element(d, "#download").get_attribute("href")
    d.execute_script("window.release()")
    until(d, lambda b: b.execute_script("return window.released"))
    d.execute_async_script("requestAnimationFrame(()=>requestAnimationFrame(arguments[0]))")
    assert element(d, "#download").get_attribute("href") == old, "Stale completion replaced new data"
    d.switch_to.frame(element(d, "#preview"))
    until(d, lambda b: element(b, "h1").text == q.STUDENT)
    d.switch_to.default_content()
    reset(d)
    invalid = path.with_name("oversize.pdf")
    invalid.write_bytes(q.invalid("oversized"))
    element(d, "#file").send_keys(str(invalid))
    until(d, lambda b: "5 MiB" in element(b, "#status").text)
    assert not element(d, "#result").is_displayed()
    element(d, "#file").send_keys(str(path))
    wait_ready(d)
    reset(d)
    no_errors(d)
    print("PASS double-click, exact sample bytes, pending reset, retry, stale response, oversize recovery and reselection")


def check_anchor(d, target):
    link = element(d, f'nav a[href="#{target}"]')
    if d.switch_to.active_element == link:
        ActionChains(d).send_keys(Keys.ENTER).perform()
    else:
        d.execute_script("arguments[0].scrollIntoView({block:'center',behavior:'instant'})", link)
        link.click()
    until(d, lambda b: b.execute_script("""
        const el = document.querySelector(':target');
        return el?.id === arguments[0] && el.getBoundingClientRect().top < innerHeight &&
               el.getBoundingClientRect().bottom > 0;
    """, target))


def check_portfolio(d, kind, url):
    if kind == "full":
        assert element(d, "h1").text == q.AUTHOR
        assert [a.get_attribute("href") for a in d.find_elements(By.CSS_SELECTOR, "#projects a")] == [
            link for _, link in q.PROJECTS.values()]
        assert q.CERT in element(d, "#certifications").text
        assert all(result in element(d, "#experience").text for dates, result in q.JOBS.values())
        assert q.STUDENT not in element(d, "body").text
        if url:
            assert element(d, "header").text.count("Portfolio") == 1
            link = element(d, f'a[href="{url}"]')
            assert link.get_attribute("target") == "_blank" and "noopener" in link.get_attribute("rel")
            original = d.current_window_handle
            link.click()
            until(d, lambda b: len(b.window_handles) == 2)
            d.switch_to.window(next(w for w in d.window_handles if w != original))
            until(d, lambda b: b.current_url == url and element(b, "#choose").is_displayed())
            assert d.execute_script("return window.opener === null")
            d.close()
            d.switch_to.window(original)
            d.switch_to.frame(element(d, "#preview"))
    elif kind == "sparse":
        assert element(d, "h1").text == q.STUDENT
        assert q.AUTHOR not in element(d, "body").text
        assert len(d.find_elements(By.CSS_SELECTOR, "#projects article")) == len(q.LABS)
        assert all(skill in element(d, "#skills").text for skill in q.SKILLS)
    else:
        assert element(d, "#projects a").get_attribute("href") == q.LONG_URL
        assert element(d, "h1").text == q.LONG_NAME
    fits(d)


def check_online(d, url, directory):
    paths = {}
    for build in (q.sparse, q.full, q.columns, q.markup):
        path = directory / f"{build.__name__}.pdf"
        path.write_bytes(build(url) if build == q.full else build())
        paths[build.__name__] = path
    check_races(d, url, paths["sparse"])
    downloads = {}
    for width in WIDTHS:
        viewport(d, width)
        d.get(url)
        fits(d)
        assert d.execute_script("""
            return Array.from(document.querySelectorAll('.mini-project > span')).every(
              el => el.offsetHeight <= Math.ceil(parseFloat(getComputedStyle(el).lineHeight)));
        """), "A project number wrapped onto two lines"
        capture(d, f"upload-{width}")
        for target in (".wordmark", "#sample", "#choose"):
            d.switch_to.active_element.send_keys(Keys.TAB)
            assert d.switch_to.active_element == element(d, target), target
            assert d.execute_script("return getComputedStyle(document.activeElement).outlineStyle !== 'none'")
        element(d, "#choose").send_keys(Keys.SHIFT, Keys.TAB, Keys.NULL)
        d.switch_to.active_element.send_keys(Keys.ENTER)
        wait_ready(d)
        d.switch_to.frame(element(d, "#preview"))
        until(d, lambda b: element(b, "h1").is_displayed())
        sample_name = element(d, "h1").text
        d.switch_to.default_content()
        reset(d)
        assert element(d, ".example-paper h2").text == sample_name + "."
        # Observe the exact HTML returned to the app, without changing the response.
        d.execute_script("""
            const send = window.fetch.bind(window);
            window.fetch = async (...args) => {
              const response = await send(...args);
              window.received = (await response.clone().json()).html;
              return response;
            };
        """)
        for kind, path in paths.items():
            element(d, "#file").send_keys(str(path))
            wait_ready(d)
            fits(d)
            assert d.execute_script("return document.querySelector('#preview').getBoundingClientRect().bottom <= innerHeight")
            if kind == "markup":
                d.switch_to.frame(element(d, "#preview"))
                until(d, lambda b: q.LITERAL in element(b, "body").text)
                assert not d.find_elements(By.CSS_SELECTOR, "script, img, a:not([href^='#'])")
                d.switch_to.default_content()
                reset(d)
                continue
            d.switch_to.frame(element(d, "#preview"))
            until(d, lambda b: element(b, "h1").is_displayed())
            assert sample_name not in element(d, "body").text
            d.switch_to.default_content()
            if kind != "columns":
                capture(d, f"{kind}-preview-{width}")
            expected = d.execute_script("return window.received")
            blob = element(d, "#download").get_attribute("href")
            assert blob.startswith("blob:")
            assert element(d, "#preview").get_dom_attribute("src") == blob
            ActionChains(d).send_keys(Keys.TAB).perform()
            d.switch_to.frame(element(d, "#preview"))
            until(d, lambda b: element(b, "h1").is_displayed())
            assert d.switch_to.active_element == element(d, "nav a")
            check_portfolio(d, kind, url)
            if kind == "full":
                element(d, "h1").click()
                ActionChains(d).send_keys(Keys.PAGE_DOWN).perform()
                until(d, lambda b: b.execute_script("return scrollY > 0"))
                ActionChains(d).send_keys(Keys.HOME).perform()
                until(d, lambda b: b.execute_script("return scrollY === 0"))
                check_anchor(d, "achievements")
            check_anchor(d, "projects")
            d.switch_to.default_content()
            if width == WIDTHS[0]:
                before = set(directory.glob("*.html"))
                element(d, "#download").send_keys(Keys.ENTER)
                new = until(d, lambda b: set(directory.glob("*.html")) - before)
                downloaded = new.pop()
                assert downloaded.read_bytes() == expected.encode("utf-8")
                downloads[kind] = downloaded
            reset(d)
        no_errors(d)
        print(f"PASS {width}px upload, keyboard, preview, scroll, anchors, links, literal HTML, overflow, console")
    return downloads


def check_offline(d, downloads):
    d.execute_cdp_cmd("Network.enable", {})
    d.execute_cdp_cmd("Network.emulateNetworkConditions", {
        "offline": True, "latency": 0, "downloadThroughput": 0, "uploadThroughput": 0,
    })
    for width in WIDTHS:
        viewport(d, width)
        for kind, file in downloads.items():
            d.get(file.as_uri())
            assert d.execute_script("return !navigator.onLine && location.protocol === 'file:'")
            assert d.execute_script("return getComputedStyle(document.body).color") == "rgb(44, 58, 82)"  # --text in portfolio.css: the embedded stylesheet applied offline
            assert d.execute_script("return performance.getEntriesByType('resource').length") == 0
            check_portfolio(d, kind, None)
            capture(d, f"{kind}-{width}")
            check_anchor(d, "education")
            check_anchor(d, "projects")
        no_errors(d)
        print(f"PASS {width}px offline standalone HTML, content, styles, navigation and overflow")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--driver", required=True, help="Path to a local ChromeDriver")
    parser.add_argument("--chrome", help="Optional Chrome executable")
    args = parser.parse_args()
    SHOTS.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp, chrome(args, Path(tmp)) as driver:
        print("Chrome", driver.capabilities["browserVersion"])
        with local_server() as url:
            downloads = check_online(driver, url, Path(tmp))
        print("PASS downloaded files match API responses. QA server stopped and listening port closed.")
        check_offline(driver, downloads)


if __name__ == "__main__":
    main()
