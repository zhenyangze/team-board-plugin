// Display names are search hints only. The form always submits an email.
function memberName(p, email) {
  if (!email) return "";
  return (
    p.member_names[email] ||
    data.directory[email] ||
    (email === data.me ? data.config.name : "")
  );
}
function isListed(p, email) {
  return email === p.creator || Object.hasOwn(p.members, email);
}
function memberRole(p, email) {
  return email === p.creator ? "owner" : p.members[email] || p.default_role;
}
function canAssign(p, email) {
  return (
    memberRole(p, email) !== "viewer" &&
    (p.assignment_mode === "open" || isListed(p, email))
  );
}
function memberRows(p) {
  const known = new Set([
    p.creator,
    ...Object.keys(p.members),
    data.me,
    ...Object.keys(data.directory),
  ]);
  for (const card of data.tasks)
    if (card.project === p.id && card.owner) known.add(card.owner);
  return [...known].map((email) => ({
    email,
    name: memberName(p, email),
    role: memberRole(p, email),
    listed: isListed(p, email),
  }));
}
function matchesMember(row, q) {
  return [row.name, row.email].some((value) =>
    value
      .normalize("NFKC")
      .toLowerCase()
      .includes(q.normalize("NFKC").toLowerCase()),
  );
}
function memberInfo(row) {
  const label = row.name || row.email.split("@")[0];
  return `${avatar(label)}<span class="memberText"><strong>${esc(label)}</strong><small>${esc(row.email)}</small></span>`;
}
function owner(email = "") {
  return `<div class="ownerPicker">
    <div class="between"><label for="assignee">${t("负责人")}</label><button type="button" class="plain" id="selfAssign">${t("分给我")}</button></div>
    <div class="ownerBox">
      <input id="assignee" name="owner" role="combobox" aria-controls="teamEmails" aria-expanded="false" aria-autocomplete="list" aria-describedby="ownerHint" value="${esc(email)}" placeholder="${t("搜索姓名或邮箱，留空可认领")}" autocomplete="off" spellcheck="false" maxlength="120">
      <div id="teamEmails" role="listbox" aria-label="${t("可选负责人")}" hidden></div>
    </div>
    <div class="ownerHelp"><small id="ownerHint" role="status"></small><button type="button" id="newEmail" class="plain" hidden>${t("使用新邮箱")}</button></div>
  </div>`;
}
function initOwnerPicker(p) {
  const field = $("#assignee"),
    box = $("#teamEmails"),
    hint = $("#ownerHint"),
    add = $("#newEmail"),
    self = $("#selfAssign");
  const original = field.value;
  const rows = memberRows(p);
  const known = new Map(rows.map((r) => [r.email, r]));
  const eligible = rows.filter((r) => canAssign(p, r.email));
  const manual = p.assignment_mode === "open" && p.default_role !== "viewer";
  let confirmed = "",
    active = -1,
    visible = [];
  const value = () => field.value.trim().toLowerCase();
  function validate() {
    const email = value(),
      row = known.get(email);
    self.hidden = !canAssign(p, data.me) || email === data.me;
    add.hidden = true;
    let error = "";
    if (!email)
      hint.textContent = manual ? "" : t("仅可选择已列名的可写项目成员");
    else if (email === original || (row && canAssign(p, email)))
      hint.textContent = row
        ? [row.name, roleLabel(row.role)].filter(Boolean).join(" · ")
        : "";
    else if (row || !manual)
      error =
        row?.role === "viewer"
          ? t("该负责人是只读成员，请先调整项目角色")
          : t("请从可选成员中选择负责人");
    else if (/^[^\s<>@,;]+@[^\s<>@,;]+$/.test(email)) {
      if (email === confirmed)
        hint.textContent = t("新邮箱尚未登记，请核对拼写");
      else {
        error = t("未在目录中找到该邮箱");
        add.hidden = false;
      }
    } else error = t("请选择成员或输入完整邮箱");
    if (error) hint.textContent = error;
    field.setCustomValidity(error);
  }
  function hide() {
    box.hidden = true;
    field.setAttribute("aria-expanded", "false");
    field.removeAttribute("aria-activedescendant");
    active = -1;
  }
  function choose(email) {
    field.value = email;
    dialog.dataset.dirty = "1";
    validate();
    hide();
  }
  function draw(query) {
    hide();
    visible = eligible.filter((r) => matchesMember(r, query)).slice(0, 30);
    if (!visible.length) return;
    box.innerHTML = visible
      .map(
        (row, i) =>
          `<div role="option" id="member-${i}" data-index="${i}" aria-selected="false">${memberInfo(row)}<small>${esc(roleLabel(row.role))}</small></div>`,
      )
      .join("");
    box.hidden = false;
    field.setAttribute("aria-expanded", "true");
    const r = field.getBoundingClientRect(),
      frame = dialog.getBoundingClientRect();
    box.classList.toggle(
      "above",
      frame.bottom - r.bottom < 245 && r.top - frame.top > 245,
    );
  }
  const reopen = () => draw(field.validity.valid ? "" : value());
  field.onfocus = () => {
    field.select();
    reopen();
  };
  field.onclick = () => {
    if (box.hidden) reopen();
  };
  field.oninput = () => {
    confirmed = "";
    validate();
    draw(value());
  };
  field.onblur = () => {
    field.value = value();
    hide();
  };
  field.onkeydown = (e) => {
    if (e.isComposing) return;
    if (e.key === "Escape" && !box.hidden) {
      e.preventDefault();
      hide();
      return;
    }
    if (e.key === "Enter" && active >= 0) {
      e.preventDefault();
      choose(visible[active].email);
      return;
    }
    if (!["ArrowUp", "ArrowDown"].includes(e.key)) return;
    e.preventDefault();
    if (box.hidden) reopen();
    if (!visible.length) return;
    active =
      e.key === "ArrowDown"
        ? (active + 1) % visible.length
        : active <= 0
          ? visible.length - 1
          : active - 1;
    for (const [i, item] of [...box.children].entries())
      item.setAttribute("aria-selected", String(i === active));
    const item = box.children[active];
    field.setAttribute("aria-activedescendant", item.id);
    item.scrollIntoView({ block: "nearest" });
  };
  box.onmousedown = (e) => e.preventDefault();
  box.onclick = (e) => {
    const item = e.target.closest("[data-index]");
    if (item) choose(visible[+item.dataset.index].email);
  };
  self.onclick = () => choose(data.me);
  add.onclick = () => {
    confirmed = value();
    choose(confirmed);
  };
  validate();
}

