from pathlib import Path
from playwright.sync_api import sync_playwright


def test_add_to_cart(record_property):
    record_property("securefix_source", "src/cart.js")
    with sync_playwright() as playwright:
        chrome = "chrome" if Path("/Applications/Google Chrome.app").exists() else None
        with playwright.chromium.launch(channel=chrome) as browser:
            page = browser.new_page()
            page.set_content('<button id="add">Add</button><output id="count">0</output>')
            page.add_script_tag(path="src/cart.js")
            page.get_by_role("button", name="Add").click()
            assert page.locator("#count").inner_text() == "1"
            page.get_by_role("button", name="Add").click()
            assert page.locator("#count").inner_text() == "2"
