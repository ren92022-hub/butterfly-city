"""Run against a local server: python tests/browser_smoke.py [URL]. No cloud calls."""
import json
import sys

from playwright.sync_api import expect, sync_playwright


def check(page, url):
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(url)
    expect(page.locator("#status")).to_have_text("Replay")
    expect(page.locator("#play")).to_have_accessible_name("Play")
    expect(page.locator(".alt .pin")).to_contain_text("+12s")
    for w, h in [(320, 568), (390, 844), (768, 1024), (1280, 720), (1440, 900)]:
        page.set_viewport_size({"width": w, "height": h})
        page.evaluate("document.fonts.ready")
        assert page.evaluate("document.body.scrollWidth <= innerWidth"), w
        for element in ("#q", "#feed"):
            assert page.locator(element).evaluate("el => el.scrollHeight <= el.clientHeight + 1"), (element, w)

    page.locator("#restart").click()
    expect(page.locator("#clock")).to_have_text("00:00")
    expect(page.locator(".alt .pin")).to_be_hidden()
    page.locator("#scrub").fill("230")
    expect(page.locator("#clock")).to_have_text("03:50")
    page.wait_for_function("""() => {
        const [a,b] = document.querySelectorAll('.map canvas');
        return a.width > 300 && a.toDataURL() === b.toDataURL();
    }""")
    page.locator("#scrub").fill("2700")
    expect(page.locator("#clock")).to_have_text("45:00")
    assert page.evaluate("""() => {
        const [a,b] = document.querySelectorAll('.map canvas');
        return a.toDataURL() !== b.toDataURL();
    }""")
    page.select_option("#measure", "jammed")
    unzoomed = page.locator(".base canvas").evaluate("canvas => canvas.toDataURL()")
    page.locator("#in").click()
    page.wait_for_function("before => document.querySelector('.base canvas').toDataURL() !== before", arg=unzoomed)
    original = page.locator(".base canvas").evaluate("canvas => canvas.toDataURL()")
    page.locator("#trial").click()
    expect(page.locator("#result")).to_contain_text("-29.0%")
    expect(page.locator("#clock")).to_have_text("45:00")
    expect(page.locator("#measure")).to_have_value("jammed")
    assert page.locator(".base canvas").evaluate("canvas => canvas.toDataURL()") == original
    page.locator("#trial").click()
    expect(page.locator("#result")).to_contain_text("-62.6%")

    page.locator("#evidence").click()
    with page.expect_download() as download:
        page.locator("#download").click()
    data = json.loads(download.value.path().read_text())
    assert data["worlds"] == 336 and len(data["holdout"]["alt"]["delays"]) == 3
    page.keyboard.press("Escape")
    expect(page.locator("#evidence")).to_be_focused()
    page.locator("#language").click()
    expect(page.locator("#measure")).to_have_value("jammed")
    page.locator(".alt .pin").click()
    page.locator("#use").click()
    expect(page.locator("#q")).to_have_value("测试 F6 路口东西向绿灯延长 7 秒。")
    # Delay EOF after the real result arrives, as during executor shutdown.
    page.evaluate("""() => {
        const fetch = window.fetch;
        window.fetch = async (...args) => {
            window.fetch = fetch;
            const response = await fetch(...args);
            return new Response(response.body.pipeThrough(new TransformStream({
                flush: () => new Promise(resolve => { window.finishStream = resolve; })
            })));
        };
    }""")
    page.locator("#go").click()
    page.wait_for_function("typeof window.finishStream === 'function'", timeout=30000)
    expect(page.locator("#status")).to_have_text("运行中")
    expect(page.locator("#evidence")).to_be_disabled()
    page.evaluate("window.finishStream()")
    expect(page.locator("#status")).to_have_text("已完成", timeout=30000)
    expect(page.locator("#go")).to_have_text("运行智能体")
    expect(page.locator("#result")).to_contain_text("-29.0%")
    page.locator("#q").fill("Test a change of 42s")
    page.locator("#q").press("Enter")
    expect(page.locator("#notice")).to_contain_text("1 to 30")
    page.route("**/api/run", lambda route: route.fulfill(
        content_type="text/event-stream", body='data: {"type":"status","text":"Waiting"}\n\n'))
    page.locator("#q").fill("Find the cheapest change")
    page.locator("#go").click()
    expect(page.locator("#notice")).to_contain_text("实验意外中断")
    expect(page.locator("#result")).to_contain_text("-29.0%")
    assert not errors, errors


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8877/"
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome")
        tab = browser.new_page(reduced_motion="reduce", accept_downloads=True)
        settings = tab.request.get(target.rstrip("/") + "/api/config").json()
        if settings["hosted"] or settings["executor"] != "local" or settings["claude"]:
            raise SystemExit("Browser smoke requires a local, no-key server.")
        check(tab, target)
        browser.close()
        print("Passed: responsive layout, paired playback, both examples, export, live trial and error recovery.")
