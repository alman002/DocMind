"""Run against an empty disposable local workspace."""

import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

Path("docs").mkdir(exist_ok=True)
with sync_playwright() as p:
    browser = p.chromium.launch(channel="chromium")
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    page.goto(os.environ.get("DOCMIND_URL", "http://127.0.0.1:8000"))
    expect(page.get_by_text("Try an example")).to_be_visible()
    page.screenshot(path="docs/start.png")
    page.locator("input[type=file]").set_input_files("evaluation/corpus/arctic.txt")
    expect(page.get_by_text("arctic.txt", exact=True)).to_be_visible()
    box = page.get_by_label("Question", exact=True)
    box.fill("Where does the Arctic survey depart from?")
    box.press("Enter")
    expect(page.get_by_text("Tromso", exact=False)).to_be_visible()
    page.get_by_role("button", name="[1]", exact=True).click()
    expect(page.get_by_text("Source evidence")).to_be_visible()
    page.screenshot(path="docs/library.png")
    page.get_by_label("Toggle theme").click()
    page.screenshot(path="docs/dark.png")
    page.get_by_label("Close source").click()
    page.on("dialog", lambda dialog: dialog.accept())
    page.get_by_label("Delete arctic.txt").click()
    expect(page.get_by_text("Try an example")).to_be_visible()
    page.set_viewport_size({"width": 390, "height": 844})
    page.reload()
    page.get_by_text("Try an example").click()
    expect(page.get_by_text("Tromso", exact=False)).to_be_visible(timeout=30000)
    page.get_by_role("button", name="[1]", exact=True).click()
    expect(page.get_by_text("Source evidence")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    browser.close()
