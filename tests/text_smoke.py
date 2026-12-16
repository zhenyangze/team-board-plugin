"""Exercise large pastes, code reading, and Git attachment round trips in Chromium."""

import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

from playwright.sync_api import sync_playwright
from prototype_smoke import CMD, board


def paste(field, value):
    field.focus()
    start = time.monotonic()
    handled = field.evaluate(
        """(el,text)=>{
      const data = new DataTransfer();
      data.setData("text/plain",text);
      return !el.dispatchEvent(new ClipboardEvent("paste",{
        clipboardData:data, bubbles:true, cancelable:true
      }));
    }""",
        value,
    )
    assert handled
    field.evaluate(
        "() => new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(()=>r())))"
    )
    return time.monotonic() - start


def check(root, browser):
    repo = root / "team.git"
    subprocess.run(["git", "init", "--bare", "-q", repo], check=True)
    env = {**os.environ, "GIT_TEAM_BOARD_HOME": str(root / "profile")}

    def run(*args):
        return json.loads(subprocess.check_output([*CMD, *args], env=env))

    run("configure", "--url", repo, "--name", "林晓", "--email", "lin@example.org")
    run("project", "文本验收")
    with board(browser, env) as page:
        loc = page.locator
        area = loc("textarea[name=note]")
        title = loc("input[name=title]")
        save = loc("#actions .primary")
        convert = loc("#fields .convertText:visible")
        undo = loc("#fields .undoPaste:visible")

        def screenshot(name):
            if folder := os.getenv("TEXT_SCREENSHOTS"):
                page.screenshot(
                    path=Path(folder) / (name + ".png"),
                    animations="disabled",
                    caret="hide",
                )

        def create(name):
            loc("[data-op=create]").first.click()
            title.fill(name)

        def submit(name):
            save.click()
            loc("#editor").wait_for(state="hidden")
            card = loc(".card").filter(has_text=name).first
            card.wait_for()
            return card.get_attribute("data-id")

        create("测试" * 61)
        save.click()
        assert (
            len(title.input_value()) == 122
            and title.get_attribute("aria-invalid") == "true"
        )
        title.fill("粘贴代码")
        lines = "x\n" * 14999 + "y"
        duration = paste(area, lines)
        print(f"15000 lines pasted in {duration:.3f}s")
        assert area.input_value() == lines
        undo.click()
        large = "🧩" * 30000 + "TAIL"
        paste(area, large)
        assert area.input_value() == large
        save.click()
        assert (
            loc("#editor").is_visible() and "30004" in loc(".invalidText").inner_text()
        )
        assert not loc(".card").count()
        assert "转为附件" in loc(".invalidText [role=status]").inner_text()
        for w, h in [(320, 568), (1440, 900)]:
            page.set_viewport_size(dict(width=w, height=h))
            area.evaluate("e=>e.scrollIntoView({block:'center'})")
            assert page.evaluate("""()=>['#editor [data-op=close]','#actions .primary'].every(s=>{
              const e=document.querySelector(s),r=e.getBoundingClientRect();
              return document.elementFromPoint(r.left+r.width/2,r.top+r.height/2)===e
            }) && document.querySelector('#fields').scrollWidth<=document.querySelector('#fields').clientWidth""")
            screenshot("over-limit-" + str(w))
        convert.click()
        assert "task-description.txt" in loc("#deliveryNames").inner_text()
        convert.click()
        assert area.input_value() == large
        undo.click()
        area.fill("请核对附件")
        area.press("End")
        paste(area, large)
        convert.click()
        assert area.input_value() == "请核对附件"
        tid = submit("粘贴代码")
        result = run("context", tid, "--verify-files")
        assert result["description"] == "请核对附件"
        target = root / "paste.txt"
        run("download", result["task"]["resources"][0], "--output", target)
        assert target.read_bytes() == large.encode()

        create("任务详情")
        paste(area, "very long\n" * 20000)
        assert area.evaluate("el=>el.readOnly")
        convert.click()
        area.fill("保留此说明")
        convert.click()
        undo.click()
        assert area.input_value() == "保留此说明"
        area.fill("")
        code = (
            '  const label = "<layout-check>🐝 &";\n'
            + "  const a = 42;\n" * 800
            + "// END  "
        )
        text = "    <layout-check> & ' \"\n```js\n" + code + "\n```\n  "
        paste(area, text)
        tid = submit("任务详情")
        assert run("context", tid)["description"] == text
        loc(f'.card[data-id="{tid}"]').click()
        loc(".longNote summary").first.click()
        block = loc("#fields .snippet").first
        assert block.locator("code").text_content() == code
        assert block.locator(".syntax-keyword").count()
        assert not loc("layout-check").count()
        page.evaluate("""()=>Object.defineProperty(navigator,'clipboard',{
          value:{writeText:async text=>window.copied=text}
        })""")
        block.locator(".copySnippet").click()
        assert page.evaluate("window.copied") == code
        for w, h in [(1440, 900), (1024, 720), (390, 844), (320, 568)]:
            page.set_viewport_size(dict(width=w, height=h))
            page.emulate_media(color_scheme="dark" if w < 500 else "light")
            assert page.evaluate("""()=>document.documentElement.scrollWidth<=innerWidth &&
              [...document.querySelectorAll('#editor,#fields,#actions,.richText,.snippet')].every(
              e=>e.scrollWidth<=e.clientWidth+1)""")
            pre = block.locator("pre")
            assert pre.evaluate(
                "e=>e.scrollHeight>e.clientHeight && (e.scrollTop=e.scrollHeight)>0 && e.scrollTop>0"
            )
            pre.evaluate("e=>e.scrollTop=0")
            loc("#editor [data-op=close]").click(trial=True)
            screenshot("snippet-" + str(w))

        page.set_viewport_size(dict(width=1440, height=900))
        loc("[data-disc=tab][data-key=comments]").click()
        comment = loc("#commentText")
        paste(comment, large)
        loc("[data-disc=send]").click()
        assert comment.input_value() == large and loc(".post").count() == 0
        comment.fill(text)
        loc("[data-disc=send]").click()
        loc(".post .snippet").first.wait_for()
        assert run("comments", tid)[0]["text"] == text
        loc("#actions [data-id=handoff]").click()
        area.fill("交接原始日志")
        area.press("End")
        paste(area, large)
        convert.click()
        loc("#deliveryPanel details summary").click()
        evidence = loc("textarea[data-evidence=context]")
        paste(evidence, large)
        save.click()
        assert evidence.get_attribute("aria-invalid") == "true"
        evidence.fill("    a = 1  ")
        save.click()
        loc("#fields textarea[name=note]").wait_for(state="hidden")
        ctx = run("context", tid, "--verify-files")
        assert ctx["history"][-1]["note"] == "交接原始日志"
        assert ctx["history"][-1]["delivery"]["context"] == "    a = 1  "
        run("download", ctx["task"]["resources"][0], "--output", root / "handoff.txt")
        assert (root / "handoff.txt").read_bytes() == large.encode()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("BROWSER_BIN"))
        check(Path(tmp), browser)
        browser.close()
