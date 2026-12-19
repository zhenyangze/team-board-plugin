// A personal lane can represent several stages, or none, in this particular project.
let cardDrag = null;
function moveTarget(card, index) {
  const p = project(card.project);
  const first = p.stages[0],
    last = p.stages.at(-1);
  const stages =
    view === "mine"
      ? [
          [first],
          p.stages.slice(1, -1).filter((stage) => stage !== p.review_stage),
          p.review_stage ? [p.review_stage] : [],
          [last],
        ][index]
      : [p.stages[index]];
  const [stage] = stages;
  if (!stage) return { error: ui("该项目没有对应阶段") };
  if (stage !== first && card.blocked)
    return { error: ui("请先完成前置任务或解决关联问题") };
  if (stage === last && (!card.review_id || !canReview(card, p)))
    return { error: ui("请先提交验收，由创建者或管理员确认完成") };
  const review = stage === p.review_stage;
  if ((review || stage === last) && card.children_done !== card.children.length)
    return { error: ui("请先完成全部子任务") };
  const back = card.stage === p.review_stage && stage !== last;
  const label =
    stages.length > 1
      ? ui("选择目标阶段")
      : ui("松开移至") + " · " + stageLabel(p, stage);
  return { stages, review, back, label };
}

async function moveCard({ card, button }, lane, { stages, review, back }) {
  const [stage] = stages;
  const p = project(card.project);
  const decision =
    stage === p.stages.at(-1)
      ? "approve"
      : review
        ? "submit"
        : back && card.review_id && canReview(card, p)
          ? "reject"
          : "";
  if (decision) {
    await api("detail", { task: card.id });
    if (workspace?.card.id === card.id) taskAction(decision);
    return;
  }
  if (back || stages.length > 1) {
    const label = ui(back ? "退回修改" : "移动任务");
    const target =
      stages.length > 1
        ? `<label>${ui("选择目标阶段")}<select required name="stage">${opt("", ui("选择目标阶段"), "")}${stages.map((s) => opt(s, stageLabel(p, s), "")).join("")}</select></label>`
        : `<input type="hidden" name="stage" value="${esc(stage)}"><small>${esc(stageLabel(p, card.stage))} → ${esc(stageLabel(p, stage))}</small>`;
    modal(
      label,
      `<input type="hidden" name="task" value="${esc(card.id)}"><strong class="moveTitle">${esc(card.title)}</strong>` +
        target +
        (back ? note(ui("填写退回原因")) : ""),
      "move",
      label,
    );
    return;
  }
  // Leave the original in place until the server confirms publication.
  button.classList.add("moving");
  lane.dataset.moveHint = ui("正在保存并同步…");
  try {
    await api("move", {
      task: card.id,
      stage,
      expected: card.heads.map((h) => h.id),
    });
  } finally {
    delete lane.dataset.moveHint;
    button.classList.remove("moving");
  }
}

function revealMove(id) {
  const moved = $(".projectBoard .card[data-id='" + id + "']");
  if (!moved) return;
  moved.scrollIntoView({ block: "nearest", inline: "nearest" });
  moved.focus({ preventScroll: true });
  moved.classList.add("justMoved");
  setTimeout(() => moved.classList.remove("justMoved"), 1500);
}

function highlightLane(drag, lane) {
  if (drag.lane === lane) return;
  if (drag.lane) {
    delete drag.lane.dataset.moveHint;
    drag.lane.classList.remove("moveBlocked");
  }
  drag.lane = lane;
  drag.target = null;
  if (!lane || lane === drag.origin) return;
  const index = Array.from(drag.lanes.children).indexOf(lane);
  const target = (drag.target = moveTarget(drag.card, index));
  lane.dataset.moveHint = target.error || target.label;
  lane.classList.toggle("moveBlocked", Boolean(target.error));
}
function endCardDrag() {
  if (!cardDrag) return;
  clearInterval(cardDrag.timer);
  highlightLane(cardDrag, null);
  cardDrag.button.classList.remove("moving");
  cardDrag.origin.classList.remove("dragOrigin");
  cardDrag.lanes.classList.remove("dragging");
  cardDrag = null;
}

function scrollDrag(drag) {
  const { lanes, x, y } = drag;
  if (!lanes.isConnected) return endCardDrag();
  if (x == null) return;
  const bounds = lanes.getBoundingClientRect();
  const step = (pos, start, end) =>
    pos < start + 40 ? -12 : pos > end - 40 ? 12 : 0;
  lanes.scrollLeft += step(x, bounds.left, bounds.right);
  const lane = document.elementFromPoint(x, y)?.closest(".lane");
  highlightLane(drag, lanes.contains(lane) ? lane : null);
  const body = drag.lane?.querySelector(".laneBody");
  if (body) {
    const box = body.getBoundingClientRect();
    body.scrollTop += step(y, box.top, box.bottom);
  }
}

function bindCardMoves(lanes) {
  endCardDrag();
  lanes.ondragstart = (e) => {
    const button = e.target.closest('.card[draggable="true"]');
    if (!button || busy || dialog.open) return e.preventDefault();
    const card = task(button.dataset.id);
    if (!card || !taskRights(card, project(card.project)).active)
      return e.preventDefault();
    e.dataTransfer.effectAllowed = "move";
    e.dataTransfer.setData("application/x-board-card", "move");
    const drag = (cardDrag = {
      card,
      button,
      lanes,
      origin: button.closest(".lane"),
    });
    // WebKit cancels a native drag if the source stops receiving pointer events.
    drag.origin.classList.add("dragOrigin");
    lanes.classList.add("dragging");
    drag.timer = setInterval(() => scrollDrag(drag), 24);
    // Give the browser a full-opacity native drag image.
    setTimeout(() => {
      if (cardDrag === drag) button.classList.add("moving");
    }, 0);
  };
  lanes.ondragenter = lanes.ondragover = (e) => {
    const drag = cardDrag;
    if (drag?.lanes !== lanes) return;
    e.preventDefault();
    drag.x = e.clientX;
    drag.y = e.clientY;
    highlightLane(drag, e.target.closest(".lane"));
    e.dataTransfer.dropEffect =
      drag.target && !drag.target.error ? "move" : "none";
  };
  lanes.ondragleave = (e) => {
    if (cardDrag?.lanes === lanes && !lanes.contains(e.relatedTarget)) {
      cardDrag.x = null;
      highlightLane(cardDrag, null);
    }
  };
  lanes.ondrop = (e) => {
    const drag = cardDrag;
    if (drag?.lanes !== lanes) return;
    e.preventDefault();
    highlightLane(drag, e.target.closest(".lane"));
    const { lane, target } = drag;
    endCardDrag();
    if (!target || busy || dialog.open) return;
    if (target.error) return toast(target.error);
    moveCard(drag, lane, target);
  };
  lanes.ondragend = endCardDrag;
}
