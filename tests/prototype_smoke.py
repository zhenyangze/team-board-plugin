"""Test six prototype revisions via CLI and Chromium against disposable Git remotes."""

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

from playwright.sync_api import sync_playwright
from test_board import SCRIPT

TITLE = "订单结算页改版"
NOTES = [
    "首次提交，支持直接付款",
    "增加收货地址",
    "增加优惠券入口",
    "移除优惠券，改用自动折扣",
    "付款前确认订单",
    "开发定稿，保留自动折扣，确认后再支付",
]
DEV = "dev@example.org"
CMD = [sys.executable, "-B", str(SCRIPT), "--lang", "zh-CN"]


def prototype(version, requirement):
    files = {}
    for name, title in [
        ("index", "订单结算"),
        ("confirm", "确认订单"),
        ("result", "支付结果"),
    ]:
        files[name + ".html"] = f"""<!doctype html>
<html lang="zh-CN"><meta charset="utf-8">
<link rel="stylesheet" href="theme.css"><style>
body{{font:16px system-ui;color:#183833;padding:24px}}
main{{padding:24px;background:#ecf6f3;border-radius:16px}}
button{{background:#177465;color:white;padding:12px 20px;border:0;border-radius:8px}}
</style><main><small>原型 V{version}</small><h1>{title}</h1><p>{requirement}</p>
<button>{"确认订单" if version >= 5 else "直接支付"}</button></main>
<script src="flow.js"></script></html>"""
    files["theme.css"] = f"/* V{version} */ main {{ border: {version}px solid teal }}"
    files["flow.js"] = f"""
document.title = '订单 V{version}';
document.querySelector("button").onclick=()=>location.href="./result.html?from=confirm";
"""
    return {name: text.encode() for name, text in files.items()}


