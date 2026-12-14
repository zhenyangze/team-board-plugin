"""Browser preview checks. Requires Playwright, Chromium and ffmpeg."""

import os
import subprocess
import sys
import tempfile
import json
from pathlib import Path

from playwright.sync_api import sync_playwright
from test_board import SCRIPT


def check(tmp):
    repo = tmp / "demo.git"
    subprocess.run(["git", "init", "-q", "--bare", repo], check=True)
    env = {**os.environ, "GIT_TEAM_BOARD_HOME": str(tmp / "test")}
    cmd = [sys.executable, "-B", str(SCRIPT)]

    def run(*args):
        return json.loads(subprocess.check_output([*cmd, *args], env=env))

    run("configure", "--url", str(repo), "--name", "林夏", "--email", "lin@example.org")
    project = run("project", "产品工作台")["id"]
    folder = run("mkdir", project, "交付资料")["id"]
    for name, source in [
        ("voice.wav", "sine=frequency=300:duration=2"),
        ("demo.webm", "color=c=teal:s=320x180:d=2"),
        ("logo.png", "color=c=blue:s=60x60:d=1"),
    ]:
        flags = ["-frames:v", "1"] if name.endswith("png") else []
        subprocess.run(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-f",
                "lavfi",
                "-i",
                source,
                *flags,
                tmp / name,
            ],
            check=True,
        )
    page_html = """<!DOCTYPE html><html><head><meta http-equiv="refresh" content="0;url=https://outside.invalid/">
    <style>body{color:#14332b}h1{color:#146755}main{padding:18px 28px;border-radius:16px;background:#e7f6ed}h2{margin-top:30px}li{margin:10px 0}</style>
    </head><body><main><small>PROJECT / 01</small><h1>发布验收清单</h1><p>产品、研发与测试共同确认以下事项。</p></main>
    <h2>发布准备</h2><ul><li>确认本次版本与任务范围</li><li>完成核心流程的回归测试</li><li>核对发布说明和回滚方案</li></ul>
    <h2>交接记录</h2><p>填写验收结论，附上测试结果和演示视频。</p><script>document.body.textContent='executed'</script><img src="https://outside.invalid/tracker"></body></html>"""
    (tmp / "验收说明.html").write_text(page_html)
    (tmp / "data.csv").write_text("名称,数量\n资料,3")
    (tmp / "raw.bin").write_bytes(b"ABC")
    for file in [
        "voice.wav",
        "demo.webm",
        "logo.png",
        "验收说明.html",
        "data.csv",
        "raw.bin",
    ]:
        rid = run("upload", project, tmp / file, "--folder", folder)["id"]
        if file == "data.csv":
            assert run("preview", rid)["rows"][1] == ["资料", "3"]
    run("create", project, "版本验收", "--resource", folder)
    proc = subprocess.Popen(cmd + ["serve"], env=env, stdout=subprocess.PIPE, text=True)
    try:
        url = proc.stdout.readline().strip()
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv("BROWSER_BIN"))
            page = browser.new_page(
                locale="zh-CN", viewport={"width": 1420, "height": 855}
            )
            page.set_default_timeout(5000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on(
                "request",
                lambda req: (
                    errors.append(req.url) if "outside.invalid" in req.url else None
                ),
            )
            page.goto(url)
            page.get_by_text("版本验收", exact=True).first.click()
            page.locator("#editor .linkItem").filter(has_text="交付资料").click()
            for name, tag in [
                ("验收说明.html", "iframe"),
                ("demo.webm", "video"),
                ("voice.wav", "audio"),
                ("logo.png", "img"),
                ("data.csv", "table"),
                ("raw.bin", ".empty"),
            ]:
                page.locator(".previewEntry").filter(has_text=name).click()
                target = page.locator("#fileBody " + tag)
                target.wait_for()
                if tag == "iframe":
                    heading = page.frame_locator("#fileBody iframe").locator("h1")
                    assert heading.inner_text() == "发布验收清单"
                    assert (
                        heading.evaluate("e => getComputedStyle(e).color")
                        == "rgb(20, 103, 85)"
                    )
                    if os.environ.get("SCREENSHOTS"):
                        page.screenshot(
                            path=str(
                                Path(os.environ["SCREENSHOTS"]) / "html-preview.png"
                            )
                        )
                    page.get_by_text("源码", exact=True).click()
                    assert page.locator("#fileBody pre").text_content() == page_html
                    page.get_by_text("页面", exact=True).click()
                    heading.wait_for()
                elif tag in ("video", "audio"):
                    assert target.evaluate("e=>e.controls")
                    assert target.evaluate("""async e => {
                        e.muted = true;
                        await e.play();
                        await new Promise(resolve => e.addEventListener("timeupdate", resolve, {once:true}));
                        e.pause();
                        return e.currentTime > 0;
                    }""")
                elif tag == "img":
                    assert (
                        target.evaluate(
                            "async e=>{await e.decode();return e.naturalWidth}"
                        )
                        == 60
                    )
                elif tag == "table":
                    assert "资料" in target.inner_text()
                with page.expect_download() as download:
                    page.locator("#saveFile").click()
                assert download.value.path().read_bytes() == (tmp / name).read_bytes()
                page.locator("#previewBack").click()
            assert not errors, errors
            browser.close()
            print(
                "HTML, video, audio, image, table, fallback and original downloads passed"
            )
    finally:
        proc.terminate()
        proc.wait()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp))
