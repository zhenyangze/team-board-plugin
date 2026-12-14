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
            "--note",
            note,
        )["id"]
        if stage != "待办":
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
            page = browser.new_page(viewport={"width": 1420, "height": 855})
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
                    page.locator("dialog")
                    if page.locator("dialog").is_visible()
                    else page
                ).get_by_text(text, exact=True).first.click()
                page.locator("body:not([aria-busy])").wait_for()

            click("只看我的")
            assert page.locator(".card").count() == 2
            click("消息通知分组")
            page.locator("textarea").fill("已完成验收")
            page.locator("select[name=stage]").select_option(label="已完成")
            click("更新任务")
            click("消息通知分组")
            page.locator("textarea").fill("本期归档")
            click("归档任务")
            click("归档任务")
            click("消息通知分组")
            page.locator("textarea").fill("补充测试")
            click("恢复任务")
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
            page.locator("#status").filter(has_text="已同步").wait_for(
                timeout=26000
            )
            assert len(peer("show")["tasks"]) == 10
            assert not run("show")["pending"]
            assert not errors, errors
            print("UI passed", len(run("show")["tasks"]))
            browser.close()
    finally:
        proc.terminate()
        proc.wait()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        test_ui(Path(tmp))
