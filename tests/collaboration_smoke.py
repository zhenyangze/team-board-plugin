"""Two people, two projects and a live browser against a disposable Git remote."""

from datetime import date, timedelta
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from playwright.sync_api import sync_playwright
from test_board import SCRIPT


def check(tmp):
    repo = tmp / "tasks.git"
    subprocess.run(["git", "init", "-q", "--bare", repo], check=True)
    cmd = [sys.executable, "-B", str(SCRIPT)]

    def env(user):
        return {**os.environ, "GIT_TEAM_BOARD_HOME": str(tmp / user)}

    def run(user, *args):
        return json.loads(subprocess.check_output([*cmd, *args], env=env(user)))

    def day(offset):
        return (date.today() + timedelta(days=offset)).isoformat()

    me, peer = "lin@example.org", "mei@example.org"
    for who, name in [(me, "林夏"), (peer, "梅青")]:
        run(who, "configure", "--url", repo, "--name", name, "--email", who)
    p = run(peer, "project", "产品工作台")["id"]
    q = run(peer, "project", "移动端体验")["id"]
    assigned = run(
        peer,
        "create",
        p,
        "核对发布清单",
        "--owner",
        me,
        "--note",
        "验收文档已补齐，请核对移动端版本。",
        "--priority",
        "P0",
        "--due",
        day(0),
    )["id"]
    other = run(
        peer,
        "create",
        q,
        "回归深色模式",
        "--owner",
        me,
        "--note",
        "重点检查夜间模式下的表格。",
        "--due",
        day(2),
    )["id"]
    run(peer, "create", q, "整理历史样本", "--owner", me)
    old = run(peer, "create", p, "试运行记录", "--owner", me)["id"]
    run(peer, "archive", old, "--note", "已归档，保留验收记录")
    run(me, "pull")
    run(
        me,
        "create",
        p,
        "更新部署指引",
        "--owner",
        me,
        "--priority",
        "P1",
        "--due",
        day(-1),
        "--note",
        "同步环境配置示例。",
    )
    run(
        me,
        "create",
        p,
        "安排发布窗口",
        "--owner",
        me,
        "--depends-on",
        assigned,
        "--note",
        "等待验收完成。",
    )
    run(
        me,
        "create",
        q,
        "复核图标尺寸",
        "--owner",
        peer,
        "--note",
        "请分别检查平板和手机上的显示效果。",
    )
    run(me, "message", "--notify", me, "--note", "单独提醒")
    proc = subprocess.Popen(
        [*cmd, "serve"], env=env(me), stdout=subprocess.PIPE, text=True
    )
    try:
        url = proc.stdout.readline().strip()
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv("BROWSER_BIN"))
            page = browser.new_page(
                locale="zh-CN", viewport={"width": 1380, "height": 895}
            )
            page.set_default_timeout(6000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(url)

            def click(selector):
                page.locator(selector).click()
                page.locator("body:not([aria-busy])").wait_for()

            click("[data-op=view][data-id=focus]")
            assert page.locator(".focusItem").count() == 5
            if os.getenv("SCREENSHOTS"):
                page.locator("#status").filter(has_text="已同步").wait_for()
                page.screenshot(
                    path=str(Path(os.environ["SCREENSHOTS"]) / "focus.png"),
                    full_page=True,
                )
            page.set_viewport_size({"width": 390, "height": 844})
            page.emulate_media(color_scheme="dark")
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.set_viewport_size({"width": 1380, "height": 895})
            page.emulate_media(color_scheme="light")
            page.locator("#focusProject").select_option(p)
            click("[data-op=focusFilter][data-id=incoming]")
            assert page.locator(".focusItem").count() == 1
            click(".focusItem")
            click(".taskMore summary")
            click(".taskMore [data-id=archive]")
            page.locator("#editor textarea[name=note]").fill("稍后处理")
            page.once("dialog", lambda d: d.dismiss())
            click('#editor [value="archive"]')
            assert page.locator("#editor").is_visible()
            page.once("dialog", lambda d: d.accept())
            click("#editor [data-op=close]")
            click(".focusItem")
            assert not page.locator("[data-op=accept]").count()
            assert "待接手" not in page.locator("#editor").inner_text()
            click("#actions [data-id=start]")
            click("#actions .primary")
            assert not page.locator(".focusItem").count()
            assert not run(peer, "inbox", "--project", p)[0].get("accepts")
            assert run(peer, "context", assigned)["task"]["stage"] == "进行中"
            click("#nav [data-op=view][data-id=mine]")
            assert (
                page.locator(".lane")
                .nth(1)
                .locator(f'.card[data-id="{assigned}"]')
                .count()
                == 1
            )
            click("[data-op=view][data-id=inbox]")
            page.locator("#mailSearch").fill("单独提醒")
            click(".mailSubject [data-op=mail]")
            assert page.locator("#editor .bodytext").inner_text() == "单独提醒"
            click("#editor [data-op=close]")
            click("#letters [data-op=file]")
            click("[data-op=archivedMail]")
            click("#letters [data-op=unfile]")
            click("[data-op=archivedMail]")
            page.locator("#mailProject").select_option(p)
            page.locator("#mailSearch").fill("发布清单")
            click("#readPage button")
            unread = run(me, "inbox", "--unread")
            assert other in {e["id"] for e in unread}
            assert assigned not in {e["id"] for e in unread}
            assert any(e["note"] == "单独提醒" for e in unread)
            page.locator("#mailSearch").fill("试运行记录")
            page.locator("[data-op=archivedTask]").first.click()
            page.locator("#editor #heading").filter(has_text="试运行记录").wait_for()
            click("#editor [data-op=close]")
            click(f'[data-op=view][data-id="{p}"]')
            click("[data-op=create]")
            click("#assignee")
            assert page.locator("#teamEmails [role=option]").count() >= 2
            page.keyboard.press("Escape")
            page.locator("#editor textarea[name=note]").fill("验收说明")
            click("[data-op=outline]")
            draft = page.locator("#editor textarea[name=note]").input_value()
            assert "下一步" in draft and "验收说明" in draft
            page.once("dialog", lambda d: d.dismiss())
            page.keyboard.press("Escape")
            assert page.locator("#editor").is_visible()
            page.once("dialog", lambda d: d.accept())
            click("#editor [data-op=close]")
            page.locator("#language").select_option("en")
            page.locator("body:not([aria-busy])").wait_for()
            click("[data-op=view][data-id=focus]")
            assert "Ready to start" in page.locator("#page").inner_text()
            assert not errors, errors
            browser.close()
            print(
                "Focus, direct assignment, scoped read, archive links, draft and language passed"
            )
    finally:
        proc.terminate()
        proc.wait()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp))
