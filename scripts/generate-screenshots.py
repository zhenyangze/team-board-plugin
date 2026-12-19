"""Capture the shipped UI using localized data in disposable Git repositories."""

import argparse
import json
import os
import subprocess
import sys
import tempfile
from datetime import date, timedelta
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "plugins/git-team-board/skills/team-board/scripts/board.py"
LANGUAGES = ("en", "zh-CN")


def seed(tmp, locale):
    def tr(en, zh):
        return zh if locale == "zh-CN" else en

    def email(person):
        return f"{person}@example.org"

    def env(person):
        clean = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        return {**clean, "GIT_TEAM_BOARD_HOME": str(tmp / person)}

    def run(person, *args):
        result = subprocess.check_output(
            [sys.executable, "-B", CLI, *args], env=env(person), cwd=tmp
        )
        return json.loads(result)

    def alex(*args):
        return run("alex", *args)

    remote = tmp / "atlas.git"
    subprocess.run(["git", "init", "-q", "--bare", remote], check=True, env=env("alex"))
    for key, name in [
        ("alex", tr("Alex Chen", "陈安")),
        ("emma", tr("Emma Lin", "林夏")),
        ("leo", tr("Leo Wu", "吴越")),
        ("mia", tr("Mia Zhou", "周宁")),
    ]:
        run(key, "configure", "--url", remote, "--name", name, "--email", email(key))
        run(key, "language", locale)

    stages = tr(
        ["To do", "In progress", "In review", "Done"],
        ["待办", "进行中", "待验收", "已完成"],
    )
    project = alex(
        "project", tr("Atlas 2.4 Release", "星图 2.4 发布"), "--stages", *stages
    )["id"]
    mobile = alex("project", tr("Mobile app", "移动端体验"))["id"]
    design = alex("project", tr("Design system", "设计系统"))["id"]
    for person, role in [
        ("leo", "admin"),
        ("emma", "member"),
        ("mia", "member"),
        ("guest", "viewer"),
    ]:
        alex("role", project, email(person), role)
    for name in [tr("Design reviews", "设计评审"), tr("Research", "用户研究")]:
        alex("mkdir", project, name)
    guide = tmp / tr("Release checklist.html", "发布检查清单.html")
    guide.write_text(checklist(tr), encoding="utf-8")
    guide_id = alex("upload", project, guide)["id"]
    cases = tmp / tr("Search tests.csv", "搜索测试结果.csv")
    cases.write_text(
        tr(
            "Scenario,Passed\nOffline,12\nSearch,20\n",
            "场景,通过数\n离线,12\n搜索,20\n",
        ),
        encoding="utf-8",
    )
    notes = tmp / tr("Field notes.md", "实地测试记录.md")
    notes.write_text(
        tr(
            "# Field notes\n\n- Trail names stay visible offline.\n- Cached routes open on restart.",
            "# 实地测试记录\n\n- 离线时仍显示路线名称。\n- 重启后可打开已缓存的路线。",
        ),
        encoding="utf-8",
    )
    notes_id = alex("upload", project, notes)["id"]
    for person in ("emma", "leo", "mia"):
        run(person, "pull")

    def create(who, title, note, priority, days, *extra, pid=project, author="alex"):
        args = [
            "create",
            pid,
            title,
            "--note",
            note,
            "--goal",
            title,
            "--priority",
            priority,
            "--due",
            (date.today() + timedelta(days=days)).isoformat(),
            *extra,
        ]
        if who:
            args.extend(["--owner", email(who)])
        return run(author, *args)["id"]

    def stage(tid, column, note):
        if column == 1:
            alex("change", tid, "--stage", stages[column], "--note", note)
            return
        card = alex("context", tid)["task"]
        who = card["owner"].split("@")[0]
        submission = run(
            who,
            "submit",
            tid,
            "--outcome",
            "delivered",
            "--summary",
            card["title"],
            "--verification",
            note,
            "--expected",
            card["heads"][0]["id"],
        )
        if column == 3:
            alex("approve", tid, "--expected", submission["id"], "--confirm")

    create(
        "alex",
        tr("Check map gestures", "检查地图手势"),
        tr("Try zoom and pan with one hand.", "单手测试缩放与平移。"),
        "P1",
        -1,
        pid=mobile,
    )
    create(
        "emma",
        tr("Update map markers", "更新地图标记"),
        tr("Review contrast in dark mode.", "复查深色模式下的对比度。"),
        "P2",
        2,
        pid=design,
    )
    root = create(
        "alex",
        tr("Offline maps", "离线地图"),
        tr(
            "Save a trail before losing signal and open it again after a restart.",
            "出发前保存路线，断网重启后仍能打开。",
        ),
        "P0",
        0,
    )
    stage(
        root,
        1,
        tr(
            "Downloads work. Checking recovery after a restart.",
            "路线下载已可用，正在验证重启后的恢复流程。",
        ),
    )
    child = create(
        "leo",
        tr("Resume downloads", "断点续传"),
        tr("Keep partial downloads when the app closes.", "关闭应用后保留下载进度。"),
        "P1",
        1,
        "--parent",
        root,
    )
    grandchild = create(
        "leo",
        tr("Cache trail tiles", "缓存路线瓦片"),
        tr("Store tiles by region and zoom level.", "按地区和缩放级别保存瓦片。"),
        "P2",
        0,
        "--parent",
        child,
    )
    stage(
        grandchild,
        3,
        tr("Cached tiles survive a restart.", "重启后可正常加载缓存瓦片。"),
    )
    stage(child, 2, tr("Resumed after reconnecting.", "恢复网络后下载正常继续。"))
    create(
        "alex",
        tr("Offline field test", "离线实地测试"),
        tr("Walk the north loop in airplane mode.", "开启飞行模式，沿北侧环线测试。"),
        "P1",
        2,
        "--parent",
        root,
        "--depends-on",
        child,
        "--resource",
        notes_id,
    )
    create(
        "",
        tr("Translate trail tips", "翻译路线提示"),
        tr("Review the new distance and elevation labels.", "核对新版距离和海拔提示。"),
        "P2",
        4,
    )
    thread = create(
        "emma",
        tr("Trail search filters", "路线搜索筛选"),
        tr(
            "Let hikers filter routes by distance and difficulty.",
            "支持按距离和难度筛选徒步路线。",
        ),
        "P1",
        1,
    )
    stage(
        thread,
        1,
        tr(
            "Distance presets are ready. Reviewing difficulty labels.",
            "距离选项已完成，正在核对难度标签。",
        ),
    )
    done = create(
        "leo",
        tr("Speed up search", "优化搜索速度"),
        tr(
            "Return the first results in under 300 ms on a cached map.",
            "地图缓存后，首批搜索结果应在 300 毫秒内返回。",
        ),
        "P1",
        0,
    )
    run("leo", "pull")
    run(
        "leo",
        "note",
        done,
        "--note",
        tr("Reproduced on the north loop.", "已在北侧环线复现。"),
    )
    submitted = run(
        "leo",
        "submit",
        done,
        "--outcome",
        "delivered",
        "--summary",
        tr(
            "Median search time dropped from 420 ms to 180 ms.",
            "搜索耗时中位数从 420 毫秒降至 180 毫秒。",
        ),
        "--decisions",
        tr("Reuse the local index across map views.", "不同地图视图共用本地索引。"),
        "--verification",
        tr(
            "All 32 checks passed, including 12 offline cases.",
            "32 项检查全部通过，含 12 项离线测试。",
        ),
        "--next-steps",
        tr(
            "Check latency on older phones after rollout.",
            "发布后复查旧机型的搜索延迟。",
        ),
        "--commit",
        "b73c1e4",
        "--file",
        cases,
    )
    alex("approve", done, "--expected", submitted["id"], "--confirm")
    review = create(
        "alex",
        tr("Release readiness", "发布前验收"),
        tr(
            "Confirm the route planner and offline map checklist.",
            "确认路线规划及离线地图检查清单。",
        ),
        "P0",
        1,
        "--resource",
        guide_id,
        author="mia",
    )
    alex("pull")
    stage(
        review,
        2,
        tr(
            "Mobile checks passed. Waiting for final approval.",
            "移动端检查已通过，等待最终确认。",
        ),
    )
    run(
        "mia",
        "note",
        review,
        "--note",
        tr(
            "The release checklist includes the new offline tests.",
            "发布清单已补充离线场景。",
        ),
    )
    first = run(
        "emma",
        "comment",
        thread,
        "--note",
        tr(
            "**Distance** now uses three presets. @alex@example.org should we keep the last choice?",
            "**距离**已改为三个选项。@alex@example.org 需要保留上次选择吗？",
        ),
        "--resource",
        notes_id,
    )["id"]
    alex(
        "comment",
        thread,
        "--reply-to",
        first,
        "--note",
        tr(
            "Yes, keep it when switching maps. Clear it when the user taps Reset.",
            "切换地图时保留，点击「重置」后清空。",
        ),
    )
    run("mia", "react", thread, first, "👍")
    run(
        "mia",
        "comment",
        thread,
        "--note",
        tr(
            "I’ll cover both flows in the next field test.",
            "下一轮实地测试会覆盖这两种情况。",
        ),
    )
    alex("pull")
    return env("alex"), dict(
        project=project,
        thread=thread,
        root=root,
        review=review,
        done=done,
        guide=guide_id,
    )