function members(p) {
  const manage = p.role === "owner",
    strict = p.assignment_mode === "strict";
  const rows = memberRows(p);
  $("#page").innerHTML =
    tabs(p) +
    `<div class="between"><h1>${esc(p.name)}</h1>${manage ? btn("role", t("设置成员"), "", "primary") : ""}</div>
    <p class="summary">${t("角色用于防误操作。Git 仓库权限决定实际读写范围。")}</p>
    <div class="entry between memberPolicy"><div><strong>${t("任务分配模式")} · ${t(strict ? "严格" : "普通")}</strong>
    <small>${t(strict || p.default_role === "viewer" ? "仅可选择已列名的可写项目成员" : "可选择团队成员，也可确认使用新邮箱")}</small></div>
    ${manage ? btn("assignmentMode", t("修改")) : ""}</div>
    <div class="entry between"><strong>${t("未列名成员")}</strong><div class="row">${roleLabel(p.default_role)} ${manage ? btn("role", t("修改"), "*") : ""}</div></div>
    <div class="between memberSearch"><h2>${t("成员目录")}</h2><input type="search" id="memberQuery" aria-label="${t("按姓名或邮箱搜索")}" placeholder="${t("按姓名或邮箱搜索")}"></div>
    <div id="memberRows"></div>
    <p class="muted">${t("创建者管理角色，管理员管理所有任务，成员管理自己创建或负责的任务，只读成员可查看和下载。")}</p>`;
  let limit = 30;
  function draw() {
    const hits = rows.filter((r) =>
      matchesMember(r, $("#memberQuery").value.trim()),
    );
    $("#memberRows").innerHTML =
      hits
        .slice(0, limit)
        .map(
          (r) => `<div class="entry memberRow">
      ${memberInfo(r)}
      <small>${r.listed ? roleLabel(r.role) : t("未列名成员")}</small>
      ${manage && r.role !== "owner" ? btn("role", t(r.listed ? "修改" : "加入项目"), r.email) : ""}</div>`,
        )
        .join("") || `<p class="muted">${t("未找到成员")}</p>`;
    if (hits.length > limit) {
      const more = document.createElement("button");
      more.textContent = t("加载更多");
      more.onclick = () => {
        limit += 30;
        draw();
      };
      $("#memberRows").append(more);
    }
  }
  $("#memberQuery").oninput = () => {
    limit = 30;
    draw();
  };
  draw();
}
function editAssignmentMode(p) {
  modal(
    t("任务分配模式"),
    `<input type="hidden" name="project" value="${p.id}"><label>${t("任务分配模式")}
    <select name="mode">${opt("open", t("普通"), p.assignment_mode)}${opt("strict", t("严格"), p.assignment_mode)}</select></label>
    <p class="muted">${t("严格模式仅允许项目创建者和列名的可写成员接收或认领新任务。已有任务不变。")}</p>`,
    "assignment-mode",
    t("保存修改"),
  );
}
