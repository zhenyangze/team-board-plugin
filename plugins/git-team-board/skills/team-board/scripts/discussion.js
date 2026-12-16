// Task activity has its own composer. Keep the original task heads and both drafts
// when the board syncs in the background.
let workspace = null;
const space = $("#conversation");
const discussionTabsMap = {
  comments: "讨论",
  tree: "子任务",
  handoffs: "交接记录",
  files: "关联资料",
  log: "操作日志",
};
const operations = {
  comment: "发表评论",
  "edit-comment": "编辑评论",
  withdraw: "撤回评论",
  react: "表情回应",
  create: "新建任务",
  change: "更新任务",
  note: "追加上下文",
  archive: "归档任务",
  restore: "恢复任务",
};
const actionButton = (action, label, id = "", cls = "") =>
  `<button type="button" data-disc="${action}" data-key="${esc(id)}" class="${cls}">${esc(label)}</button>`;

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
    const inline = esc(line).replace(
      /`([^`\n]+)`|\*\*([^*\n]+)\*\*|(^|\s)(@[\w.+-]+@[\w.-]+)/g,
      (_, literal, strong, space, email) =>
        literal
          ? `<code>${literal}</code>`
          : strong
            ? `<strong>${strong}</strong>`
            : `${space}<mark>${email}</mark>`,
    );
    body.push(
      inline
        .replace(/^#{1,4} (.+)$/, "<strong>$1</strong>")
        .replace(/^[-*] /, "• ")
        .replace(/^&gt; (.+)$/, "<q>$1</q>"),
    );
  }
  return `<div class="richText">${body.join("\n")}</div>`;
}

async function openComment(id) {
  const message = data.inbox.find((row) => row.id === id);
  if (!message) return;
  if (message.task_archived) await openArchivedTask(message.task);
  else await api("detail", { task: message.task });
  if (workspace?.card.id !== message.task) return;
  const index = workspace.comments.findIndex(
    (post) => post.id === (message.target || id),
  );
  if (index < 0) return;
  selectTab("comments");
  workspace.limit = Math.max(60, workspace.comments.length - index);
  drawActivity("start");
  mobileTab(true);
  const post =
    $("#activity").querySelectorAll(".post")[
      index - Math.max(0, workspace.comments.length - workspace.limit)
    ];
  post.classList.add("highlight");
  post.scrollIntoView({ block: "center" });
}
function mobileTab(active = !dialog.classList.contains("mobileActivity")) {
  dialog.classList.toggle("mobileActivity", active);
  $("#mobileTab").textContent = t(active ? "任务详情" : "讨论与子任务");
  dialog.scrollTop = 0;
}
function hasDiscussionDraft() {
  return !!(
    workspace &&
    ($("#commentText")?.value ||
      $("#commentFile")?.files.length ||
      $("#commentResource")?.value ||
      workspace.edit)
  );
}
function resetWorkspace() {
  workspace = null;
  dialog.classList.remove("withDiscussion", "mobileActivity");
  space.hidden = true;
  space.replaceChildren();
}
function openWorkspace(card, { history, comments, batches, workflow }) {
  const p = project(card.project);
  workspace = {
    card,
    workflow,
    history,
    batches,
    comments,
    tab: "comments",
    edit: null,
    reply: null,
    collapsed: new Set(),
    limit: 60,
    canWrite: writable(p) && !card.archived,
  };
  dialog.classList.add("withDiscussion");
  mobileTab(false);
  space.hidden = false;
  space.innerHTML = `<div id="discussionTabs"></div>
  <div id="activity"></div>
  <div id="discussionError" role="status"></div>
  <div id="composer" hidden>
    <div id="replyContext"></div>
    <textarea id="commentText" aria-label="${t("评论")}" placeholder="${t("写评论，支持 Markdown 和 @邮箱")}"></textarea>
    <div class="composeTools">
      <select id="mention" aria-label="${t("提及成员")}"></select>
      <label id="attach">${t("附件")}<input id="commentFile" type="file"></label>
      <input type="search" id="resourceQuery" hidden placeholder="${t("按名称或编号搜索")}" aria-label="${t("按名称或编号搜索")}">
      <select id="commentResource" aria-label="${t("关联资料")}"></select>
      ${actionButton("discard", t("清空草稿"), "", "plain") + actionButton("send", t("发表评论"), "", "primary")}
    </div><div id="fileName"></div>
  </div>`;
  $("#editor form").scrollTop = 0;
  $("#resourceQuery").oninput = populateResources;
  $("#commentFile").onchange = () => {
    const input = $("#commentFile");
    if (input.files[0]?.size > 20 * 1024 * 1024) {
      input.value = "";
      $("#discussionError").textContent = t("单文件上限为 20 MiB");
    }
    $("#fileName").textContent = input.files[0]?.name || "";
  };
  $("#mention").onchange = (e) => {
    const el = $("#commentText");
    if (!e.target.value) return;
    const prefix =
      el.selectionStart && !/\s/.test(el.value[el.selectionStart - 1])
        ? " "
        : "";
    el.setRangeText(
      prefix + "@" + e.target.value + " ",
      el.selectionStart,
      el.selectionEnd,
      "end",
    );
    e.target.value = "";
    el.dispatchEvent(new Event("input"));
    el.focus();
  };
  watchText($("#commentText"));
  $("#commentText").onkeydown = (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key === "Enter" && !e.isComposing) {
      e.preventDefault();
      sendComment();
    }
  };
  refreshWorkspace({ history, comments }, "open");
  if (history.at(-1)?.delivery) selectTab("handoffs");
  else if (history.at(-1)?.attachments?.length && card.resources.length)
    selectTab("files");
}
// Keep the resource picker bounded even for projects with thousands of files.
function populateResources() {
  const field = $("#commentResource"),
    search = $("#resourceQuery");
  const selected = field.value,
    q = search.value.trim().toLowerCase();
  const options = [opt("", t("关联资料"), selected)];
  if (selected && resource(selected))
    options.push(
      opt(
        selected,
        fileLabel(resource(selected)) + " · " + pathLabel(resource(selected)),
        selected,
      ),
    );
  let total = 0;
  for (const item of data.library) {
    if (item.project !== workspace.card.project) continue;
    total++;
    if (options.length > 100) break;
    if (
      item.id !== selected &&
      (!q || item.id.includes(q) || pathLabel(item).toLowerCase().includes(q))
    )
      options.push(
        opt(item.id, fileLabel(item) + " · " + pathLabel(item), selected),
      );
  }
  search.hidden = !!workspace.edit || total <= 100;
  field.innerHTML = options.join("");
}
function editContext() {
  const { edit, reply } = workspace,
    target = edit || reply;
  $("#replyContext").innerHTML = target
    ? `<span>${t(edit ? "编辑评论" : "回复")} · ${esc(target.author)} · ${esc(target.text.slice(0, 42))}</span>${actionButton("cancel", t("取消"))}`
    : "";
  populateResources();
  $("#attach").hidden = $("#commentResource").hidden = !!edit;
  $('[data-disc="send"]').textContent = t(edit ? "保存修改" : "发表评论");
}
function clearComposer() {
  workspace.edit = workspace.reply = null;
  for (const key of [
    "commentText",
    "commentResource",
    "resourceQuery",
    "commentFile",
  ])
    $("#" + key).value = "";
  $("#commentText").dispatchEvent(new Event("input"));
  $("#fileName").textContent = "";
  editContext();
}
function refreshWorkspace(detail, kind) {
  const w = workspace,
    current = task(w.card.id),
    p = project(w.card.project);
  Object.assign(w, detail);
  w.records = new Map(w.history.map((e) => [e.id, e]));
  w.batchIndex = new Map(w.batches.map((b) => [b.id, b]));
  w.batchNotes = new Map(w.history.map((e) => [e.id, e.note]));
  w.canWrite = !!current && !current.archived && writable(p);
  w.posts = new Map(w.comments.map((c) => [c.id, c]));
  if (kind === "comment" || kind === "edit-comment") clearComposer();
  else populateResources();
  const people = new Set([
    p.creator,
    ...Object.keys(p.members),
    w.card.creator,
    w.card.owner,
    ...w.comments.map((c) => c.by),
    ...data.tasks.filter((c) => c.project === p.id).map((c) => c.owner),
  ]);
  $("#mention").innerHTML =
    opt("", t("@ 成员"), "") +
    [...people]
      .filter((e) => e && e !== data.me)
      .map((e) => opt(e, e))
      .join("");
  const stale =
    !current ||
    current.heads.map((h) => h.id).join() !==
      w.card.heads.map((h) => h.id).join();
  // Keep the original heads and inputs while the user is editing.
  if (!w.editMode && current) {
    w.card = current;
    drawTaskSummary();
  }
  $("#discussionError").textContent =
    stale && (!current || w.editMode)
      ? t("任务状态已更新，请重新打开卡片核对")
      : data.pending
        ? t("已保存到本地 · 待重试")
        : "";
  if (w.reply || w.edit) {
    const target = w.posts.get((w.reply || w.edit).id);
    if (!target || target.withdrawn)
      $("#discussionError").textContent = t("原评论不存在或已撤回");
    if (w.reply) {
      w.reply = target;
      editContext();
    }
  }
  drawActivity(
    ["comment", "open"].includes(kind)
      ? "end"
      : kind === "sync"
        ? "follow"
        : "keep",
  );
}
async function receiveUpdates(board, start) {
  const w = workspace,
    current = board.tasks.find((c) => c.id === w.card.id);
  let detail = { history: w.history, comments: w.comments };
  if (
    current &&
    ["seq", "count", "comment_count"].some(
      (key) => current[key] !== task(w.card.id)?.[key],
    )
  ) {
    const response = await fetch("/api", {
      method: "POST",
      headers: { "X-Board": token, "Content-Type": "application/json" },
      body: JSON.stringify({
        kind: "detail",
        task: w.card.id,
        connection: data.connection,
        revision: board.revision,
      }),
    });
    detail = await response.json();
    if (detail.error) throw Error(detail.error);
  }
  if (start !== generation || busy || w !== workspace || !dialog.open) return;
  data = board;
  render();
  showSync(!board.pending);
  refreshWorkspace(detail, "sync");
}
function fileLinks(ids) {
  return ids
    .map((id) => {
      const r = resource(id);
      return r
        ? btn("preview", fileIcon(r) + esc(pathLabel(r)), id, "linkItem")
        : "";
    })
    .join("");
}
function postMarkup(c) {
  const original = workspace.posts.get(c.reply_to);
  const reply = original
    ? `<blockquote>${esc(original.author)} · ${esc(original.withdrawn ? t("评论已撤回") : original.text.slice(0, 100).replaceAll("**", ""))}</blockquote>`
    : "";
  const mine = c.by === data.me;
  const controls = workspace.canWrite
    ? actionButton("reply", t("回复"), c.id) +
      (mine
        ? actionButton("edit", t("编辑"), c.id) +
          actionButton("withdraw", t("撤回"), c.id)
        : "") +
      actionButton("emojis", "☺ +", c.id)
    : "";
  const chips = Object.entries(c.reactions)
    .map(
      ([emoji, users]) =>
        `<button type="button" data-disc="react" data-key="${esc(c.id)}" data-emoji="${esc(emoji)}" title="${esc(users.join(", "))}" aria-pressed="${users.includes(data.me)}" ${workspace.canWrite ? "" : "disabled"}>${esc(emoji)} ${users.length}</button>`,
    )
    .join("");
  return `<article class="post" data-post="${esc(c.id)}">${avatar(c.author)}
    <div><div class="byline"><strong title="${esc(c.by)}">${esc(c.author)}</strong><small>${mine ? t("我") + " · " : ""}${when(c)} ${c.edited_at ? t("已编辑") : ""}</small></div>
    ${c.withdrawn ? `<small>${t("评论已撤回")}</small>` : reply + markdown(c.text) + fileLinks(c.attachments) + `<div class="postActions">${chips}${controls}</div><div class="emojis" hidden></div>`}</div></article>`;
}
function treeMarkup(root) {
  const records = new Map(data.tasks.map((c) => [c.id, c]));
  const seen = new Set(),
    rows = [],
    stack = [[root, 0]];
  while (stack.length && rows.length < workspace.limit) {
    const [card, depth] = stack.pop();
    if (seen.has(card.id)) continue;
    seen.add(card.id);
    const hasChildren = card.children?.length,
      closed = workspace.collapsed.has(card.id);
    const title = depth
      ? btn(
          records.has(card.id) ? "related" : "archivedTask",
          esc(card.title),
          card.id,
          "plain",
        )
      : `<strong>${esc(card.title)}</strong>`;
    const canAdd = workspace.canWrite && !card.archived && !card.completed;
    rows.push(`<div class="treeNode" style="margin-inline-start:${Math.min(depth, 6) * 14}px"><div class="nodeTitle">${hasChildren ? actionButton("toggle", closed ? "▸" : "▾", card.id) : "↳"}${title}${canAdd ? btn("subtask", t("＋ 子任务"), card.id) : ""}</div>
      <small>${card.archived ? t("已归档") : esc(stageLabel(project(card.project), card.stage)) + " · " + esc(card.owner || t("待认领"))}</small>${card.priority ? badges(card) : ""}</div>`);
    if (hasChildren && !closed)
      for (let i = card.children.length - 1; i >= 0; i--) {
        const id = card.children[i];
        stack.push([
          records.get(id) || { id, title: taskName(card, id), archived: true },
          depth + 1,
        ]);
      }
  }
  return (
    rows.join("") + (stack.length ? actionButton("more", t("加载更多")) : "")
  );
}
function textChange(e) {
  if (e.kind !== "create" && !("title" in e || "description" in e)) return "";
  return `<details class="textChange" data-event="${esc(e.id)}"><summary>${t(e.kind === "create" ? "新建任务" : "编辑任务")} · ${esc(e.title || t("任务描述"))}</summary></details>`;
}
// Render a historical description only when its entry is expanded.
space.addEventListener(
  "toggle",
  (event) => {
    const box = event.target;
    if (!box.matches(".textChange") || !box.open || box.childElementCount > 1)
      return;
    const e = workspace?.records.get(box.dataset.event);
    if (!e) return;
    const description = e.kind === "create" ? e.note : e.description;
    box.insertAdjacentHTML(
      "beforeend",
      `<div>${e.kind === "change" ? `<small>${esc(e.note)}</small>` : ""}${description === undefined ? "" : description ? markdown(description) : `<small>${t("已清空描述")}</small>`}</div>`,
    );
  },
  true,
);
function recordMarkup(e) {
  const p = project(workspace.card.project);
  const action =
    e.delivery?.type === "complete"
      ? "已交付"
      : e.delivery?.type === "handoff"
        ? "转交任务"
        : e.accepts
          ? "已确认接手"
          : operations[e.discussion || e.kind] || "追加上下文";
  const state = e.stage
    ? esc(stageLabel(p, e.stage)) + " · " + esc(e.owner || t("待认领"))
    : "";
  return `<div class="record"><small>${esc(e.author)} · ${esc(e.by)} · ${when(e)}</small>
    <div>${t(action)} ${state}</div>${workspace.tab === "log" ? textChange(e) : `<small>${esc(describePlan(e))}</small>${markdown(e.note)}${deliveryMarkup(e)}`}</div>`;
}
function selectTab(tab) {
  workspace.tab = tab;
  workspace.limit = 60;
  drawActivity(tab === "comments" ? "end" : "start");
}
function drawActivity(mode) {
  const w = workspace,
    card = task(w.card.id) || w.card,
    box = $("#activity");
  const top = box.scrollTop,
    height = box.scrollHeight,
    atEnd = height - top - box.clientHeight < 30;
  const handoffs = w.history.filter(
    (e) => !e.discussion && !e.automatic_note && e.kind !== "create",
  );
  const files = [
    ...new Set([
      ...card.resources,
      ...w.batches.flatMap((b) => b.files.map((f) => f.id)),
      ...w.comments.flatMap((c) => c.attachments),
    ]),
  ];
  const counts = {
    comments: w.comments.filter((c) => !c.withdrawn).length,
    tree: card.children.length,
    handoffs: handoffs.length,
    files: files.length,
  };
  $("#discussionTabs").innerHTML = Object.entries(discussionTabsMap)
    .map(([key, label]) =>
      actionButton(
        "tab",
        t(label) + (counts[key] ? " " + counts[key] : ""),
        key,
        w.tab === key ? "selected" : "",
      ),
    )
    .join("");
  $("#composer").hidden = w.tab !== "comments" || !w.canWrite;
  if (w.tab === "tree") box.innerHTML = treeMarkup(card);
  else {
    const posts = w.tab === "comments";
    const rows = posts
      ? w.comments
      : w.tab === "files"
        ? files
        : w.tab === "log"
          ? w.history
          : handoffs;
    const more =
      rows.length > w.limit ? actionButton("more", t("加载更多")) : "";
    const content = posts
      ? more + rows.slice(-w.limit).map(postMarkup).join("")
      : (w.tab === "files"
          ? versionList(rows)
          : rows.slice(-w.limit).reverse().map(recordMarkup).join("")) +
        (w.tab === "files" ? "" : more);
    box.innerHTML =
      content ||
      `<div class="empty">${t(posts ? "还没有评论" : "暂无记录")}</div>`;
  }
  if (mode === "end" || (mode === "follow" && atEnd && w.tab === "comments"))
    box.scrollTop = box.scrollHeight;
  else if (mode === "more" && w.tab === "comments")
    box.scrollTop = top + box.scrollHeight - height;
  else box.scrollTop = mode === "start" ? 0 : top;
}
async function sendComment() {
  const w = workspace;
  if (busy || !w?.canWrite || w.reading) return;
  if (!validateTextFields($("#composer"))) return;
  const text = $("#commentText").value,
    file = $("#commentFile").files[0],
    rid = $("#commentResource").value;
  if (!text.trim()) {
    $("#discussionError").textContent = t("请输入评论");
    $("#commentText").focus();
    return;
  }
  const fields = { task: w.card.id, note: text };
  if (w.edit)
    Object.assign(fields, { target: w.edit.id, version: w.edit.version });
  else
    Object.assign(fields, {
      reply_to: w.reply?.id || "",
      resources: rid ? [rid] : [],
    });
  space.inert = true;
  try {
    if (file && !w.edit) {
      if (file.size > 20 * 1024 * 1024) throw Error(t("单文件上限为 20 MiB"));
      w.reading = busy = true;
      document.body.setAttribute("aria-busy", "true");
      const content = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(reader.result.split(",")[1]);
        reader.onerror = () => reject(Error(t("文件读取失败")));
        reader.readAsDataURL(file);
      });
      fields.file = { name: file.name, content };
      w.reading = busy = false;
    }
    await api(w.edit ? "edit-comment" : "comment", fields);
  } catch (e) {
    $("#discussionError").textContent = e.message;
  } finally {
    space.inert = false;
    w.reading = busy = false;
    document.body.removeAttribute("aria-busy");
  }
}
space.onclick = (e) => {
  const b = e.target.closest("[data-disc]");
  if (!b || busy || !workspace) return;
  const { disc, key, emoji } = b.dataset,
    w = workspace,
    c = w.posts.get(key);
  if (disc === "tab") return selectTab(key);
  if (disc === "more") {
    w.limit += 60;
    return drawActivity("more");
  }
  if (disc === "toggle") {
    if (w.collapsed.has(key)) w.collapsed.delete(key);
    else w.collapsed.add(key);
    return drawActivity("keep");
  }
  if (!w.canWrite) return;
  if (disc === "send") return sendComment();
  if (disc === "discard") {
    if (!hasDiscussionDraft() || confirm(t("放弃未保存的编辑？")))
      clearComposer();
    return;
  }
  if (disc === "cancel") {
    if (w.edit) clearComposer();
    else {
      w.reply = null;
      editContext();
    }
    return;
  }
  if (!c || c.withdrawn) return;
  if (disc === "edit" || disc === "reply") {
    if (
      (w.edit || disc === "edit") &&
      hasDiscussionDraft() &&
      !confirm(t("放弃未保存的编辑？"))
    )
      return;
    if (w.edit || disc === "edit") clearComposer();
    if (disc === "edit") {
      w.edit = c;
      $("#commentText").value = c.text;
      $("#commentText").dispatchEvent(new Event("input"));
    } else w.reply = c;
    editContext();
    return $("#commentText").focus();
  }
  if (
    disc === "withdraw" &&
    confirm(t("撤回这条评论？Git 历史和资料库中的文件会保留。"))
  )
    return api("withdraw", {
      task: w.card.id,
      target: key,
      version: c.version,
    });
  if (disc === "emojis") {
    const menu = b.closest(".post").querySelector(".emojis");
    menu.innerHTML = ["👍", "❤️", "🎉", "👀", "✅", "🤔"]
      .map(
        (symbol) =>
          `<button type="button" data-disc="react" data-key="${esc(key)}" data-emoji="${symbol}">${symbol}</button>`,
      )
      .join("");
    menu.hidden = !menu.hidden;
  }
  if (disc === "react")
    return api("react", {
      task: w.card.id,
      target: key,
      emoji,
      remove: c.reactions[emoji]?.includes(data.me) || false,
    });
};
