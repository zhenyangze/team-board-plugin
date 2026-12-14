// Decisions and downloads always use immutable event IDs, never the displayed ordinal.
function versionActions(card, batch) {
  const p = project(card.project);
  let actions = "";
  if (!card.archived && !card.completed && !card.conflict && writable(p)) {
    if (card.baseline !== batch.id && (card.creator === data.me || admin(p)))
      actions += btn("baseline", t("设为定稿"), batch.id);
    if (
      card.baseline === batch.id &&
      card.adopted !== batch.id &&
      card.owner === data.me
    )
      actions += btn("adopt", t("确认采用"), batch.id);
  }
  return actions + btn("bundle", t("下载 ZIP"), batch.id, "zip");
}

function versionStatus(card, batch, latest) {
  return [
    `V${batch.number}`,
    card.baseline === batch.id && t("定稿"),
    card.adopted === batch.id && t("已采用"),
    latest && t("最新上传"),
  ]
    .filter(Boolean)
    .join(" · ");
}

function versionPanel(card, history, batches) {
  if (!batches.length) return "";
  const latest = batches.at(-1);
  const chosen = batches.find((b) => b.id === card.baseline) || latest;
  const inUse = batches.find((b) => b.id === card.adopted);
  const note = history.find((e) => e.id === chosen.id)?.note;
  const warnings = [];
  if (chosen !== latest)
    warnings.push(`${t("新上传待核对")} V${latest.number}`);
  if (inUse && chosen !== inUse)
    warnings.push(`${t("当前仍采用")} V${inUse.number}`);
  const extra =
    batches.length > 1
      ? btn(
          "versions",
          t("查看版本") + " (" + batches.length + ")",
          "",
          "plain",
        )
      : "";
  return `<section class="versionPanel">
    <div class="versionBar"><strong>${versionStatus(card, chosen, latest === chosen)}</strong>${extra}</div>
    ${warnings.length ? `<div class="warn">${warnings.join(" · ")}</div>` : ""}
    ${note && batches.length > 1 ? `<div class="versionNote">${esc(note)}</div>` : ""}
    <div class="versionBar"><small>${t("版本文件")} · ${chosen.files.length}</small>${versionActions(card, chosen)}</div>
  </section>`;
}

function fileBatch(batch, withNote = false) {
  if (!batch) return "";
  const w = workspace,
    card = task(w.card.id) || w.card;
  const title = versionStatus(card, batch, batch === w.batches.at(-1));
  const labels = { added: "新增", changed: "已修改", same: "未变" };
  const compact =
    batch.files.length + batch.removed.length > 3 ||
    (withNote && w.batches.length > 1);
  const note = withNote && w.batchNotes.get(batch.id);
  const rows =
    batch.files
      .map((f) => {
        const r = resource(f.id);
        const change =
          batch.number > 1 ? `<small>${t(labels[f.change])}</small>` : "";
        return `<div>${r ? btn("preview", fileIcon(r) + esc(f.path), f.id, "linkItem") : esc(f.path)}${change}</div>`;
      })
      .join("") +
    batch.removed
      .map(
        (name) =>
          `<div><s>${esc(name)}</s> <small>${t("本次未附")}</small></div>`,
      )
      .join("");
  return `<div class="batchBlock">
    <div class="versionBar"><b>${title}</b>${withNote ? versionActions(card, batch) : btn("bundle", t("下载 ZIP"), batch.id, "zip")}</div>
    ${note ? `<div class="versionNote">${esc(note)}</div>` : ""}
    <details ${compact ? "" : "open"}><summary>${t("版本文件")} (${batch.files.length})${batch.number > 1 ? " · " + t("与上一版比较") : ""}</summary>
      <div class="batchRows">${rows}</div></details></div>`;
}

function versionList(files) {
  const w = workspace;
  const grouped = new Set(w.batches.flatMap((b) => b.files.map((f) => f.id)));
  const rest = files.filter((id) => !grouped.has(id));
  const ordered = [...w.batches].reverse();
  const other = fileLinks(rest.slice(0, w.limit));
  const all =
    (ordered.length > 1 || rest.length > 0) &&
    files.some((id) => resource(id)?.kind === "upload")
      ? `<div class="versionBar"><strong>${t("关联资料")} · ${files.length}</strong>${btn("bundle", t("全部下载 ZIP"), "all", "zip")}</div>`
      : "";
  const more =
    Math.max(rest.length, ordered.length) > w.limit
      ? actionButton("more", t("加载更多"))
      : "";
  return (
    all +
    ordered
      .slice(0, w.limit)
      .map((batch) => fileBatch(batch, true))
      .join("") +
    other +
    more
  );
}

async function saveBundle(button) {
  const w = workspace,
    batch = button.dataset.id,
    old = button.textContent;
  button.disabled = true;
  button.textContent = t("打包中…");
  try {
    const response = await fetch("/api", {
      method: "POST",
      headers: { "X-Board": token, "Content-Type": "application/json" },
      body: JSON.stringify({
        kind: "bundle",
        task: w.card.id,
        connection: data.connection,
        batch,
      }),
    });
    if (!response.ok) throw Error((await response.json()).error);
    const link = document.createElement("a");
    link.href = URL.createObjectURL(await response.blob());
    const version = w.batchIndex.get(batch);
    const name = w.card.title
      .replace(/[^\p{L}\p{N} _-]/gu, "")
      .trim()
      .slice(0, 40);
    link.download =
      (name || w.card.id) +
      "-" +
      (version ? "V" + version.number : "all") +
      ".zip";
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(link.href), 60000);
  } catch (err) {
    if (workspace === w)
      $("#discussionError").textContent = $("#error").textContent =
        serverMessage(err.message);
  } finally {
    button.disabled = false;
    button.textContent = old;
  }
}

function selectVersion(kind, id) {
  if (dialog.dataset.dirty || hasDiscussionDraft()) {
    $("#discussionError").textContent = $("#error").textContent =
      t("请先保存当前编辑");
    return;
  }
  const card = task(workspace.card.id);
  if (
    !card ||
    workspace.card.heads.map((h) => h.id).join() !==
      card.heads.map((h) => h.id).join()
  ) {
    $("#discussionError").textContent = $("#error").textContent =
      t("任务状态已更新，请重新打开卡片核对");
    return;
  }
  if (
    kind === "baseline" &&
    card.baseline &&
    !confirm(t("替换原定稿？研发已采用的版本将保留。"))
  )
    return;
  api(kind, {
    task: card.id,
    batch: id,
    expected: card.heads.map((h) => h.id),
  });
}
