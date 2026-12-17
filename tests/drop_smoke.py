"""Verify task creation from desktop drops with two disposable Git profiles."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import zipfile

from playwright.sync_api import sync_playwright
from prototype_smoke import CMD, board


def check(root, browser, desktop):
    repo = root / "team.git"
    subprocess.run(["git", "init", "--bare", "-q", repo], check=True)

    def env(name):
        return {**os.environ, "GIT_TEAM_BOARD_HOME": str(root / name)}

    def cli(name, *args):
        return json.loads(subprocess.check_output([*CMD, *args], env=env(name)))

    for user in ["design", "dev"]:
        cli(
            user,
            "configure",
            "--url",
            repo,
            "--name",
            user,
            "--email",
            user + "@example.org",
        )
    cli("design", "project", "移动端体验")
    folder = root / "prototype"
    (folder / "assets").mkdir(parents=True)
    files = {
        "index.html": b'<link rel="stylesheet" href="assets/theme.css"><p>Not loaded</p><script src="assets/main.js"></script>',
        "assets/theme.css": b"p{color:teal}",
        "assets/main.js": b'document.querySelector("p").textContent="Loaded"',
    }
    for name, content in files.items():
        (folder / name).write_bytes(content)
    notes = root / "验收说明 & 细节.txt"
    notes.write_text("设计说明\n1. 完成注册")
    sample = root / "示例.csv"
    sample.write_bytes(b"case,expected\nlogin,ok\n")
    unwanted = root / "obsolete.txt"
    unwanted.write_text("remove me")
    large = root / "large.bin"
    with large.open("wb") as f:
        f.truncate(20 * 1024 * 1024)

    with board(browser, env("design")) as page:
        loc = page.locator
        create = loc("[data-op=create]")
        title = loc("#editor input[name=title]")
        drop = loc(".dropTarget")
        names = loc("#deliveryNames > div")
        save = loc("#actions .primary")
        session = page.context.new_cdp_session(page) if desktop else None

        def shot(name):
            if output := os.getenv("SCREENSHOTS"):
                page.screenshot(path=Path(output) / f"{name}.png")

        def desktop_drop(paths, target, show=False):
            # Browser-level drop with real paths exercises directory enumeration.
            target.scroll_into_view_if_needed()
            box = target.bounding_box()
            for phase in ["dragEnter", "dragOver", "drop"]:
                session.send(
                    "Input.dispatchDragEvent",
                    dict(
                        type=phase,
                        x=box["x"] + box["width"] / 2,
                        y=box["y"] + box["height"] / 2,
                        data={
                            "items": [],
                            "files": [str(p) for p in paths],
                            "dragOperationsMask": 1,
                        },
                    ),
                )
                if phase == "dragOver":
                    loc(".dropOverlay").wait_for()
                    if show:
                        shot("drag")
            loc(".dropOverlay").wait_for(state="hidden")
            loc("#actions .primary:enabled").wait_for()
            assert save.is_enabled()

        def cancel():
            page.once("dialog", lambda d: d.accept())
            loc("#editor [data-op=close]").click()
            loc("#editor").wait_for(state="hidden")

        # A picker selection and an external drop should append in either order.
        create.click()
        title.fill("混合添加文件")
        loc("#deliveryFiles").set_input_files(sample)
        drop.drop({"files": [notes, unwanted]})
        assert names.count() == 3
        names.filter(has_text=unwanted.name).locator("button").click()
        drop.drop({"files": notes})
        assert names.count() == 2
        save.click()
        loc("#editor").wait_for(state="hidden")
        mixed = loc(".card").filter(has_text="混合添加文件")
        mid = mixed.get_attribute("data-id")
        assert len(cli("dev", "context", mid, "--verify-files")["resources"]) == 2
        print("Picker, simulated drop, removal and shared Git retrieval passed")
        if not desktop:
            return
        before = {mid}
        create.click()
        # The backdrop is retargeted to the modal by the browser.
        assert loc("#editor").evaluate("""dialog=>{
          const dt=new DataTransfer();
          dt.items.add(new File(["sample"],"outside.txt"));
          const drop=new DragEvent("drop",{dataTransfer:dt,bubbles:true,cancelable:true,clientX:1,clientY:1});
          return !dialog.dispatchEvent(drop);
        }""")
        assert names.count() == 0
        desktop_drop([large], drop)
        assert names.count() == 1 and "20.0 MiB" in loc("#deliveryCount").inner_text()
        names.locator("button").click()
        # Stage a directory that only completes after the user cancels.
        loc("#deliveryPanel").evaluate("""panel=>{
          const reader={readEntries(ok){window.finishDrop=()=>ok([])}};
          const item={kind:"file",webkitGetAsEntry:()=>({isDirectory:true,createReader:()=>reader})};
          const event=new Event("drop",{bubbles:true,cancelable:true});
          Object.defineProperty(event,"dataTransfer",{value:{types:["Files"],items:[item]}});
          panel.dispatchEvent(event);
        }""")
        assert save.is_disabled()
        cancel()
        create.click()
        page.evaluate("window.finishDrop()")
        assert save.is_enabled() and names.count() == 0
        print("Backdrop, exact limit, mid-read cancellation and reopen passed")
        desktop_drop([notes, unwanted], title, True)
        assert names.count() == 2
        assert not title.input_value()
        cancel()
        assert {t["id"] for t in cli("dev", "show")["tasks"]} == before
        create.click()
        assert names.count() == 0
        title.fill("注册页交互原型")
        loc("textarea[name=note]").fill("请核对表单校验和错误提示。")
        drop.drop({"files": [notes, unwanted]})
        assert names.count() == 2
        desktop_drop([folder], drop)
        assert names.count() == 5, loc("#deliveryPanel").inner_text()
        assert "assets/theme.css" in loc("#deliveryNames").inner_text()
        drop.drop(
            {
                "files": [
                    {"name": name, "buffer": b"conflict", "mimeType": "text/plain"}
                    for name in ("INDEX.HTML", "assets")
                ]
            }
        )
        assert names.count() == 5 and "跳过" in loc("#dropStatus").inner_text()
        with page.expect_file_chooser() as picker:
            loc("#chooseFiles").click()
        picker.value.set_files([notes, sample])
        assert names.count() == 6
        assert "跳过" in loc("#dropStatus").inner_text()
        names.filter(has_text=unwanted.name).locator("button").click()
        assert names.count() == 5
        shot("attachments")
        desktop_drop([unwanted, large], drop)
        assert names.count() == 5 and "20 MiB" in loc("#dropStatus").inner_text()
        assert {t["id"] for t in cli("dev", "show")["tasks"]} == before
        drop.drop(
            {"files": {"name": ".env", "buffer": b"sample", "mimeType": "text/plain"}}
        )
        save.click()
        loc("#error").filter(has_text="密钥").wait_for()
        assert {t["id"] for t in cli("dev", "show")["tasks"]} == before
        names.filter(has_text=".env").locator("button").click()
        assert names.count() == 5
        save.click()
        loc("#editor").wait_for(state="hidden")
        card = loc(".card").filter(has_text="注册页交互原型")
        tid = card.get_attribute("data-id")
        ctx = cli("dev", "context", tid, "--verify-files")
        files.update({p.name: p.read_bytes() for p in (notes, sample)})
        assert set(f["path"] for f in ctx["batches"][0]["files"]) == set(files)
        dest = root / "download.zip"
        cli("dev", "bundle", tid, "--batch", ctx["batches"][0]["id"], "--output", dest)
        with zipfile.ZipFile(dest) as z:
            assert {p: z.read(p) for p in z.namelist()} == files
        print(
            "Multi-drop, picker, duplicate handling, removal, size, sensitive files, Git sync and ZIP passed"
        )
        card.click()
        loc("#discussionTabs [data-key=files]").click()
        loc("#activity .batchBlock summary").click()
        loc("#activity .linkItem").filter(has_text="index.html").click()
        para = page.frame_locator("#fileBody iframe").locator("p")
        page.frame_locator("#fileBody iframe").get_by_text(
            "Loaded", exact=True
        ).wait_for()
        assert para.evaluate("e=>getComputedStyle(e).color") == "rgb(0, 128, 128)"
        loc("#closePreview").click()
        loc(".taskMore summary").click()
        loc("[data-op=subtask]").click()
        title.fill("核对输入框样式")
        desktop_drop([notes], drop)
        shot("subtask")
        save.click()
        loc("#editor").wait_for(state="hidden")
        child = next(t for t in cli("dev", "show")["tasks"] if t["parent"] == tid)
        assert len(cli("dev", "context", child["id"])["resources"]) == 1
        print("Nested prototype CSS/JS preview and child task attachment passed")
        create.click()
        title.fill("核对多语言排版")
        many = root / "many"
        many.mkdir()
        for i in range(121):
            (many / f"sample-{i:03}.txt").write_text("test")
        desktop_drop([many], drop)
        assert names.count() == 121, names.count()
        for width in (320, 390, 840, 1440):
            page.set_viewport_size({"width": width, "height": 720})
            page.emulate_media(color_scheme="dark" if width < 500 else "light")
            drop.scroll_into_view_if_needed()
            assert loc("#fields").evaluate("e=>e.scrollWidth<=e.clientWidth")
            assert loc("#deliveryNames").evaluate(
                "e=>e.clientHeight<=130&&e.scrollHeight>e.clientHeight"
            )
            assert save.evaluate("e=>e.getBoundingClientRect().bottom<=innerHeight")
            if width == 390:
                shot("narrow")
        cancel()
        assert len(cli("dev", "show")["tasks"]) == 3
        print("121 files, responsive layout, cancellation and clean drafts passed")

        loc("#language").select_option("en")
        loc('html[lang="en"]').wait_for()
        page.set_viewport_size({"width": 320, "height": 650})
        create.click()
        loc("#chooseFiles").filter(has_text="Drop files").wait_for()
        title.fill("Exact upload limit")
        desktop_drop([large], drop)
        assert loc("#fields").evaluate("e=>e.scrollWidth<=e.clientWidth")
        shot("english")
        save.click()
        loc("#editor").wait_for(state="hidden", timeout=45000)
        tid = (
            loc(".card").filter(has_text="Exact upload limit").get_attribute("data-id")
        )
        ctx = cli("dev", "context", tid, "--verify-files")
        assert ctx["resources"][0]["size"] == large.stat().st_size
        print("English 320px layout and 20 MiB Git upload and retrieval passed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder, sync_playwright() as pw:
        desktop = os.getenv("DROP_ENGINE", "chromium") == "chromium"
        browser = (
            pw.chromium.launch(executable_path=os.getenv("BROWSER_BIN"))
            if desktop
            else pw.webkit.launch()
        )
        check(Path(folder), browser, desktop)
        browser.close()
