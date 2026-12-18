"""Exercise task reading, focused edits and the complete review cycle with real Git."""

import json
import os
from pathlib import Path
import subprocess
import tempfile

from playwright.sync_api import sync_playwright
from prototype_smoke import board, CMD


def check(root, browser):
    repo = root / "team.git"
    subprocess.run(["git", "init", "-q", "--bare", repo], check=True)
    env = {**os.environ, "GIT_TEAM_BOARD_HOME": str(root / "profile")}

    def run(*args):
        return json.loads(subprocess.check_output([*CMD, *args], env=env))

    email = "lin@example.org"
    run("configure", "--url", repo, "--name", "林晓", "--email", email)
    pid = run("project", "商城体验", "--stages", "待办", "开发中", "待验收", "已完成")[
        "id"
    ]
    html = root / "index.html"
    html.write_text("<h1>订单确认</h1>")
    tid = run(
        "create",
        pid,
        "订单结算页改版",
        "--note",
        "付款前增加订单确认页，展示商品明细、优惠金额和收货地址。",
        "--file",
        html,
    )["task"]
    run("baseline", tid, tid, "--expected", tid)
    run("comment", tid, "--note", "请一起检查移动端的底部支付按钮。")

    def current():
        return run("context", tid, "--verify-files")["task"]

    with board(browser, env) as page:
        loc = page.locator
        editor = loc("#editor")
        primary = loc("#actions > .primary")
        stage = loc("#fields [name=stage]")
        note = loc("#fields [name=note]")

        close = editor.locator('[data-op="close"]')

        def check_close():
            assert close.evaluate("""button => {
                const dialog = button.closest("dialog");
                const b = button.getBoundingClientRect(), d = dialog.getBoundingClientRect();
                const clear = [...dialog.querySelectorAll("#heading,#mobileTab,#discussionTabs button")]
                  .every(el => {
                    const r = el.getBoundingClientRect();
                    return r.right <= b.left || r.top >= b.bottom || r.bottom <= b.top;
                  });
                return clear && b.top >= d.top && b.top - d.top <= 18 &&
                  b.right <= d.right && d.right - b.right <= 18 && b.width >= 36 &&
                  button === document.elementFromPoint(b.left + b.width / 2, b.top + b.height / 2);
            }""")

        def open_task():
            loc(f'.card[data-id="{tid}"]').click()
            loc(".taskMeta").wait_for()
            assert not loc("#fields :is(input,select,textarea):visible").count()
            check_close()
            assert primary.count() == 1
            assert primary.evaluate("""b => {
                const r=b.getBoundingClientRect(), d=b.closest('dialog').getBoundingClientRect();
                return r.bottom<d.bottom && r.right<d.right && b.closest('form').scrollWidth<=b.closest('form').clientWidth;
            }""")

        def save():
            primary.click()
            editor.wait_for(state="hidden")

        def snap(name):
            if os.environ.get("SCREENSHOTS"):
                page.screenshot(
                    path=Path(os.environ["SCREENSHOTS"]) / (name + ".png"),
                    animations="disabled",
                    caret="hide",
                )

        open_task()
        assert primary.inner_text() == "认领任务"
        save()
        assert current()["owner"] == email
        open_task()
        assert primary.inner_text() == "开始处理"
        primary.click()
        assert stage.input_value() == "开发中"
        save()
        assert current()["stage"] == "开发中"
        open_task()
        loc(".taskMeta [data-id=priority]").click()
        assert (
            loc("#fields select").count() == 1 and not loc("#fields [name=due]").count()
        )
        loc("#fields [name=priority]").select_option("P1")
        save()
        open_task()
        loc(".taskMeta [data-id=due]").click()
        assert not loc("#fields select").count()
        loc("#fields [name=due]").fill("2027-01-15")
        save()
        open_task()
        loc("#actions [data-id=handoff]").click()
        note.fill("移动端已调整按钮位置，桌面端布局保持不变。请核对新版原型。")
        html.write_text("<h1>确认付款</h1>")
        loc("#deliveryFiles").set_input_files(html)
        snap("handoff")
        save()
        task = current()
        assert (task["priority"], task["due"], task["owner"], task["stage"]) == (
            "P1",
            "2027-01-15",
            email,
            "开发中",
        )
        assert task["baseline"] == tid
        open_task()
        assert "V2" in loc("#versionBox .warn").inner_text()
        assert "桌面端" in loc("#fields").inner_text()
        assert primary.inner_text() == "更新进度"
        loc(".taskMeta [data-id=due]").click()
        loc("#fields [name=due]").fill("2027-01-18")
        save()
        open_task()
        assert "桌面端" in loc("#fields").inner_text()
        assert loc("#versionBox .versionNote").count() == 0
        snap("task-detail")
        for width in (1024, 861, 860, 360):
            page.set_viewport_size({"width": width, "height": 740})
            check_close()
        page.set_viewport_size({"width": 390, "height": 844})
        page.emulate_media(color_scheme="dark")
        assert primary.evaluate(
            "b=>b.getBoundingClientRect().bottom<b.closest('dialog').getBoundingClientRect().bottom"
        )
        check_close()
        snap("mobile-dark")
        loc("#fields [data-op=taskTab][data-id=handoffs]").click()
        loc("#activity").wait_for()
        check_close()
        loc("#mobileTab").click()
        primary.click()
        note.fill("草稿")
        check_close()
        page.once("dialog", lambda d: d.dismiss())
        close.click()
        assert note.input_value() == "草稿"
        page.once("dialog", lambda d: d.dismiss())
        loc("#actions [data-id=cancel]").click()
        assert note.input_value() == "草稿"
        page.once("dialog", lambda d: d.accept())
        loc("#actions [data-id=cancel]").click()
        loc(".taskMeta").wait_for()
        page.set_viewport_size({"width": 1440, "height": 900})
        page.emulate_media(color_scheme="light")
        for attempt in range(2):
            primary.click()
            stage.select_option("待验收")
            note.fill("请验收订单页")
            save()
            open_task()
            assert primary.inner_text() == "完成验收"
            if not attempt:
                loc(".taskMore summary").click()
                loc(".taskMore [data-id=return]").click()
                assert stage.input_value() == "开发中" and note.evaluate(
                    "el=>el.required"
                )
                note.fill("请补充空地址场景")
                save()
                open_task()
        primary.click()
        assert stage.input_value() == "已完成"
        save()
        assert current()["completed"]
        open_task()
        assert primary.inner_text() == "重新打开"
        primary.click()
        save()
        assert current()["stage"] == "开发中"
        open_task()
        loc("#actions [data-id=handoff]").click()
        note.fill("请复核地址表单")
        loc(".editFold").filter(has_text="指定接手人").locator("summary").click()
        loc("#fields [name=owner]").fill("mei@example.org")
        loc("#newEmail").click()
        save()
        assert current()["owner"] == "mei@example.org"
        assert not current()["pending_acceptance"]
        peer = {**env, "GIT_TEAM_BOARD_HOME": str(root / "peer")}
        subprocess.check_output(
            [
                *CMD,
                "configure",
                "--url",
                repo,
                "--name",
                "梅青",
                "--email",
                "mei@example.org",
            ],
            env=peer,
        )
    with board(browser, peer) as page:
        page.locator(f'.card[data-id="{tid}"]').click()
        page.locator(".taskMeta").wait_for()
        assert not page.locator("[data-op=accept]").count()
        assert "待接手" not in page.locator("#editor").inner_text()
        # A teammate edits the date while the recipient is typing a progress update.
        page.locator("#actions > .primary[data-id=progress]").click()
        draft = page.locator("#fields [name=note]")
        draft.fill("尚未提交的进度")
        page.locator("#fields [name=stage]").select_option("待验收")
        run("change", tid, "--due", "2027-01-20", "--note", "调整验收时间")
        page.locator("#discussionError").filter(has_text="任务状态已更新").wait_for(
            timeout=18000
        )
        assert draft.input_value() == "尚未提交的进度"
        page.locator("#actions > .primary").click()
        page.locator("#editor").wait_for(state="hidden")
        updated = current()
        assert updated["stage"] == "待验收" and updated["due"] == "2027-01-20"
        assert not updated["conflict"]
        assert run("context", tid)["history"][-1]["note"] == "尚未提交的进度"
        # A competing edit to the very same field must keep the local draft.
        page.locator(f'.card[data-id="{tid}"]').click()
        page.locator(".taskMeta [data-id=due]").click()
        date_field = page.locator("#fields input[name=due]")
        date_field.fill("2027-01-24")
        run("change", tid, "--due", "2027-01-21", "--note", "再次调整")
        page.locator("#actions > .primary").click()
        page.locator("#error").filter(has_text="任务状态已更新").wait_for()
        assert (
            current()["due"] == "2027-01-21"
            and date_field.input_value() == "2027-01-24"
        )
        page.locator("#discussionError").filter(has_text="任务状态已更新").wait_for(
            timeout=18000
        )
        page.once("dialog", lambda d: d.accept())
        page.locator("#actions [data-id=cancel]").click()
        page.locator(".taskMeta [data-id=due][title*='2027-01-21']").wait_for()
        assert "再次调整" in page.locator("#fields").inner_text()
        assert not page.locator("#discussionError").inner_text()
        print(
            "Claim, start, isolated field edits, pinned files, draft, mobile, review, return, reopen, direct transfer and stale edit protection passed"
        )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("BROWSER_BIN"))
        check(Path(tmp), browser)
        browser.close()
