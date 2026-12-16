"""Exercise project navigation on a 160-card board in a disposable Git remote."""

from datetime import date, timedelta
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from playwright.sync_api import sync_playwright
from test_board import SCRIPT


def seed(tmp):
    os.environ["GIT_TEAM_BOARD_HOME"] = str(tmp / "profile")
    sys.path.insert(0, str(SCRIPT.parent))
    import board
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
        data = json.dumps(value, ensure_ascii=False).encode()
        stream.extend(
            f"M 100644 inline {path}\ndata {len(data)}\n".encode() + data + b"\n"
        )

    add("board-format.json", {"format": "git-team-board", "version": 1})
    meta = dict(
        version=1, author="陈安", by=board.identity(), at="2026-12-14T01:01:01+00:00"
    )
    project = dict(
        **meta,
        id="f" * 16,
        kind="project",
        seq=1,
        name="星图 2.4 发布",
        stages=list(board.STAGES),
    )
    add(storage.projection(project)[0], project)
    add(storage.event_path(project), project)
    topics = [
        "搜索结果",
        "离线地图",
        "路线详情",
        "行程分享",
        "收藏夹",
        "位置权限",
        "消息中心",
        "语音导航",
        "轨迹导入",
        "地形图层",
    ]
    work = [
        ["梳理验收标准", "补充异常场景", "确认设计稿", "安排小范围试用"],
        ["优化加载速度", "修复深色模式", "实现状态同步", "调整窄屏布局"],
        ["核对交互细节", "检查多语言文案", "验证弱网体验", "复测旧版兼容性"],
        ["更新使用指南", "补充回归测试", "完成体验走查", "整理发布记录"],
    ]
    people = ["alex", "mia", "leo", "emma", "noah", "zoe", "liang"]
    for i in range(160):
        col = i % 4
        n = i // 4
        tid = f"{(i + 1) * 0x9E3779B1:016x}"[::-1]
        name = people[(n + 2 * col) % len(people)]
        title = f"{topics[(n + 3 * col) % 10]} · {work[col][n // 10]}"
        due = date.today() + timedelta(days=(n % 9) - 1)
        event = dict(
            **meta,
            id=tid,
            seq=i + 2,
            kind="create",
            project=project["id"],
            title=title,
            stage=board.STAGES[col],
            priority=("P0", "P1", "P2", "P3")[(n // 10 + col) % 4],
            owner="" if col == 0 and n % 6 == 3 else name + "@example.org",
            note="整理测试样例，核对移动端与桌面端的展示效果，并记录需要跟进的问题。",
            due=due.isoformat(),
            request_acceptance=i == 10,
            depends_on=["1b9773e900000000"] if i == 13 else [],
        )
        add(storage.event_path(event), event)
        card = board.make_card([event], project)
        if event["request_acceptance"]:
            # Simulate a card written by a client before direct assignment.
            card["handoff"].pop("effective_at", None)
            card["pending_acceptance"] = True
        add(storage.card_path(card), card)
    board.git("fast-import", "--quiet", data=bytes(stream))
    assert board.synchronize()["synced"]
    return board.ref(board.LOCAL)


def measure(page, label):
    stats = page.locator(".lane").evaluate_all("""lanes=>lanes.map(l=>{
      const cards=[...l.querySelectorAll('.card')], rect=l.querySelector('.laneBody').getBoundingClientRect();
      if(rect.left<0 || rect.right>innerWidth) return 0;
      const end=Math.min(innerHeight,rect.bottom);
      return cards.filter(c=>c.getBoundingClientRect().bottom<=end && c.getBoundingClientRect().top>=Math.max(0,rect.top)).length;
    })""")
    print(label, stats, sum(stats), flush=True)
    if os.getenv("SCREENSHOTS"):
        page.mouse.move(1, 1)
        page.screenshot(
            path=str(Path(os.environ["SCREENSHOTS"]) / ("density-" + label + ".png"))
        )
    return sum(stats)


def check_shared_header(page):
    project = page.locator("#projectList [data-op=view]").first.get_attribute("data-id")

    def measure_header():
        return page.evaluate("""() => {
            const rect = (s) => {
              const {x,y,width,height}=document.querySelector(s).getBoundingClientRect();
              return [x,y,width,height];
            };
            const content=getComputedStyle(document.querySelector("#page"));
            return [rect("main > header"),rect("#branch"),content.paddingTop,content.paddingLeft];
        }""")

    expected = measure_header()
    for view in ("focus", "mine", "inbox", "archive", project):
        if view == project and not page.locator("#projectList").is_visible():
            page.locator("#toggleProjects").click()
        page.locator(f'#nav [data-op=view][data-id="{view}"]').click()
        page.locator("body:not([aria-busy])").wait_for()
        actual = measure_header()
        assert actual == expected, (view, page.viewport_size, expected, actual)


def check_project_tabs(page):
    """Compare every button, including wrapped labels, after content loads."""
    tabs = page.locator("#page > .tabs")
    before = None
    for panel in ("board", "library", "report", "members", "board"):
        tabs.locator(f'[data-id="{panel}"]').click()
        tabs.locator(f'.chosen[data-id="{panel}"]').wait_for()
        if panel == "report":
            page.locator("#results .totals").wait_for()
        positions = tabs.evaluate("""bar => [bar, ...bar.querySelectorAll("button")].map(el => {
          const {x, y, width, height} = el.getBoundingClientRect();
          return [x, y, width, height];
        })""")
        assert len(positions) == 5
        if before is None:
            before = positions
        assert positions == before, (page.viewport_size, panel, before, positions)


def check(tmp):
    revision = seed(tmp)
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
            page.set_default_timeout(6000)
            page.goto(proc.stdout.readline().strip())
            page.locator(".card").first.wait_for()
            page.locator("#status").filter(has_text="已同步").wait_for()

            def switch(mode):
                page.locator(f'.density [data-id="{mode}"]').click()
                page.locator(
                    f'.density [data-id="{mode}"][aria-pressed=true]'
                ).wait_for()

            def counts():
                return page.locator(".laneBody").evaluate_all(
                    "bs=>bs.map(b=>b.querySelectorAll('.card').length)"
                )

            def anchor():
                return page.locator(".laneBody").first.evaluate(
                    """b=>[...b.children].find(c=>c.offsetTop+c.offsetHeight>b.scrollTop).dataset.id"""
                )

            assert page.locator(".density .active").inner_text() == "紧凑"
            assert counts() == [30] * 4
            assert page.locator(".lane .count").all_inner_texts() == ["40"] * 4
            check_shared_header(page)
            check_project_tabs(page)
            compact = measure(page, "compact")
            switch("standard")
            standard = measure(page, "standard")
            assert compact >= 24 and compact > standard
            page.reload()
            page.locator(".density .active").filter(has_text="标准").wait_for()
            page.locator(".laneBody").first.evaluate(
                "b=>b.scrollTop=b.children[8].offsetTop"
            )
            previous = anchor()
            switch("compact")
            assert anchor() == previous
            assert page.locator(".laneBody").nth(1).evaluate("b=>b.scrollTop") == 0
            page.locator('[data-op="moreLane"]').first.click()
            assert counts() == [40, 30, 30, 30]
            previous = anchor()
            subprocess.run(
                [sys.executable, "-B", SCRIPT, "density", "standard"], check=True
            )
            page.locator('[data-op="sync"]').click()
            page.locator(".density .active").filter(has_text="标准").wait_for()
            assert anchor() == previous and counts() == [40, 30, 30, 30]
            switch("compact")
            last = (
                page.locator(".laneBody")
                .first.locator(".card")
                .last.get_attribute("data-id")
            )
            search = page.locator("#search")
            search.fill("mia@example.org")
            assert 0 < sum(counts()) < 30
            assert page.locator(".card .person").evaluate_all(
                "xs=>xs.every(x=>x.title==='mia@example.org')"
            )
            search.fill("")
            assert counts() == [30] * 4
            legacy_id = f"{11 * 0x9E3779B1:016x}"[::-1]
            search.fill("#" + legacy_id[:6])
            legacy_card = page.locator(f'.card[data-id="{legacy_id}"]')
            assert "待接手" not in legacy_card.inner_text()
            assert not legacy_card.locator(".pendingTag").count()
            search.fill("#" + last[:6])
            assert counts() == [1, 0, 0, 0]
            assert page.locator(".card").get_attribute("data-id") == last
            search.fill("")
            page.locator("#language").select_option("en")
            page.locator(".density .active").filter(has_text="Compact").wait_for()
            page.emulate_media(color_scheme="dark")
            measure(page, "compact-dark")
            page.set_viewport_size({"width": 390, "height": 844})
            check_shared_header(page)
            check_project_tabs(page)
            assert measure(page, "mobile") >= 2
            page.locator(".lanes").evaluate("l=>l.scrollLeft=l.scrollWidth")
            assert page.locator(".lanes").evaluate("l=>l.scrollLeft>0")
            assert page.evaluate("document.body.scrollWidth<=innerWidth")
            switch("standard")
            assert page.locator(".lanes").evaluate("l=>l.scrollLeft>0")
            assert page.evaluate("document.body.scrollWidth<=innerWidth")
            switch("compact")
            state = json.loads(
                subprocess.check_output(
                    [sys.executable, "-B", SCRIPT, "show", "--cached"]
                )
            )
            legacy = next(t for t in state["tasks"] if t["id"] == legacy_id)
            assert not legacy["pending_acceptance"]
            assert not legacy["handoff"]["accepted_at"]
            assert legacy["handoff"]["effective_at"] == legacy["handoff"]["at"]
            assert state["revision"] == revision
            assert state["density"] == "compact"
            assert not errors, errors
            browser.close()
    finally:
        proc.terminate()
        proc.wait()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        check(Path(temp))
