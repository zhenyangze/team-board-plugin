"""Two independent UI servers sharing a disposable board, including a failed push."""

import json
import os
from pathlib import Path
import subprocess
import tempfile

from playwright.sync_api import expect, sync_playwright
from prototype_smoke import CMD, board


def check(root, browser):
    repo = root / "team.git"
    subprocess.run(["git", "init", "-q", "--bare", repo], check=True)

    def env(user):
        return {**os.environ, "GIT_TEAM_BOARD_HOME": str(root / user)}

    def cli(user, *args):
        return json.loads(subprocess.check_output([*CMD, *args], env=env(user)))

    def register(user, name):
        return cli(
            user,
            "configure",
            "--url",
            repo,
            "--name",
            name,
            "--email",
            user + "@example.org",
        )

    register("owner", "林夏")
    pid = cli("owner", "project", "商城体验")["id"]
    cli("owner", "assignment-mode", pid, "strict")
    with board(browser, env("owner")) as owner, board(browser, env("dev")) as dev:
        loc = owner.locator
        members_tab = loc("[data-op=panel][data-id=members]")
        members_tab.click()
        query = loc("#memberQuery")
        query.fill("dev@")
        query.evaluate("e=>e.setSelectionRange(1,3)")
        expect(loc("#memberRows")).to_contain_text("未找到成员")

        def save(name, expected):
            dev.locator("#editor [name=name]").fill(name)
            with dev.expect_response(
                lambda res: (
                    res.url.endswith("/api")
                    and '"configure"' in (res.request.post_data or "")
                )
            ) as result:
                dev.locator("#actions .primary").click()
            assert result.value.json()["profile"] == expected
            expect(dev.locator("#editor")).not_to_be_visible()

        dev.locator("#editor [name=url]").fill(str(repo))
        dev.locator("#editor [name=email]").fill("dev@example.org")
        save("王川", "registered")
        row = loc(".memberRow").filter(has_text="dev@example.org")
        expect(row).to_contain_text("王川", timeout=12000)
        expect(row).to_contain_text("新登记")
        expect(query).to_be_focused()
        expect(query).to_have_value("dev@")
        assert query.evaluate("e=>[e.selectionStart,e.selectionEnd]") == [1, 3]
        expect(loc("#memberRows h3")).to_have_text("未列名成员 · 1")
        expect(row).to_contain_text("加入项目")
        assert not cli("owner", "members", pid, "--cached", "--search", "dev@")[
            "members"
        ][0]["assignable"]
        dev.locator("[data-op=configure]").click()
        save("小川", "updated")
        expect(row).to_contain_text("小川", timeout=12000)
        expect(query).to_be_focused()
        expect(query).to_have_value("dev@")
        query.fill("")
        expect(loc(".memberRow")).to_have_count(2)
        loc("[data-op=panel][data-id=board]").click()
        register("qa", "梅青")
        expect(members_tab.locator(".newMemberDot")).to_be_visible(timeout=12000)
        members_tab.click()
        expect(loc(".newProfile")).to_have_count(1)
        expect(loc(".memberRow").first).to_contain_text("梅青")

        def snap(name):
            if os.getenv("SCREENSHOTS"):
                owner.screenshot(
                    path=Path(os.environ["SCREENSHOTS"]) / (name + ".png"),
                    full_page=True,
                )

        snap("members")
        owner.set_viewport_size({"width": 375, "height": 812})
        owner.emulate_media(color_scheme="dark")
        for lang in ["zh-CN", "en"]:
            if lang == "en":
                loc("#language").select_option(lang)
            expect(owner.locator("html")).to_have_attribute("lang", lang)
            expect(query).to_have_attribute(
                "placeholder",
                "Search by name or email" if lang == "en" else "按姓名或邮箱搜索",
            )
            assert owner.evaluate("document.documentElement.scrollWidth <= innerWidth")
            snap("members-mobile-" + lang)
        row.locator("[data-op=role]").click()
        loc("#actions .primary").click()
        expect(loc("#editor")).not_to_be_visible()
        expect(row).to_contain_text("Edit")
        assert cli("owner", "members", pid, "--cached", "--search", "dev@")["members"][
            0
        ]["assignable"]

        hook = repo / "hooks/pre-receive"
        hook.write_text("#!/bin/sh\nexit 1\n")
        hook.chmod(0o755)
        dev.locator("[data-op=configure]").click()
        save("王小川", "failed")
        expect(dev.locator(".profileWarning")).to_be_visible()
        expect(row).to_contain_text("小川")
        assert cli("owner", "show")["directory"]["dev@example.org"] == "小川"
        hook.unlink()
        dev.locator("[data-op=configure]").click()
        save("王小川", "updated")
        expect(dev.locator(".profileWarning")).not_to_be_visible()
        expect(row).to_contain_text("王小川", timeout=12000)
        print(
            "Live registration, focused search, rename, notification, membership, mobile and failed push retry passed"
        )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("BROWSER_BIN"))
        check(Path(tmp), browser)
        browser.close()
