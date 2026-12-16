// Personal views use the same day boundaries and handoff records as the CLI.
let focusProject = "",
  focusFilter = "",
  mailProject = "",
  mailQuery = "";
function resetCollaboration() {
  focusProject = focusFilter = mailProject = mailQuery = "";
  archivedMail = unreadOnly = false;
}
const reasons = {
  conflict: "并发冲突",
  incoming: "待开始",
  overdue: "已逾期",
  today: "今天到期",
  blocked: "受阻",
  soon: "未来三天到期",
};
function projectFilter(id, selected) {
  return `<select id="${id}" aria-label="${t("按项目筛选")}">${opt("", t("全部项目"), selected) + data.projects.map((p) => opt(p.id, p.name, selected)).join("")}</select>`;
}
function focusView(append = false) {
  const projects = new Map(data.projects.map((p) => [p.id, p]));
  const tasks = new Map(data.tasks.map((e) => [e.id, e]));
  const list = data.tasks.filter(
    (e) => e.focus.length && (!focusProject || focusProject === e.project),
  );
  const keys = Object.keys(reasons);
  const score = (e) => Math.min(...e.focus.map((k) => keys.indexOf(k)));
  const visible = list
    .filter((e) => !focusFilter || e.focus.includes(focusFilter))
    .sort((a, b) => score(a) - score(b));
  const group = (key, label, n) =>
    btn(
      "focusFilter",
      esc(t(label)) + " <b>" + n + "</b>",
      key,
      focusFilter === key ? "chosen" : "plain",
    );
  const entries = visible
    .slice(append ? limit - 30 : 0, limit)
    .map((e) => {
      const p = projects.get(e.project);
      const relation = e.blocked_by
        .map((i) => tasks.get(i)?.title || taskName(e, i))
        .join(" · ");
      const context = e.latest.note;
      const contact = stageLabel(p, e.stage);
      return btn(
        "task",
        `
      <div class="focusMain">
        <small>${esc(p.name)} · ${esc(contact)} · #${esc(e.id.slice(0, 6))}</small>
        <h3>${esc(e.title)}</h3>
        ${relation ? '<p class="warn">' + t("等待完成") + " · " + esc(relation) + "</p>" : ""}
        ${context ? '<p class="muted">' + esc(context) + "</p>" : ""}
      </div>
      <div class="focusState">
        <div class="badges">${e.focus.map((k) => '<span class="reason ' + k + '">' + t(reasons[k]) + "</span>").join("")}</div>
        <small>${priorityLabel(e.priority)}${e.due ? " · " + esc(e.due) : ""}</small>
      </div>
      <span aria-hidden="true" class="go">›</span>`,
        e.id,
        "focusItem",
      );
    })
    .join("");
  if (append) {
    $(".focusList").insertAdjacentHTML("beforeend", entries);
    if (visible.length <= limit) $("#page [data-op=more]").remove();
    return;
  }
  $("#page").innerHTML =
    `<div class="between"><h1>${t("工作台")}</h1>${projectFilter("focusProject", focusProject)}</div>
    <p class="summary">${esc(data.today)} · ${t("显示分配给你的待办、临期、受阻和冲突任务。")}</p>
    <div class="focusFilters row">${group("", "全部", list.length)}${keys.map((k) => group(k, reasons[k], list.filter((e) => e.focus.includes(k)).length)).join("")}</div>
    <section class="focusList">${entries || '<div class="empty"><h3>' + t("当前没有待跟进事项") + "</h3><p>" + t("可前往我的任务查看全部进度。") + "</p>" + btn("view", t("我的任务"), "mine") + "</div>"}</section>
    ${visible.length > limit ? btn("more", t("加载更多")) : ""}`;
  $("#focusProject").onchange = (e) => {
    focusProject = e.target.value;
    limit = 30;
    focusView();
  };
}
function enhanceEditor(kind) {
  const recipient = $("#editor input[name=owner]");
  if (recipient) {
    const pid =
      $("#editor input[name=project]")?.value ||
      task($("#editor input[name=task]")?.value)?.project;
    const p = project(pid);
    if (p) initOwnerPicker(p);
  }
  if (["change", "create", "note"].includes(kind) && !workspace) {
    const field = $("#editor textarea[name=note]");
    field?.parentElement.insertAdjacentHTML(
      "afterend",
      btn("outline", t("插入交接提纲"), "", "plain outline"),
    );
  }
  for (const field of document.querySelectorAll(
    "#fields input[name=title], #fields textarea[name=note], #fields textarea[name=description], #fields textarea[data-evidence]",
  ))
    watchText(field);
  const body =
    $("#fields textarea[name=description]") ||
    (["create", "change", "note"].includes(kind) &&
      $("#fields textarea[name=note]"));
  if (body) setupFormatting(body);
}
function insertOutline() {
  const field = $("#editor textarea[name=note]");
  const outline = ["完成情况", "验证结果", "相关资料", "待解决问题", "下一步"]
    .map((key) => t(key) + "  ")
    .join("\n");
  if (field.readOnly) return;
  const start = field.value.length + (field.value ? 2 : 0);
  field.value += (field.value ? "\n\n" : "") + outline;
  field.dispatchEvent(new Event("input", { bubbles: true }));
  field.focus();
  field.setSelectionRange(
    start + outline.indexOf("\n"),
    start + outline.indexOf("\n"),
  );
  dialog.dataset.dirty = "1";
}
dialog.addEventListener("cancel", (e) => {
  if (busy || !leaveDraft()) e.preventDefault();
});
window.addEventListener("beforeunload", (e) => {
  if (dialog.open && (dialog.dataset.dirty || hasDiscussionDraft())) {
    e.preventDefault();
    e.returnValue = true;
  }
});

