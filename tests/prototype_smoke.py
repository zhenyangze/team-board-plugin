"""Test six prototype revisions via CLI and Chromium against disposable Git remotes."""

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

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
    files["theme.css"] = f"/* V{version} */ main {{ border: 1px solid teal }}"
    files["flow.js"] = f"document.title = '订单 V{version}'"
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
        page.locator("#deliveryPanel summary").click()
    else:
        page.locator("[data-op=create]").click()
        page.locator("input[name=title]").fill(TITLE)
        page.locator("input[name=owner]").fill(DEV)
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
        if mode == "web" or links.count():
            assert {
                link.get_attribute("data-id") for link in links.all()
            } == batch.keys()
    print("File links in V6 handoff:", rows.first.locator(".linkItem").count())
    snapshot("history")
    page.locator("#discussionTabs [data-key=files]").click()
    assert page.locator("#activity .linkItem").count() == sum(map(len, batches))
    snapshot("files")
    for version, batch in enumerate(batches, 1):
        for rid, data in batch.items():
            if not data.startswith(b"<!doctype"):
                continue
            page.locator(f'#activity .linkItem[data-id="{rid}"]').click()
            frame = page.frame_locator("#fileBody iframe")
            assert frame.locator("small").inner_text() == f"原型 V{version}"
            assert frame.locator("p").inner_text() == NOTES[version - 1]
            if (
                version == len(batches)
                and "订单结算" in frame.locator("h1").inner_text()
            ):
                snapshot("preview")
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
    for rid in latest:
        # Only trust the five known fixture names, never a board-supplied path.
        (name,) = [n for n in files if resources[rid]["name"] in (n, rid[:8] + "-" + n)]
        run("研发", "download", rid, "--cached", "--output", restored / name)
        assert (restored / name).read_bytes() == files[name]
        if name.endswith(".html"):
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
        == "1px"
    )
    local.close()
    print("V6 restored by resource ID with original filenames: CSS and JS loaded")
    prompt = run("研发", "context", tid, "--cached", "--prompt")
    assert NOTES[-1] in prompt
    if any(rid not in prompt for rid in latest):
        assert "节选" in prompt
    # Report selection risks separately from data loss and corrupted downloads.
    print(
        "V6 IDs in copied brief:",
        sum(rid in prompt for rid in latest),
        "/",
        len(latest),
    )
    print(
        "V6 files exported under original names:",
        sum((tmp / "export" / n).exists() for n in files),
    )
    messages = run("研发", "inbox", "--unread")
    print("Unread notifications:", len(messages))
    assert len(messages) == len(NOTES)
    if os.getenv("SCREENSHOTS"):
        (Path(os.environ["SCREENSHOTS"]) / f"{mode}-brief.txt").write_text(prompt)
    with board(browser, env("研发")) as page:
        inspect_ui(page, tid, batches, mode)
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
