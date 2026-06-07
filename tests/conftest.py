"""Fixtures for the frontend tests: a static file server + a real browser.

No backend, DB, or Ollama — the tests load the real frontend modules and drive the
components with synthetic events. CI just needs `playwright install chromium`; locally,
set PLAYWRIGHT_CHROMIUM to a system chromium to skip that download.
"""

import functools
import http.server
import os
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent


class _Handler(http.server.SimpleHTTPRequestHandler):
    # Serve .js/.mjs with a JS MIME type so the browser accepts ES module imports.
    extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        ".js": "text/javascript",
        ".mjs": "text/javascript",
    }

    def log_message(self, *args):
        pass


@pytest.fixture(scope="session")
def web_base():
    handler = functools.partial(_Handler, directory=str(ROOT))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    import threading

    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


@pytest.fixture(scope="session")
def browser():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        try:
            exe = os.environ.get("PLAYWRIGHT_CHROMIUM")
            chromium = p.chromium.launch(executable_path=exe) if exe else p.chromium.launch()
        except Exception as e:
            pytest.skip(f"no chromium for playwright ({e}); run `uv run playwright install chromium`")
        yield chromium
        chromium.close()


@pytest.fixture
def harness(browser, web_base):
    """A page with the frontend modules loaded and a `.messages` container ready."""
    page = browser.new_page()
    page.goto(f"{web_base}/tests/frontend_harness.html")
    page.wait_for_function("() => customElements.get('chat-message') && window.linkifyRefs")
    yield page
    page.close()
