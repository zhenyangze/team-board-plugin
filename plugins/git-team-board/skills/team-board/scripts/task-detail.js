// Only create the requested editor. Reading and editing share the discussion,
// but the task and comment drafts have independent lifetimes.
function details(id, detail) {
  const card = task(id);
  modal(card.title, "", "dismiss", t("关闭"));
  openWorkspace(card, detail);
}

function taskRights(card, p) {
  const write = writable(p);
  const edit = write && (admin(p) || card.creator === data.me || mine(card));
  return { write, edit, active: edit && !card.archived && !card.conflict };
}
function taskButton(mode, label, style = "") {
  return btn("taskAction", t(label), mode, style);
}
function taskControls(card, p) {
  const { write, edit, active } = taskRights(card, p);
  if (!write || card.archived)
    return card.archived && edit
      ? taskButton("restore", "恢复任务", "primary")
      : "";
  const handoff = taskButton("handoff", "追加交接");
  if (card.conflict)
    return handoff + (edit ? taskButton("merge", "核对冲突", "primary") : "");
  const menu = [
    card.review_id && canReview(card, p)
      ? taskButton("reject", "退回修改")
      : "",
    !card.completed ? btn("subtask", t("＋ 添加子任务"), card.id) : "",
    active ? taskButton("archive", "归档任务", "archiveAction") : "",
  ].join("");
  const more = menu
    ? `<details class="taskMore"><summary>${t("更多")} ···</summary><div>${menu}</div></details>`
    : "";
  let primary = "";
  const { active: working } = workspace.workflow;
  if (card.review_id)
    return (
      more +
      handoff +
      (canReview(card, p) ? taskButton("approve", "完成验收", "primary") : "")
    );
  if (!card.owner && !card.completed && canAssign(p, data.me))
    primary = taskButton("take", "认领任务", "primary");
  else if (active) {
    if (card.completed) primary = taskButton("reopen", "重新打开", "primary");
    else if (
      working &&
      card.stage === p.stages[0] &&
      !card.blocked &&
      mine(card)
    )
      primary = taskButton("start", "开始处理", "primary");
    else primary = taskButton("progress", "更新进度", "primary");
  }
  return (
    more +
    (primary ? handoff + primary : taskButton("handoff", "追加交接", "primary"))
  );
}

function taskMeta(card, p) {
  const canEdit = taskRights(card, p).active;
  const names = workspace.history.findLast(
    (e) => e.by === card.owner && e.author,
  )?.author;
  const personLabel = !card.owner
    ? t("待认领")
    : card.owner === data.me
      ? t("我负责")
      : memberName(p, card.owner) || names || card.owner.split("@")[0];
  const due = card.due
    ? (card.overdue ? t("已逾期") + " · " : "") +
      new Date(card.due + "T00:00:00").toLocaleDateString(locale, {
        month: "short",
        day: "numeric",
        ...(card.due.slice(0, 4) !== data.today.slice(0, 4)
          ? { year: "numeric" }
          : {}),
      })
    : t("无截止日");
  const chip = (key, label, value, hint, cls = "") => {
    const title = esc(t(label) + " · " + hint);
    return canEdit
      ? `<button type="button" data-op="taskAction" data-id="${key}" title="${title}" aria-label="${title}" class="${cls}">${esc(value)}</button>`
      : `<span class="${cls}" title="${title}">${esc(value)}</span>`;
  };
  const stage = card.archived ? t("已归档") : stageLabel(p, card.stage);
  const cc = card.cc || [];
  const copyLabel = cc.length
    ? t("抄送") + " " + ccSummary(p, cc)
    : "+ " + t("抄送人");
  return `<div class="taskMeta">
    ${chip("progress", "进度阶段", stage, stage, "detailStage")}
    ${chip("owner", "负责人", personLabel, card.owner || personLabel)}
    ${
      canEdit
        ? chip("cc", "抄送人", copyLabel, cc.join(", ") || t("选填，可多选"))
        : cc.length
          ? `<details class="ccList"><summary>${esc(copyLabel)}</summary>${cc.map((email) => `<small>${esc(email)}</small>`).join("")}</details>`
          : ""
    }
    ${chip("due", "截止日期", due, card.due || due, card.overdue ? "warn" : "")}
    ${chip("priority", "优先级", priorityLabel(card.priority), priorityLabel(card.priority))}
    </div>`;
}

