"""Create and edit multi-recipient tasks and inspect a viewer's copy in Chromium."""

import json
import os
from pathlib import Path
import subprocess
import tempfile

from playwright.sync_api import sync_playwright, expect

from prototype_smoke import CMD, board


def check(root, browser):
    repo = root / "team.git"
    subprocess.run(["git", "init", "-q", "--bare", repo], check=True)

    def env(user):
        return {**os.environ, "GIT_TEAM_BOARD_HOME": str(root / user)}

    def cli(*args, user="pm"):
        return json.loads(subprocess.check_output([*CMD, *args], env=env(user)))

    for user, name in [
        ("pm", "林夏"),
        ("dev", "陈晓"),
        ("qa", "小青"),
        ("ux", "设计"),
        ("ops", "运营"),
    ]:
        cli(
            "configure",
            "--url",
            repo,
            "--name",
            name,
            "--email",
            user + "@example.org",
            user=user,
        )
    pid = cli("project", "商城体验")["id"]
    cli("role", pid, "qa@example.org", "viewer")

    def snap(page, name):
        if os.environ.get("SCREENSHOTS"):
            page.screenshot(
                path=Path(os.environ["SCREENSHOTS"]) / (name + ".png"),
                animations="disabled",
                caret="hide",
            )

    with board(browser, env("pm")) as page:
        loc = page.locator
        box = loc("[data-picker=cc]")
        search = box.locator("input")

        def choose(user):
            box.locator(f'[data-email="{user}@example.org"]').click()

        def submit():
            loc("#actions .primary").click()
            loc("#editor").wait_for(state="hidden")

        loc("[data-op=create]").click()
        loc("#editor [name=title]").fill("订单结算页改版")
        loc("#assignee").fill("dev@example.org")
        loc("#teamEmails [role=option]").filter(has_text="dev@example.org").click()
        box.locator("summary").click()
        search.fill("小青")
        search.press("Enter")
        choose("qa")
        choose("ux")
        choose("ops")
        expect(box.locator("[aria-pressed=true]")).to_have_count(3)
        snap(page, "cc-create")
        submit()
        card = loc(".card").filter(has_text="订单结算页改版").first
        expect(card).to_contain_text("抄送 3")
        tid = card.get_attribute("data-id")
        assert cli("context", tid)["task"]["cc"] == [
            "ops@example.org",
            "qa@example.org",
            "ux@example.org",
        ]
        card.click()
        expect(loc(".taskMeta [data-id=cc]")).to_contain_text("+1")
        snap(page, "cc-detail")
        loc(".taskMeta [data-id=cc]").click()
        choose("ops")
        submit()
        expect(card).to_contain_text("抄送 2")
        card.click()
        loc(".editTask").click()
        box.locator("summary").click()
        expect(box.locator("[aria-pressed=true]")).to_have_count(2)
        page.set_viewport_size({"width": 390, "height": 844})
        page.emulate_media(color_scheme="dark")
        search.fill("new@example.org")
        box.locator('[data-email="new@example.org"]').click()
        assert loc("#fields").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
        snap(page, "cc-mobile")
        submit()
        assert cli("context", tid)["task"]["cc"] == [
            "new@example.org",
            "qa@example.org",
            "ux@example.org",
        ]
        assert len(cli("inbox", user="ops")) == 1
        page.set_viewport_size({"width": 1440, "height": 900})
        loc("#language").select_option("en")
        expect(loc("html")).to_have_attribute("lang", "en")
        loc("[data-op=create]").click()
        expect(box.locator("summary")).to_contain_text("CC recipients")
        box.locator("summary").click()
        expect(box.locator("input")).to_have_attribute(
            "placeholder", "Search by name or email"
        )
    with board(browser, env("qa")) as page:
        loc = page.locator
        loc("[data-op=view][data-id=inbox]").click()
        expect(loc(".mailSubject small")).to_have_count(3)
        assert all(
            "抄送" in s and "任务分配" not in s
            for s in loc(".mailSubject small").all_inner_texts()
        )
        snap(page, "cc-inbox")
        loc(".mailSubject button").first.click()
        loc(".ccList summary").click()
        expect(loc(".ccList")).to_contain_text("ux@example.org")
        expect(loc(".taskMeta [data-id=cc]")).to_have_count(0)
    print("Multi-CC picker, editing, mobile dark mode, inbox and viewer passed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("BROWSER_BIN"))
        check(Path(tmp), browser)
        browser.close()
