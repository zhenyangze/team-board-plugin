"""Deep lists, project navigation and exact receipt scope against a disposable Git remote."""

from datetime import date
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from playwright.sync_api import sync_playwright
from test_board import SCRIPT


def seed(root):
    os.environ["GIT_TEAM_BOARD_HOME"] = str(root / "profile")
    sys.path.insert(0, str(SCRIPT.parent))
    import board
    import planning
    import settings
    import storage

    remote = root / "team.git"
    subprocess.run(["git", "init", "-q", "--bare", remote], check=True)
    settings.save(
        dict(url=str(remote), name="林夏", email="lin@example.org", branch="demo")
    )
    board.connect()
    stream = bytearray(
        b"commit refs/team-board/local\ncommitter Demo <demo@example.org> 1797219685 +0000\ndata 4\nseed\n"
    )

    def write(path, row):
        data = json.dumps(row, ensure_ascii=False).encode()
        stream.extend(
            f"M 100644 inline {path}\ndata {len(data)}\n".encode() + data + b"\n"
        )

    def record(seq, kind, **fields):
        e = dict(
            id=f"{seq:016x}",
            version=1,
            kind=kind,
            seq=seq,
            author="林夏",
            by=board.identity(),
            at="2026-12-14T01:01:01+00:00",
            **fields,
        )
        write(storage.event_path(e), e)
        for path in storage.projection(e):
            write(path, e)
        return e

    write("board-format.json", dict(format="git-team-board", version=1))
    projects = [
        record(
            i,
            "project",
            name=f"项目 {i:03} · 长名称验收",
            stages=["计划", "联调", "QA", "发布"] if i == 2 else list(board.STAGES),
        )
        for i in range(1, 161)
    ]
    messages = []
    for i in range(480):
        custom = 180 <= i < 240
        p = projects[int(custom)]
        e = record(
            1000 + i,
            "create",
            project=p["id"],
            title=f"任务 {i:04}",
            owner=board.identity(),
            stage=p["stages"][1 + i % 3 if custom else 0],
            note=f"验收记录 {i:04}" + ("\n<b>详细说明</b>" * 100 if i == 479 else ""),
            due=date.today().isoformat(),
            priority="P0",
            to=[board.identity()],
        )
        messages.append(e["id"])
        history = [e]
        if i >= 240:
            history.append(
                record(
                    2000 + i,
                    "archive",
                    task=e["id"],
                    owner=e["owner"],
                    stage=e["stage"],
                    parents=[e["id"]],
                    note=f"归档 {i:04}",
                )
            )
        card = board.make_card(history, p)
        write(storage.card_path(card), card)
        if card["archived"]:
            write(planning.archive_path(card["id"]), planning.archive_link(card))
    record(3000, "read", messages=messages[::4])
    board.git("fast-import", "--quiet", data=bytes(stream))
    assert board.synchronize()["synced"]
    return board, remote


