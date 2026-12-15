"""Exercise version actions in the real task drawer against a disposable repository.
Uses the same test-only document and browser dependencies as office_smoke.py.
"""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import zipfile

from playwright.sync_api import sync_playwright
from docx import Document
from prototype_smoke import board, CMD
from office_smoke import fixtures


def check(browser, root):
    repo = root / "team.git"
    subprocess.run(["git", "init", "-q", "--bare", repo], check=True)
    env = {**os.environ, "GIT_TEAM_BOARD_HOME": str(root / "profile")}

    def run(*args):
        return json.loads(subprocess.check_output([*CMD, *args], env=env))

    run("configure", "--url", repo, "--name", "林夏", "--email", "pm@example.org")
    project = run("project", "产品体验")["id"]
    src = root / "demo"
    (src / "css").mkdir(parents=True)
    index = src / "index.html"
    index.write_text(
        '<link rel="stylesheet" href="css/theme.css"><main>确认订单</main><script src="flow.js"></script>'
    )
    js = src / "flow.js"
    js.write_text("document.querySelector('main').innerText+=' · 已加载';")
    css = src / "css/theme.css"
    css.write_text("main{color:teal}")
    task = run(
        "create",
        project,
        "订单结算页改版",
        "--note",
        "核对订单页面样式",
        "--file-root",
        src,
        "--file",
        index,
        "--file",
        css,
        "--file",
        js,
    )["id"]
    approved = run("baseline", task, task, "--expected", task)
    style = root / "颜色调整.css"
    style.write_text("main{color:navy}")
    docs = fixtures(root)
    office = run("create", project, "交付文档", "--file", docs[2])["id"]
    revision = root / "评审稿.docx"
    doc = Document()
    doc.add_heading("结算页验收 · 第二版", 1)
    doc.add_paragraph("更新验收金额")
    doc.save(revision)
    with board(browser, env) as page:

        def open_task(tid):
            page.locator(f'.card[data-id="{tid}"]').click()
            page.locator("#discussionTabs [data-key=files]").click()

        def snapshot(name):
            if os.getenv("SCREENSHOTS"):
                page.screenshot(path=Path(os.environ["SCREENSHOTS"]) / (name + ".png"))

        def menu(filename):
            latest.get_by_role(
                "button", name="附件操作 · " + filename, exact=True
            ).click()

        def upload(f):
            with page.expect_file_chooser() as picker:
                page.locator("#pickRevision").click()
            picker.value.set_files(f)

        def save():
            page.locator("#saveRevision").click()
            page.locator("#fileOptions").wait_for(state="hidden")
            page.locator("#activity .batchBlock").nth(1).wait_for(state="attached")

        def color(expected):
            page.locator("#fileBody iframe").wait_for()
            main = page.frame_locator("#fileBody iframe").locator("main")
            assert main.inner_text() == "确认订单 · 已加载"
            assert main.evaluate("e=>getComputedStyle(e).color") == expected
            page.locator("#closePreview").click()

        latest = page.locator("#activity .batchBlock").first
        open_task(task)
        menu("css/theme.css")
        upload(css)
        page.locator("#saveRevision").click()
        page.locator("#revisionError").filter(has_text="文件内容未变化").wait_for()
        upload(style)
        snapshot("update")
        save()
        assert "V2" in latest.inner_text()
        assert "V1" in page.locator(".versionPanel").inner_text()
        snapshot("versions")
        latest.locator(".linkItem").filter(has_text="index.html").click()
        color("rgb(0, 0, 128)")
        menu("index.html")
        page.locator(".revisionHistory summary").click()
        history = page.locator(".revisionHistory [data-batch]")
        history.last.wait_for()
        assert history.count() == 2
        history.last.locator("[data-op=preview]").click()
        color("rgb(0, 128, 128)")
        page.locator("#closeOptions").click()
        older = page.locator("#activity .batchBlock").nth(1)
        older.locator("summary").click()
        older.locator(".linkItem").filter(has_text="index.html").click()
        color("rgb(0, 128, 128)")
        older.locator(".fileMore").first.click()
        assert page.locator("#pickRevision").count() == 0
        page.locator("#closeOptions").click()
        with page.expect_download() as download:
            latest.locator("[data-op=bundle]").click()
        with zipfile.ZipFile(download.value.path()) as archive:
            assert archive.read("css/theme.css") == style.read_bytes()
            assert archive.read("flow.js") == js.read_bytes()
            assert archive.read("index.html") == index.read_bytes()
        ctx = run("context", task, "--verify-files")
        assert not ctx["pending"] and len(ctx["verified_files"]) == 4
        assert ctx["task"]["baseline"] == task
        assert ctx["history"][-1]["parents"] == [approved["id"]]
        page.locator("#editor [data-op=close]").click()
        open_task(office)
        menu(docs[2].name)
        upload(revision)
        save()
        menu(docs[2].name)
        page.locator(".revisionHistory summary").click()
        history.first.locator("[data-op=preview]").click()
        page.locator("#fileBody h2").filter(has_text="第二版").wait_for()
        page.locator("#closePreview").click()
        history.last.locator("[data-op=preview]").click()
        page.locator("#fileBody h2").filter(has_text="订单验收说明").wait_for()
        page.locator("#closePreview").click()
        page.set_viewport_size({"width": 390, "height": 844})
        page.emulate_media(color_scheme="dark")
        snapshot("history-dark")
        assert page.locator("#fileOptions").evaluate("e=>e.scrollWidth<=e.clientWidth")
        page.once("dialog", lambda d: d.accept())
        page.locator("#unlinkFile").click()
        latest.get_by_text("V3", exact=False).first.wait_for()
        assert "已移除全部附件" in latest.inner_text()
        assert not latest.locator("[data-op=bundle]").count()
        ctx = run("context", office, "--verify-files")
        assert not ctx["pending"] and len(ctx["verified_files"]) == 2
        assert not ctx["task"]["resources"]
        print(
            "Incremental CSS, pinned previews, original paths, ZIP, Word history and unlink passed"
        )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("BROWSER_BIN"))
        check(browser, Path(folder))
        browser.close()