const taskFieldLabels = {
  title: "任务标题",
  description: "任务描述",
  stage: "进度阶段",
  owner: "负责人",
  cc: "抄送人",
  goal: "交付目标",
  criteria: "验收标准",
  priority: "优先级",
  due: "截止日期",
  parent: "父任务",
  depends_on: "前置任务",
  resources: "关联资料",
  archive: "已归档",
  baseline: "定稿",
  adopted: "采用版本",
};

function simpleConflict(card) {
  return (
    card.conflict_fields?.length &&
    card.conflict_fields.every((k) =>
      ["priority", "stage", "due", "title", "description"].includes(k),
    )
  );
}
function conflictValue(head, key, p) {
  if (key === "stage") return stageLabel(p, head.stage);
  if (key === "priority") return priorityLabel(head.priority);
  if (key === "due") return head.due || t("无截止日");
  return branchText(head)[key];
}
function attention(card, p) {
  if (card.conflict) {
    const label = card.conflict_fields
      ?.map((key) => t(taskFieldLabels[key]))
      .join("、");
    const summary = label
      ? t("需要核对") + " · " + label
      : t("多人同时修改，请核对后确认阶段和负责人。");
    if (simpleConflict(card))
      return `<div class="detailAlert">${esc(summary)}</div>`;
    return `<div class="detailAlert">${esc(summary)}${card.heads.map((h) => `<p>${esc(h.author)} → ${esc(stageLabel(p, h.stage))} · ${esc(h.owner || t("待认领"))} · ${esc(describePlan(h))}</p>`).join("")}</div>`;
  }
  const alerts = [];
  if (card.blocked)
    alerts.push(
      card.relation_issue
        ? t("关系异常")
        : t("受阻") +
            " · " +
            card.blocked_by.map((id) => esc(taskName(card, id))).join("、"),
    );
  return alerts
    .map((text) => `<div class="detailAlert">${text}</div>`)
    .join("");
}

