"""Exercise task text updates, log history and conflict resolution with real Git."""

import json
import os
from pathlib import Path
import subprocess
import tempfile

from playwright.sync_api import sync_playwright
from prototype_smoke import CMD, board


def check(root, browser):
    remote = root / "team.git"
    subprocess.run(["git", "init", "--bare", "-q", remote], check=True)

    def profile(who):
        return {**os.environ, "GIT_TEAM_BOARD_HOME": str(root / who)}

    def run(who, *args):
        return json.loads(subprocess.check_output([*CMD, *args], env=profile(who)))

    def snap(page, name):
        if folder := os.getenv("SCREENSHOTS"):
            page.screenshot(
                path=Path(folder) / (name + ".png"), animations="disabled", caret="hide"
            )

    for who in ("lin", "li", "wu"):
        run(
            who,
            "configure",
            "--url",
            remote,
            "--name",
            who,
            "--email",
            who + "@example.org",
        )
    pid = run("lin", "project", "商城体验")["id"]
    original = "  支持收货地址修改。\r\n"
    tid = run(
        "lin",
        "create",
        pid,
        "订单结算页",
        "--note",
        original,
        "--owner",
        "li@example.org",
    )["id"]
    run("lin", "note", tid, "--note", "已同步设计稿")
    new_title = "订单结算页 · 优惠券"
    desc = "  付款前展示优惠券 <task-test>。\n```js\n  const n = 2;\n```\n"
    with board(browser, profile("lin")) as page:
        loc = page.locator
        card = loc(f'.card[data-id="{tid}"]')
        editor = loc("#editor")
        title = loc("#fields [name=title]")
        description = loc("#fields [name=description]")
        save = loc("#actions .primary")

        def edit():
            card.click()
            loc(".editTask").click()

        edit()
        assert title.input_value() == "订单结算页"
        assert description.input_value() == original.replace("\r\n", "\n")
        save.click()
        loc("#error").filter(has_text="任务内容没有变化").wait_for()
        title.fill(new_title)
        description.fill("a" * 30001)
        save.click()
        assert description.get_attribute("aria-invalid") == "true"

        # Formatting is reversible, uses the current selection and never evaluates HTML.
        def format_text(action, text):
            description.fill(text)
            description.select_text()
            loc(f'[data-md="{action}"]').click()
            return description.input_value()

        assert format_text("bold", "优惠券") == "**优惠券**"
        loc('[data-md="bold"]').click()
        assert description.input_value() == "优惠券"
        assert format_text("italic", "说明") == "*说明*"
        assert format_text("strike", "旧版") == "~~旧版~~"
        assert format_text("list", "一\n二") == "- 一\n- 二"
        assert format_text("quote", "产品确认") == "> 产品确认"
        assert format_text("code", "x < y") == "```\nx < y\n```"
        heading = format_text("heading", "验收标准")
        items = format_text("check", "付款前展示优惠券\n金额不得为负数")
        table = format_text("table", "使用满减券")
        assert "| 验收项 |" in table
        description.fill(heading + "\n" + items + "\n" + table)
        loc(".mdToggle").click()
        preview = loc("#taskBodyPreview")
        assert preview.locator(".mdTitle").inner_text() == "验收标准"
        assert preview.locator(".mdMarker").count() == 2
        assert preview.locator("td").first.inner_text() == "使用满减券"
        snap(page, "format-preview")
        description.fill("**已修改** <task-test> *提示* ~~原价~~")
        preview.locator("del").wait_for()
        assert preview.locator("em").inner_text() == "提示"
        assert preview.locator("strong").inner_text() == "已修改"
        assert not loc("task-test").count()
        loc(".mdToggle").click()
        assert preview.is_hidden()
        description.fill(desc)
        loc("#fields [name=priority]").select_option("P1")
        snap(page, "edit")
        save.click()
        editor.wait_for(state="hidden")
        assert new_title in card.inner_text()
        ctx = run("li", "context", tid)
        assert ctx["description"] == desc and ctx["task"]["priority"] == "P1"
        assert ctx["history"][0]["note"] == original
        assert run("li", "inbox")[0]["id"] == ctx["history"][-1]["id"]
        card.click()
        loc(".taskDescription .snippet").wait_for()
        assert loc("#heading").inner_text() == new_title
        assert not loc("task-test").count()
        assert "已同步设计稿" in loc("#fields").inner_text()
        snap(page, "detail")
        loc(".taskDescription [data-id=log]").click()
        loc(".textChange summary").last.click()
        loc(".textChange[open] .richText").filter(
            has_text="支持收货地址修改"
        ).wait_for()
        snap(page, "history")
        page.set_viewport_size(dict(width=320, height=660))
        page.emulate_media(color_scheme="dark")
        loc("#mobileTab").click()
        loc(".editTask").click()
        assert description.input_value() == desc
        assert page.evaluate("""()=>['#fields','#editor','#actions'].every(
          s=>document.querySelector(s).scrollWidth<=document.querySelector(s).clientWidth+1)""")
        snap(page, "edit-mobile")
        title.fill("我的草稿")
        run("li", "change", tid, "--title", "订单确认页 · 优惠券选择")
        save.click()
        loc("#error").filter(has_text="任务状态已更新").wait_for()
        assert title.input_value() == "我的草稿"
        assert run("li", "context", tid)["task"]["title"] == "订单确认页 · 优惠券选择"
    with board(browser, profile("wu")) as page:
        page.locator(f'.card[data-id="{tid}"]').click()
        page.locator(".taskMeta").wait_for()
        assert not page.locator(".editTask").count()
    run("lin", "pull")
    offline = remote.rename(root / "offline.git")
    run(
        "lin",
        "change",
        tid,
        "--description",
        "默认选中优惠金额最高的券。",
        "--due",
        "2027-01-02",
        "--priority",
        "P0",
    )
    run(
        "li",
        "change",
        tid,
        "--description",
        "用户可以手动换券，切换后立即刷新应付金额。",
        "--due",
        "2027-01-03",
        "--stage",
        "进行中",
    )
    offline.rename(remote)
    run("li", "sync")
    run("lin", "sync")
    with board(browser, profile("lin")) as page:
        page.locator(f'.card[data-id="{tid}"]').click()
        page.locator("#actions [data-id=merge]").click()
        choose = page.locator("#textChoice")
        assert choose.input_value() == ""
        assert page.locator("[data-merge-field]").count() == 2
        assert page.locator("#fields [name=priority],#fields [name=stage]").count() == 0
        due = page.locator('[data-merge-field="due"]')
        due.select_option("0")
        assert page.locator('[name="due"]').input_value() == "2027-01-02"
        page.locator("#status").filter(has_text="项冲突待确认").wait_for()
        values = set()
        for i in range(2):
            choose.select_option(str(i))
            values.add(page.locator("[name=description]").input_value())
        assert values == {
            "默认选中优惠金额最高的券。",
            "用户可以手动换券，切换后立即刷新应付金额。",
        }
        assert page.locator('[name="due"]').input_value() == "2027-01-02"
        page.fill("[name=note]", "保留原定交付日期，补充手动换券的验收要求。")
        snap(page, "merge")
        page.set_viewport_size(dict(width=360, height=720))
        assert page.evaluate("""()=>['#fields','#editor','#actions'].every(
          s=>document.querySelector(s).scrollWidth<=document.querySelector(s).clientWidth+1)""")
        page.fill("[name=description]", "合并后的验收标准")
        page.fill("[name=note]", "确认采用两个版本的要求")
        page.once("dialog", lambda d: d.accept())
        page.locator("#actions .primary").click()
        page.locator("#editor").wait_for(state="hidden")
        merged = run("li", "context", tid)
        assert (
            not merged["task"]["conflict"]
            and merged["description"] == "合并后的验收标准"
            and merged["task"]["due"] == "2027-01-02"
            and merged["task"]["priority"] == "P0"
            and merged["task"]["stage"] == "进行中"
        )
    print("Task edits, history, role checks, stale drafts and offline merges passed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("BROWSER_BIN"))
        check(Path(tmp), browser)
        browser.close()
