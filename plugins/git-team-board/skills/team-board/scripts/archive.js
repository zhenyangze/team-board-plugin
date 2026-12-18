// Keep just one page and the currently opened detail. The list is read-only.
let archiveProject = "",
  archiveOffset = 0,
  archiveDetail,
  archiveTimer;
function resetArchive() {
  archiveProject = "";
  archiveOffset = 0;
  archiveDetail = null;
}

function archiveView() {
  const previousY = $("#archivePager") ? window.scrollY : 0;
  const old = $(".archiveTools #search");
  const focused = old && document.activeElement === old;
  const label = t("搜索任务、编号或负责人");
  $("#page").innerHTML = `
    <div class="row archiveHeading"><h1>${t("归档任务")}</h1><small id="archiveCount" role="status"></small></div>
    <div class="archiveBar">
      <div class="row archiveTools">
        ${projectFilter("archiveProject", archiveProject)}
        <select id="facet" aria-label="${t("筛选任务")}">${[
          ["", t("全部任务")],
          ["blocked", t("受阻")],
          ["child", t("子任务")],
          ...priorities.map((k) => [k, priorityLabel(k)]),
        ]
          .map(([key, name]) => opt(key, name, facet))
          .join("")}</select>
        <input type="search" id="search" placeholder="${label}" aria-label="${label}" value="${esc(query)}">
        <div class="row" id="archivePager"></div>
      </div>
      <div class="archiveGrid archiveLabels" aria-hidden="true"><span>${t("任务标题")}</span><span>${t("项目名称")}</span><span>${t("进度阶段")}</span><span>${t("负责人")}</span><span>${t("归档日期")}</span></div>
    </div><div id="cards"></div>`;
  $("#archiveProject").onchange = (e) => {
    archiveProject = e.target.value;
    archivePage(0);
  };
  $("#facet").onchange = (e) => {
    facet = e.target.value;
    archivePage(0);
  };
  const search = $("#search");
  if (focused) {
    search.focus({ preventScroll: true });
    search.setSelectionRange(
      old.selectionStart,
      old.selectionEnd,
      old.selectionDirection,
    );
  }
  search.oncompositionstart = () => (search.composing = true);
  search.oncompositionend = () => {
    search.composing = false;
    search.oninput();
    if (search.waiting) schedule(0);
  };
  search.oninput = () => {
    query = search.value;
    cancelList();
    archiveOffset = 0;
    if (!search.composing) {
      archiveTimer = setTimeout(() => archivePage(0), 200);
    }
  };
  return archivePage(archiveOffset, previousY);
}

function archiveRow(card) {
  const p = project(card.project);
  const owner = memberName(p, card.owner) || card.owner || t("待认领");
  const stage = stageLabel(p, card.stage);
  const hint = [card.title, card.latest.note].filter(Boolean).join("\n");
  const date = card.latest.at.slice(0, 10);
  return `<div class="taskTile archiveRow">
    ${btn(
      "task",
      `<span class="archiveTitle" title="${esc(hint)}"><span class="prio ${esc(card.priority)}">${esc(card.priority)}</span>
      <strong>${esc(card.title)}</strong><small class="mono" title="${esc(card.id)}">#${esc(card.id.slice(0, 6))}</small></span>
      <span title="${esc(p.name)}">${esc(p.name)}</span>
      <span title="${esc(stage)}">${esc(stage)}</span>
      <span title="${esc(card.owner)}">${esc(owner)}</span>
      <time datetime="${esc(date)}">${esc(date)}</time>`,
      card.id,
      "archiveGrid",
    )}
    ${copyButton(card.id)}
  </div>`;
}

function archivePage(offset, previousY) {
  archivedRows = [];
  const scrolled = $(".archiveBar").getBoundingClientRect().top <= 0;
  $("#archivePager").replaceChildren();
  return fetchList(
    "archive-page",
    { query, facet, project: archiveProject },
    offset,
    (result) => {
      const { items, matched, total, size, completed } = result;
      archivedRows = items;
      archiveOffset = result.offset;
      const current = Math.floor(archiveOffset / size) + 1;
      const pages = Math.ceil(matched / size);
      $("#archiveCount").textContent =
        query || facet || archiveProject
          ? `${t("匹配")} ${matched} / ${total}`
          : completed == null
            ? String(total)
            : `${total} · ${t("已完成")} ${completed}`;
      $("#cards").innerHTML =
        items.map(archiveRow).join("") ||
        `<div class="empty">${total ? t("暂无匹配项") : t("暂无任务")}</div>`;
      if (pages > 1) {
        const pager = $("#archivePager");
        pager.innerHTML = `<button type="button" id="archivePrev" ${current <= 1 ? "disabled" : ""}>${t("上一页")}</button>
        <input type="number" id="archiveNumber" aria-label="${t("页码")}" min="1" max="${pages}" value="${current}"><span>/ ${pages}</span>
        <button type="button" id="archiveNext" ${result.more ? "" : "disabled"}>${t("下一页")}</button>`;
        $("#archivePrev").onclick = () => archivePage(archiveOffset - size);
        $("#archiveNext").onclick = () => archivePage(archiveOffset + size);
        const number = $("#archiveNumber");
        number.onkeydown = (e) => {
          if (e.key === "Enter") number.blur();
        };
        number.onchange = () => {
          const page = Math.max(
            1,
            Math.min(pages, Math.trunc(number.valueAsNumber) || current),
          );
          number.value = page;
          if (page !== current) archivePage((page - 1) * size);
        };
      }
      if (previousY !== undefined) window.scrollTo(0, previousY);
      else if (scrolled)
        $(".archiveHeading").scrollIntoView({ block: "start" });
    },
  );
}