function taskExcerpt(text) {
  if (text.length <= 260 && text.split("\n").length <= 5) return markdown(text);
  const first = Array.from(
    text
      .replace(/^ {0,3}```[^\n]*\n/gm, "")
      .split("\n", 4)
      .join("\n"),
  )
    .slice(0, 240)
    .join("");
  return `<details class="longNote"><summary><span>${esc(first)}…</span><b>${t("展开全文")}</b><b>${t("收起全文")}</b></summary>${markdown(text)}</details>`;
}

// Resolve only the active branches. Descriptions never travel in list rows.
function branchText(head) {
  const first = workspace.history[0],
    events = workspace.records;
  return {
    title: events.get(head.title_revision)?.title ?? first.title,
    description:
      events.get(head.description_revision)?.description ?? first.note,
  };
}
function taskDescription(card, p) {
  const editable = taskRights(card, p).active && !card.completed;
  const head = card.heads.at(-1);
  const current = branchText(head);
  const revised = card.heads.some(
    (h) => h.title_revision || h.description_revision,
  );
  if (!editable && !revised && !current.description) return "";
  const label =
    workspace.batches.length > 1 && !head.description_revision
      ? "初始描述"
      : "任务描述";
  return `<div class="readSection taskDescription"><div class="between">
    <h3>${t(label)}</h3><div class="row">
    ${revised ? btn("taskTab", t("修改记录"), "log", "plain") : ""}
    ${editable ? taskButton("properties", "编辑任务", "editTask") : ""}
    </div></div>${current.description ? taskExcerpt(current.description) : ""}</div>`;
}
function textEditor(choices) {
  const chooser =
    choices.length > 1
      ? `<label>${t("选择要保留的版本")}<select required id="textChoice">
    ${opt("", t("选择要保留的版本"), "")}${choices.map((v, i) => opt(i, workspace.card.heads[i].author + " · " + workspace.card.heads[i].id.slice(0, 8) + " · " + v.title, "")).join("")}
    </select></label><small>${t("核对并编辑合并后的内容")}</small>`
      : "";
  return (
    chooser +
    input(t("任务标题"), "title", "", "required") +
    `<label>${t("背景与验收标准")}<textarea name="description" rows="6"></textarea></label>`
  );
}
function initTextEditor(choices) {
  $(".taskEdit").addEventListener("input", () => {
    if ($("#error").textContent === t("任务内容没有变化"))
      $("#error").textContent = "";
  });
  const title = $("#fields input[name=title]"),
    description = $("#fields textarea[name=description]");
  const fill = ({ title: name, description: text }) => {
    title.value = name;
    description.value = text;
    for (const field of [title, description])
      field.dispatchEvent(new Event("input"));
  };
  const choice = $("#textChoice");
  if (choice) {
    title.readOnly = description.readOnly = true;
    choice.onchange = () => {
      title.readOnly = description.readOnly = !choice.value;
      if (choice.value) fill(choices[Number(choice.value)]);
    };
  } else {
    fill(choices[0]);
    // Compare with the values displayed by the browser, including normalized
    // line endings. A title-only edit must leave a CLI-created CRLF note alone.
    workspace.originalText = {
      title: title.value,
      description: description.value,
    };
  }
}
function drawTaskSummary() {
  const { card, history, batches } = workspace,
    p = project(card.project);
  $("#heading").textContent = card.title;
  const latest = history.findLast(
    (e) =>
      e.kind !== "create" &&
      !e.discussion &&
      !e.automatic_note &&
      !e.accepts &&
      !e.baseline &&
      !e.adopted &&
      e.note,
  );
  const links = related(card, p, batches);
  const summary = `<div class="between taskIdentity">
      <small title="#${card.id}">${esc(p.name)}　/　#${card.id.slice(0, 8)}</small>${copyButton(card.id, true)}
    </div>
    ${taskMeta(card, p)}${attention(card, p)}
    ${goalSummary(card, p)}
    ${taskDescription(card, p)}
    ${batches.length ? `<div class="readSection" id="versionBox"><h3>${t("附件版本")}</h3>${versionPanel(card, batches, latest)}</div>` : ""}
    ${
      latest
        ? `<div class="readSection"><div class="between"><h3>${t("最新交接")}</h3>${btn("taskTab", t("查看记录") + " ›", "handoffs", "plain")}</div>
       ${taskExcerpt(latest.note)}<small>${esc(latest.author)} · ${when(latest)}</small></div>`
        : ""
    }
    <div id="taskLinks">${links}</div>`;
  // Preserve open excerpts, focus and menu state when other cards sync.
  if (workspace.summary !== summary) {
    $("#fields").innerHTML = summary;
    workspace.summary = summary;
  }
  const controls = taskControls(card, p);
  if (workspace.controls !== controls) {
    $("#actions").innerHTML = controls;
    workspace.controls = controls;
  }
}

dialog.addEventListener("click", (event) => {
  const menu = $(".taskMore[open]");
  if (menu && !menu.contains(event.target)) menu.open = false;
});

// Each choice fills one field only. Keep the unedited values from the
// merged projection, including independent edits on the competing branches.
function conflictEditor(card, p) {
  const rows = card.conflict_fields
    .map((key) => {
      const name = t(taskFieldLabels[key]);
      const options = card.heads
        .map((h, index) => {
          const text = conflictValue(h, key, p);
          const preview = text.length > 85 ? text.slice(0, 85) + "…" : text;
          return opt(
            String(index),
            h.author + " · " + (preview || t("空白")),
            "",
          );
        })
        .join("");
      const editor =
        key === "stage" || key === "priority"
          ? `<select name="${key}" aria-label="${name}">${(key === "stage" ? p.stages : priorities).map((val) => opt(val, key === "stage" ? stageLabel(p, val) : priorityLabel(val), "")).join("")}</select>`
          : key === "description"
            ? `<textarea name="description" aria-label="${name}" rows="6"></textarea>`
            : `<input aria-label="${name}" name="${key}" type="${key === "due" ? "date" : "text"}" ${key === "title" ? "required" : ""}>`;
      return `<div class="mergeField"><label>${name}<select required data-merge-field="${key}" ${key === "description" ? 'id="textChoice"' : ""}>${opt("", t("选择要保留的版本"), "")}${options}</select></label>
      <div hidden><label>${editor}</label></div></div>`;
    })
    .join("");
  workspace.editMode = "merge";
  $("#error").textContent = "";
  $("#fields").innerHTML = `<div class="taskEdit">
    <input type="hidden" name="task" value="${esc(card.id)}">
    <h3>${t("核对冲突")}</h3><small>${t("逐项选择，可在选中后编辑。其他改动会保留。")}</small>
    ${rows}${note(t("合并说明"))}</div>`;
  $("#actions").innerHTML =
    taskButton("cancel", "取消", "plain") +
    `<button class="primary" value="change">${t("确认并合并")}</button>`;
  enhanceEditor("change");
  for (const choice of document.querySelectorAll("[data-merge-field]")) {
    const key = choice.dataset.mergeField;
    const field = $(`#fields [name="${key}"]`);
    const box = choice.closest(".mergeField").lastElementChild;
    choice.onchange = () => {
      box.hidden = !choice.value;
      if (box.hidden) return;
      const head = card.heads[Number(choice.value)];
      field.value = ["title", "description"].includes(key)
        ? branchText(head)[key]
        : head[key];
      field.dispatchEvent(new Event("input"));
    };
  }
  $("#fields").scrollTop = 0;
  $("[data-merge-field]").focus({ preventScroll: true });
}

function taskAction(mode) {
  const w = workspace;
  if (!w) return;
  if (mode === "cancel") {
    if (dialog.dataset.dirty && !confirm(t("放弃未保存的编辑？"))) return;
    delete dialog.dataset.dirty;
    w.editMode = null;
    w.summary = w.controls = null;
    $("#error").textContent = "";
    // A refresh may have delivered a new head while the form was open.
    const current = task(w.card.id);
    if (
      current &&
      [
        t("任务状态已更新，请重新打开卡片核对"),
        t("任务状态已更新，保存时会核对改动。"),
      ].includes($("#discussionError").textContent)
    )
      $("#discussionError").textContent = "";
    w.card = current || w.card;
    drawTaskSummary();
    $("#fields").scrollTop = 0;
    return;
  }
  const card = w.card,
    p = project(card.project);
  if (["approve", "reject", "submit", "goal", "askGoal"].includes(mode))
    return reviewEditor(mode, card, p);
  if (mode === "merge" && simpleConflict(card)) return conflictEditor(card, p);
  if (mode === "take") {
    if (hasDiscussionDraft()) {
      $("#discussionError").textContent = t("请先发送或取消评论草稿。");
      selectTab("comments");
      mobileTab(true);
      return;
    }
    return api("claim", {
      task: card.id,
      expected: card.heads.map((h) => h.id),
      note: t("认领任务"),
      automatic_note: true,
    });
  }
  const { active } = taskRights(card, p);
  const { active: working } = w.workflow;
  const preferred = {
    start: working,
    reopen: working || p.stages[0],
  };
  const stage = preferred[mode] || card.stage;
  const headings = {
    properties: "编辑任务",
    owner: "负责人",
    cc: "抄送人",
    priority: "优先级",
    due: "截止日期",
    start: "开始处理",
    progress: "更新进度",

    reopen: "重新打开",
    archive: "归档任务",
    restore: "恢复任务",
    merge: "核对冲突",
    handoff: "追加交接",
  };
  const editing = mode === "properties";
  const choices = editing || mode === "merge" ? card.heads.map(branchText) : [];
  const mergeText =
    mode === "merge" &&
    choices.some(
      (v) =>
        v.title !== choices[0].title ||
        v.description !== choices[0].description,
    );
  const transition = ["start", "progress", "reopen", "merge"].includes(mode);
  const handoff = mode === "handoff";
  const plan = ["properties", "priority", "due", "merge"].includes(mode);
  const ownerField = owner(card.owner);
  const kind =
    mode === "archive" || mode === "restore"
      ? mode
      : handoff
        ? "note"
        : "change";
  const stageField = `<label>${t("进度阶段")}<select name="stage">${p.stages
    .filter(
      (s) => s === stage || (s !== p.stages.at(-1) && s !== w.workflow.review),
    )
    .map((s) => opt(s, stageLabel(p, s), stage))
    .join("")}</select></label>`;
  const extra = transition || handoff;
  const required = ["merge", "archive", "restore", "handoff"].includes(mode);
  const noteLabel =
    mode === "restore"
      ? "恢复原因"
      : mode === "archive"
        ? "归档原因"
        : handoff
          ? "交接说明"
          : "进展说明";
  const delivery = extra && (active || mode === "merge");
  w.editMode = mode;
  $("#error").textContent = "";
  $("#fields").innerHTML = `<div class="taskEdit">
    <input type="hidden" name="task" value="${card.id}">
    <div class="between"><h3>${t(headings[mode])}</h3>${copyButton(card.id, true)}</div>
    ${mode === "merge" ? attention(card, p) : ""}
    ${editing || mergeText ? textEditor(editing ? choices.slice(-1) : choices) : ""}
    ${transition || editing ? stageField : ""}
    ${mode === "owner" || mode === "properties" || mode === "merge" ? ownerField : ""}
    ${editing || mode === "merge" || mode === "cc" ? ccPicker(mode === "cc" || card.conflict_fields?.includes("cc")) : ""}
    ${(editing || mode === "merge") && canReview(card, p) && !card.completed ? goalForm(card) : ""}
    ${plan ? planForm(card, mode) : ""}
    ${editing ? note(t("修改说明（选填）"), false) + `<small>${t("保存后将通知任务创建者、负责人和抄送人")}</small>` : note(t(noteLabel) + (required ? "" : " " + t("（选填）")), required)}
    ${delivery ? deliveryForm() : ""}
    ${extra && active ? `<details class="editFold"><summary>${t("指定接手人")}</summary>${ownerField}</details>` : ""}
    ${extra ? `<details class="editFold"><summary>${t("更多选项")}</summary>${btn("outline", t("插入交接提纲"), "", "plain outline")}${notify()}<small>${t("仓库成员可读。自动通知任务创建者、相关负责人和抄送人。")}</small></details>` : ""}
    </div>`;
  const save = {
    merge: "确认并合并",
    archive: "归档任务",
    restore: "恢复任务",
    handoff: "保存交接",
    start: "开始处理",
    reopen: "重新打开",
  };
  $("#actions").innerHTML =
    taskButton("cancel", "取消", "plain") +
    `<button class="primary" value="${kind}">${t(save[mode] || "保存修改")}</button>`;
  if (preferred[mode]) {
    const field = $("#fields select[name=stage]");
    field.onchange = () => {
      $("#actions .primary").textContent = t(
        field.value === stage ? save[mode] : "保存修改",
      );
    };
  }
  initGoal();
  if (plan || mode === "cc") setupPickers(p, card);
  if (delivery) initDelivery();
  enhanceEditor(kind);
  if (editing || mergeText)
    initTextEditor(editing ? choices.slice(-1) : choices);
  $("#fields").scrollTop = 0;
  if (mode === "cc") {
    $(".ccPicker input").focus({ preventScroll: true });
    return;
  }
  const focus = transition
    ? "stage"
    : editing
      ? "title"
      : plan || mode === "owner"
        ? mode
        : "note";
  $("#fields [name=" + focus + "]")?.focus({ preventScroll: true });
}

function taskSubmission(kind, fields, evidence) {
  const card = workspace.card,
    mode = workspace.editMode;
  if (mode === "approve") fields.confirm = fields.confirm === "on";
  if (mode === "reject")
    fields.note = [$("#reason").value, fields.note.trim()]
      .filter(Boolean)
      .join(" · ");
  if (mode === "properties") {
    fields.title = fields.title.trim();
    for (const key of ["title", "description"]) {
      if (fields[key] === workspace.originalText[key]) delete fields[key];
    }
  }
  if (mode === "merge") {
    fields.stage ??= card.stage;
    fields.owner ??= card.owner;
    return kind;
  }
  const changes = [];
  for (const key of [
    "title",
    "description",
    "owner",
    "cc",
    "goal",
    "criteria",
    "stage",
    "priority",
    "due",
    "parent",
    "depends_on",
    "resources",
  ]) {
    if (!(key in fields)) continue;
    if (JSON.stringify(fields[key]) === JSON.stringify(card[key]))
      delete fields[key];
    else changes.push(key);
  }
  if (mode === "handoff" && (changes.length || evidence)) kind = "change";
  if (kind !== "change") return kind;
  if (!evidence) fields.merge_disjoint = true;
  if (!changes.length && !evidence) {
    if (mode === "properties" || mode === "goal") {
      $("#error").textContent = t("任务内容没有变化");
      return null;
    }
    if (fields.note?.trim()) return "note";
    $("#error").textContent = t("请修改任务或填写进展说明");
    return null;
  }
  if (!fields.note?.trim()) {
    if (!evidence) fields.automatic_note = true;
    fields.note = changes.length
      ? t("更新任务") +
        " · " +
        changes.map((key) => t(taskFieldLabels[key])).join(" / ")
      : t("交付成果与附件");
  }
  return kind;
}
