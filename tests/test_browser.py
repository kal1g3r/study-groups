"""Chromium end-to-end checks for the Bulgarian interface and its accessibility."""

import json
import os
from pathlib import Path
import threading
import pytest
from playwright.sync_api import sync_playwright, expect
from werkzeug.serving import make_server


@pytest.mark.parametrize("criterion", ["AC-9"], ids=["AC-9"])
def test_browser_journey(criterion, app):
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    samples = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(
                executable_path=os.getenv("CHROMIUM_PATH") or None
            )
            owner = browser.new_page(viewport={"width": 1280, "height": 900})
            student = browser.new_page(viewport={"width": 380, "height": 850})
            handles = []
            for page in [owner, student]:
                session = page.context.new_cdp_session(page)
                session.send("Profiler.enable")
                session.send(
                    "Profiler.startPreciseCoverage",
                    {"callCount": True, "detailed": True},
                )
                handles.append(session)

            def capture():
                for handle in handles:
                    result = handle.send("Profiler.takePreciseCoverage")
                    samples.extend(
                        x["functions"]
                        for x in result["result"]
                        if x["url"].endswith("/static/app.js")
                    )

            # A long, unbroken address used to widen the mobile catalogue.
            student_email = "student12345678901234567890123456789012345@browser.test"
            for page, email in [
                (owner, "owner@browser.test"),
                (student, student_email),
            ]:
                page.goto(base)
                expect(page.get_by_role("heading", name="Вход")).to_be_visible()
                page.get_by_role("button", name="Създай акаунт").click()
                page.get_by_label("Имейл").fill(email)
                page.get_by_label("Парола").fill("browser test password")
                page.get_by_role("button", name="Регистрирай се").click()
                expect(page.locator("#pageTitle")).to_have_text("Открий група")
                expect(page.locator("#who")).to_have_text(email)
                expect(page.locator("#items")).to_contain_text("Няма групи")
            # Complete the create-and-schedule flow using a keyboard.
            owner.get_by_role("button", name="Нова група").focus()
            owner.keyboard.press("Enter")
            expect(owner.get_by_label("Име на групата")).to_be_focused()
            owner.keyboard.type("Limits")
            owner.keyboard.press("Tab")
            owner.keyboard.press("Home")
            owner.keyboard.press("Tab")
            owner.keyboard.type("Limits and derivatives")
            owner.keyboard.press("Tab")
            owner.keyboard.press("Tab")
            owner.keyboard.press("Enter")
            expect(owner.get_by_role("heading", name="Limits")).to_be_visible()
            owner.get_by_role("button", name="Редактирай").click()
            owner.get_by_label("Описание").fill("Limits and derivatives workshop")
            owner.get_by_role("button", name="Запази").click()
            expect(owner.locator("#items")).to_contain_text("workshop")
            owner.get_by_role("button", name="Насрочи сесия").click()
            owner.get_by_label("Тема на сесията").fill("Limit practice")
            owner.get_by_label("Дата и час").fill("2099-12-01T10:00")
            owner.get_by_role("button", name="Запази").click()
            expect(owner.get_by_role("dialog")).not_to_be_visible()
            owner.get_by_role("button", name="Нова група").click()
            owner.get_by_role("button", name="Отказ").click()
            capture()
            student.get_by_role("button", name="Всички групи").click()
            expect(student.get_by_role("heading", name="Limits")).to_be_visible()
            for width in [380, 768, 1280]:
                student.set_viewport_size(dict(width=width, height=850))
                assert student.evaluate("document.documentElement.scrollWidth") <= width
            student.context.set_offline(True)
            student.get_by_role("button", name="Всички групи").click()
            expect(student.locator("#status")).to_contain_text("Връзката прекъсна")
            expect(student.locator("#items")).to_be_empty()
            student.context.set_offline(False)
            student.get_by_role("button", name="Опитай отново").click()
            expect(student.get_by_role("heading", name="Limits")).to_be_visible()
            expect(student.locator("#retry")).to_be_hidden()
            student.get_by_role("button", name="Моите групи").click()
            expect(student.locator("#items")).to_contain_text("Все още не членуваш")
            student.get_by_role("button", name="Предстоящи сесии").click()
            expect(student.locator("#items")).to_contain_text("няма предстоящи")
            student.get_by_role("button", name="Всички групи").click()
            student.locator("#courseFilter").select_option("web")
            student.locator("#courseFilter").select_option("")
            # AC-9: keep long recommendations inside the viewport. Invalidate
            # both a visible suggestion and a late answer after editing the goal.
            goal = student.locator("#goal")
            suggest = student.get_by_role("button", name="Препоръчай група")
            output = student.locator("#suggestion")
            endpoint = "**/api/recommendations"
            response = {"source": "model", "group": {
                "id": "a" * 32, "title": "М" * 80, "course": "Висша математика",
            }}
            student.route(endpoint, lambda route: route.fulfill(json=response))
            goal.fill("Матрици")
            suggest.click()
            expect(output.locator("button")).to_be_visible()
            for width in [380, 768, 1280]:
                student.set_viewport_size(dict(width=width, height=850))
                assert student.evaluate("document.documentElement.scrollWidth") <= width
            goal.fill("Физика")
            expect(output).to_be_empty()
            student.unroute(endpoint)
            pending = []
            student.route(endpoint, lambda route: pending.append(route))
            with student.expect_request(endpoint):
                suggest.click()
            expect(output).to_contain_text("Търся")
            goal.fill("Алгебра")
            pending[0].fulfill(json=response)
            expect(suggest).to_be_enabled()
            expect(output).to_be_empty()
            student.unroute(endpoint)
            student.locator("#goal").fill("Limits")
            student.get_by_role("button", name="Препоръчай група").click()
            expect(student.locator("#suggestion")).to_contain_text(
                "Използвано е търсене по ключови думи"
            )
            join = student.get_by_role(
                "button", name="Присъедини се към предложената група"
            )
            join.focus()
            student.keyboard.press("Enter")
            expect(student.locator("#items")).to_contain_text("Членуваш")
            student.get_by_role("button", name="Предстоящи сесии").click()
            expect(student.locator("#items")).to_contain_text("Limit practice")
            capture()
            student.get_by_role("button", name="Изход").click()
            expect(student.get_by_role("heading", name="Вход")).to_be_visible()
            student.get_by_label("Имейл").fill(student_email)
            student.get_by_label("Парола").fill("wrong password")
            student.get_by_role("button", name="Влез", exact=True).click()
            expect(student.locator("#status")).to_contain_text("Невалиден")
            student.get_by_label("Парола").fill("browser test password")
            student.get_by_role("button", name="Влез", exact=True).click()
            expect(student.locator("#items")).to_contain_text("Членуваш")
            capture()
            browser.close()
        Path(".browser-coverage.json").write_text(json.dumps(samples))
    finally:
        server.shutdown()
        thread.join()
