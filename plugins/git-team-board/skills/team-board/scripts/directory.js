// Display names are search hints only. The form always submits an email.
function memberName(p, email) {
  if (!email) return "";
  return (
    p.member_names[email] ||
    data.directory[email] ||
    p.participants?.[email] ||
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
    ...Object.keys(p.participants || {}),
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
  return [row.name, row.email, data.directory[row.email] || ""].some((value) =>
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
function ccSummary(p, emails) {
  const names = emails
    .slice(0, 2)
    .map((email) => memberName(p, email) || email);
  return (
    names.join(", ") + (emails.length > 2 ? " +" + (emails.length - 2) : "")
  );
}
function ccPicker(open = false) {
  return `<div class="pickers ccPicker">
    <details data-picker="cc" ${open ? "open" : ""}>
      <summary>${t("抄送人")} <span></span></summary>
      <small>${t("可多选，持续接收任务动态，不改变项目权限。")}</small>
      <input type="search" autocomplete="off" maxlength="120" placeholder="${t("搜索姓名或邮箱")}" aria-label="${t("抄送人")}">
      <div class="choices"></div>
    </details>
  </div>`;
}
function initCcPicker(box, p, emails) {
  const chosen = new Set(emails);
  const search = box.querySelector("input");
  const choices = box.querySelector(".choices");
  const strict = p.assignment_mode === "strict";
  let rows;
  function draw() {
    const selected = [...chosen].sort();
    box.dataset.value = JSON.stringify(selected);
    box.querySelector("summary span").textContent = selected.length
      ? ccSummary(p, selected)
      : t("选填，可多选");
    if (!box.open) return;
    rows ??= memberRows(p).filter((row) => !strict || row.listed);
    const q = search.value.trim().toLowerCase();
    const option = (email, name, manual = false) => {
      const on = chosen.has(email);
      return `<button type="button" class="${on ? "chosen" : "plain"}" aria-pressed="${on}" data-email="${esc(email)}">${on ? "✓" : "＋"} ${manual ? t("使用新邮箱") : esc(name)} ${name || manual ? " · " : ""}${esc(email)}</button>`;
    };
    const items = selected
      .filter((email) =>
        matchesMember({ email, name: memberName(p, email) }, q),
      )
      .map((email) => option(email, memberName(p, email)));
    if (
      !strict &&
      /^[^\s<>@,;]+@[^\s<>@,;]+$/.test(q) &&
      !chosen.has(q) &&
      !rows.some((r) => r.email === q)
    )
      items.push(option(q, "", true));
    let remaining = 30;
    for (const row of rows) {
      if (chosen.has(row.email) || (q && !matchesMember(row, q))) continue;
      items.push(option(row.email, row.name));
      if (!--remaining) break;
    }
    choices.innerHTML = items.join("") || `<small>${t("暂无匹配项")}</small>`;
  }
  search.oninput = () => {
    draw();
    choices.scrollTop = 0;
  };
  search.onkeydown = (e) => {
    if (e.key === "Enter") e.preventDefault();
  };
  box.ontoggle = draw;
  choices.onclick = (e) => {
    const b = e.target.closest("[data-email]");
    if (!b) return;
    const email = b.dataset.email;
    if (chosen.has(email)) chosen.delete(email);
    else chosen.add(email);
    dialog.dataset.dirty = "1";
    search.value = "";
    draw();
    choices.scrollTop = 0;
    search.focus({ preventScroll: true });
  };
  draw();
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

// Compare successive snapshots in this browser only. Opening a repository
// for the first time should not announce the entire directory as new.
let previousDirectory, directoryConnection;
const newProfiles = new Set();
function trackMembers() {
  const next = data.directory;
  if (directoryConnection !== data.connection) {
    newProfiles.clear();
    directoryConnection = data.connection;
  } else if (previousDirectory && previousDirectory !== next) {
    let added = 0;
    for (const email of Object.keys(next)) {
      if (email !== data.me && !Object.hasOwn(previousDirectory, email)) {
        newProfiles.add(email);
        added++;
      }
    }
    if (
      added &&
      !busy &&
      !dialog.open &&
      (panel !== "members" || $("#memberQuery")?.value)
    )
      toast(t("团队新登记成员") + " · " + added, "members");
  }
  previousDirectory = next;
}

function profileHint() {
  if (!data.me) return "";
  const name = data.directory[data.me];
  if (!name) return t("尚未登记到团队目录，请检查写权限后重新保存。");
  if (name !== data.config.name)
    return t("团队显示名与本机不同，保存前请核对。") + " " + name;
  return "";
}

function retentionLabel(days) {
  return days ? t("完成 {days} 天后").replace("{days}", days) : t("未开启");
}

function editRetention(p) {
  modal(
    t("自动归档"),
    `<input type="hidden" name="project" value="${p.id}">
     <input type="hidden" name="expected_rule" value="${esc(p.archive_rule)}">
     <label>${t("归档时间")}<select name="days">${[0, 3, 7, 15, 30].map((n) => opt(String(n), retentionLabel(n), String(p.archive_days))).join("")}</select></label>
     <p class="muted">${t("设置对整个项目生效，包含已完成的旧任务。项目创建者或管理员运行看板服务时每天检查，离线时暂停。")}</p>
     <p class="muted">${t("归档后可在左侧「归档任务」查看或恢复。恢复后重新计时，不会逐条发送归档通知。")}</p>`,
    "auto-archive",
    t("保存修改"),
  );
}

function members(p) {
  const manage = p.role === "owner",
    strict = p.assignment_mode === "strict";
  if ($("#toast").dataset.source === "members" && !$("#memberQuery")?.value)
    $("#toast").textContent = "";
  const rows = memberRows(p);
  const old = $("#memberQuery");
  const keep = old?.dataset.project === p.id;
  const focused = keep && document.activeElement === old;
  const limits = keep ? old.limits : [30, 30];
  const groups = [
    [t("未列名成员"), rows.filter((r) => !r.listed).reverse()],
    [t("项目成员"), rows.filter((r) => r.listed)],
  ];
  for (const [, people] of groups)
    people.sort(
      (a, b) =>
        Number(newProfiles.has(b.email)) - Number(newProfiles.has(a.email)),
    );

  $("#page").innerHTML =
    tabs(p) +
    `<div class="between memberHeader"><h1>${esc(p.name)}</h1>${manage ? btn("role", t("设置成员"), "", "primary") : ""}</div>
    <p class="summary">${t("角色用于防误操作。Git 仓库权限决定实际读写范围。")}</p>
    <div class="memberSettings"><div class="entry between memberPolicy"><div><strong>${t("任务分配模式")} · ${t(strict ? "严格" : "普通")}</strong>
    <small>${t(strict || p.default_role === "viewer" ? "仅可选择已列名的可写项目成员" : "可选择团队成员，也可确认使用新邮箱")}</small></div>
    ${manage ? btn("assignmentMode", t("修改")) : ""}</div>
    <div class="entry between"><strong>${t("未列名成员的默认角色")}</strong><div class="row">${roleLabel(p.default_role)} ${manage ? btn("role", t("修改"), "*") : ""}</div></div>
    <div class="entry between memberPolicy retentionPolicy"><div><strong>${t("自动归档")} · ${retentionLabel(p.archive_days)}</strong>
    <small>${t("仅归档已完成的任务，可在左侧「归档任务」查看。")}</small></div>
    ${admin(p) ? btn("retention", t("修改")) : ""}</div></div>
    <div class="between memberSearch"><h2>${t("成员目录")} · ${rows.length}</h2><input type="search" id="memberQuery" data-project="${esc(p.id)}" aria-label="${t("按姓名或邮箱搜索")}" placeholder="${t("按姓名或邮箱搜索")}"></div>
    <div id="memberRows"></div>
    <p class="muted">${t("创建者管理角色，管理员管理所有任务，成员管理自己创建或负责的任务，只读成员可查看和下载。")}</p>`;
  const search = $("#memberQuery");
  if (keep) {
    search.value = old.value;
    search.setSelectionRange(
      old.selectionStart,
      old.selectionEnd,
      old.selectionDirection,
    );
  }
  search.oncompositionstart = () => (search.composing = true);
  search.oncompositionend = () => {
    search.composing = false;
    if (search.waiting) schedule(0);
  };
  search.limits = limits;
  function draw() {
    const list = $("#memberRows");
    list.replaceChildren();
    const q = search.value.trim();
    groups.forEach(([label, people], index) => {
      const hits = q ? people.filter((r) => matchesMember(r, q)) : people;
      if (!hits.length) return;
      const group = document.createElement("section");
      group.innerHTML =
        `<h3>${label} · ${hits.length}</h3>` +
        hits
          .slice(0, limits[index])
          .map(
            (r) => `<div class="entry memberRow">
      ${memberInfo(r)}
      ${newProfiles.has(r.email) ? `<span class="newProfile">${t("新登记")}</span>` : ""}
      ${r.listed ? `<small>${roleLabel(r.role)}</small>` : !data.directory[r.email] && Object.hasOwn(p.participants || {}, r.email) ? `<small>${t("历史参与者")}</small>` : ""}
      ${manage && r.role !== "owner" ? btn("role", t(r.listed ? "修改" : "加入项目"), r.email) : ""}</div>`,
          )
          .join("");
      if (hits.length > limits[index]) {
        const more = document.createElement("button");
        more.textContent = t("加载更多");
        more.onclick = () => {
          limits[index] += 30;
          draw();
        };
        group.append(more);
      }
      list.append(group);
    });
    if (!list.childElementCount)
      list.innerHTML = `<p class="muted">${t("未找到成员")}</p>`;
  }
  search.oninput = () => {
    limits.fill(30);
    draw();
  };
  draw();
  if (focused) search.focus({ preventScroll: true });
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
