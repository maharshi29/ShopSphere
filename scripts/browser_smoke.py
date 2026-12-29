"""Optional Playwright browser check against local seeded development services."""

import os
from pathlib import Path

from playwright.sync_api import sync_playwright

pw = next(
    s.split("=")[1]
    for s in Path(".env").read_text().splitlines()
    if s.startswith("DEMO_PASSWORD=")
)
with sync_playwright() as p:
    b = p.chromium.launch(headless=True, executable_path=os.getenv("CHROMIUM_PATH"))
    page = b.new_page(viewport={"width": 1360, "height": 920})
    page.set_default_timeout(10000)
    errors = []

    def check_policy(message):
        if "content security policy" in message.text.lower():
            errors.append(message.text)

    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", check_policy)
    page.on("dialog", lambda d: d.accept())
    page.goto("http://127.0.0.1:8000")

    def click(s):
        page.get_by_role("button", name=s, exact=True).first.click()
        # The store ignores a second action while its API request is pending.
        page.locator("body.busy").wait_for(state="detached")

    def login(name):
        click("Sign in")
        page.fill("[name=email]", name + "@example.com")
        page.fill("[name=password]", pw)
        page.locator("[data-form=login] button").click()

    page.wait_for_selector(".art")

    if os.getenv("SHOP_SCREENSHOTS"):
        page.screenshot(path="docs/store.png")
    page.fill("[name=q]", "Laptop")
    click("Search")
    page.wait_for_selector('h3:text("Laptop")')
    click("View →")
    click("Add to bag")
    page.get_by_text("Added to bag", exact=True).wait_for()
    click("Bag")
    page.wait_for_selector("text=Sign in to checkout")
    login("buyer92")
    page.wait_for_selector(".art")
    click("Bag")
    click("Reserve & checkout")
    page.wait_for_selector("text=PENDING_PAYMENT")
    click("Bag")
    click("Resume order")
    click("Simulate payment")
    page.wait_for_selector("text=CAPTURED")
    click("Cancel order")
    page.wait_for_selector("text=REFUNDED")
    click("Buy again")
    click("Reserve & checkout")
    click("Simulate payment")
    page.wait_for_selector("text=CAPTURED")
    order = page.locator("h2").first.inner_text()
    click("Log out")
    login("admin")
    page.wait_for_selector("meter")

    if os.getenv("SHOP_SCREENSHOTS"):
        page.screenshot(path="docs/dashboard.png")

    def track():
        click("Manage orders")
        click("Track")
        page.get_by_text(order, exact=True).wait_for()

    track()
    for state in ("PROCESSING", "SHIPPED", "DELIVERED"):
        click("Mark " + state)
    page.get_by_text("DELIVERED", exact=True).wait_for()
    click("Log out")
    login("buyer92")
    page.wait_for_selector(".art")
    click("Orders")
    click("Track")
    page.fill("[name=reason]", "Wrong size")
    click("Request full return")
    page.get_by_text("RETURN_REQUESTED", exact=True).wait_for()
    click("Log out")
    login("admin")
    track()
    for state in ("APPROVED", "PICKED_UP", "RECEIVED"):
        click("Return → " + state)
    page.wait_for_selector("text=REFUNDED")
    click("Manage")
    click("Customers")
    click("Next")
    click("Previous")
    click("Manage")
    click("Products & inventory")
    click("Next")
    click("Previous")
    page.set_viewport_size({"width": 390, "height": 844})
    click("Shop")
    page.wait_for_selector(".art")
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    assert not errors, errors
    print("PASS")
