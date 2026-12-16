"""Two inboxes in a disposable Git remote. Never call the native notification API."""

import os
import sys
import tempfile
import subprocess
import json
from pathlib import Path
from playwright.sync_api import sync_playwright
from prototype_smoke import board
from test_board import SCRIPT


def check(root):
    remote = root / "team.git"
    subprocess.run(["git", "init", "--bare", "-q", remote], check=True)

    def env(user):
        return {**os.environ, "GIT_TEAM_BOARD_HOME": str(root / user)}

    def run(user, *args):
        return json.loads(
            subprocess.check_output(
                [sys.executable, "-B", SCRIPT, *args], env=env(user)
            )
        )

    for user in ["sender", "me"]:
        run(
            user,
            "configure",
            "--url",
            remote,
            "--email",
            user + "@example.org",
            "--name",
            "林夏" if user == "sender" else "周宁",
        )
    pid = run("sender", "project", "移动端体验")["id"]

    def direct(text):
        return run("sender", "message", "--notify", "me@example.org", "--note", text)[
            "id"
        ]

    old = direct("之前的未读消息")
    run("me", "pull")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("BROWSER_BIN"))
        with board(browser, env("me")) as page:
            loc = page.locator
            loc("#status").filter(has_text="已同步").wait_for()
            alert = loc("#inboxAlert")
            assert not alert.is_visible()
            assert loc("#nav [data-id=inbox] b").inner_text() == "1"
            # Unread count remains one, but the inbox contains a different message.
            run("me", "read", old)
            direct("新消息 <b>原文</b>")
            alert.wait_for(timeout=13000)
            assert "林夏" in alert.inner_text()
            alert.locator(".alertLink").click()
            loc("#editor .bodytext").wait_for()
            assert loc("#editor .bodytext").inner_text() == "新消息 <b>原文</b>"
            loc("#editor [data-op=close]").click()
            assert len(run("me", "inbox", "--unread")) == 1
            page.reload()
            loc("#status").filter(has_text="已同步").wait_for()
            assert not alert.is_visible()
            loc("#nav [data-id=inbox]").click()
            loc("[data-op=alerts]").click()
            panel = loc("#alertSettings")
            panel.wait_for()
            assert panel.locator("[name=in_app]").is_checked()
            assert not panel.locator("[name=desktop]").is_checked()
            panel.locator("[name=background]").check()
            assert panel.locator("[name=desktop]").is_checked()
            panel.locator("[name=desktop]").uncheck()
            assert not panel.locator("[name=background]").is_checked()
            panel.locator("[name=quiet]").check()
            if os.getenv("SCREENSHOTS"):
                page.screenshot(path=Path(os.environ["SCREENSHOTS"]) / "settings.png")
            page.set_viewport_size({"width": 390, "height": 844})
            page.emulate_media(color_scheme="dark")
            assert panel.evaluate("e=>e.scrollWidth<=e.clientWidth")
            if os.getenv("SCREENSHOTS"):
                page.screenshot(path=Path(os.environ["SCREENSHOTS"]) / "mobile.png")
            panel.locator("[name=quiet]").uncheck()
            panel.locator("[name=direct]").uncheck()
            panel.locator("[type=submit]").click()
            panel.wait_for(state="hidden")
            assert "direct" not in run("me", "alerts")["options"]["types"]
            page.set_viewport_size({"width": 1280, "height": 720})
            page.emulate_media(color_scheme="light")
            direct("静音的定向消息")
            page.evaluate("sync(true)")
            assert not alert.is_visible()
            loc("[data-op=message]").click()
            loc("#editor textarea").fill("保留草稿")
            tid = run(
                "sender",
                "create",
                pid,
                "复测移动端布局",
                "--owner",
                "me@example.org",
                "--note",
                "检查暗色模式",
            )["id"]
            page.evaluate("sync(true)")
            assert not alert.is_visible()
            assert loc("#editor textarea").input_value() == "保留草稿"
            page.once("dialog", lambda d: d.accept())
            loc("#editor [data-op=close]").click()
            alert.wait_for()
            assert "复测移动端布局" in alert.inner_text()
            if os.getenv("SCREENSHOTS"):
                page.screenshot(path=Path(os.environ["SCREENSHOTS"]) / "notice.png")
            alert.locator(".alertLink").click()
            loc("#editor #heading").filter(has_text="复测移动端布局").wait_for()
            loc("#editor [data-op=close]").click()
            run("sender", "comment", tid, "--note", "请再看下间距")
            page.evaluate("sync(true)")
            alert.locator(".alertLink").click()
            loc(".post.highlight").filter(has_text="请再看下间距").wait_for()
            loc("#editor [data-op=close]").click()
            run("me", "alerts", "--types", "direct")
            page.evaluate("clearTimeout(timerSync)")
            direct("批次一")
            direct("批次二")
            page.evaluate("sync(true)")
            assert "新消息 · 2" in alert.inner_text()
            alert.locator(".alertLink").click()
            loc("#letters .entry").first.wait_for()
            assert "批次二" in loc("#letters").inner_text()
            assert not alert.is_visible()
            page.evaluate("clearTimeout(timerSync)")
            second = browser.new_page(locale="zh-CN")
            second.goto(page.url)
            second.locator("#status").filter(has_text="已同步").wait_for()
            second.evaluate("clearTimeout(timerSync)")
            direct("两扇窗口只提醒一次")
            page.evaluate("sync(true)")
            second.evaluate("sync(true)")
            assert alert.is_visible()
            assert not second.locator("#inboxAlert").is_visible()
            second.close()
            loc("#inboxAlert button").last.click()
            loc("#language").select_option("en")
            loc("[data-op=alerts]").filter(has_text="Alert settings").click()
            panel.filter(has_text="Quiet hours").wait_for()
            page.set_viewport_size({"width": 320, "height": 660})
            if os.getenv("SCREENSHOTS"):
                page.screenshot(path=Path(os.environ["SCREENSHOTS"]) / "en-settings.png")
            assert panel.evaluate("e=>e.scrollWidth<=e.clientWidth")
            assert "Quiet hours" in panel.inner_text()
            assert panel.locator("[type=submit]").evaluate(
                "b=>b.getBoundingClientRect().bottom<=innerHeight"
            )
        browser.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp))
    print("Git alerts, filters, draft protection, click targets and batching passed")