def checklist(tr):
    rows = [
        (
            tr("Offline maps", "离线地图"),
            tr(
                "Open a saved trail in airplane mode.", "在飞行模式下打开已保存的路线。"
            ),
        ),
        (
            tr("Route search", "路线搜索"),
            tr("Find a trail using distance filters.", "使用距离筛选查找路线。"),
        ),
        (
            tr("Download recovery", "下载恢复"),
            tr("Resume after switching networks.", "切换网络后继续下载。"),
        ),
        (
            tr("Release approval", "发布确认"),
            tr("Collect final sign-off from QA.", "请测试负责人确认验收结果。"),
        ),
    ]
    entries = "".join(
        f"<div><b>{i:02d}</b><section><strong>{name}</strong><p>{body}</p></section></div>"
        for i, (name, body) in enumerate(rows, 1)
    )
    return f"""<!doctype html><meta charset="utf-8"><style>
    body{{font:16px/1.5 system-ui;color:#173e36;margin:28px}}
    header{{padding:24px;border-radius:16px;background:#e2f3eb}}
    small{{font-weight:600;letter-spacing:2px;color:#196653}}
    h1{{margin:6px 0;font-size:28px}}
    div{{display:flex;gap:20px;padding:18px 4px;border-bottom:1px solid #dfe9e5}}
    b{{color:#247961;font-size:18px}}p{{margin:4px 0 0;color:#516861}}
    </style><header><small>ATLAS / 2.4</small><h1>{tr("Release checklist", "发布检查清单")}</h1>
    {tr("Mobile app · Quality assurance", "移动端体验 · 质量验收")}</header>{entries}"""


