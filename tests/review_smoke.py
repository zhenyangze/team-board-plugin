"""Exercise low-input task creation and the reviewer boundary in Chromium."""

import json
import os
from pathlib import Path
import subprocess
import tempfile

from playwright.sync_api import expect, sync_playwright

from prototype_smoke import CMD, board


def check(root, browser):
    repo = root / "board.git"
    subprocess.run(["git", "init", "--bare", "-q", repo], check=True)

    def env(user):
        return {**os.environ, "GIT_TEAM_BOARD_HOME": str(root / user)}

    def run(user, *args):
        return json.loads(subprocess.check_output([*CMD, *args], env=env(user)))

    for key, name in [("pm", "产品"), ("dev", "研发")]:
        run(
            key,
            "configure",
            "--name",
            name,
            "--email",
            key + "@example.org",
            "--url",
            repo,
        )
    run("pm", "project", "AllyNext")

    def save(page):
        page.locator("#actions .primary").click()
        page.locator("#editor").wait_for(state="hidden")

    def shot(page, name):
        if os.environ.get("SCREENSHOTS"):
            page.screenshot(
                path=Path(os.environ["SCREENSHOTS"]) / (name + ".png"),
                animations="disabled",
                caret="hide",
            )

    def open_card(page):
        page.locator(".card").filter(has_text="检查插件翻译").first.click()
        page.locator(".taskMeta").wait_for()

    with board(browser, env("pm")) as p:
        loc = p.locator
        loc("[data-op=create]").click()
        loc("[name=title]").fill("检查插件翻译问题")
        loc("[name=owner]").fill("dev@")
        loc("#teamEmails [role=option]").first.click()
        shot(p, "review-new")
        save(p)
        t = run("pm", "show")["tasks"][0]
        assert not t["goal"] and t["owner"] == "dev@example.org"
        tid = t["id"]
    with board(browser, env("dev")) as p:
        open_card(p)
        expect(p.locator("[data-id=submit]")).to_have_count(0)
        p.locator("[data-id=askGoal]").click()
        save(p)
        assert run("pm", "inbox")[0]["task"] == tid
    with board(browser, env("pm")) as p:
        loc = p.locator
        open_card(p)
        loc(".goalInfo [data-id=goal]").click()
        loc('[data-goal="fix"]').click()
        loc(".goalForm summary").click()
        loc("[name=criteria]").fill("支持中英文")
        loc("#suggestGoal").click()
        assert loc("[name=criteria]").input_value() == "支持中英文"
        loc("#useGoal").click()
        shot(p, "review-goal")
        save(p)
        card = run("dev", "context", tid)["task"]
        assert card["goal"] == "fix" and card["criteria"].startswith("支持中英文\n")
    with board(browser, env("dev")) as p:
        loc = p.locator
        open_card(p)
        loc(".goalInfo [data-id=submit]").click()
        loc("[name=outcome]").select_option("fixed")
        loc("[name=note]").fill("修复弹窗语言切换")
        loc("[data-evidence=verification]").fill("双向切换通过")
        loc("#actions .primary").click()
        expect(loc("#error")).to_contain_text("改动说明")
        assert not run("dev", "context", tid)["task"]["review_id"]
        loc("[data-evidence=changes]").fill("dialog.ts 切换语言时刷新文案")
        save(p)
        open_card(p)
        expect(loc("[data-id=approve]")).to_have_count(0)
        expect(loc("[data-id=reject]")).to_have_count(0)
        expect(loc(".goalInfo")).to_contain_text("等待人工验收")
    with board(browser, env("pm")) as p:
        loc = p.locator
        open_card(p)
        loc("#actions [data-id=approve]").click()
        expect(loc(".reviewProof")).to_contain_text("dialog.ts")
        shot(p, "review-approve")
        p.set_viewport_size({"width": 375, "height": 812})
        p.emulate_media(color_scheme="dark")
        assert loc("#fields").evaluate("e=>e.scrollWidth<=e.clientWidth+1")
        shot(p, "review-mobile")
        loc("#actions .primary").click()
        assert not run("pm", "context", tid)["task"]["completed"]
        loc("[name=confirm]").check()
        save(p)
        assert run("dev", "context", tid)["task"]["completed"]
        loc("#language").select_option("en")
        expect(loc("html")).to_have_attribute("lang", "en")
        loc("[data-op=create]").click()
        loc("[name=title]").fill("Report")
        loc("[data-goal=report]").click()
        expect(loc(".goalForm")).to_contain_text("Report only")
        save(p)
        assert (
            next(x for x in run("pm", "show")["tasks"] if x["title"] == "Report")[
                "goal"
            ]
            == "report"
        )
    print(
        "Two-user review, manual scope, suggestions, missing proof, mobile approval, English passed"
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("BROWSER_BIN"))
        check(Path(tmp), browser)
        browser.close()
