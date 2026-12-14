"""Exercise a 10,000-file library in a disposable Git repository."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from playwright.sync_api import sync_playwright
from test_board import SCRIPT


def seed(tmp):
    os.environ["GIT_TEAM_BOARD_HOME"] = str(tmp / "user")
    sys.path.insert(0, str(SCRIPT.parent))
    import board
    import library
    import settings
    import storage

    remote = tmp / "atlas.git"
    subprocess.run(["git", "init", "--bare", "-q", remote], check=True)
    settings.save(
        dict(
            url=str(remote),
            name="陈安",
            email="alex@example.org",
            branch="codex/team-board",
        )
    )
    board.connect()
    stream = bytearray(
        b"commit refs/team-board/local\ncommitter Demo <alex@example.org> 1797219685 +0000\ndata 4\nseed\n"
    )

    def add(path, value):
        raw = json.dumps(value, ensure_ascii=False).encode()
        stream.extend(
            f"M 100644 inline {path}\ndata {len(raw)}\n".encode() + raw + b"\n"
        )

    add("board-format.json", {"format": "git-team-board", "version": 1})
    meta = dict(
        version=1, author="陈安", by=board.identity(), at="2026-12-14T01:01:01+00:00"
    )
    p = dict(
        **meta,
        id="f" * 16,
        kind="project",
        seq=1,
        name="星图 2.4 发布",
        stages=list(board.STAGES),
    )
    add(storage.projection(p)[0], p)
    add(storage.event_path(p), p)
    folders = ["产品设计", "开发规范", "数据分析", "验收与交付"]
    names = [
        "01 发布说明.md",
        "02 路线设计.pdf",
        "03 交互演示.mp4",
        "04 测试结果.csv",
        "05 页面预览.html",
        "06 地图图例.png",
        "07 访谈录音.wav",
    ]
    raw = b"# Release notes\n"
    blob = board.git("hash-object", "-w", "--stdin", data=raw).decode().strip()
    for i in range(10004):
        root = i < 4
        name = (
            folders[i] if root else names[i - 4] if i < 11 else f"归档记录 {i - 10}.md"
        )
        event = dict(
            **meta,
            kind="mkdir" if root else "upload",
            id=f"{i + 1:016x}",
            name=name,
            project=p["id"],
            seq=i + 2,
            folder="" if i < 9000 else f"{i % 4 + 1:016x}",
        )
        if not root:
            event.update(blob=blob, size=len(raw))
            stream.extend(f"M 100644 {blob} {library.blob_path(event)}\n".encode())
        add(storage.projection(event)[0], event)
        add(storage.event_path(event), event)
    board.git("fast-import", "--quiet", data=bytes(stream))
    assert board.synchronize()["synced"]
    assert "blob" not in board.snapshot(compact=True)["library"][-1]
    return raw


def check(tmp):
    raw = seed(tmp)
    proc = subprocess.Popen(
        [sys.executable, "-B", SCRIPT, "serve"], stdout=subprocess.PIPE, text=True
    )
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv("BROWSER_BIN"))
            page = browser.new_page(
                locale="zh-CN",
                viewport={"width": 1440, "height": 900},
                color_scheme="light",
            )
            errors = []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.set_default_timeout(8000)
            page.goto(proc.stdout.readline().strip())
            page.locator('[data-id="library"]').click()
            page.locator("#status").filter(has_text="已同步").wait_for()

            def snap(name):
                if os.getenv("SCREENSHOTS"):
                    page.mouse.move(0, 0)
                    page.screenshot(
                        path=str(
                            Path(os.environ["SCREENSHOTS"])
                            / ("library-" + name + ".png")
                        )
                    )

            rows = page.locator("#resourceRows [data-rid]")
            assert rows.count() == 50
            assert rows.first.locator(".fileIcon.folder").count() == 1
            assert rows.nth(4).locator(".fileIcon.doc").count() == 1
            snap("large")
            page.locator('[data-step="1"]').click()
            assert rows.count() == 50
            jump = page.locator(".libFoot input")
            jump.fill("180")
            jump.press("Enter")
            assert jump.input_value() == "180" and rows.count() == 50
            page.locator("[data-filter=type]").select_option("folder")
            assert rows.count() == 4
            rows.first.locator(".libOpen").click()
            assert rows.count() == 50
            page.locator("[data-op=libBack]").click()
            assert rows.count() == 4
            page.locator("[data-filter=type]").select_option("files")
            page.locator("[data-filter=scope]").select_option("all")
            assert "10000" in page.locator(".libFoot").inner_text()
            query = page.locator(".libSearch input")
            query.fill("归档记录 9993.md")
            assert rows.count() == 1
            rows.first.locator(".libPath").click()
            assert rows.count() == 50
            page.locator("[data-op=libBack]").click()
            assert rows.count() == 1 and query.input_value() == "归档记录 9993.md"
            rows.first.locator(".libOpen").click()
            page.locator("#preview article").wait_for()
            with page.expect_download() as download:
                page.locator("#saveFile").click()
            assert download.value.path().read_bytes() == raw
            page.keyboard.press("Escape")
            query.fill("")
            page.locator("[data-filter=scope]").select_option("here")
            page.locator("[data-filter=type]").select_option("")
            page.locator("[data-filter=sort]").select_option("recent")
            page.locator("#language").select_option("en")
            page.locator('html[lang="en"]').wait_for()
            page.emulate_media(color_scheme="dark")
            snap("dark")
            for w in (390, 320, 860, 1024):
                page.set_viewport_size({"width": w, "height": 844})
                if w == 390:
                    snap("mobile")
                assert page.evaluate(
                    "document.body.scrollWidth<=innerWidth && document.querySelector('.libRows').scrollWidth<=document.querySelector('.libRows').clientWidth"
                ), w
            assert not errors, errors
            print(
                "10,000 files, paging, folders, search, preview, download and narrow layout passed"
            )
            browser.close()
    finally:
        proc.terminate()
        proc.wait()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp))