// Keep the published rows tied to their query and revision. A page may
// finish after a faster search, a Git refresh, or a switch to another view.
let pendingList,
  archivedRows = [];
function cancelList() {
  pendingList?.abort();
  pendingList = null;
  if (!busy) document.body.removeAttribute("aria-busy");
}
async function fetchList(kind, filters, offset, publish) {
  cancelList();
  const controller = (pendingList = new AbortController());
  document.body.setAttribute("aria-busy", "true");
  const target = $(kind === "archive-page" ? "#cards" : "#letters");
  if (!offset)
    target.innerHTML = `<p class="empty" role="status">${t("加载中…")}</p>`;
  try {
    const response = await fetch("/api", {
      method: "POST",
      headers: { "X-Board": token, "Content-Type": "application/json" },
      signal: controller.signal,
      body: JSON.stringify({
        kind,
        connection: data.connection,
        revision: data.revision,
        offset,
        ...filters,
      }),
    });
    const result = await response.json();
    if (controller !== pendingList) return;
    if (result.error || !response.ok)
      throw Error(result.error || t("同步失败"));
    publish(result);
    return true;
  } catch (err) {
    if (controller !== pendingList) return;
    if (!offset)
      target.innerHTML = `<p class="empty">${esc(serverMessage(err.message))}</p>`;
    toast(serverMessage(err.message));
  } finally {
    if (controller === pendingList) cancelList();
  }
}
function archivePage(append = false) {
  if (!append) archivedRows = [];
  return fetchList(
    "archive-page",
    { query, facet },
    archivedRows.length,
    (result) => {
      const pct = result.total
        ? Math.round((result.completed * 100) / result.total)
        : 0;
      $("#page .summary").innerHTML =
        `<progress value="${pct}" max="100"></progress><strong>${pct}%</strong> · ${t("已完成")} ${result.completed} / ${result.total}`;
      archivedRows.push(...result.items);
      if (append) {
        const more = $("#cards [data-op=more]");
        more.insertAdjacentHTML(
          "beforebegin",
          result.items.map(lanesState.card).join(""),
        );
        if (!result.more) more.remove();
      } else drawCards(result);
    },
  );
}
async function openArchivedTask(id) {
  view = "archive";
  filter = facet = "";
  query = "#" + id;
  panel = "board";
  await render();
  window.scrollTo(0, 0);
  if (view === "archive" && task(id)) await api("detail", { task: id });
}
function inbox() {
  $("#page").innerHTML =
    `<div class="between"><h1>${t("收件箱")}</h1><div class="row">${btn("alerts", t("提醒设置"))}${btn("message", t("发消息"), "", "primary")}</div></div>
    <div class="summary">${t("仅显示发给")} ${esc(data.me)} ${t("的消息。仓库读者可查看全部记录。")}</div>
    <div class="row tools mailTools">${projectFilter("mailProject", mailProject)}
    <input type="search" id="mailSearch" aria-label="${t("搜索发件人、任务或摘要")}" placeholder="${t("搜索发件人、任务或摘要")}" value="${esc(mailQuery)}">
    ${btn("archivedMail", archivedMail ? t("返回收件箱") : t("已归档消息"))}${btn("unread", unreadOnly ? t("查看全部") : t("只看未读"))}
    <span id="readPage"></span></div><div id="letters"></div>`;
  $("#mailProject").onchange = (e) => {
    mailProject = e.target.value;
    letters();
  };
  $("#mailSearch").oninput = (e) => {
    mailQuery = e.target.value;
    letters();
  };
  letters();
}
function visibleUnread() {
  return data.inbox
    .filter((e) => !e.read)
    .slice(0, 10000)
    .map((e) => e.id);
}
let moreLetters = false;
function applyReceipt(kind, ids) {
  if (pendingList) return letters();
  const changed = new Set(ids);
  if (kind === "read" && !unreadOnly) {
    for (const row of data.inbox) if (changed.has(row.id)) row.read = true;
  } else {
    data.inbox = data.inbox.filter((row) => !changed.has(row.id));
    if (!data.inbox.length && moreLetters) return letters();
  }
  drawLetters(moreLetters);
}
function letters(append = false) {
  if (!append) {
    data.inbox = [];
    $("#readPage").replaceChildren();
    $("#letters").replaceChildren();
  }
  return fetchList(
    "mail-page",
    {
      query: mailQuery,
      project: mailProject,
      filed: archivedMail,
      unread: unreadOnly,
    },
    append ? data.inbox.length : 0,
    (result) => {
      if (!append) data.inbox = [];
      data.inbox.push(...result.items);
      drawLetters(result.more, append ? result.items : null);
    },
  );
}
function drawLetters(more, extra = null) {
  moreLetters = more;
  const page = extra || data.inbox;
  const count = visibleUnread().length;
  $("#readPage").innerHTML = count
    ? btn("read", t("本页标为已读") + " (" + count + ")", "all", "plain")
    : "";
  const html =
    (page
      .map((e) => {
        const tid = e.task || e.id;
        const p = project(e.project);
        const label = e.discussion
          ? t(
              e.mentions?.includes(data.me)
                ? "提到了你"
                : e.reply_to
                  ? "回复了评论"
                  : "发表评论",
            )
          : e.accepts
            ? t("已确认接手")
            : e.assigned || e.request_acceptance
              ? t("任务分配")
              : e.stage
                ? stageLabel(p, e.stage)
                : t("追加上下文");
        const linked = e.task_title && p;
        const op = e.discussion
          ? "commentLink"
          : e.task_archived
            ? "archivedTask"
            : "task";
        const sender = e.author + " · " + e.by;
        const subject = linked ? e.task_title : sender;
        const action = linked
          ? t(e.discussion ? "查看评论" : "查看任务")
          : t("阅读全文");
        const meta = [
          linked && e.author,
          linked && p.name,
          e.attachment_count && t("上传附件") + " " + e.attachment_count,
        ]
          .filter(Boolean)
          .join(" · ");
        const title = action + " · " + subject;
        return `<article class="entry mailRow ${e.read ? "" : "unread"}">
          <div class="mailContent">
            <div class="mailSubject">
              <button type="button" class="plain" data-op="${linked ? op : "mail"}" data-id="${esc(linked && !e.discussion ? tid : e.id)}" title="${esc(title)}" aria-label="${esc(title)}">${esc(subject)}</button>
              ${linked ? `<small>${esc(label)}${e.task_archived ? " · " + t("已归档") : ""}</small>` : ""}
            </div>
            <div class="mailSnippet">
              ${meta ? `<span title="${esc(sender + (p ? " · " + p.name : ""))}">${esc(meta)}</span>` : ""}
              ${e.note ? `<button type="button" class="plain" data-op="mail" data-id="${esc(e.id)}" title="${t("阅读全文")}" aria-label="${t("阅读全文")} · ${esc(subject)}">${esc(e.note)}${e.truncated ? "…" : ""}</button>` : ""}
            </div>
          </div>
          <time datetime="${esc(e.at)}">${when(e)}</time>
          <div class="mailActions">
            ${e.read ? `<small>${t("已读")}</small>` : btn("read", t("标为已读"), e.id, "plain")}
            ${btn(e.archived ? "unfile" : "file", e.archived ? t("恢复消息") : t("归档消息"), e.id, "plain")}
          </div>
        </article>`;
      })
      .join("") || '<div class="empty">' + t("没有消息") + "</div>") +
    (more ? btn("more", t("加载更多")) : "");
  if (extra) $("#letters [data-op=more]").outerHTML = html;
  else $("#letters").innerHTML = html;
}