def capture(browser, tmp, locale):
    env, ids = seed(tmp, locale)
    out = ROOT / "docs" / "screenshots" / locale
    out.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(
        [sys.executable, "-B", CLI, "serve"],
        cwd=tmp,
        env=env,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        page = browser.new_page(
            locale="zh-CN" if locale == "zh-CN" else "en-US",
            viewport={"width": 1440, "height": 900},
            color_scheme="light",
        )
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.set_default_timeout(10000)
        page.goto(proc.stdout.readline().strip())
        page.locator("#status").filter(
            has_text="已同步" if locale == "zh-CN" else "Synced"
        ).wait_for()

        def click(selector):
            page.locator(selector).click()
            page.locator("body:not([aria-busy])").wait_for()

        def nav(key):
            click(f'[data-op="view"][data-id="{ids.get(key, key)}"]')

        def snap(name):
            page.mouse.move(1, 1)
            page.evaluate("window.scrollTo(0,0)")
            assert page.locator("html").get_attribute("lang") == locale
            if locale == "en":
                # The language picker also includes the inactive Chinese option.
                visible = page.locator("body").inner_text().replace("简体中文", "")
                unexpected = [
                    line
                    for line in visible.splitlines()
                    if any("\u4e00" <= c <= "\u9fff" for c in line)
                ]
                assert not unexpected, (name, unexpected)
            assert not errors, errors
            page.screenshot(
                path=out / f"{name}.png",
                animations="disabled",
                caret="hide",
                full_page=not page.locator("dialog[open]").count(),
            )
            print(locale, name, flush=True)

        nav("project")
        assert page.locator(".card").count() == 8
        snap("board-light")
        page.emulate_media(color_scheme="dark")
        snap("board-dark")
        page.emulate_media(color_scheme="light")
        for key, tab, name in [
            ("thread", "comments", "discussion"),
            ("root", "tree", "subtasks"),
            ("review", "handoffs", "task-detail"),
            ("done", "handoffs", "delivery"),
        ]:
            click(f'.card[data-id="{ids[key]}"]')
            click(f'[data-disc="tab"][data-key="{tab}"]')
            page.locator("#editor form").evaluate("(form)=>form.scrollTop=0")
            if key == "thread":
                assert page.locator(".post").count() == 3
            if key == "review":
                page.locator(".taskMeta").wait_for()
                assert not page.locator('[data-op="accept"]').count()
            if key == "done":
                page.locator(".deliveryEvidence").wait_for()
            if key == "root":
                assert page.locator(".treeNode").count() == 4
            snap(name)
            click("#editor [data-op=close]")
        for panel in ("members", "report", "library"):
            click(f'[data-op="panel"][data-id="{panel}"]')
            if panel == "report":
                page.locator("#results table").last.wait_for()
            snap(panel)
        click(f'.libOpen[data-op="preview"][data-id="{ids["guide"]}"]')
        heading = page.frame_locator("#fileBody iframe").locator("h1").inner_text()
        assert heading == ("发布检查清单" if locale == "zh-CN" else "Release checklist")
        snap("preview")
        click("#closePreview")
        for key in ("focus", "mine", "inbox"):
            nav(key)
            snap(key)
        page.close()
    finally:
        proc.terminate()
        proc.wait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--lang", choices=LANGUAGES)
    args = parser.parse_args()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.getenv("BROWSER_BIN"))
        for locale in [args.lang] if args.lang else LANGUAGES:
            with tempfile.TemporaryDirectory() as directory:
                capture(browser, Path(directory), locale)
        browser.close()
