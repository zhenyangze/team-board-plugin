"""Two people, one project and a live browser against a disposable Git remote."""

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
    assigned = run(
        peer,
        "create",
        p,
        "核对发布清单",
        "--owner",
        me,
        "--note",
        "验收移动端和网页端的发布结果，补齐上线记录。",
        "--priority",
        "P1",
        "--due",
        day(2),
    )["id"]
    child = run(peer, "create", p, "移动端验收", "--parent", assigned, "--owner", me)[
        "id"
    ]
    run(peer, "create", p, "回归深色模式", "--parent", child, "--owner", peer)
    run(
        peer,
        "comment",
        assigned,
        "--note",
        "**移动端**已完成第一轮回归。请 @lin@example.org 确认验收范围。",
    )
    deliverable = run(
        peer,
        "create",
        p,
        "发布验收报告",
        "--goal",
        "report",
        "--owner",
        me,
        "--note",
        "验证桌面端及移动端交付物",
    )["id"]
    run(me, "pull")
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
                if selector == "[data-op=sync]":
                    # The sync button has its own pending state, independent of form writes.
                    page.locator("[data-op=sync]:enabled").wait_for()

            page.on("pageerror", lambda e: print(e))
            card = f'.card[data-id="{assigned}"]'
            page.context.grant_permissions(["clipboard-read", "clipboard-write"])
            click(f'.copyContext[data-id="{assigned}"]')
            page.locator(".copyContext.copied").wait_for()
            assert not page.locator("#editor").is_visible()
            prompt = page.evaluate("navigator.clipboard.readText()")
            assert all(
                term in prompt
                for term in [assigned, child, "核对发布清单", "第一轮回归", "P1"]
            )
            click(card)
            click("#actions [data-id=handoff]")
            note = page.locator("textarea[name=note]")
            note.fill("交接草稿")
            click("#editor .copyContext")
            page.locator("#editor .copied").wait_for()
            assert page.evaluate("navigator.clipboard.readText()") == prompt
            assert note.input_value() == "交接草稿"
            click("[data-disc=reply]")
            body = page.locator("#commentText")
            body.fill("已确认，详见附件。")
            page.locator("#mention").select_option(peer)
            page.locator("#commentFile").set_input_files(
                {
                    "name": "验收说明.md",
                    "mimeType": "text/markdown",
                    "buffer": b"# Notes",
                }
            )
            click("[data-disc=send]")
            assert page.locator(".post").count() == 2, page.locator(
                "#discussionError"
            ).inner_text()
            assert note.input_value() == "交接草稿"
            assert run(peer, "inbox")[0]["mentions"] == [peer]
            click(".post:last-child [data-disc=emojis]")
            click(".post:last-child .emojis [data-emoji='👍']")
            assert page.locator("button[aria-pressed=true][data-emoji]").count() == 1
            click(".post .linkItem")
            page.locator("#fileBody").filter(has_text="Notes").wait_for()
            click("#closePreview")
            click("[data-disc=edit]")
            body.fill("已确认，**验收说明**已附上。网页端还需验证窄屏布局。")
            click("[data-disc=send]")
            assert (
                page.locator(".post:last-child .richText strong").inner_text()
                == "验收说明"
            )
            body.fill("评论草稿")
            run(peer, "comment", assigned, "--note", "好的，我来跟进窄屏布局。")
            page.locator(".post").filter(has_text="我来跟进").wait_for(timeout=15000)
            assert body.input_value() == "评论草稿" and note.input_value() == "交接草稿"
            page.locator("#editor form").evaluate("(form)=>form.scrollTop=0")
            if os.getenv("SCREENSHOTS"):
                page.screenshot(
                    path=str(Path(os.environ["SCREENSHOTS"]) / "discussion.png")
                )
            click("[data-disc=tab][data-key=tree]")
            assert page.locator(".treeNode").count() == 3
            click(f"[data-disc=toggle][data-key='{child}']")
            assert page.locator(".treeNode").count() == 2
            click(f"[data-disc=toggle][data-key='{child}']")
            page.emulate_media(color_scheme="dark")
            page.locator("#editor form").evaluate("(form)=>form.scrollTop=0")
            if os.getenv("SCREENSHOTS"):
                page.screenshot(
                    path=str(Path(os.environ["SCREENSHOTS"]) / "subtasks.png")
                )
            page.set_viewport_size({"width": 390, "height": 844})
            click("#mobileTab")
            assert page.locator("#discussionTabs").is_visible()
            assert page.evaluate(
                "document.querySelector('#editor').scrollWidth <= document.querySelector('#editor').clientWidth"
            )
            click("[data-disc=tab][data-key=files]")
            assert page.locator("#activity .linkItem").count() == 1
            click("[data-disc=tab][data-key=log]")
            assert "表情回应" in page.locator("#activity").inner_text()
            click("[data-disc=tab][data-key=comments]")
            assert body.input_value() == "评论草稿"
            page.once("dialog", lambda d: d.accept())
            click("[data-disc=withdraw]")
            assert "评论已撤回" in page.locator("#activity").inner_text()
            page.once("dialog", lambda d: d.accept())
            click("#editor [data-op=close]")
            click("[data-op=view][data-id=inbox]")
            page.locator("[data-op=commentLink]").first.click()
            page.locator(".post.highlight").wait_for()
            assert "我来跟进" in page.locator(".post.highlight").inner_text()
            click("#editor [data-op=close]")
            click(f"[data-op=view][data-id='{p}']")
            page.set_viewport_size({"width": 1380, "height": 895})
            page.emulate_media(color_scheme="light")
            delivery_card = f'.card[data-id="{deliverable}"]'
            click(delivery_card)
            click(".goalInfo [data-id=submit]")
            note.fill("验收通过，交付测试记录与发布清单。")
            click("#deliveryPanel summary")
            page.locator("[data-evidence=verification]").fill(
                "桌面端、移动端共 32 项通过"
            )
            page.locator("[data-evidence=next_steps]").fill("发布后复查线上状态")
            page.locator("#deliveryCommits").fill("abc1234")
            files = page.locator("#deliveryFiles")
            files.set_input_files(
                {"name": ".env", "mimeType": "text/plain", "buffer": b"example"}
            )
            click("#actions .primary")
            assert "密钥" in page.locator("#error").inner_text()
            assert not run(peer, "context", deliverable)["task"]["completed"]
            files.set_input_files(
                [
                    {"name": name, "mimeType": "text/markdown", "buffer": b"# Verified"}
                    for name in ["测试记录.md", "发布清单.md"]
                ]
            )
            click("#actions .primary")
            page.locator("#editor").wait_for(state="hidden")
            assert run(peer, "context", deliverable)["task"]["review_id"]
            click(delivery_card)
            assert "32 项通过" in page.locator(".deliveryEvidence").inner_text()
            click("#editor .copyContext")
            page.locator("#editor .copied").wait_for()
            copied = page.evaluate("navigator.clipboard.readText()")
            assert all(
                term in copied
                for term in ["32 项通过", "abc1234", "测试记录.md", "发布清单.md"]
            )
            assert page.locator(".deliveryEvidence .linkItem").count() == 2
            if os.getenv("SCREENSHOTS"):
                page.screenshot(
                    path=str(Path(os.environ["SCREENSHOTS"]) / "delivery.png")
                )
            page.locator(".deliveryEvidence .linkItem").first.click()
            page.locator("#fileBody").filter(has_text="Verified").wait_for()
            click("#closePreview")
            click("#editor [data-op=close]")
            # The create endpoint accepts multiple inputs, including requests above 500 KB.
            click("[data-op=create]")
            page.locator("input[name=title]").fill("带附件的新任务")
            picture = SCRIPT.parents[5] / "docs/screenshots/zh-CN/board-light.png"
            files.set_input_files(
                [
                    {
                        "name": "截图.png",
                        "mimeType": "image/png",
                        "buffer": picture.read_bytes(),
                    },
                    {
                        "name": "说明.txt",
                        "mimeType": "text/plain",
                        "buffer": b"task input" * 51000,
                    },
                ]
            )
            assert "截图.png" in page.locator("#deliveryNames").inner_text()
            click("#actions .primary")
            page.locator("#editor").wait_for(state="hidden")
            new_card = page.locator(".card").filter(has_text="带附件的新任务")
            tid = new_card.get_attribute("data-id")
            received = run(peer, "context", tid)
            assert {r["name"] for r in received["resources"]} == {
                "截图.png",
                "说明.txt",
            }
            assert not received["last_delivery_id"]
            click(f'.card[data-id="{tid}"]')
            page.locator("#activity .linkItem").filter(has_text="截图.png").click()
            page.locator("#fileBody img").wait_for()
            click("#closePreview")
            click("#editor [data-op=close]")
            # A CLI review should reach a teammate's open board with its evidence.
            review = run(peer, "create", p, "验证检索性能", "--goal", "report")["id"]
            run(peer, "progress", review, "start", "--note", "准备回归")
            report = tmp / "review.txt"
            report.write_text("Review evidence")
            run(
                peer,
                "progress",
                review,
                "review",
                "--summary",
                "请复核",
                "--outcome",
                "report",
                "--verification",
                "大目录检查通过",
                "--file",
                report,
            )
            click("[data-op=sync]")
            review_card = f'.card[data-id="{review}"]'
            assert (
                "待验收"
                in page.locator(f".lane:has({review_card}) > .between").inner_text()
            )
            click(review_card)
            page.locator(".deliveryEvidence").wait_for()
            assert "请复核" in page.locator("#activity").inner_text()
            assert "大目录检查通过" in page.locator(".deliveryEvidence").inner_text()
            click(".deliveryEvidence .linkItem")
            page.locator("#fileBody").filter(has_text="Review evidence").wait_for()
            click("#closePreview")
            click("#editor [data-op=close]")
            page.set_viewport_size({"width": 390, "height": 844})
            run(peer, "role", p, me, "viewer")
            page.locator("#language").select_option("en")
            page.locator("body:not([aria-busy])").wait_for()
            click("[data-op=sync]")
            page.locator(".tabs small").filter(has_text="Viewer").wait_for()
            page.evaluate(
                "Object.defineProperty(navigator,'clipboard',{value:undefined})"
            )
            click(f'.copyContext[data-id="{assigned}"]')
            page.locator("#copyDialog[open]").wait_for()
            manual = page.locator("#copyDialog textarea")
            assert (
                "Assignee" in manual.input_value() and assigned in manual.input_value()
            )
            assert manual.evaluate(
                "el=>el.selectionEnd===el.value.length && el.selectionStart===0"
            )
            click("#copyDialog button")
            click(card)
            click("#mobileTab")
            assert not page.locator("#commentText").is_visible()
            assert "Discussion" in page.locator("#discussionTabs").inner_text()
            assert not errors, errors
            browser.close()
            print(
                "Discussion, tree, remote updates, drafts, attachments, withdrawal and viewer mode passed"
            )
    finally:
        proc.terminate()
        proc.wait()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp))