// Match Python len() rather than HTML maxlength, which counts UTF-16 units
// and silently drops the tail of a paste. Keep each draft local to its field.
function watchText(field) {
  const title = field.name === "title";
  const limit = title ? 120 : 30000;
  const panel = field.name === "note" && $("#deliveryPanel");
  const bar = document.createElement("div");
  bar.className = "textTools";
  bar.innerHTML = `<small role="status"></small><button type="button" class="plain undoPaste">${t("撤销粘贴")}</button><button type="button" class="plain convertText"></button><small class="textCount"></small>`;
  (field.closest("label") || field).after(bar);
  if (
    field.name === "note" &&
    bar.nextElementSibling?.classList.contains("outline")
  )
    bar.prepend(bar.nextElementSibling);
  const message = bar.querySelector("[role=status]"),
    count = bar.lastElementChild,
    undo = bar.querySelector(".undoPaste"),
    convert = bar.querySelector(".convertText");
  let paste = null,
    staged = null;
  function refresh() {
    const text = field.value;
    const n = Array.from(text).length;
    const over = n > limit;
    count.textContent = `${n} / ${limit}`;
    count.hidden =
      n < limit * 0.8 &&
      (title || !["note", "description"].includes(field.name));
    undo.hidden = !paste;
    const outline = bar.querySelector(".outline");
    if (outline) outline.hidden = !!paste || over;
    convert.hidden =
      !panel ||
      !(
        staged ||
        paste?.pending ||
        n >= 1000 ||
        text.includes("```") ||
        text.split("\n", 7).length > 6
      );
    convert.textContent = t(staged ? "撤销转换" : "转为附件");
    field.setAttribute("aria-invalid", String(over || !!paste?.pending));
    bar.classList.toggle("invalidText", over || !!paste?.pending);
    message.textContent = paste?.pending
      ? t("暂存的长文本，请转为附件或撤销粘贴")
      : over
        ? t(
            panel && !staged
              ? "超出字数限制，请缩短正文或转为附件"
              : "超出字数限制，请缩短内容",
          )
        : "";
    bar.hidden =
      count.hidden && undo.hidden && convert.hidden && !message.textContent;
  }
  function changed() {
    field.dispatchEvent(new Event("input", { bubbles: true }));
  }
  field.addEventListener("input", () => {
    paste = null;
    refresh();
  });
  if (!title)
    field.addEventListener("paste", (event) => {
      const raw = event.clipboardData?.getData("text/plain");
      if (
        !raw ||
        field.readOnly ||
        (raw.length < 1000 && raw.split("\n", 101).length < 101)
      )
        return;
      event.preventDefault();
      // Skip the browser's line-by-line rich editing path. Very large pastes
      // stay outside the textarea until the user explicitly chooses attachment.
      const previous = field.value;
      const pending =
        raw.length +
          previous.length -
          (field.selectionEnd - field.selectionStart) >
        120000;
      if (
        pending &&
        (!panel || staged || new Blob([raw]).size > 20 * 1024 * 1024)
      ) {
        bar.hidden = false;
        message.textContent = t(
          new Blob([raw]).size > 20 * 1024 * 1024
            ? "单文件上限为 20 MiB"
            : "超出字数限制，请缩短内容",
        );
        return;
      }
      const start = field.selectionStart,
        end = field.selectionEnd;
      if (pending) field.readOnly = true;
      else field.setRangeText(raw, start, end, "end");
      changed();
      paste = { previous, start, end, raw, pending };
      refresh();
    });
  undo.onclick = () => {
    const { previous, start, end } = paste;
    field.readOnly = false;
    field.value = previous;
    field.focus();
    field.setSelectionRange(start, end);
    changed();
  };
  convert.onclick = () => {
    if (staged) {
      const restore = staged;
      const same = field.value === restore.remaining;
      panel.textFile = null;
      staged = null;
      if (restore.pending) {
        // Do not discard edits made to the summary after conversion.
        if (same) field.value = restore.previous;
        field.readOnly = true;
        changed();
        paste = {
          ...restore,
          previous: field.value,
          start: same ? restore.start : field.value.length,
          end: same ? restore.end : field.value.length,
        };
        refresh();
      } else {
        field.value = same
          ? restore.original
          : field.value + (field.value ? "\n" : "") + restore.raw;
        changed();
        if (same && restore.previous !== undefined) {
          paste = restore;
          refresh();
        }
      }
    } else {
      const original = field.value;
      const raw = paste?.raw || original;
      const other = paste
        ? paste.previous.slice(0, paste.start) + paste.previous.slice(paste.end)
        : "";
      let name = "task-description.txt",
        i = 1;
      const names = new Set(selectedFiles().map((file) => file.name));
      while (names.has(name)) name = `task-description-${++i}.txt`;
      panel.textFile = new File([raw], name, { type: "text/plain" });
      const placeholder = t("详见附件") + " · " + name;
      staged = {
        ...paste,
        raw,
        original,
        remaining: other.trim() ? other : placeholder,
      };
      field.readOnly = false;
      field.value = staged.remaining;
      changed();
    }
    panel.dispatchEvent(new Event("input", { bubbles: true }));
  };
  refresh();
}
function validateTextFields(container) {
  const invalid = container.querySelector(
    'textarea[aria-invalid="true"], input[name=title][aria-invalid="true"]',
  );
  if (!invalid) return true;
  const fold = invalid.closest("details");
  if (fold) fold.open = true;
  invalid.focus();
  invalid.scrollIntoView({ block: "center" });
  return false;
}
