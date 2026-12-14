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
  incoming: "等我接手",
  overdue: "已逾期",
  today: "今天到期",
  blocked: "受阻",
  soon: "未来三天到期",
  waiting: "等对方接手",
};
function projectFilter(id, selected) {
  return `<select id="${id}" aria-label="${t("按项目筛选")}">${opt("", t("全部项目"), selected) + data.projects.map((p) => opt(p.id, p.name, selected)).join("")}</select>`;
}
function focusView() {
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
    .slice(0, limit)
    .map((e) => {
      const p = projects.get(e.project);
      const h = e.handoff;
      const waiting = e.focus.includes("waiting");
      const relation = e.blocked_by
        .map((i) => tasks.get(i)?.title || taskName(e, i))
        .join(" · ");
      const context =
        e.pending_acceptance && h.summary ? h.summary : e.latest.note;
      const contact = waiting
        ? t("交给") + " " + e.owner
        : e.focus.includes("incoming")
          ? t("来自") + " " + h.by
          : stageLabel(p, e.stage);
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
  $("#page").innerHTML =
    `<div class="between"><h1>${t("工作台")}</h1>${projectFilter("focusProject", focusProject)}</div>
    <p class="summary">${esc(data.today)} · ${t("仅显示需要你跟进的事项，含你转出的待确认任务。")}</p>
    <div class="focusFilters row">${group("", "全部", list.length)}${keys.map((k) => group(k, reasons[k], list.filter((e) => e.focus.includes(k)).length)).join("")}</div>
    <section class="focusList">${entries || '<div class="empty"><h3>' + t("当前没有待跟进事项") + "</h3><p>" + t("可前往我的任务查看全部进度。") + "</p>" + btn("view", t("我的任务"), "mine") + "</div>"}</section>
    ${visible.length > limit ? btn("more", t("加载更多")) : ""}`;
  $("#focusProject").onchange = (e) => {
    focusProject = e.target.value;
    limit = 30;
    focusView();
  };
}
function assignmentPanel(card, p) {
  const h = card.handoff;
  if (!h || card.conflict || (!h.accepted_at && !card.pending_acceptance))
    return "";
  const accepted = Boolean(h.accepted_at);
  const mine = card.owner === data.me;
  const action =
    !accepted && mine && writable(p)
      ? btn("accept", t("确认接手"), card.id, "primary")
      : "";
  const status = accepted
    ? t("已确认接手") + " · " + when({ at: h.accepted_at })
    : t("待接手");
  return `<div class="handoff"><div class="between"><strong>${esc(status)}</strong>${action}</div>
   <small>${esc(h.by)} → ${esc(card.owner)}</small>
   ${h.summary && h.id !== card.id ? "<p>" + esc(h.summary) + "</p>" : ""}
   ${action ? "<small>" + t("确认后会通知交接人和创建者，任务阶段保持不变。") + "</small>" : ""}</div>`;
}
function enhanceEditor(kind) {
  const recipient = $("#editor input[name=owner]");
  if (recipient) {
    const pid =
      $("#editor input[name=project]")?.value ||
      task($("#editor input[name=task]")?.value)?.project;
    const p = project(pid);
    if (p) {
      const options = new Set([p.creator, data.me, ...Object.keys(p.members)]);
      for (const card of data.tasks)
        if (card.project === pid && card.owner) options.add(card.owner);
      const list = document.createElement("datalist");
      list.id = "teamEmails";
      for (const email of options) {
        const role =
          email === p.creator ? "owner" : p.members[email] || p.default_role;
        if (role !== "viewer") list.append(new Option(roleLabel(role), email));
      }
      recipient.after(list);
      recipient.setAttribute("list", list.id);
    }
  }
  if (["change", "create", "note"].includes(kind)) {
    const field = $("#editor textarea[name=note]");
    field?.parentElement.insertAdjacentHTML(
      "afterend",
      btn("outline", t("插入交接提纲"), "", "plain outline"),
    );
  }
}
function insertOutline() {
  const field = $("#editor textarea[name=note]");
  const outline = ["完成情况", "验证结果", "相关资料", "待解决问题", "下一步"]
    .map((key) => t(key) + "  ")
    .join("\n");
  if (field.value.length + outline.length + 2 > field.maxLength) return;
  const start = field.value.length + (field.value ? 2 : 0);
  field.value += (field.value ? "\n\n" : "") + outline;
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

function filteredMail() {
  const q = mailQuery.trim().toLowerCase();
  return data.inbox.filter(
    (e) =>
      e.archived === archivedMail &&
      (!unreadOnly || !e.read) &&
      (!mailProject || e.project === mailProject) &&
      (!q ||
        [e.author, e.by, e.task_title, e.note, e.task || e.id]
          .join(" ")
          .toLowerCase()
          .includes(q)),
  );
}
async function openArchivedTask(id) {
  view = "archive";
  filter = facet = query = "";
  panel = "board";
  limit = 30;
  await api("show");
  if (task(id)) await api("detail", { task: id });
}
function inbox() {
  $("#page").innerHTML =
    `<div class="between"><h1>${t("收件箱")}</h1>${btn("message", t("发消息"), "", "primary")}</div>
    <div class="summary">${t("仅显示发给")} ${esc(data.me)} ${t("的消息。仓库读者可查看全部记录。")}</div>
    <div class="row tools">${projectFilter("mailProject", mailProject)}
    <input type="search" id="mailSearch" placeholder="${t("搜索发件人、任务或摘要")}" value="${esc(mailQuery)}">
    ${btn("archivedMail", archivedMail ? t("返回收件箱") : t("已归档消息"))}${btn("unread", unreadOnly ? t("查看全部") : t("只看未读"))}
    <span id="readPage"></span></div><div id="letters"></div>`;
  $("#mailProject").onchange = (e) => {
    mailProject = e.target.value;
    limit = 30;
    letters();
  };
  $("#mailSearch").oninput = (e) => {
    mailQuery = e.target.value;
    limit = 30;
    letters();
  };
  letters();
}
function letters() {
  const items = filteredMail();
  const page = items.slice(0, limit);
  const count = page.filter((e) => !e.read).length;
  $("#readPage").innerHTML = count
    ? btn("read", t("本页标为已读") + " (" + count + ")", "all", "plain")
    : "";
  $("#letters").innerHTML =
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
            : e.request_acceptance
              ? t("交接请求")
              : e.stage
                ? stageLabel(p, e.stage)
                : t("追加上下文");
        const linked = e.task_title && p;
        return `<article class="entry ${e.read ? "" : "unread"}"><div class="between"><strong>${esc(e.author)} · ${esc(e.by)}</strong><small>${when(e)}</small></div>
      ${linked ? `<h3>${esc(p.name)} / ${esc(e.task_title)} · ${esc(label)} ${e.task_archived ? " · " + t("已归档") : ""}</h3>` : ""}
      ${e.attachment_count ? `<small>${t("上传附件")} · ${e.attachment_count}</small>` : ""}
      <p>${esc(e.note)}</p><div class="row">
      ${linked && e.discussion ? btn("commentLink", t("查看评论"), e.id) : linked ? btn(e.task_archived ? "archivedTask" : "task", t("查看任务"), tid) : ""}
      ${e.truncated ? btn("mail", t("阅读全文"), e.id) : ""}
      ${btn(e.archived ? "unfile" : "file", e.archived ? t("恢复消息") : t("归档消息"), e.id)}
      ${e.read ? t("已读") : btn("read", t("标为已读"), e.id)}</div></article>`;
      })
      .join("") || '<div class="empty">' + t("没有消息") + "</div>") +
    (items.length > limit ? btn("more", t("加载更多")) : "");
}
