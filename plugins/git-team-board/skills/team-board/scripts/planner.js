// Display strings are translated at render time, never inside user content.
let translations = {},
  locale = "zh-CN",
  panel = "board",
  folder = "",
  facet = "";
const t = (key) => (locale === "en" ? translations[key] || key : key);
function serverMessage(text) {
  if (locale !== "en") return text;
  for (const key of Object.keys(translations).sort(
    (a, b) => b.length - a.length,
  ))
    if (text.includes(key)) text = text.replaceAll(key, translations[key]);
  return text;
}
function language() {
  const pref = data.language || "auto";
  locale =
    pref === "auto"
      ? navigator.language.startsWith("zh")
        ? "zh-CN"
        : "en"
      : pref;
  document.documentElement.lang = locale;
  document.title = t("Git 团队看板");
  $("#brandText").textContent = t("团队看板");
  $("#language").innerHTML =
    opt("auto", t("跟随系统"), pref) +
    opt("zh-CN", "简体中文", pref) +
    opt("en", "English", pref);
  $("#language").setAttribute("aria-label", t("显示语言"));
  $('[data-op="sync"]').textContent = t("立即同步");
  $('[data-op="close"]').setAttribute("aria-label", t("关闭"));
}
$("#language").onchange = (e) => api("language", { language: e.target.value });
const admin = (p) => ["owner", "admin"].includes(p.role);
const writable = (p) => p.role !== "viewer";
const roleLabel = (key) =>
  t(
    {
      owner: "创建者",
      admin: "管理员",
      member: "成员",
      viewer: "只读",
      inherit: "使用默认角色",
    }[key],
  );
let indexedLibrary, resourceIndex;
function resource(id) {
  if (!id) return;
  if (indexedLibrary !== data.library) {
    indexedLibrary = data.library;
    resourceIndex = new Map(indexedLibrary.map((item) => [item.id, item]));
  }
  return resourceIndex.get(id);
}
const stageLabel = (p, s) =>
  p?.stages.join("|") === "待办|进行中|待验收|已完成" ? t(s) : s;
const priorities = ["P0", "P1", "P2", "P3"];
const priorityLabel = (k) =>
  k + " " + t(["紧急", "高", "普通", "低"][priorities.indexOf(k)]);
function tabs(p) {
  return (
    '<div class="row tabs">' +
    [
      ["board", "看板"],
      ["library", "资料库"],
      ["report", "报表"],
      ["members", "成员与权限"],
    ]
      .map(([id, name]) =>
        btn("panel", t(name), id, panel === id ? "chosen" : "plain"),
      )
      .join("") +
    "<small>" +
    esc(roleLabel(p.role)) +
    "</small></div>"
  );
}
function members(p) {
  const canManage = p.role === "owner";
  const rows = [
    [p.creator, "owner"],
    ...Object.entries(p.members),
    ["*", p.default_role],
  ];
  $("#page").innerHTML =
    tabs(p) +
    `<div class="between"><h1>${esc(p.name)}</h1>${canManage ? btn("role", t("设置成员"), "", "primary") : ""}</div>
    <p class="summary">${t("角色用于防误操作。Git 仓库权限决定实际读写范围。")}</p>
    ${rows
      .map(
        ([
          email,
          role,
        ]) => `<div class="entry between"><strong>${email === "*" ? t("未列名成员") : esc(email)}</strong>
      <div class="row">${roleLabel(role)} ${canManage && role !== "owner" ? btn("role", t("修改"), email) : ""}</div></div>`,
      )
      .join("")}
    <p class="muted">${t("创建者管理角色，管理员管理所有任务，成员管理自己创建或负责的任务，只读成员可查看和下载。")}</p>`;
}
function editRole(subject) {
  const p = project(view),
    def = subject === "*";
  const roles = def
    ? ["viewer", "member"]
    : ["admin", "member", "viewer", "inherit"];
  const field = def
    ? '<input type="hidden" name="subject" value="*">'
    : input(
        t("成员邮箱"),
        "subject",
        subject,
        'type="email" required ' + (subject ? "readonly" : ""),
      );
  modal(
    def ? t("未列名成员") : t("设置成员"),
    `<input type="hidden" name="project" value="${view}">${field}
    <label>${t("角色")}<select name="role">${roles.map((r) => opt(r, roleLabel(r), def ? p.default_role : p.members[subject] || "member")).join("")}</select></label>`,
    "role",
    t("保存角色"),
  );
}
function pathLabel(item) {
  const trail = [],
    seen = new Set();
  while (item && !seen.has(item.id)) {
    seen.add(item.id);
    trail.unshift(item.name);
    item = resource(item.folder);
  }
  return trail.join(" / ");
}
function libraryView(p) {
  const list = data.library.filter(
    (e) => e.project === p.id && e.folder === folder,
  );
  const dir = resource(folder);
  $("#page").innerHTML =
    tabs(p) +
    `<div class="between"><h1>${esc(p.name)}</h1>${writable(p) ? '<div class="row">' + btn("mkdir", t("新建文件夹")) + btn("upload", t("上传文件"), "", "primary") + "</div>" : ""}</div>
    <div class="row summary">${dir ? btn("folder", t("返回上级"), dir.folder) : ""} ${t("项目资料库")} ${dir ? " / " + esc(pathLabel(dir)) : ""}</div>
    ${
      list
        .map(
          (
            e,
          ) => `<div class="entry between"><div><h3>${esc(e.name)}</h3><small>${e.kind === "mkdir" ? t("文件夹") : sizeText(e.size)} · ${esc(e.author)} · ${when(e)} · #${e.id}</small></div>
    ${e.kind === "mkdir" ? btn("folder", t("打开"), e.id) : '<div class="row">' + btn("preview", t("预览"), e.id) + btn("download", t("下载"), e.id) + "</div>"}</div>`,
        )
        .join("") || '<div class="empty">' + t("此文件夹为空") + "</div>"
    }`;
}
const sizeText = (n) =>
  n < 1024
    ? n + " B"
    : n < 1048576
      ? (n / 1024).toFixed(1) + " KiB"
      : (n / 1048576).toFixed(1) + " MiB";
