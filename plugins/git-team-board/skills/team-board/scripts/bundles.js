// Decisions and downloads always use immutable event IDs, never the displayed ordinal.
function versionActions(card, batch) {
  if (!batch.files.length) return "";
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
    !batch.files.length ? t("已移除全部附件") : latest && t("最新上传"),
  ]
    .filter(Boolean)
    .join(" · ");
}

function versionPanel(card, batches, latestHandoff) {
  if (!batches.length) return "";
  const latest = batches.at(-1);
  const chosen = batches.find((b) => b.id === card.baseline) || latest;
  const inUse = batches.find((b) => b.id === card.adopted);
  // The initial description and latest handoff already appear next to the version.
  const note =
    chosen.id !== card.id &&
    chosen.id !== latestHandoff?.id &&
    workspace.batchNotes.get(chosen.id);
  const warnings = [];
  if (chosen !== latest)
    warnings.push(`${t("新上传待核对")} V${latest.number}`);
  if (inUse && chosen !== inUse)
    warnings.push(`${t("当前仍采用")} V${inUse.number}`);
  const extra = btn(
    "versions",
    t("查看版本") + " (" + batches.length + ")",
    "",
    "plain",
  );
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
        const more = r
          ? `<button type="button" class="fileMore" aria-label="${t("附件操作")} · ${esc(f.path)}" title="${t("附件操作")}" data-op="fileOptions" data-id="${esc(f.id)}">···</button>`
          : "";
        return `<div>${r ? btn("preview", fileIcon(r) + esc(f.path), f.id, "linkItem") : esc(f.path)}${change}${more}</div>`;
      })
      .join("") +
    batch.removed
      .map(
        (name) =>
          `<div><s>${esc(name)}</s> <small>${t("本次未附")}</small></div>`,
      )
      .join("");
  return `<div class="batchBlock" data-batch="${esc(batch.id)}">
    <div class="versionBar"><b>${title}</b>${withNote ? versionActions(card, batch) : batch.files.length ? btn("bundle", t("下载 ZIP"), batch.id, "zip") : ""}</div>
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

// Bind the picker to the version the user opened. A sync must never silently
// turn a replacement into a write against a different snapshot.
function openFileOptions(batchId, rid) {
  const w = workspace,
    batch = w?.batchIndex.get(batchId);
  const file = batch?.files.find((f) => f.id === rid);
  if (!file) return;
  const card = w.card,
    p = project(card.project);
  const latest = batch === w.batches.at(-1);
  const editable =
    latest &&
    writable(p) &&
    !card.archived &&
    !card.conflict &&
    !card.completed &&
    (mine(card) || admin(p) || card.creator === data.me);
  const options = $("#fileOptions");
  const history = [];
  const records = new Map(w.history.map((record) => [record.id, record]));
  for (const row of w.batches) {
    const entry = row.files.find((f) => f.path === file.path);
    if (entry) history.push({ row, entry });
  }
  options.innerHTML = `
    <div class="between"><small>V${batch.number} · ${t("附件操作")}</small>
      <button id="closeOptions" aria-label="${t("关闭")}">×</button></div>
    <h2 id="revisionTitle">${esc(file.path)}</h2>
    <div class="row fileCommands" data-batch="${esc(batch.id)}">
      ${editable ? `<button class="primary" id="pickRevision">${t("上传新版本")}</button><input type="file" hidden id="revisionFile">` : ""}
      ${btn("preview", t("预览"), rid)}${btn("download", t("下载"), rid)}
    </div>
    ${
      editable
        ? `<p class="revisionHelp">${t("仅更新此文件，保留原路径和其他附件。定稿与采用版本不变。")}</p>
      <div id="revisionChoice" hidden><strong></strong><button class="primary" id="saveRevision">${t("保存新版本")}</button></div>`
        : !latest
          ? `<p class="revisionHelp">${t("历史版本只读，请在最新版本中更新附件。")}</p>`
          : ""
    }
    <div id="revisionError" role="alert"></div>
    <details class="revisionHistory"><summary>${t("历史版本")} (${history.length})</summary><div></div></details>
    ${editable ? `<button class="plain" id="unlinkFile">${t("移除关联")}</button>` : ""}`;
  $("#closeOptions").onclick = () => options.close();
  const list = options.querySelector(".revisionHistory");
  list.ontoggle = () => {
    if (!list.open || list.querySelector("div").childElementCount) return;
    list.querySelector("div").innerHTML = history
      .reverse()
      .map(({ row, entry }) => {
        const r = records.get(row.id);
        return `<div data-batch="${esc(row.id)}" class="row"><span>V${row.number} · ${entry.change === "same" ? t("未变") : entry.change === "added" ? t("新增") : t("已修改")}<small>${r ? esc(r.author) + " · " + when(r) : ""}</small></span>
      ${btn("preview", t("预览"), entry.id)}${btn("download", t("下载"), entry.id)}</div>`;
      })
      .join("");
  };
  if (editable) {
    const picker = $("#revisionFile");
    const choice = $("#revisionChoice");
    $("#pickRevision").onclick = () => picker.click();
    picker.onchange = () => {
      const f = picker.files[0];
      const large = f?.size > 20 * 1024 * 1024;
      $("#revisionError").textContent = large ? t("单文件上限为 20 MiB") : "";
      choice.hidden = !f || large;
      choice.querySelector("strong").textContent = f?.name || "";
    };
    $("#saveRevision").onclick = () =>
      saveFileRevision(w, batch, rid, picker.files[0]);
    $("#unlinkFile").onclick = () => {
      if (
        confirm(
          t("从新版本移除此附件？历史版本和资料库原件会保留。") +
            "\n" +
            file.path,
        )
      )
        saveFileRevision(w, batch, rid, null);
    };
  }
  options.showModal();
}

async function saveFileRevision(w, batch, rid, file) {
  const options = $("#fileOptions"),
    error = $("#revisionError");
  if (busy || file === undefined) return;
  if (dialog.dataset.dirty || hasDiscussionDraft()) {
    error.textContent = t("请先保存当前编辑");
    return;
  }
  if (w !== workspace || w.batches.at(-1)?.id !== batch.id) {
    error.textContent = t("附件版本已变化，请从最新版本操作");
    return;
  }
  const fields = {
    task: w.card.id,
    batch: batch.id,
    resource: rid,
    expected: w.card.heads.map((h) => h.id),
  };
  options.inert = true;
  options.oncancel = (e) => e.preventDefault();
  try {
    busy = true;
    if (file) fields.files = [await readTaskFile(file)];
    busy = false;
    const saved = await api(file ? "update-file" : "unlink-file", fields);
    if (!saved) return;
    options.close();
    await api("detail", { task: fields.task });
    if (workspace?.card.id === fields.task) {
      selectTab("files");
      mobileTab(true);
      const block = $("#activity .batchBlock details");
      if (block) block.open = true;
    }
  } catch (err) {
    error.textContent = err.message;
  } finally {
    busy = false;
    options.oncancel = null;
    options.inert = false;
  }
}
