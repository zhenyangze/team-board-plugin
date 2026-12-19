// Goal and acceptance are distinct from the description and assignment receipt.
function canReview(card, p) {
  return writable(p) && (admin(p) || card.creator === data.me);
}
function goalText(goal) {
  if (goal === "fix") return t("发现问题就修复");
  if (goal === "report") return t("只交检查报告");
  return goal || t("待确认");
}
function goalForm(card = {}) {
  const custom = card.goal && !["fix", "report"].includes(card.goal);
  return `<div class="goalForm">
    <div class="between"><strong>${t("希望交付什么？")}</strong><small>${t("（选填）")}</small></div>
    <div class="row" role="group" aria-label="${t("交付目标")}">
    ${["fix", "report", "custom"].map((value) => `<button type="button" data-goal="${value}">${value === "custom" ? t("自己写") : goalText(value)}</button>`).join("")}
    </div>
    <input name="goal" type="hidden" value="${esc(card.goal)}">
    <input id="customGoal" aria-label="${t("交付目标")}" maxlength="500" value="${custom ? esc(card.goal) : ""}" placeholder="${t("用一句话描述预期成果")}">
    <small id="goalHelp"></small>
    <details ${card.criteria ? "open" : ""}><summary>${t("补充验收标准")}</summary>
    <textarea name="criteria" aria-label="${t("验收标准")}" rows="2" maxlength="3000" placeholder="${t("用自己的话写即可，每行一条")}">${esc(card.criteria)}</textarea>
    <button class="plain" type="button" id="suggestGoal">${t("看看建议写法")}</button>
    <div class="goalSuggestion" hidden><p></p><button type="button" class="plain" id="useGoal">${t("追加到原文")}</button></div></details></div>`;
}
function initGoal() {
  const field = $(".goalForm [name=goal]");
  if (!field) return;
  const buttons = document.querySelectorAll("[data-goal]"),
    custom = $("#customGoal"),
    criteria = $(".goalForm [name=criteria]"),
    suggestion = $(".goalSuggestion");
  function select(value) {
    for (const b of buttons)
      b.setAttribute("aria-pressed", b.dataset.goal === value);
    custom.hidden = value !== "custom";
    field.value = custom.hidden ? value : custom.value.trim();
    $("#goalHelp").textContent = field.value
      ? t("交付后由创建者或管理员验收。")
      : t("可先创建或排查，送审前确认目标。");
    suggestion.hidden = true;
  }
  select(["fix", "report", ""].includes(field.value) ? field.value : "custom");
  custom.oninput = () => select("custom");
  for (const b of buttons)
    b.onclick = () => {
      select(b.getAttribute("aria-pressed") === "true" ? "" : b.dataset.goal);
      if (!custom.hidden) custom.focus();
      dialog.dataset.dirty = "1";
    };
  $("#suggestGoal").onclick = () => {
    const title =
      $("#fields [name=title]")?.value || workspace?.card.title || "";
    const lang = /翻译|漏译|语言|i18n|translat/i.test(title);
    const report = field.value === "report";
    suggestion.querySelector("p").textContent = t(
      lang
        ? report
          ? "列出漏译位置、切换步骤和实际显示内容。"
          : "切换语言后无需重开页面，文案和提示均显示目标语言。"
        : report
          ? "列出检查范围、发现的问题和复现步骤。"
          : "说明处理前后的差异，附上可复核的验证结果。",
    );
    suggestion.hidden = false;
  };
  $("#useGoal").onclick = () => {
    const next = [criteria.value, suggestion.querySelector("p").textContent]
      .filter(Boolean)
      .join("\n");
    if (next.length > criteria.maxLength) {
      $("#error").textContent = t("验收标准最多 3000 字");
      return;
    }
    criteria.value = next;
    criteria.dispatchEvent(new Event("input", { bubbles: true }));
    suggestion.hidden = true;
    criteria.focus();
  };
}
function goalSummary(card, p) {
  const edit = taskRights(card, p).active && !card.completed;
  const reviewer = canReview(card, p);
  const action =
    edit && reviewer
      ? taskButton("goal", card.goal ? "修改目标" : "确认目标", "plain")
      : edit && !card.goal
        ? taskButton("askGoal", "请创建者确认", "plain")
        : "";
  const send =
    edit && card.goal && !card.review_id
      ? taskButton("submit", "提交验收", "plain")
      : "";
  if (!card.goal && !card.criteria && !edit) return "";
  return `<div class="readSection goalInfo"><div class="between"><strong>${t("交付目标")}</strong><div class="row">${action}${send}</div></div>
    <p>${esc(goalText(card.goal))}</p>
    ${card.criteria ? `<details><summary>${t("验收标准")}</summary><p>${esc(card.criteria)}</p></details>` : ""}
    ${card.review_id ? `<small>${t("已提交，等待人工验收")}</small>` : ""}</div>`;
}
function reviewEditor(mode, card, p) {
  const w = workspace;
  const submission = w.records.get(card.review_id);
  const spec = `<div class="goalInfo"><strong>${esc(goalText(card.goal))}</strong>${card.criteria ? `<p>${esc(card.criteria)}</p>` : ""}</div>`;
  let body = "",
    kind = mode,
    label = "",
    heading = "";
  if (mode === "goal") {
    kind = "change";
    heading = "确认目标";
    label = "保存修改";
    body = goalForm(card);
  } else if (mode === "askGoal") {
    kind = "note";
    heading = "请创建者确认";
    label = "发送";
    body = note(t("补充说明"));
  } else if (mode === "submit") {
    if (!card.goal)
      return reviewEditor(canReview(card, p) ? "goal" : "askGoal", card, p);
    heading = label = "提交验收";
    const choices =
      card.goal === "fix"
        ? [
            ["fixed", "已修复并复测"],
            ["not-reproduced", "未复现，请核对"],
          ]
        : card.goal === "report"
          ? [["report", "只交检查报告"]]
          : [["delivered", "已交付"]];
    body =
      spec +
      `<label>${t("交付结果")}<select name="outcome">
      ${choices.length > 1 ? opt("", t("请选择"), "") : ""}${choices.map(([id, key]) => opt(id, t(key))).join("")}</select></label>
      ${card.goal === "fix" ? `<small>${t("只检查出问题时，请返回更新进度。")}</small>` : ""}
      ${note(t("实际结果"))}
      <label id="changeProof" hidden>${t("修改文件及改动说明")}<textarea rows="2" data-evidence="changes" placeholder="${t("也可在交付详情中填写代码提交编号")}"></textarea></label>
      <label>${t("验证结果")}<textarea rows="2" required data-evidence="verification" placeholder="${t("如何验证？实际结果是什么？")}"></textarea></label>` +
      deliveryForm(true);
  } else {
    if (!submission || !canReview(card, p)) return;
    const proof = submission.delivery;
    const result = {
      "not-reproduced": "未复现，请核对",
      fixed: "已修复并复测",
      report: "只交检查报告",
      delivered: "已交付",
    }[proof.outcome];
    body =
      spec +
      `<div class="reviewProof"><strong>${t(result)} · ${esc(submission.author)}</strong>${markdown(submission.note)}${deliveryMarkup(submission)}</div>`;
    if (mode === "approve") {
      heading = "完成验收";
      label = "确认完成";
      const confirmation =
        card.goal === "report"
          ? "我确认收下报告，产品问题仍需单独跟进"
          : proof.outcome === "not-reproduced"
            ? "我已核对复现步骤，接受未复现的结论，未确认修复"
            : "我已核对交付结果和全部验收标准";
      body += `<label class="confirmReview"><input required type="checkbox" name="confirm">${t(confirmation)}</label>`;
    } else {
      heading = label = "退回修改";
      body +=
        `<label>${t("退回原因")}<select id="reason">${["请补充可复核的验证结果", "交付内容与目标不符", ...(card.goal === "fix" ? ["请修复检查中发现的问题"] : [])].map((key) => opt(t(key), t(key))).join("")}</select></label>` +
        note(t("补充说明"), false);
    }
  }
  w.editMode = mode;
  $("#error").textContent = "";
  $("#fields").innerHTML =
    `<div class="taskEdit"><input type="hidden" name="task" value="${card.id}"><h3>${t(heading)}</h3>${body}</div>`;
  $("#actions").innerHTML =
    taskButton("cancel", "取消", "plain") +
    `<button class="primary" value="${kind}">${t(label)}</button>`;
  if (mode === "goal") initGoal();
  if (mode === "askGoal")
    $("#fields [name=note]").value = t(
      "请确认本次交付目标，并在任务详情中设置。",
    );
  if (mode === "submit") {
    const choice = $("#fields [name=outcome]");
    choice.required = true;
    choice.onchange = () => {
      $("#changeProof").hidden = choice.value !== "fixed";
    };
    choice.onchange();
    initDelivery();
  }
  enhanceEditor(kind);
  $("#fields").scrollTop = 0;
}