function addItem(op) {
  const body =
    op === "mkdir"
      ? input(t("文件夹名称"), "name", "", "required maxlength=200")
      : `<label>${t("选择文件")}<input type="file" id="upload" required></label><small>${t("单文件上限为 20 MiB")} · ${t("仓库成员可读，请勿上传密钥。")}</small>`;
  modal(
    t(op === "mkdir" ? "新建文件夹" : "上传文件"),
    `<input name="project" type="hidden" value="${view}"><input name="folder" type="hidden" value="${folder}">` +
      body,
    op,
    t("保存"),
  );
}
async function fileRequest(id, kind, signal) {
  const response = await fetch("/api", {
    method: "POST",
    signal,
    headers: { "X-Board": token, "Content-Type": "application/json" },
    body: JSON.stringify({
      kind,
      connection: data.connection,
      resource: id,
    }),
  });
  if (!response.ok) throw Error((await response.json()).error);
  return response;
}
async function download(id) {
  try {
    const response = await fileRequest(id, "download");
    const link = document.createElement("a");
    link.href = URL.createObjectURL(await response.blob());
    link.download = resource(id).name;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 60000);
  } catch (err) {
    if ($("#preview").open)
      $("#fileStatus").textContent = serverMessage(err.message);
    else if (dialog.open) $("#error").textContent = serverMessage(err.message);
    else toast(serverMessage(err.message));
  }
}
function badges(card) {
  const { priority, due, overdue } = card;
  return `<div class="badges"><span class="prio ${priority}">${esc(priorityLabel(priority))}</span>
    ${due ? `<span class="${overdue ? "warn" : ""}">${overdue ? t("已逾期") + " · " : ""}${esc(due)}</span>` : ""}
    ${taskFlags(card)}</div>`;
}
function taskFlags(card) {
  return `${card.comment_count ? `<span>${t("讨论")} ${card.comment_count}</span>` : ""}
    ${card.pending_acceptance ? '<b class="pendingTag">' + t("待接手") + "</b>" : ""}
    ${card.blocked ? '<b class="warn">' + (card.relation_issue ? t("关系异常") : t("受阻")) + "</b>" : ""}
    ${card.children.length ? t("子任务") + " " + card.children_done + "/" + card.children.length : ""}
    ${card.resources.length ? t("资料") + " " + card.resources.length : ""}`.trim();
}
function taskName(card, id) {
  return task(id)?.title || card?.archived_links?.[id] || id;
}
function related(card, p) {
  const links = (ids, label) =>
    ids.length
      ? `<div class="badges"><small>${t(label)}</small>${ids.map((id) => (task(id) ? btn("related", esc(task(id).title), id) : btn("archivedTask", esc(taskName(card, id)) + " (" + t("已归档") + ")", id))).join(" ")}</div>`
      : "";
  return (
    badges(card) +
    links(card.parent ? [card.parent] : [], "父任务") +
    links(card.children.slice(0, 5), "子任务") +
    links(card.depends_on, "前置任务") +
    links(card.dependents, "后续任务") +
    card.resources
      .map((id) => {
        const r = resource(id);
        return r
          ? btn(
              "preview",
              (r.kind === "mkdir" ? icon("project") : t("预览") + " · ") +
                esc(pathLabel(r)),
              id,
              "linkItem",
            )
          : "";
      })
      .join("") +
    (writable(p) && !card.archived && !card.completed
      ? btn("subtask", t("＋ 添加子任务"), card.id, "linkItem")
      : "")
  );
}
function planForm(card = {}) {
  return `<div class="planRow"><label>${t("优先级")}<select name="priority">${priorities.map((k) => opt(k, priorityLabel(k), card.priority || "P2")).join("")}</select></label>
    ${input(t("截止日期"), "due", card.due || "", 'type="date"')}</div>
    <div class="pickers">${[
      ["parent", "父任务"],
      ["depends_on", "前置任务"],
      ["resources", "关联资料"],
    ]
      .map(
        ([key, label]) =>
          `<details data-picker="${key}"><summary>${t(label)} <span></span></summary><input type="search" placeholder="${t("按名称或编号搜索")}" aria-label="${t(label)}"><div class="choices"></div></details>`,
      )
      .join("")}</div>`;
}
function setupPickers(p, card = {}) {
  document.querySelectorAll("[data-picker]").forEach((box) => {
    const key = box.dataset.picker,
      single = key === "parent",
      files = key === "resources",
      search = box.querySelector("input");
    const chosen = new Set(
      single ? (card.parent ? [card.parent] : []) : card[key] || [],
    );
    const label = (id) =>
      files ? pathLabel(resource(id)) || id : taskName(card, id);
    const draw = () => {
      box.dataset.value = JSON.stringify([...chosen].sort());
      box.querySelector("summary span").textContent = chosen.size
        ? "(" + chosen.size + ")"
        : "";
      if (!box.open) return;
      const q = search.value.toLowerCase();
      const choices = [...chosen];
      for (const e of files ? data.library : data.tasks) {
        if (choices.length >= chosen.size + 30) break;
        if (
          e.project !== p.id ||
          e.archived ||
          e.id === card.id ||
          chosen.has(e.id)
        )
          continue;
        if (!q || (e.id + " " + (e.name || e.title)).toLowerCase().includes(q))
          choices.push(e.id);
      }
      box.querySelector(".choices").innerHTML =
        choices
          .map((id) =>
            btn(
              "choose",
              (chosen.has(id) ? "✓ " : "＋ ") +
                esc(label(id)) +
                " · " +
                esc(id.slice(0, 6)),
              id,
              chosen.has(id) ? "chosen" : "plain",
            ),
          )
          .join("") || "<small>" + t("暂无匹配项") + "</small>";
    };
    search.oninput = draw;
    box.ontoggle = draw;
    search.onkeydown = (e) => {
      if (e.key === "Enter") e.preventDefault();
    };
    box.onclick = (e) => {
      const b = e.target.closest('[data-op="choose"]');
      if (!b) return;
      e.stopPropagation();
      dialog.dataset.dirty = "1";
      const id = b.dataset.id;
      if (chosen.has(id)) chosen.delete(id);
      else {
        if (single) chosen.clear();
        chosen.add(id);
      }
      draw();
    };
    draw();
  });
}
function createTask(p, parent = "") {
  const card = { parent };
  modal(
    parent ? t("新建子任务") : t("新建任务"),
    `<input type="hidden" name="project" value="${p.id}">` +
      (parent
        ? "<small>" + t("父任务") + " · " + esc(task(parent).title) + "</small>"
        : "") +
      input(t("任务标题"), "title", "", "required maxlength=120") +
      owner() +
      planForm(card) +
      note(t("背景与验收标准"), false) +
      taskFilesForm() +
      notify(),
    "create",
    t("创建任务"),
  );
  setupPickers(p, card);
  initDelivery();
}
function describePlan(e) {
  if (!e.priority) return "";
  return [
    priorityLabel(e.priority),
    e.due,
    e.parent ? t("父任务") + " " + taskName(null, e.parent) : "",
    ...e.depends_on.map((id) => t("前置任务") + " " + taskName(null, id)),
    ...e.resources.map((id) => pathLabel(resource(id)) || id),
  ]
    .filter(Boolean)
    .join(" · ");
}
function leaveDraft() {
  return (
    !dialog.open ||
    (!dialog.dataset.dirty && !hasDiscussionDraft()) ||
    confirm(t("放弃未保存的编辑？"))
  );
}
$("#editor form").addEventListener("input", () => (dialog.dataset.dirty = "1"));

