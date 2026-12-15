"""Install via Codex in a disposable HOME. Substitute a local main for GitHub."""

from pathlib import Path
import json
import os
import shutil
import subprocess
import tempfile
import time
from playwright.sync_api import sync_playwright
from test_board import SCRIPT


def check(tmp):
    source = SCRIPT.parents[5]
    remote = tmp / "source"
    home = tmp / "home"
    codex = home / ".codex"
    codex.mkdir(parents=True)
    profile = home / ".config/git-team-board"
    env = {
        **os.environ,
        "HOME": str(home),
        "CODEX_HOME": str(codex),
        "GIT_TEAM_BOARD_HOME": str(profile),
    }
    for folder in (".agents", "plugins"):
        shutil.copytree(
            source / folder,
            remote / folder,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
    shutil.copy(source / "install.sh", remote)
    package = remote / "plugins/git-team-board"
    updater = package / "skills/team-board/scripts/updater.py"
    updater.write_text(
        updater.read_text().replace(
            "https://github.com/zhenyangze/team-board-plugin.git", str(remote)
        )
    )

    def command(*args):
        return subprocess.check_output(args, env=env, cwd=remote, text=True)

    def cli(*args):
        return json.loads(command(home / ".local/bin/team-board", *args))

    def commit():
        command("git", "add", "-A")
        command(
            "git",
            "-c",
            "user.email=test@example.org",
            "-c",
            "user.name=Test",
            "commit",
            "-qm",
            "Upgrade",
        )
        return command("git", "rev-parse", "HEAD").strip()

    command("git", "init", "-q", "-b", "main")
    commit()
    command("sh", "install.sh", "--no-auto-update")
    command("git", "init", "--bare", "-q", tmp / "board.git")
    cli(
        "configure",
        "--url",
        tmp / "board.git",
        "--name",
        "Lin",
        "--email",
        "lin@example.org",
    )
    # First-time configuration publishes a profile. Neither manual nor
    # background plugin updates may move the board branch after that.
    refs = command("git", "--git-dir", tmp / "board.git", "for-each-ref")
    assert "refs/heads/codex/team-board" in refs
    assert "directory/people/" in command(
        "git",
        "--git-dir",
        tmp / "board.git",
        "ls-tree",
        "-r",
        "--name-only",
        "codex/team-board",
    )
    settings = (profile / "settings.json").read_bytes()
    assert not cli("update", "--status")["enabled"]
    for path in [package / "plugin.json", package / ".codex-plugin/plugin.json"]:
        data = json.loads(path.read_bytes())
        data["version"] = "99.1.0"
        path.write_text(json.dumps(data))
    commit()
    proc = subprocess.Popen(
        [home / ".local/bin/team-board", "serve"],
        env=env,
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        url = proc.stdout.readline().strip()
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv("BROWSER_BIN"))
            page = browser.new_page(locale="en", viewport={"width": 420, "height": 860})
            page.set_default_timeout(12000)
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(url)
            page.locator("[data-op=configure]").first.click()
            panel = page.locator("#pluginUpdates")
            panel.locator("summary").click()
            panel.get_by_text("Check for updates", exact=True).click()
            panel.get_by_text("Update plugin now", exact=True).click()
            panel.locator("small").filter(has_text="Updated.").wait_for()
            assert cli("update", "--status")["version"] == "99.1.0"
            panel.get_by_text("Enable auto-update", exact=True).click()
            panel.get_by_text("Disable auto-update", exact=True).wait_for()
            assert cli("update", "--status")["enabled"]
            assert page.locator('[name="email"]').input_value() == "lin@example.org"
            assert not errors, errors
            browser.close()
    finally:
        proc.terminate()
        proc.wait()
    # The automatic check runs asynchronously after the next ordinary command.
    (package / "proof.txt").write_text("same-version change")
    tip = commit()
    state = home / ".local/share/kapok-team/.team-board-update.json"
    old = json.loads(state.read_bytes())
    state.write_text(json.dumps(dict(old, attempt=0)))
    cli("show", "--cached")
    assert json.loads(state.read_bytes())["attempt"] == 0
    cli("show")
    for _ in range(200):
        result = json.loads(state.read_bytes())
        if result.get("revision") == tip:
            break
        time.sleep(0.1)
    assert result.get("revision") == tip, result
    assert (
        codex / "plugins/cache/kapok-team/git-team-board/99.1.0/proof.txt"
    ).read_text() == "same-version change"
    assert (profile / "settings.json").read_bytes() == settings
    assert command("git", "--git-dir", tmp / "board.git", "for-each-ref") == refs
    print(
        "Browser update, Codex installation, background refresh and board isolation passed."
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
