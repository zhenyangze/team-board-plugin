"""Check member search, explicit unknown emails and strict assignment in Chromium."""

import json
import os
from pathlib import Path
import subprocess
import tempfile

from playwright.sync_api import sync_playwright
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
        ("mei", "梅青"),
        ("dev", "陈晓"),
        ("qa", "陈晓"),
        ("guest", "观察员"),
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
    p = cli("project", "商城体验")["id"]
    cli("role", p, "mei@example.org", "admin")
    cli("role", p, "guest@example.org", "viewer")
    with board(browser, env("pm")) as page:
        loc = page.locator
        field = loc("#assignee")
        choices = loc("#teamEmails [role=option]")

        def snap(name):
            if os.environ.get("SCREENSHOTS"):
                page.screenshot(
                    path=Path(os.environ["SCREENSHOTS"]) / (name + ".png"),
                    animations="disabled",
                    caret="hide",
                )

        def submit():
            loc("#actions .primary").click()
            loc("#editor").wait_for(state="hidden")

        def create(title):
            loc("[data-op=create]").click()
            loc("#editor [name=title]").fill(title)
            field.click()

        create("优化订单确认页")
        assert choices.count() == 4
        assert "观察员" not in loc("#teamEmails").inner_text()
        snap("picker")
        field.fill("陈晓")
        assert choices.count() == 2 and not field.evaluate("e=>e.validity.valid")
        choices.filter(has_text="qa@example.org").click()
        assert field.input_value() == "qa@example.org"
        submit()
        tid = cli("show")["tasks"][0]["id"]
        assert cli("context", tid)["task"]["owner"] == "qa@example.org"
        loc(f'.card[data-id="{tid}"]').click()
        loc(".taskMeta [data-id=owner]").click()
        field.fill("mei@")
        field.press("ArrowDown")
        field.press("Enter")
        assert field.input_value() == "mei@example.org"
        submit()
        assert cli("context", tid)["task"]["owner"] == "mei@example.org"
        create("增加联调环境")
        field.fill("guest@example.org")
        assert not loc("#newEmail").is_visible() and not field.evaluate(
            "e=>e.validity.valid"
        )
        field.fill("other@example.org")
        loc("#actions .primary").click()
        assert loc("#editor").is_visible() and not field.evaluate("e=>e.validity.valid")
        loc("#newEmail").click()
        submit()
        assert len(cli("show")["tasks"]) == 2
        loc("[data-op=panel][data-id=members]").click()
        assert "未开启" in loc(".retentionPolicy").inner_text()
        loc("[data-op=retention]").click()
        loc("#editor [name=days]").select_option("7")
        snap("retention")
        submit()
        assert cli("auto-archive", p, user="dev")["days"] == 7
        assert "完成 7 天后" in loc(".retentionPolicy").inner_text()
        loc("[data-op=assignmentMode]").click()
        loc("#editor [name=mode]").select_option("strict")
        submit()
        assert cli("members", p)["assignment_mode"] == "strict"
        loc("#memberQuery").fill("dev@")
        loc("#memberRows [data-op=role]").click()
        loc("#editor [name=display_name]").fill("陈晓（研发）")
        submit()
        snap("members")
        loc("[data-op=panel][data-id=board]").click()
        create("优化退款流程")
        assert choices.count() == 3
        field.fill("typo@example.org")
        assert not loc("#newEmail").is_visible() and not field.evaluate(
            "e=>e.validity.valid"
        )
        page.set_viewport_size({"width": 390, "height": 844})
        page.emulate_media(color_scheme="dark")
        field.fill("陈")
        assert choices.count() == 1
        assert "陈晓（研发）" in choices.first.inner_text()
        assert loc("#editor").evaluate("d=>d.clientWidth>=d.scrollWidth")
        snap("mobile")
        choices.first.click()
        submit()
        assert cli("show")["tasks"][0]["owner"] == "dev@example.org"
    with board(browser, env("mei")) as page:
        loc = page.locator
        loc("[data-op=panel][data-id=members]").click()
        loc("#language").select_option("en")
        page.wait_for_selector('html[lang="en"]')
        page.set_viewport_size({"width": 375, "height": 812})
        page.emulate_media(color_scheme="dark")
        assert "7 days after completion" in loc(".retentionPolicy").inner_text()
        loc("[data-op=retention]").click()
        assert loc("#editor [name=days]").input_value() == "7"
        assert loc("#editor").evaluate("d=>d.clientWidth>=d.scrollWidth")
        snap("retention-mobile")
        loc("#editor [name=days]").select_option("0")
        submit()
        assert cli("auto-archive", p)["days"] == 0
    with board(browser, env("guest")) as page:
        loc = page.locator
        loc("[data-op=panel][data-id=members]").click()
        assert "未开启" in loc(".retentionPolicy").inner_text()
        assert loc("[data-op=retention]").count() == 0
        print(
            "Directory, duplicate names, keyboard assignment, explicit email, viewer, strict mode and mobile passed"
        )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("BROWSER_BIN"))
        check(Path(tmp), browser)
        browser.close()
