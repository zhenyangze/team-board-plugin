"""Move cards with real mouse input against an isolated two-member Git board."""

import json
import os
from pathlib import Path
import subprocess
import tempfile

from playwright.sync_api import sync_playwright
from prototype_smoke import CMD, board
from density_smoke import seed


def check(root, browser):
    repo = root / "team.git"
    subprocess.run(["git", "init", "--bare", "-q", repo], check=True)

    def env(name):
        return {**os.environ, "GIT_TEAM_BOARD_HOME": str(root / name)}

    def cli(user, *args):
        return json.loads(subprocess.check_output([*CMD, *args], env=env(user)))

    def revision():
        return subprocess.check_output(
            ["git", "-C", repo, "rev-parse", "codex/team-board"]
        )

    for user in ("design", "dev"):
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
    pid = cli("design", "project", "移动端体验")["id"]

    def new(title, *args, project=pid, owner="dev"):
        return cli(
            "design", "create", project, title, "--owner", owner + "@example.org", *args
        )["id"]

    tid = new("优化注册流程", "--goal", "注册回归")
    other = new("确认原型", owner="design")
    parent = new("完善交互")
    new("补充交互说明", "--parent", parent)
    dep = new("验收测试", "--depends-on", tid)
    cli("dev", "pull")

    def current():
        return next(t for t in cli("design", "show")["tasks"] if t["id"] == tid)

    with board(browser, env("dev")) as page:
        loc = page.locator
        lanes = loc(".projectBoard .lane")

        def shot(name):
            if output := os.getenv("SCREENSHOTS"):
                page.screenshot(path=Path(output) / f"move-{name}.png")

        def card(key=tid):
            return loc(f'.card[data-id="{key}"]')

        def in_lane(index, key=tid):
            lanes.nth(index).locator(f'.card[data-id="{key}"]').wait_for()

        def start(key=tid):
            source = card(key)
            source.scroll_into_view_if_needed()
            box = source.bounding_box()
            x, y = box["x"] + 40, box["y"] + 30
            page.mouse.move(x, y)
            page.mouse.down()
            page.mouse.move(x + 12, y, steps=4)

        def over(index):
            box = lanes.nth(index).bounding_box()
            x, y = box["x"] + box["width"] / 2, box["y"] + 190
            page.mouse.move(x, y, steps=7)
            page.mouse.move(x + 1, y)

        def drop(index, key=tid):
            start(key)
            over(index)
            page.mouse.up()

        def save():
            loc("#actions .primary").click()
            loc("#editor").wait_for(state="hidden")

        def sync():
            with page.expect_response(
                lambda r: (
                    r.url.endswith("/api")
                    and r.request.post_data_json["kind"] == "sync"
                )
            ):
                loc('[data-op="sync"]').click()
            loc('[data-op="sync"]:enabled').wait_for()

        in_lane(0)
        assert card(other).get_attribute("draggable") is None
        assert card().get_attribute("draggable") == "true"
        before = revision()
        drop(0)
        start()
        over(1)
        loc(".lane[data-move-hint]").wait_for()
        shot("drag")
        page.keyboard.press("Escape")
        page.mouse.up()
        loc(".dragging").wait_for(state="detached")
        in_lane(0)
        start(dep)
        over(1)
        loc(".lane.moveBlocked").wait_for()
        page.mouse.up()
        start(parent)
        over(3)
        loc(".lane.moveBlocked").wait_for()
        page.mouse.up()
        assert revision() == before
        print("No-op, cancel, edit permission and dependency guards passed")
        drop(1)
        in_lane(1)
        assert current()["stage"] == "进行中"
        assert not loc("#editor").is_visible()
        shot("done")
        drop(0)
        in_lane(0)
        loc('.density [data-id="standard"]').click()
        loc(".projectBoard:not(.compact)").wait_for()
        drop(1)
        in_lane(1)
        before = revision()
        drop(2)
        loc("#editor").wait_for()
        shot("review")
        loc("#editor [data-op=close]").click()
        in_lane(1)
        assert revision() == before
        drop(2)
        loc("#fields [name=note]").fill("已自测，请验收")
        loc("[data-evidence=verification]").fill("已通过")
        evidence = root / "check.txt"
        evidence.write_text("OK")
        loc("#deliveryFiles").set_input_files(evidence)
        save()
        in_lane(2)
        assert current()["stage"] == "待验收"
        assert len(cli("design", "context", tid, "--verify-files")["resources"]) == 1
        drop(1)
        loc("#fields [name=note]").fill("   ")
        loc("#actions .primary").click()
        loc("#error").filter(has_text="填写退回原因").wait_for()
        loc("#fields [name=note]").fill("请调整提示语")
        save()
        in_lane(1)
        drop(2)
        loc("#fields [name=note]").fill("已更新")
        loc("[data-evidence=verification]").fill("回归通过")
        save()
        in_lane(2)
        start()
        over(3)
        loc(".lane.moveBlocked").wait_for()
        page.mouse.up()
        assert not current()["completed"]
        cli("design", "approve", tid, "--expected", current()["review_id"], "--confirm")
        sync()
        in_lane(3)
        assert current()["completed"]
        loc('#nav [data-id="mine"]').click()
        in_lane(3)
        drop(1)
        in_lane(1)
        assert current()["owner"] == "dev@example.org"
        print(
            "Start, reset, review and attachment, request changes, approve, reopen and both densities passed"
        )
        before = revision()
        hook = repo / "hooks" / "pre-receive"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
        drop(0)
        loc("#toast").filter(has_text="未能确认移动").wait_for()
        in_lane(1)
        hook.unlink()
        sync()
        assert revision() == before and current()["stage"] == "进行中"
        offline = root / "offline.git"
        repo.rename(offline)
        try:
            drop(0)
            loc("#toast").filter(has_text="无法核对最新状态").wait_for()
            in_lane(1)
        finally:
            offline.rename(repo)
        sync()
        assert revision() == before
        start()
        over(0)
        cli(
            "design",
            "submit",
            tid,
            "--outcome",
            "delivered",
            "--verification",
            "回归通过",
            "--note",
            "已送审",
        )
        page.mouse.up()
        loc("#toast").filter(has_text="任务状态已更新").wait_for()
        in_lane(2)
        assert current()["stage"] == "待验收"
        print("Rejected push, reconnect without replay and concurrent changes passed")
        card().click()
        loc("#editor").wait_for()
        loc("#editor [data-op=close]").click()
        custom = cli(
            "design", "project", "客户端", "--stages", "排期", "设计", "实现", "发布"
        )["id"]
        another = new("切换主题", project=custom)
        sync()
        in_lane(0, another)
        start(another)
        over(2)
        loc(".lane.moveBlocked").wait_for()
        page.mouse.up()
        drop(1, another)
        loc("#editor select[name=stage]").select_option("实现")
        save()
        in_lane(1, another)
        assert "实现" in lanes.nth(1).inner_text()
        start()
        over(0)
        cli("design", "role", pid, "dev@example.org", "viewer")
        page.mouse.up()
        loc("#fields [name=note]").fill("退回")
        loc("#actions .primary").click()
        loc("#error").filter(has_text="此项目为只读").wait_for()
        page.once("dialog", lambda d: d.accept())
        loc("#editor [data-op=close]").click()
        sync()
        assert current()["stage"] == "待验收"
        loc(f'.card[data-id="{tid}"]:not([draggable])').wait_for()
        print(
            "Click editing, custom workflows, unavailable stage and viewer mode passed"
        )


