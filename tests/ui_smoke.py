"""Optional Playwright smoke test. Use a temporary repository and a local browser."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright
from test_board import SCRIPT


def test_ui(tmp):
    repo = tmp / "product.git"
    subprocess.run(["git", "init", "-q", "--bare", repo], check=True)
    cmd = [sys.executable, "-B", str(SCRIPT)]
    env = {**os.environ, "GIT_TEAM_BOARD_HOME": str(tmp / "user")}

    def run(*args):
        return json.loads(subprocess.check_output(cmd + list(args), env=env))

    run("configure", "--url", str(repo), "--name", "林夏", "--email", "lin@example.org")
    project = run("project", "产品工作台")["id"]
    run("project", "移动端体验")
    run("project", "设计系统")
    for title, owner, stage, note in [
        ("任务历史导出", "mei", "待办", "按项目导出交接记录，保留作者和时间。"),
        ("归档策略评审", "", "待办", "确认跨季度项目的恢复流程。"),
        ("消息通知分组", "lin", "进行中", "按任务聚合同一主题下的连续通知。"),
        ("成员筛选器", "jun", "进行中", "已完成按邮箱筛选，正在补充空状态。"),
        ("深色模式适配", "lin", "待验收", "浅色和深色已适配，待检查移动端。"),
        ("仓库连接设置", "an", "已完成", "配置已独立，切换仓库验证通过。"),
        ("优化首屏加载", "mei", "已完成", "仅加载卡片摘要，详情按需读取。"),
    ]:
        tid = run(
            "create",
            project,
            title,
            "--owner",
            owner + "@example.org" if owner else "",
            "--goal",
            "验收",
            "--note",
            note,
        )["id"]
        if stage in ("待验收", "已完成"):
            review = run(
                "submit",
                tid,
                "--summary",
                note,
                "--outcome",
                "delivered",
                "--verification",
                "复测通过",
            )
            if stage == "已完成":
                run("approve", tid, "--expected", review["id"], "--confirm")
        elif stage != "待办":
            run("change", tid, "--stage", stage, "--note", note)
    run("message", "--notify", "lin@example.org", "--note", "请查看本周交接记录")
    peer_env = {**env, "GIT_TEAM_BOARD_HOME": str(tmp / "peer")}

    def peer(*args):
        return json.loads(subprocess.check_output(cmd + list(args), env=peer_env))

    peer(
        "configure",
        "--url",
        repo.as_uri(),
        "--name",
        "同事",
        "--email",
        "peer@example.org",
    )
    assert len(peer("show")["tasks"]) == 7
    proc = subprocess.Popen(cmd + ["serve"], env=env, stdout=subprocess.PIPE, text=True)
    try:
        url = proc.stdout.readline().strip()
        with sync_playwright() as p:
            opts = {}
            if os.environ.get("BROWSER_BIN"):
                opts["executable_path"] = os.environ["BROWSER_BIN"]
            browser = p.chromium.launch(**opts)
            page = browser.new_page(
                locale="zh-CN", viewport={"width": 1420, "height": 855}
            )
            page.set_default_timeout(4000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("dialog", lambda dialog: dialog.accept())
            page.goto(url)
            page.locator(".card").first.wait_for()
            assert page.locator(".card").count() == 7
            for theme in ("light", "dark"):
                page.emulate_media(color_scheme=theme)
                if os.environ.get("SCREENSHOTS"):
                    page.screenshot(
                        path=str(Path(os.environ["SCREENSHOTS"]) / (theme + ".png"))
                    )

            def click(text):
                (
                    page.locator("#editor")
                    if page.locator("#editor").is_visible()
                    else page
                ).get_by_text(text, exact=True).first.click()
                page.locator("body:not([aria-busy])").wait_for()

            click("只看我的")
            assert page.locator(".card").count() == 2
            click("消息通知分组")
            page.locator(".goalInfo [data-id=submit]").click()
            page.locator("textarea[name=note]").fill("已完成开发")
            page.locator("[data-evidence=verification]").fill("复测通过")
            page.locator("#actions .primary").click()
            page.locator("#editor").wait_for(state="hidden")
            click("消息通知分组")
            click("完成验收")
            page.locator("[name=confirm]").check()
            click("确认完成")
            click("消息通知分组")
            click("更多 ···")
            click("归档任务")
            page.locator("textarea[name=note]").fill("本期归档")
            page.locator("#actions .primary").click()
            page.locator("#editor").wait_for(state="hidden")
            click("归档任务")
            click("消息通知分组")
            click("恢复任务")
            page.locator("textarea[name=note]").fill("补充测试")
            page.locator("#actions .primary").click()
            page.locator("#editor").wait_for(state="hidden")
            click("收件箱")
            click("标为已读")
            click("归档消息")
            click("已归档消息")
            click("恢复消息")
            click("产品工作台")
            click("＋ 新建任务")
            page.locator("input[name=title]").fill("新任务 <img>")
            click("创建任务")
            assert len(peer("show")["tasks"]) == 8
            click("仓库设置")
            url_field = page.locator('input[name="url"]')
            url_field.fill("https://cnb:FAKE@host/team/project")
            assert url_field.get_attribute("type") == "password"
            click("×")
            click("＋ 新建任务")
            page.locator("input[name=title]").fill("草稿不能丢")
            peer("create", project, "远端新增任务")
            page.get_by_text("收到更新", exact=False).first.wait_for(timeout=12500)
            assert page.locator("input[name=title]").input_value() == "草稿不能丢"
            click("×")
            page.get_by_text("远端新增任务", exact=True).wait_for(timeout=9000)
            offline = repo.rename(tmp / "offline.git")
            click("＋ 新建任务")
            page.locator("input[name=title]").fill("断网保存")
            click("创建任务")
            assert run("show", "--cached")["pending"]
            offline.rename(repo)
            page.locator("#status").filter(has_text="已同步").wait_for(timeout=26000)
            assert len(peer("show")["tasks"]) == 10
            assert not run("show")["pending"]
            click("资料库")
            click("新建文件夹")
            page.locator("dialog input[name=name]").fill("验收文档")
            click("保存")
            click("打开")
            click("上传文件")
            doc = (
                "# 新成员验收指南\n\n请在测试项目里验证以下操作。\n\n"
                "## 权限检查\n\n- 选择成员角色并认领一项任务\n- 切换为只读后检查下载功能\n\n"
                "## 交接记录\n\n确认交接时包含任务编号、验收结论与下一步。\n\n"
                "```\nteam-board show --mine\n```"
            ).encode()
            page.locator("input[type=file]").set_input_files(
                {"name": "guide.md", "mimeType": "text/markdown", "buffer": doc}
            )
            click("保存")
            page.locator("#editor").wait_for(state="hidden")
            with page.expect_download() as dl:
                click("下载")
            assert dl.value.path().read_bytes() == doc
            click("预览")
            page.locator("#preview article h2").wait_for()
            page.keyboard.press("Escape")
            page.locator("#preview").wait_for(state="hidden")
            click("看板")
            click("成员筛选器")
            click("更多 ···")
            click("＋ 添加子任务")
            page.locator("input[name=title]").fill("验证新成员")
            page.locator("select[name=priority]").select_option("P0")
            page.locator("input[name=due]").fill("2025-12-20")
            page.locator("input[name=owner]").fill("peer@example.org")
            for field, term in [
                ("depends_on", "任务历史导出"),
                ("resources", "guide.md"),
            ]:
                box = page.locator("[data-picker=" + field + "]")
                box.locator("summary").click()
                box.locator("button").filter(has_text=term).first.click()
            click("创建任务")
            card = page.locator(".card").filter(has_text="验证新成员")
            assert all(
                text in card.inner_text() for text in ("受阻", "已逾期", "P0", "资料 1")
            )
            card.click()
            click("追加交接")
            page.locator("#editor textarea[name=note]").fill("未保存的验收说明")
            page.locator("#discussionTabs [data-key=files]").click()
            page.locator("#editor .linkItem").filter(has_text="guide.md").click()
            page.locator("#preview article h2").wait_for()
            if os.environ.get("SCREENSHOTS"):
                page.screenshot(
                    path=str(Path(os.environ["SCREENSHOTS"]) / "preview.png")
                )
            with page.expect_download() as dl:
                page.locator("#saveFile").click()
            assert dl.value.path().read_bytes() == doc
            page.locator("#closePreview").click()
            assert (
                page.locator("#editor textarea[name=note]").input_value()
                == "未保存的验收说明"
            )
            click("×")
            click("成员与权限")
            click("设置成员")
            page.locator("[name=subject]").fill("reviewer@example.org")
            page.locator("[name=role]").select_option("viewer")
            click("保存角色")
            page.get_by_text("reviewer@example.org", exact=True).wait_for()
            click("报表")
            page.locator("table").first.wait_for()
            with page.expect_download() as dl:
                click("导出 CSV")
            assert "peer@example.org" in dl.value.path().read_text()
            if os.environ.get("SCREENSHOTS"):
                page.locator("#toast:empty").wait_for(state="attached")
                page.screenshot(
                    path=str(Path(os.environ["SCREENSHOTS"]) / "report.png"),
                    full_page=True,
                )
            page.locator("#language").select_option("en")
            page.get_by_text("Project report", exact=False).first.wait_for()
            page.locator("body:not([aria-busy])").wait_for()
            click("Board")
            assert (
                "Overdue"
                in page.locator(".card").filter(has_text="验证新成员").inner_text()
            )
            assert "林夏" in page.locator("footer").inner_text()
            if os.environ.get("SCREENSHOTS"):
                page.screenshot(
                    path=str(Path(os.environ["SCREENSHOTS"]) / "english.png"),
                    full_page=True,
                )

            assert not errors, errors
            print("UI passed", len(run("show")["tasks"]))
            browser.close()
    finally:
        proc.terminate()
        proc.wait()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        test_ui(Path(tmp))
