const $ = (s) => document.querySelector(s);
const esc = (v) =>
  String(v ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
const token = location.hash.slice(1);
const icons = {
  copy: "M9 8h11v13H9zM5 16H4V3h11v1",
  find: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0M15 15l6 6",
  newFolder: "M2 6V4h7l3 3h10v13H2V6M9 13h6m-3-3v6",
  upload: "M4 15v5h16v-5M12 16V3M6 9l6-6 6 6",
  compact: "M3 4h18M3 9h18M3 14h18M3 19h18",
  standard: "M3 4h18v6H3zM3 14h18v6H3z",
  focus: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 17l2 2 5-5",
  box: "M3 5h18v14H3z M3 13h5l2 3h4l2-3h5",
  mine: "M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M4 21v-2a8 5 0 0 1 16 0v2",
  project: "M3 5h7l2 3h9v11H3z",
  branch:
    "M6 3v12 M9 18q9 0 9-9 M9 18a3 3 0 1 1-6 0 3 3 0 1 1 6 0 M21 6a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
  settings: "M3 7h4m4 0h10M3 17h10m4 0h4M7 5h4v4H7zM13 15h4v4h-4z",
};
const icon = (k) =>
  `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${icons[k]}"/></svg>`;
const btn = (op, label, id = "", cls = "", draggable = false) =>
  `<button type="button" class="${cls}" ${draggable ? 'draggable="true"' : ""} data-op="${op}" data-id="${esc(id)}">${label}</button>`;
const opt = (value, label, selected) =>
  `<option value="${esc(value)}" ${selected === value ? "selected" : ""}>${esc(label)}</option>`;
const input = (label, name, value = "", attrs = "") =>
  `<label>${label}<input name="${name}" value="${esc(value)}" ${attrs}></label>`;
const when = (e) =>
  new Date(e.at).toLocaleString(locale, {
    month: "numeric",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
const avatar = (s) =>
  `<span class="avatar">${esc((s || "·").slice(0, 1).toUpperCase())}</span>`;
function person(card) {
  const email = card.owner;
  const label = memberName(project(card.project), email) || email.split("@")[0];
  return `<div class="person" title="${esc(email)}">${avatar(label)}<span class="mail">${esc(label || ui("待认领"))}</span></div>`;
}
const dialog = $("#editor");
let archivedMail = false,
  limit = 30;
let data,
  view = "",
  filter = "",
  query = "",
  unreadOnly = false,
  timer,
  busy = false;
let projectsById, indexedProjects;
function project(id) {
  if (indexedProjects !== data.projects) {
    indexedProjects = data.projects;
    projectsById = new Map(data.projects.map((p) => [p.id, p]));
  }
  return projectsById.get(id);
}
const task = (id) =>
  archivedRows.find((t) => t.id === id) || data.tasks.find((t) => t.id === id);
const mine = (t) => t.heads.some((e) => e.owner === data.me);
const done = (card) => card.completed;
function toast(text, source = "") {
  $("#toast").dataset.source = source;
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
  status.title = serverMessage(message);
  if (!data?.me) status.textContent = ui("未配置仓库");
  else if (synced === false)
    status.textContent = data.pending
      ? ui("已保存到本地 · 待重试")
      : ui("连接失败 · 待重试");
  else if (data.pending) status.textContent = ui("等待同步");
  else if (synced)
    status.textContent = data.revision
      ? ui("已同步") +
        " · " +
        new Date().toLocaleTimeString(locale, { hour12: false })
      : ui("已连接 · 首次保存将创建分支");
  else status.textContent = ui("正在检查远端");
  if (synced && !data.pending && !conflictCount && profileHint()) {
    status.classList.add("warn");
    status.title = profileHint();
    status.textContent = ui("已同步") + " · " + ui("成员信息待核对");
  }
  if (synced && !data.pending && conflictCount) {
    status.classList.add("warn");
    status.textContent =
      ui("已同步") + " · " + conflictCount + " " + ui("项冲突待确认");
  }
}
async function sync(manual) {
  if (!data?.me) return configure();
  if (polling || busy || cardDrag) return schedule();
  if (!manual && document.hidden) {
    if (desktopPolling) await checkHiddenAlerts();
    return schedule(document.hidden ? 30000 : 0);
  }
  const connection = data.connection;
  const start = generation,
    archive = view === "archive";
  polling = true;
  const button = $('[data-op="sync"]');
  button.disabled = true;
  if (manual) $("#status").textContent = ui("正在同步…");
  try {
    const response = await fetch("/api", {
      method: "POST",
      headers: { "X-Board": token, "Content-Type": "application/json" },
      body: JSON.stringify({
        kind: "sync",
        today: data.today,
        alerts: "visible",
        lang: locale,
        density: data.density,
        localName: data.config.name,
        connection: data.connection,
        revision: data.revision,
        pending: data.pending,
        paged: true,
      }),
    });
    const result = await response.json();
    receiveNotice(result.alerts, connection);
    if (
      generation !== start ||
      busy ||
      cardDrag ||
      archive !== (view === "archive")
    )
      return;
    if (result.error || !response.ok)
      throw Error(result.error || ui("同步失败"));
    failures = result.synced ? 0 : failures + 1;
    if (result.board) {
      const changed =
        result.board.revision !== data.revision ||
        result.board.today !== data.today ||
        result.board.config.name !== data.config.name ||
        result.board.density !== data.density;
      if (
        changed &&
        dialog.open &&
        workspace &&
        !workspace.reading &&
        !workspace.card.archived
      ) {
        await receiveUpdates(result.board, start);
        return;
      }
      if (changed && $("#memberQuery")?.composing) {
        $("#memberQuery").waiting = true;
        return;
      }
      // Keep the card's original state heads while its draft is open.
      if (
        changed &&
        (dialog.open ||
          $("#preview").open ||
          (document.activeElement?.type === "search" &&
            document.activeElement.id !== "memberQuery"))
      ) {
        $("#status").textContent = ui("收到更新 · 编辑结束后刷新");
        return;
      }
      if (changed) {
        data = result.board;
        if (!view) view = data.projects[0]?.id || "";
        render();
      } else {
        data.pending = result.board.pending;
      }
    }
    showSync(result.synced, result.message);
    if (manual) toast(serverMessage(result.message));
  } catch (e) {
    if (generation === start) {
      failures++;
      showSync(false, e.message);
      if (manual) toast(serverMessage(e.message));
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
  if (!dialog.open) resetWorkspace();
  if (!busy && $("#status").textContent.includes(ui("收到更新"))) schedule(0);
});
async function api(kind, fields = {}, notice = null) {
  if (busy) return;
  busy = true;
  generation++;
  const discussing = ["comment", "edit-comment", "withdraw", "react"].includes(
    kind,
  );
  const saving = ![
    "show",
    "detail",
    "mail",
    "configure",
    "language",
    "density",
    "pin",
  ].includes(kind);
  if (saving) {
    $("#status").textContent = ui("正在保存并同步…");
    if (discussing) $("#discussionError").textContent = ui("正在保存并同步…");
    else if (dialog.open) $("#error").textContent = ui("正在保存并同步…");
  }
  document.body.setAttribute("aria-busy", "true");
  try {
    const response = await fetch("/api", {
      method: "POST",
      headers: { "X-Board": token, "Content-Type": "application/json" },
      body: JSON.stringify({
        kind,
        opening: kind === "detail",
        paged: true,
        archives: kind === "detail" && view === "archive",
        revision: data?.revision,
        connection: data?.connection,
        ...fields,
      }),
    });
    if (response.status === 413)
      throw Error(ui("交付内容过大，请减少附件或说明。"));
    if (response.status === 403) throw Error(ui("请从 Codex 重新打开看板"));
    const result = await response.json();
    if (result.error) throw Error(result.error);
    if (kind === "pin") {
      data.pins = result.pins;
      drawProjects();
      $("#projectList").scrollTop = 0;
      return;
    }
    if (result.unread !== undefined) {
      data.revision = result.revision;
      data.pending = !result.synced;
      data.unread = result.unread;
      $('#nav [data-id="inbox"] b').textContent = data.unread || "";
      showSync(result.synced, result.message);
      applyReceipt(kind, result.affected);
      schedule();
      return;
    }
    if (kind === "density") {
      data.density = result.density;
      render();
      $('.density [aria-pressed="true"]')?.focus({ preventScroll: true });
      return;
    }
    if (kind === "detail") {
      if (result.board) {
        data = result.board;
        render();
        showSync(!data.pending);
        if (!task(fields.task))
          throw Error(ui("任务状态已更新，请重新打开卡片核对"));
      }
      return details(fields.task, result);
    }
    if (result.detail) {
      data = result.board;
      render();
      showSync(result.synced, result.message);
      refreshWorkspace(result.detail, kind);
      schedule();
      return;
    }
    if (kind === "mail") {
      const message =
        notice || data.inbox.find((row) => row.id === fields.message);
      const byline = message
        ? [message.author, message.by, when(message)].join(" · ")
        : "";
      modal(
        ui("消息全文"),
        `<p class="muted">${esc(byline)}</p><p class="bodytext">${esc(result.body)}</p>`,
        "dismiss",
        ui("关闭"),
      );
      return;
    }
    if (dialog.open) dialog.close();
    const switched = data && data.connection !== result.board.connection;
    if (switched) {
      view = "";
      query = filter = "";
      clearNotice();
      desktopPolling = false;
      resetCollaboration();
    }
    data = result.board;
    language();
    if (kind === "project" || (kind === "configure" && switched)) {
      panel = "board";
      resetLibrary();
      facet = "";
    }
    if (kind === "project") view = result.id;
    if (!view) view = data.projects[0]?.id || "";
    if (kind === "move") lanesState.recentMove = fields.task;
    render(["mkdir", "upload"].includes(kind) ? result.id : undefined);
    if (result.synced !== undefined)
      failures = result.synced ? 0 : failures + 1;
    if (kind === "configure" || kind === "show") failures = 0;
    showSync(result.synced, result.message);
    schedule(result.synced === undefined ? 0 : undefined);
    if (kind === "move") revealMove(fields.task);
    if (result.message) toast(serverMessage(result.message));
    if (!data.me) configure();
    return result;
  } catch (e) {
    if (saving) $("#status").textContent = ui("请核对保存结果");
    schedule(0);
    if ($("#fileOptions").open)
      $("#revisionError").textContent = serverMessage(e.message);
    else if (discussing && workspace)
      $("#discussionError").textContent = serverMessage(e.message);
    else if (dialog.open) $("#error").textContent = serverMessage(e.message);
    else toast(serverMessage(e.message));
  } finally {
    busy = false;
    if (pendingNotice && alertBox.hidden) presentNotice();
    if (!pendingList) document.body.removeAttribute("aria-busy");
  }
}
let conflictCount = 0;
let projectQuery = "",
  recent = [],
  countsByProject = new Map(),
  navConnection;
const navButton = (id, k, label, n) =>
  btn(
    "view",
    icon(k) +
      `<span title="${esc(label)}">${esc(label)}</span><b>${n || ""}</b>`,
    id,
    view === id ? "active" : "",
  );

function drawProjects() {
  const list = $("#projectList");
  if (!list) return;
  const q = projectQuery.trim().toLowerCase();
  const order = new Set([...data.pins, ...recent]);
  const rows = [...order]
    .map(project)
    .filter(Boolean)
    .concat(data.projects.filter((p) => !order.has(p.id)));
  list.innerHTML =
    rows
      .filter((p) => p.name.toLowerCase().includes(q))
      .map((p) => {
        const pinned = data.pins.includes(p.id);
        const label = ui(pinned ? "取消置顶" : "置顶项目");
        return `<div class="projectRow">${navButton(p.id, "project", p.name, countsByProject.get(p.id))}
      <button type="button" class="pin" data-op="pin" data-id="${esc(p.id)}" title="${label}" aria-label="${label} · ${esc(p.name)}" aria-pressed="${pinned}">${pinned ? "★" : "☆"}</button></div>`;
      })
      .join("") || `<small>${ui("没有匹配的项目")}</small>`;
}
function render(added) {
  cancelList();
  if ($("#memberQuery") && panel !== "members") newProfiles.clear();
  trackMembers();
  archivedRows = [];
  const c = data.config;
  if (navConnection !== data.connection) {
    projectQuery = "";
    recent = [];
    navConnection = data.connection;
  }
  countsByProject = new Map();
  conflictCount = 0;
  let focusCount = 0,
    mineCount = 0;
  for (const item of data.tasks) {
    if (item.archived) continue;
    countsByProject.set(
      item.project,
      (countsByProject.get(item.project) || 0) + 1,
    );
    if (item.conflict) conflictCount++;
    if (item.focus.length) focusCount++;
    if (!done(item) && mine(item)) mineCount++;
  }
  const previousTop = $("#projectList")?.scrollTop || 0;
  $("#nav").innerHTML =
    navButton("focus", "focus", ui("工作台"), focusCount) +
    navButton("mine", "mine", ui("我的任务"), mineCount) +
    navButton("inbox", "box", ui("收件箱"), data.unread) +
    navButton("archive", "project", ui("归档任务"), 0) +
    `<div class="between"><span>${ui("团队项目")}</span>
    <button type="button" id="toggleProjects" aria-expanded="false" aria-controls="projectPicker">${ui("团队项目")} · ${data.projects.length} ▾</button>
    ${btn("project", "＋", "", "plain")}</div>
    <div id="projectPicker" class="${data.projects.length === 1 ? "single" : ""}">${data.projects.length > 6 ? `<input id="projectQuery" type="search" aria-label="${ui("搜索项目")}" placeholder="${ui("搜索项目")}" value="${esc(projectQuery)}">` : ""}
    <div id="projectList"></div></div>`;
  drawProjects();
  const picker = $("#projectPicker"),
    search = $("#projectQuery");
  $("#toggleProjects").onclick = (e) => {
    const open = picker.classList.toggle("expanded");
    e.currentTarget.setAttribute("aria-expanded", String(open));
    if (open) search?.focus();
  };
  if (search) {
    search.oninput = () => {
      projectQuery = search.value;
      drawProjects();
      $("#projectList").scrollTop = 0;
    };
    search.onkeydown = (e) => {
      if (e.key === "Enter" && !e.isComposing)
        $("#projectList [data-op=view]")?.click();
    };
  }
  $("#projectList").scrollTop = previousTop;
  $("#account").innerHTML =
    btn(
      "configure",
      icon("settings") +
        ui("仓库设置") +
        (profileHint()
          ? `<span class="profileWarning" title="${esc(profileHint())}" aria-label="${esc(profileHint())}">!</span>`
          : ""),
    ) +
    `<div class="person">${avatar(c.name)}<div>${esc(c.name)}<br><small>${esc(c.email)}</small></div></div>`;
  $("#branch").innerHTML =
    icon("branch") +
    esc(
      c.url
        .split(/[/:]/)
        .filter(Boolean)
        .at(-1)
        ?.replace(/\.git$/, "") || ui("未连接"),
    ) +
    " / " +
    esc(c.branch);
  const p = project(view),
    page = $("#page");
  rememberLanes();
  page.classList.toggle("libraryPage", Boolean(p && panel === "library"));
  const boardView = view === "mine" || Boolean(p && panel === "board");
  page.classList.toggle("projectBoard", boardView);
  page.classList.toggle("compact", boardView && data.density !== "standard");
  if (view === "focus") return focusView();
  if (view === "inbox") return inbox();
  if (p && panel === "report") return reportView(p);
  if (p && panel === "members") return members(p);
  if (p && panel === "library") return libraryView(p, added);
  if (!p && view !== "mine" && view !== "archive") {
    page.innerHTML = `<div class="empty"><h2>${ui("开始团队协作")}</h2><p>${ui("看板会自动同步。创建第一个项目即可开始。")}</p>
    ${btn("project", ui("新建项目"), "", "primary")}</div>`;
    return;
  }
  const list = view === "archive" ? [] : data.tasks.filter(visible);
  const completed = list.filter(done).length,
    pct = list.length ? Math.round((100 * completed) / list.length) : 0;
  const owners = [
    ...new Set(
      list.flatMap((t) => t.heads.map((h) => h.owner)).filter(Boolean),
    ),
  ].sort();
  const conflicts = list.filter((t) => t.conflict);
  const summary = `<div class="row summary"><progress value="${pct}" max="100"></progress><strong>${pct}%</strong> · ${ui("已完成")} ${completed} / ${list.length}
  ${conflicts.length ? btn("task", conflicts.length + " " + ui("项冲突待确认"), conflicts[0].id, "warn") : ""}</div>`;
  const heading = boardView
    ? `<div class="between projectHeading">
    <div class="row"><h1>${p ? esc(p.name) : ui("我的任务")}</h1>${summary}</div>
    <div class="row">${densityControl()}${!p ? btn("project", ui("＋ 新建项目")) : writable(p) ? btn("create", ui("＋ 新建任务"), "", "primary") : ""}</div>
  </div>`
    : `<div class="between"><h1>${ui("归档任务")}</h1>${btn("project", ui("＋ 新建项目"))}</div>${summary}`;
  page.innerHTML =
    (p ? tabs(p) : "") +
    heading +
    `
  <div class="between tools">
  ${
    p
      ? `<div class="segment">${[
          ["", ui("全部任务")],
          ["mine", ui("只看我的")],
          ["none", ui("待认领")],
        ]
          .map(([v, l]) => btn("filter", l, v, filter === v ? "active" : ""))
          .join("")}</div>`
      : ui("跨项目任务")
  }
  ${boardView ? '<small id="matches" role="status"></small>' : ""}<div class="row">${
    p
      ? `<select aria-label="${ui("负责人筛选")}" id="owner">${
          opt("", ui("全部负责人"), "") +
          owners
            .map((o) => {
              const name = p ? memberName(p, o) : data.directory[o];
              return opt(o, name ? name + " · " + o : o, filter);
            })
            .join("")
        }</select>`
      : ""
  }
  <select id="facet" aria-label="${ui("筛选任务")}">${[["", ui("全部优先级")], ["overdue", ui("已逾期")], ["blocked", ui("受阻")], ["child", ui("子任务")], ...priorities.map((k) => [k, priorityLabel(k)])].map(([val, name]) => opt(val, ui(name), facet)).join("")}</select>
  <input type="search" id="search" placeholder="${ui(p ? "搜索任务、编号或负责人" : "搜索任务或最新摘要")}" value="${esc(query)}"></div></div><div id="cards"></div>`;
  $("#facet").onchange = (e) => {
    facet = e.target.value;
    cards();
  };
  $("#search").oninput = (e) => {
    query = e.target.value;
    cards();
  };
  if (p)
    $("#owner").onchange = (e) => {
      filter = e.target.value;
      render();
    };
  return cards();
}
function visible(t) {
  if (view === "archive") return Boolean(t.archived);
  return !t.archived && (view === "mine" ? mine(t) : t.project === view);
}
function densityControl() {
  return `<div role="group" aria-label="${ui("项目看板密度")}" class="segment density">${[
    ["compact", "紧凑"],
    ["standard", "标准"],
  ]
    .map(([key, label]) => {
      const selected = (data.density || "compact") === key;
      return `<button type="button" data-op="density" data-id="${key}" aria-pressed="${selected}" class="${selected ? "active" : ""}">${icon(key)}${ui(label)}</button>`;
    })
    .join("")}</div>`;
}

function copyButton(id, detail = false) {
  const label = ui("复制上下文");
  return `<button type="button" data-op="copyContext" data-id="${esc(id)}" class="copyContext" title="${label}" aria-label="${label}">${icon("copy")}${detail ? "<span>" + label + "</span>" : ""}</button>`;
}

let copying = false;
function manualCopy(text) {
  const box = $("#copyDialog");
  $("#copyInfo").textContent = ui("无法自动复制，请手动复制选中的内容");
  const input = box.querySelector("textarea"),
    close = box.querySelector("button");
  input.value = text;
  close.textContent = ui("关闭");
  close.onclick = () => box.close();
  box.onclose = () => {
    input.value = "";
  };
  box.showModal();
  input.focus();
  input.select();
}
async function copyContext(id, button) {
  if (copying) return;
  copying = true;
  button.disabled = true;
  const source = fetch("/api", {
    method: "POST",
    headers: { "X-Board": token, "Content-Type": "application/json" },
    body: JSON.stringify({
      kind: "brief",
      task: id,
      connection: data.connection,
      lang: locale,
    }),
  }).then(async (response) => {
    const result = await response.json();
    if (!response.ok || !result.text)
      throw Error(result.error || ui("复制失败，请刷新后重试"));
    return result.text;
  });
  try {
    // Queue the promise during the click so WebKit still has user activation.
    try {
      if (window.ClipboardItem && navigator.clipboard?.write) {
        const blob = source.then(
          (text) => new Blob([text], { type: "text/plain" }),
        );
        await navigator.clipboard.write([
          new ClipboardItem({ "text/plain": blob }),
        ]);
      } else {
        await navigator.clipboard.writeText(await source);
      }
    } catch {
      const text = await source;
      manualCopy(text);
      return;
    }
    if (!dialog.open) toast(ui("上下文已复制，可粘贴给 Agent"));
    const label = button.querySelector("span");
    if (label) label.textContent = ui("已复制");
    button.classList.add("copied");
    setTimeout(() => {
      button.classList.remove("copied");
      if (label) label.textContent = ui("复制上下文");
    }, 2000);
  } catch (error) {
    const message = serverMessage(
      error.message || ui("复制失败，请刷新后重试"),
    );
    if (dialog.open) $("#error").textContent = message;
    else toast(message);
  } finally {
    copying = false;
    button.disabled = false;
  }
}

function compactCard(t, movable) {
  const { priority, due, overdue } = t;
  const date = due?.slice(0, 4) === data.today.slice(0, 4) ? due.slice(5) : due;
  const deadline =
    !done(t) && due === data.today
      ? ui("今天到期")
      : (overdue ? ui("已逾期") + " " : "") + (date || "");
  const flags =
    (t.conflict ? `<b class="warn">${ui("冲突")}</b>` : "") + taskFlags(t);
  const source = view === "mine" ? project(t.project) : null;
  const origin = source
    ? source.name + " · " + stageLabel(source, t.stage)
    : "";
  const hint = [
    origin,
    t.parent && "↳ " + taskName(t, t.parent),
    t.title,
    t.latest.note?.slice(0, 240),
  ]
    .filter(Boolean)
    .join("\n");
  return btn(
    "task",
    `<div class="cardTitle" title="${esc(hint)}"><span class="prio ${esc(priority)}" title="${esc(priorityLabel(priority))}">${esc(priority)}</span>${t.parent ? '<span aria-label="' + ui("子任务") + '">↳</span>' : ""}<h3>${esc(t.title)}</h3></div>
    <div class="cardMeta">${source ? `<span class="cardOrigin" title="${esc(origin)}">${esc(origin)}</span>` : person(t)}<span class="mono" title="${esc(t.id)}">#${esc(t.id.slice(0, 6))}</span>
    ${due ? `<time class="${overdue ? "warn" : ""}" title="${esc(due)}" datetime="${esc(due)}">${esc(deadline)}</time>` : ""}</div>
    ${flags ? `<div class="badges">${flags}</div>` : ""}`,
    t.id,
    "card",
    movable,
  );
}

// Anchor each column to a task, since changing density changes row heights.
const laneBatch = 30;
let lanesState = { limits: [] };
function moreLabel(remaining) {
  return ui("加载更多") + " · " + remaining;
}
function appendLane(button, index) {
  const items = lanesState.groups[index];
  const start = lanesState.limits[index] ?? laneBatch;
  const end = start + laneBatch;
  lanesState.limits[index] = end;
  button.insertAdjacentHTML(
    "beforebegin",
    items.slice(start, end).map(lanesState.card).join(""),
  );
  button.parentElement.children[start]
    ?.querySelector(".card")
    ?.focus({ preventScroll: true });
  if (end >= items.length) button.remove();
  else button.textContent = moreLabel(items.length - end);
}
function rememberLanes() {
  const lanes = $(".projectBoard .lanes");
  if (!lanes) return;
  lanesState.left = lanes.scrollLeft;
  lanesState.anchors = Array.from(
    lanes.querySelectorAll(".laneBody"),
    (body) => {
      if (!body.scrollTop) return null;
      const first = Array.from(body.children).find(
        (c) => c.offsetTop + c.offsetHeight > body.scrollTop,
      );
      return {
        top: body.scrollTop,
        id: first?.dataset.id,
        offset: body.scrollTop - (first?.offsetTop || 0),
      };
    },
  );
}
function showLane(index, focus = false) {
  const lanes = $(".projectBoard .lanes");
  const lane = lanes.children[index];
  lanes.scrollLeft +=
    lane.getBoundingClientRect().left - lanes.getBoundingClientRect().left;
  if (focus) lane.querySelector(".laneBody").focus({ preventScroll: true });
}
function restoreLanes() {
  const lanes = $(".projectBoard .lanes");
  if (!lanes || !lanesState.anchors) return;
  lanes.scrollLeft = lanesState.left;
  lanes.querySelectorAll(".laneBody").forEach((body, i) => {
    const anchor = lanesState.anchors[i];
    if (!anchor) return;
    const card = Array.from(body.children).find(
      (c) => c.dataset.id === anchor.id,
    );
    body.scrollTop = card
      ? card.offsetTop + Math.min(anchor.offset, card.offsetHeight - 1)
      : anchor.top;
  });
}
function cards() {
  if (view === "archive") return archivePage();
  drawCards();
}
// Use each project's actual workflow. Keep custom stage names on the card.
function personalLane(item) {
  const source = project(item.project);
  if (done(item)) return 3;
  if (item.stage === source.stages[0]) return 0;
  return item.stage === source.review_stage ? 2 : 1;
}
function drawCards(archiveResult) {
  const p = project(view);
  const needle = query.trim().toLowerCase();
  const scope = JSON.stringify([data.connection, view, needle, filter, facet]);
  if (scope !== lanesState.scope) lanesState = { scope, limits: [] };
  const list = archiveResult
    ? archivedRows
    : data.tasks.filter(
        (t) =>
          visible(t) &&
          (!facet ||
            facet === t.priority ||
            (facet === "child" ? t.parent : t[facet])) &&
          (!filter ||
            (filter === "mine"
              ? mine(t)
              : t.heads.some(
                  (h) => h.owner === (filter === "none" ? "" : filter),
                ))) &&
          (!needle ||
            [
              "#" + t.id,
              t.title,
              t.latest.note,
              p?.name ?? project(t.project).name,
              t.archived,
              t.owner,
              memberName(p || project(t.project), t.owner),
            ]
              .join(" ")
              .toLowerCase()
              .includes(needle)),
      );
  const boardView = Boolean(p) || view === "mine";
  const cardContent =
    boardView && data.density !== "standard"
      ? compactCard
      : (t, movable) => {
          const latest = t.latest;
          return btn(
            "task",
            `<div class="between"><span class="mono">#${t.id.slice(0, 6)}</span><small>${when(latest)}</small></div>
    ${t.conflict ? '<strong class="warn">' + ui("需确认并发修改") + "</strong>" : ""}
    ${!p ? `<small>${esc(project(t.project).name) + " " + esc(t.archived)} · ${esc(t.stage)}</small>` : ""}
    ${badges(t)}
    ${t.parent ? `<small>↳ ${esc(taskName(t, t.parent))}</small>` : ""}
    <h3>${esc(t.title)}</h3><p>${esc(latest.note || ui("暂无上下文"))}</p>
    <div class="between">${person(t)}<small>${t.count} ${ui("条记录")}</small></div>`,
            t.id,
            "card",
            movable,
          );
        };
  const card = (t) =>
    `<div class="taskTile" data-id="${esc(t.id)}">${cardContent(t, boardView && taskRights(t, project(t.project)).active)}${copyButton(t.id)}</div>`;
  const columns = p
    ? p.stages
    : view === "archive"
      ? [ui("已归档")]
      : [ui("待处理"), ui("进行中"), ui("待验收"), ui("已完成")];
  const groups = columns.map(() => []);
  const stages = new Map(columns.map((name, i) => [name, i]));
  for (const item of list) {
    const i = p
      ? stages.get(item.stage)
      : view === "archive"
        ? 0
        : personalLane(item);
    groups[i]?.push(item);
  }
  // Keep a just-moved card visible even if priority sorting would hide it
  // behind "Load more". Only adjust this view's groups, never shared ordering.
  if (boardView && lanesState.recentMove) {
    const moved = task(lanesState.recentMove);
    if (moved) {
      const i = p ? stages.get(moved.stage) : personalLane(moved);
      const items = groups[i];
      const index = items?.indexOf(moved);
      if (index >= (lanesState.limits[i] ?? laneBatch)) {
        items.splice(index, 1);
        items.unshift(moved);
      }
    }
  }
  lanesState.groups = groups;
  lanesState.card = card;
  if (boardView) {
    $("#matches").textContent =
      needle || filter || facet ? ui("匹配") + " " + list.length : "";
  }
  const jump =
    view === "mine"
      ? `<div class="laneLinks">${columns.map((name, i) => btn("jumpLane", esc(name) + " " + groups[i].length, i, "plain")).join("")}</div>`
      : "";
  $("#cards").innerHTML =
    jump +
    '<div class="lanes">' +
    columns
      .map((name, i) => {
        const items = groups[i];
        const count = archiveResult
          ? items.length
          : (lanesState.limits[i] ?? laneBatch);
        const more = archiveResult?.more
          ? btn("more", ui("加载更多"))
          : items.length > count
            ? btn("moreLane", moreLabel(items.length - count), String(i))
            : "";
        const body =
          items.slice(0, count).map(card).join("") + more ||
          '<div class="empty">' + ui("暂无任务") + "</div>";
        return `<section class="lane"><div class="between"><div class="row"><i class="dot"></i>${esc(stageLabel(p, name))}</div><span class="count">${archiveResult?.matched ?? items.length}</span></div>
      ${boardView ? `<div class="laneBody" tabindex="0" aria-label="${esc(stageLabel(p, name))}">${body}</div>` : body}</section>`;
      })
      .join("") +
    "</div>";
  if (boardView) bindCardMoves($(".projectBoard .lanes"));
  if (view === "mine" && !lanesState.anchors && !groups[0].length) {
    const first = groups.findIndex((items) => items.length);
    if (first > 0) showLane(first);
  } else if (boardView) restoreLanes();
}
function modal(title, fields, kind, label, extra = "") {
  resetWorkspace();
  delete dialog.dataset.dirty;
  $("#heading").textContent = title;
  $("#fields").innerHTML = fields;
  $("#error").textContent = "";
  $("#actions").innerHTML =
    extra + `<button class="primary" value="${kind}">${label}</button>`;
  enhanceEditor(kind);
  if (!dialog.open) dialog.showModal();
  dialog.scrollTop = 0;
  $("#fields").scrollTop = 0;
}
async function pluginUpdate(panel, mode = "status") {
  const status = panel.querySelector("small");
  const actions = panel.querySelector(".row");
  actions.replaceChildren();
  status.textContent = ui("正在检查插件…");
  try {
    const response = await fetch("/api", {
      method: "POST",
      headers: { "X-Board": token, "Content-Type": "application/json" },
      body: JSON.stringify({ kind: "plugin-update", mode }),
    });
    const info = await response.json();
    if (info.error && !response.ok) throw Error(info.error);
    if (!info.managed) {
      panel.hidden = true;
      return;
    }
    const results = {
      current: "已是最新版本",
      updated: "已更新，请重新打开看板并新建 Codex 会话",
      available: "有可用更新",
    };
    status.textContent = [
      `v${info.version}`,
      info.enabled ? ui("每天自动更新") : ui("自动更新已关闭"),
      info.checked ? new Date(info.checked * 1000).toLocaleString(locale) : "",
      info.error ? serverMessage(info.error) : ui(results[info.result] || ""),
      info.result === "available" ? `v${info.latest_version}` : "",
    ]
      .filter(Boolean)
      .join(" · ");
    const add = (key, label) => {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = ui(label);
      button.onclick = () => pluginUpdate(panel, key);
      actions.append(button);
    };
    add(
      info.enabled ? "disable" : "enable",
      info.enabled ? "关闭自动更新" : "开启自动更新",
    );
    add("check", "检查更新");
    if (info.result === "available") add("apply", "立即更新插件");
  } catch (error) {
    status.textContent = serverMessage(error.message);
    const retry = document.createElement("button");
    retry.type = "button";
    retry.textContent = ui("刷新状态");
    retry.onclick = () => pluginUpdate(panel);
    actions.append(retry);
  }
}
function configure() {
  const c = data.config;
  modal(
    ui("仓库设置"),
    input(
      ui("项目管理仓库"),
      "url",
      c.url,
      'required autocomplete="off" spellcheck="false" placeholder="https://… / git@…"',
    ) +
      "<small>" +
      ui(
        "支持 HTTPS（含令牌）、SSH、主机别名、HTTP、git://、file:// 和绝对路径。令牌转存到系统凭据管理器。",
      ) +
      "</small>" +
      input(ui("看板专用分支"), "branch", c.branch, "required") +
      input(ui("显示名"), "name", c.name, "required maxlength=80") +
      (profileHint()
        ? `<small class="warn">${esc(profileHint())}</small>`
        : "") +
      input(ui("通知邮箱"), "email", c.email, "type=email required") +
      "<small>" +
      ui("保存后会将姓名和邮箱登记到团队 Git 目录，仓库成员可见。") +
      "</small>" +
      "<small>" +
      ui("使用同一仓库和分支即可协作。切换后原仓库未推送的内容仍保存在本机。") +
      "</small>" +
      `<details id="pluginUpdates"><summary>${ui("插件更新")} · GitHub main</summary>
        <small></small><div class="row"></div>
        <small>zhenyangze/team-board-plugin · ${ui("更新设置仅在本机生效")}</small></details>`,
    "configure",
    ui("保存设置"),
  );
  pluginUpdate($("#pluginUpdates"));
  const url = $('input[name="url"]');
  url.addEventListener("input", () => {
    url.type = /https?:\/\/[^/\s]*@/i.test(url.value) ? "password" : "text";
    url.autocomplete = "new-password";
  });
}
const note = (label, required = true) =>
  `<label>${label}<textarea name="note" ${required ? "required" : ""} placeholder="${ui("记录结果、关键决定、代码或文档位置、验证情况和下一步")}"></textarea></label>`;
const notify = () => input(ui("额外通知（多个邮箱用逗号分隔）"), "notify");
$("form").onsubmit = (e) => {
  e.preventDefault();
  if (busy || $("#deliveryPanel")?.loading) return;
  const fields = Object.fromEntries(new FormData(e.target));
  if (workspace && !workspace.editMode) return;
  let kind = e.submitter?.value || $("#actions .primary").value;
  if (kind === "dismiss") {
    if (leaveDraft()) dialog.close();
    return;
  }
  if (hasDiscussionDraft()) {
    $("#error").textContent = ui("请先发送或取消评论草稿。");
    selectTab("comments");
    mobileTab(true);
    return;
  }
  if (!validateTextFields($("#fields"))) return;
  if (kind === "configure")
    fields.expected_profile = data.directory[data.me] || null;
  if (fields.stages) fields.stages = fields.stages.split(/[,，]/);
  if ("notify" in fields)
    fields.notify = fields.notify.split(/[,，\s]+/).filter(Boolean);
  if (kind === "upload") {
    const file = $("#upload").files[0];
    if (!file || file.size > 20 * 1024 * 1024) {
      $("#error").textContent = ui("单文件上限为 20 MiB");
      return;
    }
    busy = true;
    document.body.setAttribute("aria-busy", "true");
    const reader = new FileReader();
    reader.onload = () => {
      busy = false;
      api(kind, {
        ...fields,
        name: file.name,
        content: reader.result.split(",")[1],
      });
    };
    reader.onerror = () => {
      busy = false;
      if (!pendingList) document.body.removeAttribute("aria-busy");
      $("#error").textContent = ui("文件读取失败");
    };
    reader.readAsDataURL(file);
    return;
  }
  for (const box of document.querySelectorAll("[data-picker]")) {
    const value = JSON.parse(box.dataset.value);
    fields[box.dataset.picker] =
      box.dataset.picker === "parent" ? value[0] || "" : value;
  }
  const evidence = $("#deliveryPanel") ? draftDelivery() : null;
  if (workspace) {
    kind = taskSubmission(kind, fields, evidence);
    if (!kind) return;
  }
  if (evidence && !["change", "create", "move"].includes(kind)) {
    $("#error").textContent = ui("交付内容需随任务更新一起提交。");
    return;
  }
  if (fields.task) {
    const t = workspace?.card || task(fields.task);
    fields.expected = t.heads.map((h) => h.id);
    if (
      ["note", "archive"].includes(kind) &&
      ((fields.stage ?? t.stage) !== t.stage ||
        (fields.owner ?? t.owner) !== t.owner ||
        ["due", "priority", "parent", "depends_on", "resources"].some(
          (k) =>
            k in fields && JSON.stringify(fields[k]) !== JSON.stringify(t[k]),
        ))
    ) {
      $("#error").textContent = ui("任务属性已修改，请先保存任务更新。");
      return;
    }
    if (kind === "archive") {
      if (t.archive_impact.length) {
        const affected = t.archive_impact.map((item) => taskName(t, item));
        if (
          !confirm(
            ui("以下任务仍在等待这项工作。确认归档并保留阻塞？") +
              "\n\n" +
              affected.slice(0, 6).join("\n") +
              (affected.length > 6 ? "\n…" : ""),
          )
        )
          return;
        fields.impact = t.archive_impact;
        fields.allow_blocking = true;
      } else if (
        !confirm(ui("归档后任务会移出当前项目，可在归档任务里恢复。确认归档？"))
      )
        return;
    }
    if (
      kind === "change" &&
      t.conflict &&
      !confirm(
        ui("确认将双方变更合并为") +
          " " +
          fields.stage +
          " · " +
          (fields.owner || ui("待认领")) +
          "？",
      )
    )
      return;
  }
  const claim =
    kind === "change" &&
    !("title" in fields || "description" in fields) &&
    !task(fields.task)?.owner &&
    fields.owner === data.me &&
    !task(fields.task)?.conflict;
  const action = claim ? "claim" : kind;
  if (evidence) return submitDelivery(action, fields, evidence);
  api(action, fields);
};
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-op]");
  if (!b || busy) return;
  const { op, id } = b.dataset;
  if (!data.me && !["configure", "close", "show"].includes(op))
    return configure();
  switch (op) {
    case "taskAction":
      return taskAction(id);
    case "taskTab":
      selectTab(id);
      mobileTab(true);
      break;
    case "versions":
      selectTab("files");
      mobileTab(true);
      break;
    case "bundle":
      return saveBundle(b);
    case "baseline":
    case "adopt":
      return selectVersion(op, id);
    case "close":
      if (leaveDraft()) dialog.close();
      break;
    case "commentLink":
      openComment(id);
      break;
    case "mobileTab":
      mobileTab();
      break;
    case "outline":
      insertOutline();
      break;
    case "focusFilter":
      focusFilter = id;
      limit = 30;
      focusView();
      break;
    case "archivedTask":
      if (leaveDraft()) openArchivedTask(id);
      break;
    case "alerts":
      configureAlerts();
      break;
    case "configure":
      configure();
      break;
    case "pin":
      api("pin", { project: id, pinned: !data.pins.includes(id) });
      break;
    case "view":
      if (id === "inbox") clearNotice();
      if (project(id)) {
        recent = [id, ...recent.filter((k) => k !== id)].slice(0, 5);
        projectQuery = "";
      }
      view = id;
      panel = "board";
      resetLibrary();
      filter = query = facet = "";
      limit = 30;
      render();
      window.scrollTo(0, 0);
      $("main").scrollTop = 0;
      if (project(id)) $("#projectList").scrollTop = 0;
      break;
    case "copyContext":
      copyContext(id, b);
      break;
    case "density":
      if (id !== data.density) api("density", { density: id });
      break;
    case "jumpLane":
      showLane(Number(id), true);
      break;
    case "moreLane":
      appendLane(b, Number(id));
      break;
    case "more":
      if (pendingList) break;
      if (view === "focus") {
        limit += 30;
        focusView(true);
      } else if (view === "inbox") letters(true);
      else if (view === "archive") archivePage(true);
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
        ui("新建项目"),
        input(ui("项目名称"), "name", "", "required maxlength=120") +
          input(
            ui("阶段（用逗号分隔）"),
            "stages",
            ui("待办, 进行中, 待验收, 已完成"),
            "required",
          ) +
          "<small>" +
          ui("第一列接收新任务，最后一列计入完成率。") +
          "</small>",
        "project",
        ui("创建项目"),
      );
      break;
    case "range":
      range(id);
      break;
    case "panel":
      panel = id;
      resetLibrary();
      render();
      if (panel === "members" && !polling) schedule(0);
      break;
    case "libBack":
      ({ folder, listing } = libraryHistory.pop());
      libraryView(project(view));
      break;
    case "ancestor":
      resetLibrary();
      folder = id;
      libraryView(project(view));
      break;
    case "folder":
      enterFolder(id);
      break;
    case "assignmentMode":
      editAssignmentMode(project(view));
      break;
    case "role":
      editRole(id);
      break;
    case "mkdir":
    case "upload":
      addItem(op);
      break;
    case "download":
      download(id, b.closest("[data-batch]")?.dataset.batch);
      break;
    case "fileOptions":
      openFileOptions(b.closest("[data-batch]").dataset.batch, id);
      break;
    case "preview":
      previewFile(id, [], undefined, b.closest("[data-batch]")?.dataset.batch);
      break;
    case "subtask":
      if (leaveDraft()) createTask(project(task(id).project), id);
      break;
    case "related":
      if (leaveDraft()) api("detail", { task: id });
      break;
    case "create":
      createTask(project(view));
      break;
    case "task":
      api("detail", { task: id });
      break;
    case "message":
      modal(
        ui("发消息"),
        input(ui("收件人邮箱（可用逗号分隔）"), "notify", "", "required") +
          note(ui("消息内容")) +
          "<small>" +
          ui("发送后自动同步，仓库读者可见。") +
          "</small>",
        "message",
        ui("发送消息"),
      );
      break;
    case "read":
      if (pendingList) break;
      if (id === "all") {
        const selected = visibleUnread();
        if (selected.length) api("read", { message: id, selected });
      } else api("read", { message: id });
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