def check_scroll(root, browser):
    # 40 cards per column, 30 rendered initially. Drag a newly paged-in row.
    root.mkdir()
    seed(root)
    with board(browser, os.environ.copy()) as page:
        page.set_viewport_size({"width": 960, "height": 720})
        page.emulate_media(color_scheme="dark")
        loc = page.locator
        loc("#language").select_option("en")
        loc('html[lang="en"]').wait_for()
        source = loc(".laneBody").first
        source.locator("[data-op=moreLane]").click()
        row = source.locator(".card").nth(31)
        row.scroll_into_view_if_needed()
        key = row.get_attribute("data-id")
        box = row.bounding_box()
        x, y = box["x"] + 42, box["y"] + 24
        page.mouse.move(x, y)
        page.mouse.down()
        page.mouse.move(x + 14, y, steps=4)
        lanes = loc(".lanes")
        bounds = lanes.bounding_box()
        right = bounds["x"] + bounds["width"] - 9
        bottom = bounds["y"] + bounds["height"] - 12
        page.mouse.move(right, bottom, steps=8)
        page.mouse.move(right + 1, bottom)
        page.wait_for_function("""() => {
            const lanes=document.querySelector(".lanes");
            const body=lanes.lastElementChild.querySelector(".laneBody");
            return lanes.scrollLeft+lanes.clientWidth >= lanes.scrollWidth-1 && body.scrollTop>50;
        }""")
        last = loc(".lane").last
        box = last.bounding_box()
        page.mouse.move(box["x"] + 90, box["y"] + 148, steps=4)
        loc(".lane:last-child[data-move-hint]").wait_for()
        assert "moveBlocked" in last.get_attribute("class")
        assert "review" in last.get_attribute("data-move-hint").lower()
        if output := os.getenv("SCREENSHOTS"):
            page.screenshot(path=Path(output) / "move-scroll.png")
        page.mouse.up()
        source.locator(f'.card[data-id="{key}"]').wait_for()
        assert loc(".lane .count").all_inner_texts() == ["40"] * 4
        assert lanes.evaluate("e=>e.scrollLeft>0")
        last.locator("[data-op=moreLane]").click()
        assert last.locator(".card").count() == 40
        assert last.locator(f'.card[data-id="{key}"]').count() == 0
        row.drag_to(loc(".lane").nth(1).locator(".laneBody"))
        loc(".lane").nth(1).locator(f'.card[data-id="{key}"]').wait_for()
        assert loc(".lane .count").all_inner_texts() == ["39", "41", "40", "40"]
        print(
            "160 cards, load more, English, dark mode, horizontal and vertical edge scrolling passed"
        )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = (
            pw.webkit.launch()
            if os.getenv("MOVE_ENGINE") == "webkit"
            else pw.chromium.launch(executable_path=os.getenv("BROWSER_BIN"))
        )
        check(Path(tmp), browser)
        check_scroll(Path(tmp) / "dense", browser)
        browser.close()
