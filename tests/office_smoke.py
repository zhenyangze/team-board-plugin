"""Real Office and PDF sidebar exercise. Test-only dependencies: Playwright,
openpyxl, python-docx, python-pptx and PyMuPDF. Set BROWSER_BIN for Chrome
or run headless shell with Poppler installed to test local page rendering.
"""

import json
import os
from pathlib import Path
import subprocess
import tempfile

import fitz
from docx import Document
from openpyxl import Workbook
from pptx import Presentation
from pptx.util import Inches
from playwright.sync_api import sync_playwright

from prototype_smoke import board, CMD


def fixtures(root):
    book = Workbook()
    book.active.title = "项目概览"
    book.active.append(["里程碑", "负责人", "进度"])
    book.active.append(["订单结算", "林夏", "80%"])
    hidden = book.create_sheet("历史")
    hidden.sheet_state = "hidden"
    sheet = book.create_sheet("交付清单")
    sheet.append(["项目", "", "结果"])
    sheet.append(["原型评审", None, "已完成"])
    book.save(root / "项目进度.xlsx")

    pdf = fitz.open()
    for number in (1, 2):
        pg = pdf.new_page(width=460, height=420)
        pg.draw_rect((22, 22, 438, 125), fill=(0.03, 0.38, 0.34), color=None)
        pg.insert_text(
            (46, 62), "DELIVERY    /    0" + str(number), fontsize=14, color=(1, 1, 1)
        )
        pg.insert_text(
            (46, 99),
            ["Checkout", "Release"][number - 1] + " report",
            fontsize=24,
            color=(1, 1, 1),
        )
        for i, value in enumerate([0.72, 0.48, 0.83]):
            y = 170 + i * 65
            pg.draw_rect((46, y, 410, y + 23), fill=(0.92, 0.94, 0.96), color=None)
            pg.draw_rect(
                (46, y, 46 + 364 * value, y + 23), fill=(0.11, 0.55, 0.47), color=None
            )
    pdf.save(root / "验收报告.pdf")
    image = root / "chart.png"
    pdf[0].get_pixmap().save(str(image))
    pdf.close()

    doc = Document()
    doc.add_heading("订单验收说明", 1)
    doc.add_paragraph("确认订单后，检查金额和优惠是否一致。")
    table = doc.add_table(rows=2, cols=2)
    for i, pair in enumerate([("检查项", "结果"), ("结算金额", "通过")]):
        for j, value in enumerate(pair):
            table.cell(i, j).text = value
    doc.add_picture(str(image))
    doc.add_page_break()
    doc.add_paragraph("第二页 · 复核结论")
    doc.save(root / "验收说明.docx")

    slides = Presentation()
    for name in ["订单设计评审", "交付确认"]:
        slide = slides.slides.add_slide(slides.slide_layouts[5])
        slide.shapes.title.text = name
        slide.shapes.add_picture(str(image), Inches(1), Inches(2), width=Inches(5))
    slides.save(root / "设计评审.pptx")
    return [
        root / name
        for name in ["项目进度.xlsx", "设计评审.pptx", "验收说明.docx", "验收报告.pdf"]
    ]


def exercise(root, browser):
    repo = root / "team.git"
    subprocess.run(["git", "init", "-q", "--bare", repo], check=True)
    env = {**os.environ, "GIT_TEAM_BOARD_HOME": str(root / "profile")}

    def run(*args):
        return json.loads(subprocess.check_output([*CMD, *args], env=env))

    run("configure", "--url", repo, "--name", "产品测试", "--email", "pm@example.org")
    pid = run("project", "订单体验")["id"]
    paths = fixtures(root)
    run("create", pid, "交付评审", *[arg for path in paths for arg in ("--file", path)])
    with board(browser, env) as page:
        page.locator(".card").filter(has_text="交付评审").click()
        page.locator("#discussionTabs [data-key=files]").click()
        page.locator("#activity .batchBlock summary").click()
        body = page.locator("#fileBody")
        modes = page.locator("#fileModes")

        def snapshot(name):
            if os.getenv("SCREENSHOTS"):
                page.locator("#preview").screenshot(
                    path=Path(os.environ["SCREENSHOTS"]) / (name + ".png")
                )

        for path in paths:
            ext = path.suffix[1:]
            page.locator("#activity .linkItem").filter(has_text=path.name).click()
            if ext == "xlsx":
                body.get_by_text("林夏", exact=True).wait_for()
                assert "项目概览 · 1 / 2" in modes.inner_text()
                modes.get_by_text("下一页").click()
                body.get_by_text("已完成", exact=True).wait_for()
                assert "交付清单 · 2 / 2" in modes.inner_text()
                assert body.locator("tr").nth(1).locator("td").all_text_contents() == [
                    "原型评审",
                    "",
                    "已完成",
                ]
                snapshot(ext)
                modes.get_by_label("工作表").select_option("0")
                body.get_by_text("林夏", exact=True).wait_for()
            elif ext in ("docx", "pptx"):
                if ext == "docx":
                    body.locator("h2").get_by_text("订单验收说明").wait_for()
                    assert body.locator("td").all_text_contents() == [
                        "结算金额",
                        "通过",
                    ]
                    assert "复核结论" in body.inner_text()
                    assert body.locator("hr").count() == 1
                else:
                    body.get_by_text("订单设计评审").wait_for()
                    modes.get_by_text("下一页").click()
                    body.get_by_text("交付确认").wait_for()
                    assert "2 / 2" in modes.inner_text()
                assert (
                    body.locator("img").evaluate(
                        "async e=>{await e.decode();return e.naturalWidth}"
                    )
                    == 460
                )
                snapshot(ext)
            elif page.evaluate("navigator.pdfViewerEnabled"):
                body.locator("iframe").wait_for()
                page.wait_for_timeout(1400)
                snapshot("native-pdf")
                print("Browser viewer opened")
            else:
                img = body.locator("img.pdfPage")
                img.wait_for()
                original = img.get_attribute("src")
                modes.get_by_text("下一页").click()
                modes.get_by_text("2 / 2").wait_for()
                assert img.get_attribute("src") != original
                assert (
                    img.evaluate("async e=>{await e.decode();return e.naturalWidth}")
                    > 400
                )
                snapshot("pdf")
            with page.expect_download() as download:
                page.locator("#saveFile").click()
            assert download.value.path().read_bytes() == path.read_bytes()
            page.locator("#closePreview").click()
            print(ext, "preview and original download passed")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp, sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("BROWSER_BIN"))
        exercise(Path(tmp), browser)
        browser.close()
