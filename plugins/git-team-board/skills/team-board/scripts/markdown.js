// Render only a small, inert Markdown subset. No HTML, external embeds or URLs.
function highlightCode(raw, language) {
  if (!/^(js|javascript|ts|typescript|jsx|tsx|json|py|python)$/i.test(language))
    return esc(raw);
  const tokens =
    /\/\/[^\n]*|#[^\n]*|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'|\b(?:async|await|class|const|def|else|export|false|False|for|from|function|if|import|in|let|new|None|null|return|throw|true|True|try|var|while|yield|\d+)\b/g;
  let html = "",
    last = 0,
    n = 0;
  for (const match of raw.matchAll(tokens)) {
    if (++n > 3500) return esc(raw);
    const token = match[0];
    const type = /^[#\/]/.test(token)
      ? "comment"
      : /^["']/.test(token)
        ? "string"
        : "keyword";
    html +=
      esc(raw.slice(last, match.index)) +
      `<span class="syntax-${type}">${esc(token)}</span>`;
    last = match.index + token.length;
  }
  return html + esc(raw.slice(last));
}
function snippet(raw, language) {
  return `<div class="snippet"><div><small>${esc(language || t("纯文本"))}</small><button type="button" class="plain copySnippet">${t("复制代码")}</button></div><pre tabindex="0"><code>${highlightCode(raw, language)}</code></pre></div>`;
}
dialog.addEventListener("click", async (e) => {
  const button = e.target.closest(".copySnippet");
  if (!button) return;
  const text = button.closest(".snippet").querySelector("code").textContent;
  try {
    await navigator.clipboard.writeText(text);
    button.textContent = t("已复制");
    setTimeout(() => (button.textContent = t("复制代码")), 1600);
  } catch {
    manualCopy(text);
  }
});
function markdown(text) {
  const lines = text.replace(/\r\n?/g, "\n").split("\n");
  const body = [];
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const fence = line.match(/^ {0,3}```\s*([\w.+#-]{0,32})(?:\s.*)?$/);
    if (fence) {
      const start = ++i;
      while (i < lines.length && !/^ {0,3}```\s*$/.test(lines[i])) i++;
      body.push(snippet(lines.slice(start, i).join("\n"), fence[1]));
      continue;
    }
    if (line.includes("|") && lines[i + 1]?.includes("|")) {
      const headers = tableCells(line),
        dividers = tableCells(lines[i + 1]);
      if (
        headers.length >= 2 &&
        headers.length <= 32 &&
        dividers.length === headers.length &&
        dividers.every((cell) => /^:?-{3,}:?$/.test(cell))
      ) {
        const rows = [];
        i++;
        while (lines[i + 1]?.includes("|")) {
          const cells = tableCells(lines[i + 1]);
          if (cells.length !== headers.length) break;
          rows.push(tableRow(cells, "td"));
          i++;
        }
        body.push(
          `<div class="mdTable" tabindex="0"><table><thead>${tableRow(headers, "th")}</thead><tbody>${rows.join("")}</tbody></table></div>`,
        );
        continue;
      }
    }
    const heading = line.match(/^(#{1,6}) (.+)$/);
    const item = line.match(/^([-*]|\d+[.]) (?:\[([ xX])\] )?(.*)$/);
    if (heading)
      body.push(
        `<strong class="mdTitle mdH${heading[1].length}">${inlineText(heading[2])}</strong>`,
      );
    else if (item) {
      const marker =
        item[2] !== undefined
          ? item[2] === " "
            ? "☐"
            : "☑"
          : item[1].length === 1
            ? "•"
            : item[1];
      body.push(
        `<span class="mdMarker">${marker}</span> ${inlineText(item[3])}`,
      );
    } else if (line.startsWith("> "))
      body.push(`<span class="mdQuote">${inlineText(line.slice(2))}</span>`);
    else body.push(inlineText(line));
  }
  return `<div class="richText">${body.join("\n")}</div>`;
}

function tableCells(line) {
  return line
    .trim()
    .replace(/^\||\|$/g, "")
    .split("|")
    .map((s) => s.trim());
}
function tableRow(cells, tag) {
  return `<tr>${cells.map((c) => `<${tag}>${inlineText(c)}</${tag}>`).join("")}</tr>`;
}
function inlineText(line) {
  return esc(line).replace(
    /`([^`\n]+)`|\*\*([^*\n]+)\*\*|\*([^*\n]+)\*|~~([^~\n]+)~~|(^|\s)(@[\w.+-]+@[\w.-]+)/g,
    (_, literal, strong, italic, deleted, space, email) => {
      if (literal) return `<code>${literal}</code>`;
      if (strong) return `<strong>${strong}</strong>`;
      if (italic) return `<em>${italic}</em>`;
      if (deleted) return `<del>${deleted}</del>`;
      return `${space}<mark>${email}</mark>`;
    },
  );
}

// Keep the textarea as the single editable source for Git and CLI handoffs.
function formatSelection(field, kind) {
  if (field.readOnly) return;
  let start = field.selectionStart,
    end = field.selectionEnd;
  const value = field.value,
    selected = value.slice(start, end);
  const mark = { bold: "**", italic: "*", strike: "~~" }[kind];
  let replacement,
    offset = 0,
    length = selected.length;
  if (mark) {
    if (
      start >= mark.length &&
      value.slice(start - mark.length, start) === mark &&
      value.slice(end, end + mark.length) === mark
    ) {
      start -= mark.length;
      end += mark.length;
      replacement = selected;
    } else {
      offset = mark.length;
      replacement = mark + selected + mark;
    }
  } else if (kind === "code" || kind === "table") {
    const prefix = start && value[start - 1] !== "\n" ? "\n" : "";
    const suffix = end < value.length && value[end] !== "\n" ? "\n" : "";
    if (kind === "code") {
      replacement = prefix + "```\n" + selected + "\n```" + suffix;
      offset = prefix.length + 4;
    } else {
      const sample = t("验收项");
      replacement =
        prefix +
        "| " +
        sample +
        " | " +
        t("预期结果") +
        " |\n| --- | --- |\n| " +
        selected.replaceAll("\n", " ").replaceAll("|", "｜") +
        " |  |" +
        suffix;
      offset = prefix.length + 2;
      length = sample.length;
    }
  } else {
    const prefix = { heading: "## ", list: "- ", check: "- [ ] ", quote: "> " }[
      kind
    ];
    start = start ? value.lastIndexOf("\n", start - 1) + 1 : 0;
    if (end > start && value[end - 1] === "\n") end--;
    const next = value.indexOf("\n", end);
    end = next === -1 ? value.length : next;
    const lines = value.slice(start, end).split("\n");
    const remove = lines.every((line) => line.startsWith(prefix));
    replacement = lines
      .map((line) => (remove ? line.slice(prefix.length) : prefix + line))
      .join("\n");
    if (!selected) {
      offset = replacement.length;
      length = 0;
    } else length = replacement.length;
  }
  field.setRangeText(replacement, start, end, "end");
  field.focus({ preventScroll: true });
  field.setSelectionRange(start + offset, start + offset + length);
  field.dispatchEvent(new Event("input", { bubbles: true }));
}
function setupFormatting(field) {
  const label = field.closest("label");
  const editor = document.createElement("div");
  editor.className = "mdEditor";
  label.htmlFor = field.id = "taskBody";
  label.after(editor);
  const tools = [
    ["heading", "小标题", "H"],
    ["bold", "加粗", "<b>B</b>"],
    ["italic", "斜体", "<i>I</i>"],
    ["strike", "删除线", "<s>S</s>"],
    [
      "list",
      "无序列表",
      "<svg viewBox='0 0 20 20'><path d='M2 5h1m3 0h12M2 10h1m3 0h12M2 15h1m3 0h12'/></svg>",
    ],
    [
      "check",
      "待办清单",
      "<svg viewBox='0 0 20 20'><path d='M3 3h14v14H3zM6 10l3 3 5-6'/></svg>",
    ],
    ["quote", "引用", "❞"],
    ["code", "代码块", "&lt;/&gt;"],
    [
      "table",
      "插入表格",
      "<svg viewBox='0 0 20 20'><path d='M2 3h16v14H2zM2 8h16M2 13h16M10 8v9'/></svg>",
    ],
  ];
  editor.innerHTML = `<div class="mdTools" role="group" aria-label="${t("文本格式")}">${tools.map(([key, name, icon]) => `<button type="button" data-md="${key}" title="${t(name)}" aria-label="${t(name)}">${icon}</button>`).join("")}<button class="mdToggle" type="button" aria-expanded="false" aria-controls="taskBodyPreview">${t("预览")}</button></div><div hidden id="taskBodyPreview"></div>`;
  const toolsRow = editor.firstElementChild,
    preview = editor.lastElementChild,
    toggle = toolsRow.lastElementChild;
  preview.before(field);
  function show() {
    if (!preview.hidden && editor.isConnected)
      preview.innerHTML = markdown(field.value);
  }
  toolsRow.onclick = (e) => {
    const button = e.target.closest("button");
    if (!button) return;
    if (button === toggle) {
      preview.hidden = !preview.hidden;
      toggle.setAttribute("aria-expanded", String(!preview.hidden));
      toggle.textContent = t(preview.hidden ? "预览" : "收起预览");
      if (preview.hidden) preview.replaceChildren();
      else show();
    } else formatSelection(field, button.dataset.md);
  };
  let timer;
  field.addEventListener("input", () => {
    clearTimeout(timer);
    if (!preview.hidden) timer = setTimeout(show, 120);
  });
  field.addEventListener("keydown", (e) => {
    if (e.isComposing || !(e.metaKey || e.ctrlKey) || e.altKey || e.shiftKey)
      return;
    const kind = { b: "bold", i: "italic" }[e.key.toLowerCase()];
    if (kind) {
      e.preventDefault();
      formatSelection(field, kind);
    }
  });
}
