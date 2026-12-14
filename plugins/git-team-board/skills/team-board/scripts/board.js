const $ = (s) => document.querySelector(s);
const esc = (v) =>
  String(v ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
const token = location.hash.slice(1);
const icons = {
  box: "M3 5h18v14H3z M3 13h5l2 3h4l2-3h5",
  mine: "M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M4 21v-2a8 5 0 0 1 16 0v2",
  project: "M3 5h7l2 3h9v11H3z",
  branch:
    "M6 3v12 M9 18q9 0 9-9 M9 18a3 3 0 1 1-6 0 3 3 0 1 1 6 0 M21 6a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
  settings: "M3 7h4m4 0h10M3 17h10m4 0h4M7 5h4v4H7zM13 15h4v4h-4z",
};
const icon = (k) =>
  `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${icons[k]}"/></svg>`;
const btn = (op, label, id = "", cls = "") =>
  `<button type="button" class="${cls}" data-op="${op}" data-id="${esc(id)}">${label}</button>`;
const opt = (value, label, selected) =>
  `<option value="${esc(value)}" ${selected === value ? "selected" : ""}>${esc(label)}</option>`;
const input = (label, name, value = "", attrs = "") =>
  `<label>${label}<input name="${name}" value="${esc(value)}" ${attrs}></label>`;
const when = (e) =>
  new Date(e.at).toLocaleString("zh-CN", {
    month: "numeric",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
const avatar = (s) =>
  `<span class="avatar">${esc((s || "·").slice(0, 1).toUpperCase())}</span>`;
const person = (s) =>
  `<div class="person" title="${esc(s)}">${avatar(s)}<span class="mail">${esc(s.split("@")[0] || "待认领")}</span></div>`;
const dialog = $("dialog");
let archivedMail = false,
  limit = 30;
let data,
  view = "",
  filter = "",
  query = "",
  unreadOnly = false,
  timer,
  busy = false;
const project = (id) => data.projects.find((p) => p.id === id);
const task = (id) => data.tasks.find((t) => t.id === id);
const mine = (t) => t.heads.some((e) => e.owner === data.me);
const done = (t) => !t.conflict && t.stage === project(t.project).stages.at(-1);
function toast(text) {
  $("#toast").textContent = text;
  clearTimeout(timer);
  timer = setTimeout(() => ($("#toast").textContent = ""), 4000);
}
let polling = false,
  timerSync,
  failures = 0,
  generation = 0;
function schedule(delay = 5000 * 2 ** Math.min(failures, 3)) {
  clearTimeout(timerSync);
  if (data?.me) timerSync = setTimeout(() => sync(false), delay);
}
function showSync(synced, message = "") {
  const status = $("#status");
  status.classList.toggle("warn", synced === false);
  status.title = message;
  if (!data?.me) status.textContent = "未配置仓库";
  else if (synced === false)
    status.textContent = data.pending
      ? "已保存到本地 · 待重试"
      : "连接失败 · 待重试";
  else if (data.pending) status.textContent = "等待同步";
  else if (synced)
    status.textContent = data.revision
      ? "已同步 · " + new Date().toLocaleTimeString("zh-CN", { hour12: false })
      : "已连接 · 首次保存将创建分支";
  else status.textContent = "正在检查远端";
}
async function sync(manual) {
  if (!data?.me) return configure();
  if (polling || busy || (!manual && document.hidden)) return schedule();
  const start = generation,
    archive = view === "archive";
  polling = true;
  const button = $('[data-op="sync"]');
  button.disabled = true;
  if (manual) $("#status").textContent = "正在同步…";
  try {
    const response = await fetch("/api", {
      method: "POST",
      headers: { "X-Board": token, "Content-Type": "application/json" },
      body: JSON.stringify({
        kind: "sync",
        connection: data.connection,
        revision: data.revision,
        pending: data.pending,
        archives: archive,
      }),
    });
    const result = await response.json();
    if (generation !== start || busy || archive !== (view === "archive"))
      return;
    if (result.error || !response.ok) throw Error(result.error || "同步失败");
    failures = result.synced ? 0 : failures + 1;
    if (result.board) {
      const changed = result.board.revision !== data.revision;
      // Keep the card's original state heads while its draft is open.
      if (changed && (dialog.open || document.activeElement?.id === "search")) {
        $("#status").textContent = "收到更新 · 编辑结束后刷新";
        return;
      }
      data = result.board;
      if (!view) view = data.projects[0]?.id || "";
      if (changed) render();
    }
    showSync(result.synced, result.message);
    if (manual) toast(result.message);
  } catch (e) {
    if (generation === start) {
      failures++;
      showSync(false, e.message);
      if (manual) toast(e.message);
    }
  } finally {
    button.disabled = false;
    polling = false;
    schedule();
  }
}
document.addEventListener("visibilitychange", () => {
  if (!document.hidden) schedule(0);
});
window.addEventListener("online", () => schedule(0));
dialog.addEventListener("close", () => {
  if (!busy && $("#status").textContent.includes("收到更新")) schedule(0);
});
async function api(kind, fields = {}) {
  if (busy) return;
  busy = true;
  generation++;
  const saving = !["show", "detail", "mail", "configure"].includes(kind);
  if (saving) {
    $("#status").textContent = "正在保存并同步…";
    if (dialog.open) $("#error").textContent = "正在保存并同步…";
  }
  document.body.setAttribute("aria-busy", "true");
  try {
    const response = await fetch("/api", {
      method: "POST",
      headers: { "X-Board": token, "Content-Type": "application/json" },
      body: JSON.stringify({
        kind,
        archives: view === "archive",
        revision: data?.revision,
        connection: data?.connection,
        ...fields,
      }),
    });
    if (response.status === 403) throw Error("请从 Codex 重新打开看板");
    const result = await response.json();
    if (result.error) throw Error(result.error);
    if (kind === "detail") return details(fields.task, result.history);
    if (kind === "mail")
      return (
        modal("消息全文", '<p class="bodytext"></p>', "dismiss", "关闭"),
        ($(".bodytext").textContent = result.body)
      );
    if (dialog.open) dialog.close();
    if (data && data.connection !== result.board.connection) {
      view = "";
      query = filter = "";
    }
    data = result.board;
    if (kind === "project") view = result.id;
    if (!view) view = data.projects[0]?.id || "";
    render();
    if (result.synced !== undefined)
      failures = result.synced ? 0 : failures + 1;
    if (kind === "configure" || kind === "show") failures = 0;
    showSync(result.synced, result.message);
    schedule(result.synced === undefined ? 0 : undefined);
    if (result.message) toast(result.message);
    if (!data.me) configure();
  } catch (e) {
    if (saving) $("#status").textContent = "请核对保存结果";
    schedule(0);
    if (dialog.open) $("#error").textContent = e.message;
    else toast(e.message);
  } finally {
    busy = false;
    document.body.removeAttribute("aria-busy");
  }
}
function render() {
  const c = data.config;
  const nav = (id, k, text, n) =>
    btn(
      "view",
      icon(k) + `<span>${esc(text)}</span><b>${n || ""}</b>`,
      id,
      view === id ? "active" : "",
    );
  $("#nav").innerHTML =
    nav(
      "mine",
      "mine",
      "我的任务",
      data.tasks.filter((t) => mine(t) && !done(t)).length,
    ) +
    nav(
      "inbox",
      "box",
      "收件箱",
      data.inbox.filter((e) => !e.read && !e.archived).length,
    ) +
    nav("archive", "project", "归档任务", 0) +
    `<div class="between">团队项目 ${btn("project", "＋", "", "plain")}</div>` +
    data.projects
      .map((p) =>
        nav(
          p.id,
          "project",
          p.name,
          data.tasks.filter((t) => t.project === p.id).length,
        ),
      )
      .join("");
  $("#account").innerHTML =
    btn("configure", icon("settings") + "仓库设置") +
    `<div class="person">${avatar(c.name)}<div>${esc(c.name)}<br><small>${esc(c.email)}</small></div></div>`;
  $("#branch").innerHTML =
    icon("branch") +
    esc(
      c.url
        .split(/[/:]/)
        .filter(Boolean)
        .at(-1)
        ?.replace(/\.git$/, "") || "未连接",
    ) +
    " / " +
    esc(c.branch);
  const p = project(view),
    page = $("#page");
  if (view === "inbox") return inbox();
  if (!p && view !== "mine" && view !== "archive") {
    page.innerHTML = `<div class="empty"><h2>开始团队协作</h2><p>看板会自动同步。创建第一个项目即可开始。</p>
    ${btn("project", "新建项目", "", "primary")}</div>`;
    return;
  }
  const list = data.tasks.filter(visible);
  const completed = list.filter(done).length,
    pct = list.length ? Math.round((100 * completed) / list.length) : 0;
  const owners = [
    ...new Set(
      list.flatMap((t) => t.heads.map((h) => h.owner)).filter(Boolean),
    ),
  ].sort();
  const conflicts = data.tasks.filter((t) => t.conflict);
  page.innerHTML = `<div class="between"><h1>${esc(p?.name || (view === "archive" ? "归档任务" : "我的任务"))}</h1>${p ? btn("create", "＋ 新建任务", "", "primary") : btn("project", "＋ 新建项目")}</div>
  <div class="row summary"><progress value="${pct}" max="100"></progress><strong>${pct}%</strong> · 已完成 ${completed} / ${list.length}
  ${conflicts.length ? btn("task", "有 " + conflicts.length + " 项冲突待确认", conflicts[0].id, "warn") : ""}</div>
  <div class="between tools">
  ${
    p
      ? `<div class="segment">${[
          ["", "全部任务"],
          ["mine", "只看我的"],
          ["none", "待认领"],
        ]
          .map(([v, l]) => btn("filter", l, v, filter === v ? "active" : ""))
          .join("")}</div>`
      : "跨项目任务"
  }
  <div class="row">${p ? `<select aria-label="负责人筛选" id="owner">${opt("", "全部负责人", "") + owners.map((o) => opt(o, o, filter)).join("")}</select>` : ""}
  <input type="search" id="search" placeholder="搜索任务或最新摘要" value="${esc(query)}"></div></div><div id="cards"></div>`;
  $("#search").oninput = (e) => {
    query = e.target.value;
    cards();
  };
  if (p)
    $("#owner").onchange = (e) => {
      filter = e.target.value;
      render();
    };
  cards();
}
function visible(t) {
  if (view === "archive") return Boolean(t.archived);
  return !t.archived && (view === "mine" ? mine(t) : t.project === view);
}
function cards() {
  const p = project(view);
  const list = data.tasks.filter(
    (t) =>
      visible(t) &&
      (!filter ||
        (filter === "mine"
          ? mine(t)
          : t.heads.some(
              (h) => h.owner === (filter === "none" ? "" : filter),
            ))) &&
      [t.id, t.title, t.latest.note, project(t.project).name, t.archived]
        .join(" ")
        .toLowerCase()
        .includes(query.toLowerCase()),
  );
  const card = (t) => {
    const latest = t.latest;
    return btn(
      "task",
      `<div class="between"><span class="mono">#${t.id.slice(0, 6)}</span><small>${when(latest)}</small></div>
    ${t.conflict ? '<strong class="warn">需确认并发修改</strong>' : ""}
    ${!p ? `<small>${esc(project(t.project).name) + " " + esc(t.archived)} · ${esc(t.stage)}</small>` : ""}
    <h3>${esc(t.title)}</h3><p>${esc(latest.note || "暂无上下文")}</p>
    <div class="between">${person(t.owner)}<small>${t.count} 条记录</small></div>`,
      t.id,
      "card",
    );
  };
  const columns = p
    ? p.stages
    : view === "archive"
      ? ["已归档"]
      : ["待处理", "已完成"];
  $("#cards").innerHTML =
    '<div class="lanes">' +
    columns
      .map((name, i) => {
        const items = list.filter((t) =>
          p ? t.stage === name : view === "archive" || done(t) === Boolean(i),
        );
        return `<section class="lane"><div class="between"><div class="row"><i class="dot"></i>${esc(name)}</div><span class="count">${items.length}</span></div>
    ${items.slice(0, limit).map(card).join("") + (items.length > limit ? btn("more", "加载更多") : "") || '<div class="empty">暂无任务</div>'}</section>`;
      })
      .join("") +
    "</div>";
}
function inbox() {
  const items = data.inbox.filter(
    (e) => e.archived === archivedMail && (!unreadOnly || !e.read),
  );
  $("#page").innerHTML =
    `<div class="between"><h1>收件箱</h1>${btn("message", "发消息", "", "primary")}</div>
  <div class="summary">仅显示发给 ${esc(data.me)} 的消息。仓库读者可查看全部记录。</div>
  <div class="row tools">${btn("archivedMail", archivedMail ? "返回收件箱" : "已归档消息")}${btn("unread", unreadOnly ? "查看全部" : "只看未读")}${data.inbox.some((e) => !e.read) ? btn("read", "全部标为已读", "all") : ""}</div>` +
    (items
      .slice(0, limit)
      .map((e) => {
        const t = task(e.task || e.id);
        return `<article class="entry ${e.read ? "" : "unread"}"><div class="between"><strong>${esc(e.author)} · ${esc(e.by)}</strong><small>${when(e)}</small></div>
    ${t ? `<h3>${esc(t.title)} · ${esc(e.stage || "追加上下文")} ${esc(e.owner)}</h3>` : ""}
    <p>${esc(e.note)}</p><div class="row">${t ? btn("task", "查看任务", t.id) : ""}${e.truncated ? btn("mail", "阅读全文", e.id) : ""}${btn(e.archived ? "unfile" : "file", e.archived ? "恢复消息" : "归档消息", e.id)}${e.read ? "已读" : btn("read", "标为已读", e.id)}</div></article>`;
      })
      .join("") || '<div class="empty">没有消息</div>') +
    (items.length > limit ? btn("more", "加载更多") : "");
}
function modal(title, fields, kind, label, extra = "") {
  $("#heading").textContent = title;
  $("#fields").innerHTML = fields;
  $("#error").textContent = "";
  $("#actions").innerHTML =
    extra + `<button class="primary" value="${kind}">${label}</button>`;
  dialog.showModal();
}
function configure() {
  const c = data.config;
  modal(
    "仓库设置",
    input(
      "项目管理仓库",
      "url",
      c.url,
      'required autocomplete="off" spellcheck="false" placeholder="https://… 或 git@…"',
    ) +
      "<small>支持 HTTPS（含令牌）、SSH、主机别名、HTTP、git://、file:// 和绝对路径。令牌转存到系统凭据管理器。</small>" +
      input("看板专用分支", "branch", c.branch, "required") +
      input("显示名", "name", c.name, "required") +
      input("通知邮箱", "email", c.email, "type=email required") +
      "<small>使用同一仓库和分支即可协作。切换后原仓库未推送的内容仍保存在本机。</small>",
    "configure",
    "保存设置",
  );
  const url = $('input[name="url"]');
  url.addEventListener("input", () => {
    url.type = /https?:\/\/[^/\s]*@/i.test(url.value) ? "password" : "text";
    url.autocomplete = "new-password";
  });
}
const note = (label, required = true) =>
  `<label>${label}<textarea name="note" maxlength="30000" ${required ? "required" : ""} placeholder="记录结果、关键决定、代码或文档位置、验证情况和下一步"></textarea></label>`;
const notify = () => input("额外通知（多个邮箱用逗号分隔）", "notify");
const owner = (email = "") =>
  input("负责人邮箱（留空可认领）", "owner", email, "type=email") +
  btn("claim", "分给我", "", "plain");
function details(id, records) {
  const t = task(id),
    p = project(t.project);
  const history = records
    .slice()
    .reverse()
    .map(
      (
        e,
      ) => `<div class="record"><small>${esc(e.author)} · ${esc(e.by)} · ${when(e)}</small>
  <div>${e.stage ? (e.kind === "archive" ? "归档 · " : e.kind === "restore" ? "恢复 · " : "") + esc(e.stage) + " · " + esc(e.owner || "待认领") : "追加上下文"}</div><p>${esc(e.note)}</p></div>`,
    )
    .join("");
  const conflict = t.conflict
    ? `<div class="warn">多人同时修改，请核对后确认阶段和负责人。${t.heads.map((e) => `<p>${esc(e.author)} → ${esc(e.stage)} · ${esc(e.owner || "待认领")}</p>`).join("")}</div>`
    : "";
  const canEdit = t.creator === data.me || mine(t);
  const claimable = !t.owner && !t.conflict && !t.archived;
  const title = `<small>${esc(p.name)} · #${id}</small><input type="hidden" name="task" value="${id}"><div class="timeline">${history}</div>${conflict}`;
  const info = "<small>仓库成员可读。自动通知任务创建者和相关负责人。</small>";
  if (t.archived) {
    if (!canEdit) return modal(t.title, title, "dismiss", "关闭");
    return modal(t.title, title + note("恢复原因"), "restore", "恢复任务");
  }
  if (!canEdit && !claimable)
    return modal(
      t.title,
      title + note("交接上下文") + notify() + info,
      "note",
      "追加上下文",
    );
  const archive =
    canEdit && !t.conflict ? '<button value="archive">归档任务</button>' : "";
  modal(
    t.title,
    title +
      `<label>进度阶段<select name="stage">${p.stages.map((s) => opt(s, s, t.stage)).join("")}</select></label>` +
      (canEdit ? owner(t.owner) : "") +
      note("交接上下文") +
      notify() +
      info,
    "change",
    t.conflict ? "确认并合并" : canEdit ? "更新任务" : "认领任务",
    archive + '<button value="note">仅追加上下文</button>',
  );
}
$("form").onsubmit = (e) => {
  e.preventDefault();
  const fields = Object.fromEntries(new FormData(e.target));
  const kind = e.submitter?.value || $("#actions .primary").value;
  if (kind === "dismiss") return dialog.close();
  if (fields.stages) fields.stages = fields.stages.split(/[,，]/);
  if ("notify" in fields)
    fields.notify = fields.notify.split(/[,，\s]+/).filter(Boolean);
  if (fields.task) {
    const t = task(fields.task);
    fields.expected = t.heads.map((h) => h.id);
    if (kind === "change" && !("owner" in fields)) fields.owner = data.me;
    if (
      ["note", "archive"].includes(kind) &&
      ((fields.stage ?? t.stage) !== t.stage ||
        (fields.owner ?? t.owner) !== t.owner)
    ) {
      $("#error").textContent = "阶段或负责人已修改，请先保存任务更新。";
      return;
    }
    if (
      kind === "archive" &&
      !confirm("归档后任务会移出当前项目，可在归档任务里恢复。确认归档？")
    )
      return;
    if (
      kind === "change" &&
      t.conflict &&
      !confirm(
        "确认将双方变更合并为 " +
          fields.stage +
          " · " +
          (fields.owner || "待认领") +
          "？",
      )
    )
      return;
  }
  api(kind, fields);
};
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-op]");
  if (!b || busy) return;
  const { op, id } = b.dataset;
  if (!data.me && !["configure", "close", "show"].includes(op))
    return configure();
  switch (op) {
    case "close":
      dialog.close();
      break;
    case "configure":
      configure();
      break;
    case "claim":
      $('[name="owner"]').value = data.me;
      break;
    case "view":
      view = id;
      filter = query = "";
      limit = 30;
      if (id === "archive") api("show");
      else render();
      break;
    case "more":
      limit += 30;
      view === "inbox" ? inbox() : cards();
      break;
    case "archivedMail":
      archivedMail = !archivedMail;
      inbox();
      break;
    case "file":
    case "unfile":
    case "mail":
      api(op, { message: id });
      break;
    case "filter":
      filter = id;
      render();
      break;
    case "project":
      modal(
        "新建项目",
        input("项目名称", "name", "", "required maxlength=120") +
          input(
            "阶段（用逗号分隔）",
            "stages",
            "待办, 进行中, 待验收, 已完成",
            "required",
          ) +
          "<small>第一列接收新任务，最后一列计入完成率。</small>",
        "project",
        "创建项目",
      );
      break;
    case "create":
      modal(
        "新建任务",
        `<input type="hidden" name="project" value="${view}">` +
          input("任务标题", "title", "", "required maxlength=120") +
          owner() +
          note("背景与验收标准", false) +
          notify(),
        "create",
        "创建任务",
      );
      break;
    case "task":
      api("detail", { task: id });
      break;
    case "message":
      modal(
        "发消息",
        input("收件人邮箱（可用逗号分隔）", "notify", "", "required") +
          note("消息内容") +
          "<small>发送后自动同步，仓库读者可见。</small>",
        "message",
        "发送消息",
      );
      break;
    case "read":
      api("read", { message: id });
      break;
    case "unread":
      unreadOnly = !unreadOnly;
      inbox();
      break;
    case "sync":
      sync(true);
      break;
    default:
      api(op);
  }
});
api("show");