@contextmanager
def board(browser, env):
    page = browser.new_page(locale="zh-CN", viewport={"width": 1440, "height": 900})
    proc = subprocess.Popen([*CMD, "serve"], env=env, stdout=subprocess.PIPE, text=True)
    try:
        page.set_default_timeout(8000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(proc.stdout.readline().strip())
        yield page
        assert not errors, errors
    finally:
        proc.terminate()
        proc.wait()
        page.close()


def upload(page, tid, note, paths):
    if tid:
        page.locator(f'.card[data-id="{tid}"]').click()
        page.locator("#actions [data-id=handoff]").click()
    else:
        page.locator("[data-op=create]").click()
        page.locator("input[name=title]").fill(TITLE)
        page.locator("input[name=owner]").fill(DEV)
        page.locator("#newEmail").click()
    page.locator("#editor textarea[name=note]").fill(note)
    page.locator("#deliveryFiles").set_input_files(paths)
    page.locator("#actions .primary").click()
    page.locator("#editor").wait_for(state="hidden")
    return page.locator(".card").filter(has_text=TITLE).get_attribute("data-id")


def inspect_ui(page, tid, batches, mode):
    def snapshot(name):
        if os.getenv("SCREENSHOTS"):
            page.screenshot(
                path=str(Path(os.environ["SCREENSHOTS"]) / f"{mode}-{name}.png")
            )

    page.locator(f'.card[data-id="{tid}"]').click()
    page.locator("#discussionTabs [data-key=handoffs]").click()
    rows = page.locator("#activity .record")
    assert rows.count() == len(NOTES) - 1
    for i, batch in enumerate(reversed(batches[1:])):
        row = rows.nth(i)
        assert NOTES[-1 - i] in row.inner_text()
        links = row.locator(".linkItem")
        assert not links.first.is_visible()
        assert {link.get_attribute("data-id") for link in links.all()} == batch.keys()
    print("File links in V6 handoff:", rows.first.locator(".linkItem").count())
    snapshot("history")
    assert not page.locator("#taskLinks .linkItem[data-op=preview]").count()
    with page.expect_download() as download:
        page.locator(".versionPanel [data-op=bundle]").click()
    with zipfile.ZipFile(download.value.path()) as z:
        assert {name: z.read(name) for name in z.namelist()} == prototype(6, NOTES[-1])
    page.locator("#discussionTabs [data-key=files]").click()
    assert page.locator("#activity .linkItem").count() == sum(map(len, batches))
    snapshot("files")
    with page.expect_download() as download:
        page.locator("#activity [data-op=bundle][data-id=all]").click()
    with zipfile.ZipFile(download.value.path()) as z:
        assert len(z.namelist()) == 30
        for number, note in enumerate(NOTES, 1):
            for name, content in prototype(number, note).items():
                assert z.read(f"V{number}/{name}") == content
    print("ZIP verified: 5 files in V6 and 30 across all versions")
    for version, batch in enumerate(batches, 1):
        page.locator("#activity .batchBlock").nth(len(batches) - version).locator(
            "summary"
        ).click()
        for rid, data in batch.items():
            if not data.startswith(b"<!doctype"):
                continue
            page.locator(f'#activity .linkItem[data-id="{rid}"]').click()
            frame = page.frame_locator("#fileBody iframe")
            page.locator("#fileBody iframe").wait_for(state="visible")
            assert frame.locator("small").inner_text() == f"原型 V{version}"
            assert frame.locator("p").inner_text() == NOTES[version - 1]
            assert (
                frame.locator("main").evaluate(
                    "e => getComputedStyle(e).borderTopWidth"
                )
                == f"{version}px"
            ), (
                version,
                frame.locator("main").evaluate("e=>getComputedStyle(e).borderTopWidth"),
                page.locator("#fileModes").inner_text(),
            )
            assert (
                frame.locator("body").evaluate("e => e.ownerDocument.title")
                == f"订单 V{version}"
            )
            assert frame.locator("body").evaluate("() => self.origin === 'null'")
            if (
                version == len(batches)
                and "订单结算" in frame.locator("h1").inner_text()
            ):
                snapshot("preview")
                page.locator("#fileModes select").select_option("phone")
                assert frame.locator("body").evaluate("() => innerWidth <= 390")
                page.locator("#fileModes select").select_option("desktop")
                assert frame.locator("body").evaluate("() => innerWidth > 900")
                frame.locator("button").click()
                frame.get_by_text("支付结果", exact=True).wait_for()
                assert frame.locator("small").inner_text() == f"原型 V{version}"
            page.get_by_text("源码", exact=True).click()
            assert page.locator("#fileBody pre").text_content().encode() == data
            with page.expect_download() as download:
                page.locator("#saveFile").click()
            assert download.value.path().read_bytes() == data
            page.locator("#closePreview").click()


def check(tmp, browser, mode):
    repo = tmp / "team.git"
    subprocess.run(["git", "init", "-q", "--bare", repo], check=True)

    def env(user):
        return {**os.environ, "GIT_TEAM_BOARD_HOME": str(tmp / user)}

    def run(user, *args):
        raw = subprocess.check_output([*CMD, *args], env=env(user))
        return raw.decode() if "--prompt" in args else json.loads(raw)

    def configure(user, email):
        run(user, "configure", "--url", repo, "--name", user, "--email", email)

    configure("产品", "pm@example.org")
    project = run("产品", "project", "订单体验", "--stages", "待办", "开发", "已完成")[
        "id"
    ]
    batches, originals = [], {}
    source = tmp / "原型"
    source.mkdir()
    tid = head = ""
    print(mode)
    with board(browser, env("产品")) as page:
        for version, note in enumerate(NOTES, 1):
            files = prototype(version, note)
            paths = []
            for name, data in files.items():
                path = source / name
                path.write_bytes(data)
                paths.append(path)
            summary = f"V{version} {note}"
            if mode == "web":
                tid = upload(page, tid, summary, paths)
            else:
                action = (
                    ["change", tid, "--expected", head]
                    if tid
                    else ["create", project, TITLE, "--owner", DEV]
                )
                args = [arg for path in paths for arg in ("--file", path)]
                saved = run("产品", *action, "--note", summary, *args)
                assert saved["synced"]
                tid = saved["task"]
            tip = subprocess.check_output(
                ["git", "--git-dir", repo, "rev-parse", "refs/heads/codex/team-board"],
                text=True,
            ).strip()
            view = run("产品", "context", tid, "--cached", "--verify-files")
            assert tip == view["revision"]
            event = view["history"][-1]
            ids = event.get("delivery", event)["attachments"]
            assert event["note"] == summary
            batch = dict(zip(ids, files.values(), strict=True))
            assert len(batch) == len(files) and originals.keys().isdisjoint(batch)
            originals.update(batch)
            batches.append(batch)
            assert set(view["verified_files"]) == originals.keys()
            assert set(view["task"]["resources"]) == originals.keys()
            assert len(view["task"]["heads"]) == 1
            head = view["task"]["heads"][0]["id"]
            print(
                f"V{version} {tip[:8]}: {len(batch)} added, {len(originals)} verified"
            )
            if version == 5:
                configure("旧窗口", DEV)
                stale = run("旧窗口", "context", tid)["task"]["heads"][0]["id"]

    for path in source.iterdir():
        path.unlink()
    rejected = subprocess.run(
        [*CMD, "progress", tid, "start", "--expected", stale, "--note", "基于 V5 开工"],
        env=env("旧窗口"),
        capture_output=True,
        text=True,
    )
    assert rejected.returncode and "任务状态已更新" in rejected.stderr, rejected.stderr
    configure("研发", DEV)
    ctx = run("研发", "context", tid, "--with-files", "--output", tmp / "export")
    assert ctx["revision"] == tip and not ctx["pending"]
    assert not ctx["task"]["conflict"] and not ctx["missing_resources"]
    assert len(ctx["history"]) == len(NOTES)
    for event, batch, note in zip(ctx["history"], batches, NOTES, strict=True):
        assert (
            event.get("delivery", event)["attachments"] == list(batch)
            and note in event["note"]
        )
    resources = {r["id"]: r for r in ctx["resources"]}
    assert resources.keys() == originals.keys()
    for rid, original in originals.items():
        item = resources[rid]
        assert item["sha256"] == hashlib.sha256(original).hexdigest()
        assert Path(item["path"]).read_bytes() == original
    # Select by the product's explicit decision, not resource order or a filename.
    final = [e for e in ctx["history"] if "开发定稿" in e["note"]]
    assert len(final) == 1
    latest = final[0].get("delivery", final[0])["attachments"]
    assert latest == list(batches[-1])
    restored = tmp / "final"
    restored.mkdir()
    zipped = tmp / "V6.zip"
    run("研发", "bundle", tid, "--batch", final[0]["id"], "--output", zipped)
    with zipfile.ZipFile(zipped) as archive:
        assert set(archive.namelist()) == files.keys()
        for name, expected in files.items():
            assert archive.read(name) == expected
            (restored / name).write_bytes(archive.read(name))
    for rid in latest:
        if resources[rid]["name"].endswith(".html"):
            assert (
                run("研发", "preview", rid, "--cached")["text"].encode()
                == originals[rid]
            )
    # Load only test-generated bytes, after checking all five against our fixture.
    local = browser.new_page()
    local.goto((restored / "index.html").as_uri())
    assert local.title() == "订单 V6"
    assert (
        local.locator("main").evaluate("e => getComputedStyle(e).borderTopWidth")
        == "6px"
    )
    local.close()
    print("V6 restored from ZIP with original filenames: CSS and JS loaded")
    prompt = run("研发", "context", tid, "--cached", "--prompt")
    assert NOTES[-1] in prompt
    assert all(rid in prompt for rid in latest)
    assert "节选" in prompt
    # Report selection risks separately from data loss and corrupted downloads.
    print(
        "V6 IDs in copied brief:",
        sum(rid in prompt for rid in latest),
        "/",
        len(latest),
    )
    messages = run("研发", "inbox", "--unread")
    print("Unread notifications:", len(messages))
    assert len(messages) == len(NOTES)
    if os.getenv("SCREENSHOTS"):
        (Path(os.environ["SCREENSHOTS"]) / f"{mode}-brief.txt").write_text(prompt)
    with board(browser, env("研发")) as page:
        inspect_ui(page, tid, batches, mode)

    def decide(user, op):
        run(user, "pull")
        with board(browser, env(user)) as page:
            page.locator(f'.card[data-id="{tid}"]').click()
            page.locator(f".versionPanel [data-op={op}]").click()
            page.locator("#editor").wait_for(state="hidden")

    if mode == "web":
        decide("产品", "baseline")
        decide("研发", "adopt")
        approved = run("研发", "context", tid)
        assert approved["task"]["baseline"] == approved["task"]["adopted"] == head
        head = approved["task"]["heads"][0]["id"]
    run(
        "研发",
        "accept",
        tid,
        "--assignment",
        ctx["task"]["handoff"]["id"],
        "--note",
        "确认接手 V6",
    )
    current = run("研发", "context", tid)
    assert current["task"]["heads"][0]["id"] == head
    started = run(
        "研发",
        "progress",
        tid,
        "start",
        "--stage",
        "开发",
        "--expected",
        head,
        "--note",
        "按 V6 开发，附件 " + " ".join(latest),
    )
    assert started["synced"]
    result = run("产品", "context", tid, "--verify-files")
    assert result["task"]["stage"] == "开发" and result["task"]["owner"] == DEV
    assert result["task"]["handoff"]["accepted_at"]
    assert set(result["verified_files"]) == originals.keys()
    if mode == "web":
        new = []
        for name, content in prototype(7, "增加发票入口").items():
            path = source / name
            path.write_bytes(content)
            new.extend(["--file", path])
        updated = run(
            "产品",
            "change",
            tid,
            "--expected",
            started["id"],
            "--note",
            "V7 增加发票入口",
            *new,
        )
        v7 = updated["id"]
        result = run("研发", "context", tid)
        assert (
            result["task"]["baseline"]
            == result["task"]["adopted"]
            == approved["task"]["baseline"]
        )
        assert run("研发", "inbox", "--unread")[0]["id"] == v7
        brief = run("研发", "context", tid, "--prompt")
        assert all(rid in brief for rid in latest + updated["attachments"])
        with board(browser, env("研发")) as page:
            page.locator(f'.card[data-id="{tid}"]').click()
            assert "新上传待核对 V7" in page.locator(".versionPanel").inner_text()
            page.locator(".versionPanel [data-op=versions]").click()
            if os.getenv("SCREENSHOTS"):
                page.screenshot(path=str(Path(os.environ["SCREENSHOTS"]) / "v7.png"))
        run("产品", "baseline", tid, v7, "--expected", v7)
        ctx = run("研发", "context", tid)
        assert ctx["task"]["baseline"] == v7 and ctx["task"]["adopted"] != v7
        decide("研发", "adopt")
        assert run("产品", "context", tid)["task"]["adopted"] == v7
        print("V7 arrived without replacing V6, approved then adopted explicitly.")
        with board(browser, env("产品")) as page:
            folder = tmp / "nested"
            (folder / "css").mkdir(parents=True)
            (folder / "css" / "theme.css").write_text("body {color: teal}")
            (folder / "index.html").write_text(
                '<link rel="stylesheet" href="css/theme.css?v=1"><p>Nested</p>'
                '<img src="图标.svg"><script type="module" src="css/main.js"></script>'
                '<img src="https://outside.invalid/blocked">'
            )
            (folder / "图标.svg").write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" width="15" height="15"></svg>'
            )
            (folder / "css" / "main.js").write_text(
                'document.querySelector("p").textContent = "Ready";'
            )
            page.locator("[data-op=create]").click()
            page.locator("input[name=title]").fill("文件夹上传")
            page.locator("#deliveryFolder").set_input_files(folder)
            page.locator("#deliveryNames").filter(has_text="css/theme.css").wait_for()
            page.locator("#actions .primary").click()
            page.locator("#editor").wait_for(state="hidden")
            page.locator(".card").filter(has_text="文件夹上传").click()
            with page.expect_download() as download:
                page.locator(".versionPanel [data-op=bundle]").click()
            with zipfile.ZipFile(download.value.path()) as archive:
                assert set(archive.namelist()) == {
                    "css/theme.css",
                    "css/main.js",
                    "图标.svg",
                    "index.html",
                }
                assert (
                    archive.read("css/theme.css")
                    == (folder / "css/theme.css").read_bytes()
                )
            # Chromium reports a request event even when CSP blocks it before
            # network dispatch. A route only fires if it reaches the network.
            external = []
            page.route(
                "https://outside.invalid/**",
                lambda route: external.append(route.request.url) or route.abort(),
            )
            violations = []
            page.on(
                "console",
                lambda msg: (
                    violations.append(msg.text)
                    if "outside.invalid" in msg.text and "img-src" in msg.text
                    else None
                ),
            )
            page.locator("#discussionTabs [data-key=files]").click()
            page.locator("#activity .batchBlock summary").click()
            page.locator("#activity .linkItem").filter(has_text="index.html").click()
            nested = page.frame_locator("#fileBody iframe")
            nested.get_by_text("Ready", exact=True).wait_for()
            assert (
                nested.locator("p").evaluate("e=>getComputedStyle(e).color")
                == "rgb(0, 128, 128)"
            )
            assert (
                nested.locator("img").first.evaluate(
                    "async e=>{await e.decode();return e.naturalWidth}"
                )
                == 15
            )
            assert violations and not external, (violations, external)
            page.locator("#closePreview").click()
            page.locator("#editor [data-op=close]").click()
            page.unroute("https://outside.invalid/**")
            page.locator("#language").select_option("en")
            page.locator("html[lang=en]").wait_for()
            page.locator("#editor").wait_for(state="hidden")
            page.locator(f'.card[data-id="{tid}"]').click()
            page.emulate_media(color_scheme="dark")
            page.set_viewport_size({"width": 390, "height": 844})
            page.locator(".versionPanel").filter(has_text="Approved").wait_for()
            page.locator(".versionPanel [data-op=versions]").click()
            page.locator("#activity [data-id=all]").filter(
                has_text="Download all"
            ).wait_for()
            assert page.locator("#activity").evaluate(
                "e => e.scrollWidth <= e.clientWidth"
            )
            if os.getenv("SCREENSHOTS"):
                page.screenshot(
                    path=str(Path(os.environ["SCREENSHOTS"]) / "mobile-dark.png")
                )
        print("Folder paths, English and narrow dark mode passed")
    print(
        "Stale start blocked, V6 accepted, engineering started and visible to product."
    )


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("BROWSER_BIN"))
        for mode in ["web", "cli"]:
            with tempfile.TemporaryDirectory() as folder:
                check(Path(folder), browser, mode)
        browser.close()