def check(root):
    board, remote = seed(root)
    server = subprocess.Popen(
        [sys.executable, "-B", SCRIPT, "--lang", "zh-CN", "serve"],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv("BROWSER_BIN"))
            p = browser.new_page(
                viewport={"width": 1440, "height": 900}, locale="zh-CN"
            )
            p.set_default_timeout(12000)
            errors = []
            p.on("pageerror", lambda e: errors.append(str(e)))
            p.goto(server.stdout.readline().strip())
            loc = p.locator
            loc(".card").first.wait_for()

            def settle():
                loc("body:not([aria-busy])").wait_for()
                p.evaluate(
                    "()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r())))"
                )

            def click(s):
                loc(s).first.click()
                settle()

            assert p.evaluate("data.inbox.length===0 && data.tasks.length===240")
            assert loc(".cardTitle .prio").first.evaluate("e=>e.offsetHeight<26")
            assert loc("#projectList").evaluate("e=>e.scrollHeight>e.clientHeight")
            for term in ("159", "160"):
                p.fill("#projectQuery", term)
                assert loc(".projectRow").count() == 1
                click(".pin")
            p.reload()
            loc(".card").first.wait_for()
            assert loc(".pin[aria-pressed=true]").count() == 2
            assert "160" in loc(".projectRow").first.inner_text()

            def visible_rows(selector):
                return loc(selector).evaluate_all(
                    """es=>es.filter(e=>e.getBoundingClientRect().top>=0 &&
                    e.getBoundingClientRect().bottom<=innerHeight).length"""
                )

            for key in ("mine", "focus", "archive", "inbox"):
                click(f'#nav [data-id="{key}"]')
                assert p.evaluate(
                    "scrollY===0 && document.querySelector('h1').getBoundingClientRect().top>0"
                )
                if key == "mine":
                    assert loc(".lane .count").all_inner_texts() == [
                        "180",
                        "20",
                        "20",
                        "20",
                    ]
                    assert (
                        "联调"
                        in loc(".lane").nth(1).locator(".cardOrigin").first.inner_text()
                    )
                    assert (
                        "QA"
                        in loc(".lane").nth(2).locator(".cardOrigin").first.inner_text()
                    )
                    assert loc(".compact .cardTitle").count() == 90
                    p.set_viewport_size({"width": 1280, "height": 720})
                    assert visible_rows(".lane:first-child .card") >= 6
                    p.set_viewport_size({"width": 390, "height": 844})
                    click('[data-op=jumpLane][data-id="1"]')
                    assert loc(".lane").nth(1).bounding_box()["x"] < 24
                    assert p.evaluate(
                        "document.documentElement.scrollWidth<=innerWidth"
                    )
                    p.fill("#search", "任务 0181")
                    assert loc(".lane").nth(2).bounding_box()["x"] < 24
                    assert loc(".card").count() == 1
                    p.fill("#search", "")
                    click('[data-op=jumpLane][data-id="0"]')
                    p.set_viewport_size({"width": 1440, "height": 900})
                    click("[data-op=density][data-id=standard]")
                    assert loc(".cardTitle").count() == 0
                    click("[data-op=density][data-id=compact]")
                if key == "inbox":
                    assert loc(".entry").count() == 30
                    p.set_viewport_size({"width": 1280, "height": 720})
                    assert visible_rows("#letters .entry") >= 8
                    click("#letters .mailSnippet button")
                    assert (
                        loc("#editor .bodytext").text_content().count("<b>详细说明</b>")
                        == 100
                    )
                    assert not loc("#editor .bodytext b").count()
                    click("#editor [data-op=close]")
                    p.set_viewport_size({"width": 390, "height": 844})
                    assert visible_rows("#letters .entry") >= 4
                    assert p.evaluate(
                        "document.documentElement.scrollWidth<=innerWidth"
                    )
                    p.set_viewport_size({"width": 1440, "height": 900})
                    ids = loc("#letters [data-op=read]").evaluate_all(
                        "es=>es.map(e=>e.dataset.id)"
                    )
                    assert 0 < len(ids) < 30
                    click("#readPage button")
                    assert int(loc("#nav [data-id=inbox] b").inner_text()) == 360 - len(
                        ids
                    )
                    head = board.ref(board.LOCAL)
                    assert (
                        head
                        == subprocess.check_output(
                            [
                                "git",
                                "--git-dir",
                                remote,
                                "rev-parse",
                                "refs/heads/demo",
                            ],
                            text=True,
                        ).strip()
                    )
                    # A first interaction can also register a member profile.
                    paths = (
                        board.git(
                            "diff", "--name-only", head + "~", head, "--", "people/"
                        )
                        .decode()
                        .splitlines()
                    )
                    [path] = [item for item in paths if "/receipts/" in item]
                    event = json.loads(board.git("show", head + ":" + path))
                    assert sorted(ids) == event["messages"]
                more = loc('#page [data-op="more"], #page [data-op="moreLane"]').first
                scroller = loc(".laneBody").first if key == "mine" else loc("html")
                for _ in range(5):
                    scroller.evaluate("e=>e.scrollTop=e.scrollHeight")
                    settle()
                    y = scroller.evaluate("e=>e.scrollTop")
                    assert more.bounding_box()["y"] < 900
                    assert loc("#nav .active").bounding_box()["y"] >= 0
                    more.click()
                    settle()
                    assert abs(scroller.evaluate("e=>e.scrollTop") - y) < 2
                if key == "mine":
                    assert loc(".lane").first.locator(".card").count() == 180
                    assert loc(".laneBody").nth(1).evaluate("e=>e.scrollTop") == 0
                if key == "archive":
                    p.fill("#search", "任务 0240")
                    settle()
                    assert loc(".card").count() == 1
                if key == "inbox":
                    p.fill("#mailSearch", "任务 0011")
                    p.fill("#mailSearch", "任务 0000")
                    settle()
                    assert (
                        loc(".entry").count() == 1
                        and "任务 0000" in loc(".entry").inner_text()
                    )
            p.set_viewport_size({"width": 390, "height": 844})
            click("#toggleProjects")
            p.fill("#projectQuery", "158")
            p.press("#projectQuery", "Enter")
            loc("h1").filter(has_text="158").wait_for()
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            assert not errors, errors
            browser.close()
    finally:
        server.terminate()
        server.wait()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp))
    print(
        "Paged lists, deep scrolling, project pins, search and exact Git receipts passed"
    )