const ui = t;
fetch("/en.json")
  .then((res) => res.json())
  .then((dict) => {
    translations = dict;
    api("show");
  });
let since = "",
  until = "",
  reportGeneration = 0;
const metrics = {
  assigned: "负责总数",
  open: "未完成",
  completed: "已完成",
  blocked: "受阻",
  overdue: "已逾期",
  created: "创建",
  updated: "更新",
  notes: "追加记录",
  comments: "评论",
  handoffs: "转交",
  accepted: "确认接手",
  finished: "完成任务",
  active_days: "活跃天数",
};
async function reportView(p) {
  const serial = ++reportGeneration;
  $("#page").innerHTML =
    tabs(p) +
    `<div class="between"><h1>${esc(p.name)} · ${t("项目报表")}</h1><button id="export" disabled>${t("导出 CSV")}</button></div>
    <div class="row range">${input(t("开始日期"), "since", since, 'type="date"')}${input(t("结束日期"), "until", until, 'type="date"')}${btn("range", t("应用"), "apply", "primary")}${btn("range", t("近 7 天"), "7")}${btn("range", t("全部日期"), "all")}</div>
    <div id="results" class="summary">${t("正在统计…")}</div>`;
  try {
    const res = await fetch("/api", {
      method: "POST",
      headers: { "X-Board": token, "Content-Type": "application/json" },
      body: JSON.stringify({
        kind: "report",
        connection: data.connection,
        project: p.id,
        since,
        until,
      }),
    });
    const r = await res.json();
    if (serial !== reportGeneration || !$("#results") || view !== p.id) return;
    if (r.error) throw Error(r.error);
    const group = (
      label,
      keys,
    ) => `<h3>${t(label)}</h3><div class="tableWrap"><table><thead><tr><th>${t("成员")}</th>${keys.map((k) => "<th>" + t(metrics[k]) + "</th>").join("")}</tr></thead><tbody>
    ${r.rows.map((row) => `<tr><td>${esc(row.email || t("待认领"))}</td>${keys.map((k) => `<td class="${row[k] && ["blocked", "overdue"].includes(k) ? "warn" : ""}">${row[k]}</td>`).join("")}</tr>`).join("")}
    </tbody></table></div>`;
    const totals = r.totals;
    $("#results").innerHTML =
      `<div class="totals">${["assigned", "completed", "blocked", "overdue"].map((k) => `<div><small>${t(metrics[k])}</small><b>${totals[k]}</b></div>`).join("")}</div>` +
      group("当前工作量 · 按负责人", [
        "assigned",
        "open",
        "completed",
        "blocked",
        "overdue",
      ]) +
      group("期间活动 · 按操作者", [
        "created",
        "updated",
        "notes",
        "comments",
        "handoffs",
        "accepted",
        "finished",
        "active_days",
      ]) +
      `<p>${t("日期仅筛选活动。当前工作量含子任务，不含归档。活动含归档历史，同一人重复完成同一任务只计一次。")}</p>`;
    $("#export").disabled = false;
    $("#export").onclick = () => {
      const keys = Object.keys(metrics);
      const csvCell = (value) =>
        '"' +
        String(value)
          .replace(/^[=+@-]/, "'$&")
          .replaceAll('"', '""') +
        '"';
      const rows = [
        [t("成员"), ...keys.map((k) => t(metrics[k]))],
        ...r.rows.map((row) => [
          row.email || t("待认领"),
          ...keys.map((k) => row[k]),
        ]),
      ];
      const link = document.createElement("a");
      link.href = URL.createObjectURL(
        new Blob(
          [
            "\uFEFF",
            rows.map((line) => line.map(csvCell).join(",")).join("\r\n"),
          ],
          { type: "text/csv;charset=utf-8" },
        ),
      );
      link.download =
        "team-" +
        p.id +
        "-" +
        (since || "start") +
        "-" +
        (until || "today") +
        ".csv";
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 60000);
    };
  } catch (e) {
    if ($("#results") && serial === reportGeneration)
      $("#results").textContent = serverMessage(e.message);
  }
}
function range(mode) {
  const local = (d) =>
    [
      d.getFullYear(),
      String(d.getMonth() + 1).padStart(2, "0"),
      String(d.getDate()).padStart(2, "0"),
    ].join("-");
  const now = new Date();
  since = mode === "apply" ? $('[name="since"]').value : "";
  until = mode === "apply" ? $('[name="until"]').value : "";
  if (mode === "7") {
    until = local(now);
    now.setDate(now.getDate() - 6);
    since = local(now);
  }
  reportView(project(view));
}
