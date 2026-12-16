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
    expect(page.locator("#source")).to_have_text("Modal")
    expect(page.locator("#result")).to_contain_text("85%")
    expect(page.locator("#feed")).to_contain_text("+11s missed the 121.4s limit at 151.0s")
    for w, h in [(320, 568), (390, 844), (768, 1024), (1024, 768), (1280, 720), (1440, 900)]:
        page.set_viewport_size({"width": w, "height": h})
        page.evaluate("document.fonts.ready")
        assert page.evaluate("document.body.scrollWidth <= innerWidth"), w
        if w >= 1280:
            assert page.locator("#replay").evaluate("el => el.getBoundingClientRect().bottom <= innerHeight"), w
        for element in ("#q", "#feed"):
            assert page.locator(element).evaluate("el => el.scrollHeight <= el.clientHeight + 1"), (element, w)

    page.locator("#trace").press("Enter")
    expect(page.get_by_role("dialog").get_by_role("heading", level=3)).to_contain_text("F6")
    expect(page.locator("#trace-play")).to_have_accessible_name("Play search")
    page.locator("#trace-next").click()
    expect(page.locator("#trace-total")).to_have_text("0 / 240")
    page.locator("#trace-seek").press("ArrowRight")
    expect(page.locator("#receipts")).to_contain_text("C01")
    expect(page.locator("#trace-count")).to_contain_text("7 worlds")
    for text in ("+16s", "smaller", "+13s", "+12s", "3/3"):
        page.locator("#trace-next").click()
        expect(page.locator("#trace-title")).to_contain_text(text)
    expect(page.locator("#trace-count")).to_contain_text("336 worlds")
    page.keyboard.press("Escape")
    expect(page.locator("#trace")).to_be_focused()

    page.locator("#source button").press("Enter")
    expect(page.locator("#modal-receipt")).to_be_focused()
    expect(page.locator("#modal-receipt")).to_be_in_viewport()
    page.wait_for_function("() => [...document.querySelectorAll('.captures img')].every(img => img.naturalWidth)")
    page.keyboard.press("Escape")
    expect(page.locator("#source button")).to_be_focused()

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
    expect(page.locator("#source")).to_have_text("Local CPU")
    expect(page.locator("#clock")).to_have_text("45:00")
    expect(page.locator("#measure")).to_have_value("jammed")
    assert page.locator(".base canvas").evaluate("canvas => canvas.toDataURL()") == original
    page.locator("#trial").click()
    expect(page.locator("#result")).to_contain_text("-62.6%")

    page.locator("#evidence").click()
    expect(page.locator(".captures img")).to_have_count(3)
    expect(page.locator("#content")).to_contain_text("1.24")
    with page.expect_download() as download:
        page.locator("#download").click()
    data = json.loads(download.value.path().read_text())
    assert data["worlds"] == 336 and len(data["holdout"]["alt"]["delays"]) == 3
    assert data["recorded"] and data["executor"] == "modal" and len(data["jobs"]) == 324
    assert data["benchmark"]["function_calls"] == 338 and data["render_calls"] == 2
    assert data["recovery"] == 0.85 and data["chosen"]["mean_delay"] <= data["target"]
    expect(page.locator("#content")).to_contain_text(data["notes"][0])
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
    expect(page.locator("#completed")).to_contain_text("6 / 6")
    expect(page.locator("#evidence")).to_be_disabled()
    page.evaluate("window.finishStream()")
    expect(page.locator("#status")).to_have_text("已完成", timeout=30000)
    expect(page.locator("#go")).to_have_text("运行智能体")
    expect(page.locator("#result")).to_contain_text("-29.0%")
    page.locator("#evidence").click()
    expect(page.locator("#content")).to_contain_text("平均仿真耗时")
    page.keyboard.press("Escape")
    page.locator("#trace").click()
    page.locator("#trace-seek").press("End")
    expect(page.locator("#trace-count")).to_contain_text("15 个世界")
    page.keyboard.press("Escape")
    page.locator("#q").fill("Test a change of 42s")
    page.locator("#q").press("Enter")
    expect(page.locator("#notice")).to_contain_text("1 to 30")
    page.route("**/api/run", lambda route: route.fulfill(
        content_type="text/event-stream", body='data: {"type":"status","text":"Waiting"}\n\n'))
    page.locator("#q").fill("Find the cheapest change")
    page.locator("#go").click()
    expect(page.locator("#notice")).to_contain_text("实验意外中断")
    expect(page.locator("#result")).to_contain_text("-29.0%")

    # Static hosting has no API. Neither example should need credentials or issue a POST.
    requests = []
    page.on("request", lambda req: requests.append(req.url) if "/api/" in req.url else None)
    page.goto(url + "?replay")
    expect(page.locator("#engine")).to_have_text("仅回放")
    page.locator("#go").press("Enter")
    page.locator("#trace-seek").press("End")
    expect(page.locator("#trace-count")).to_contain_text("336 个世界")
    page.keyboard.press("Escape")
    page.locator("#trial").click()
    expect(page.locator("#result")).to_contain_text("-29.0%")
    assert not requests, requests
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
        print("Passed: responsive layout, paired playback, search trace, evidence, live trial and error recovery.")
