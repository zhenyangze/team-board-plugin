// Delivery evidence belongs to the same form and Git commit as the state change.
const evidenceLabels = {
  context: "交付说明",
  decisions: "关键决策",
  verification: "验证结果",
  remaining: "遗留问题",
  next_steps: "下一步",
};
function attachmentInput(label) {
  return `<label>${ui(label)}<input id="deliveryFiles" type="file" multiple></label>
    <button type="button" id="chooseFolder" class="plain">${ui("附加文件夹")}</button><input hidden type="file" id="deliveryFolder" webkitdirectory multiple>
    <small>${ui("保留相对路径，请先排除私密文件。")}</small>
    <div id="deliveryNames"></div>
    <small>${ui("网页每次合计最多 20 MiB，更多文件可用命令行分项指定。")}</small>`;
}
function taskFilesForm() {
  return `<div id="deliveryPanel">
    ${attachmentInput("任务附件")}
    <small>${ui("保存建单时的文件副本。同步后，仓库成员可在其他电脑下载，原文件的改动不会自动同步。")}</small>
  </div>`;
}
function deliveryForm() {
  return `<div id="deliveryPanel">
    <div class="row fileTools">
      <button type="button" id="chooseFiles">＋ ${ui("添加附件")}</button>
      <input hidden type="file" id="deliveryFiles" multiple>
      <button type="button" id="chooseFolder">＋ ${ui("附加文件夹")}</button>
      <input hidden type="file" id="deliveryFolder" webkitdirectory multiple>
      <span id="deliveryCount"></span>
    </div>
    <div id="deliveryNames"></div>
    <details class="editFold"><summary>${ui("交付详情")}</summary>
    ${Object.entries(evidenceLabels)
      .map(
        ([key, label]) =>
          `<label>${ui(label)}<textarea data-evidence="${key}" rows="2"></textarea></label>`,
      )
      .join("")}
    <label>${ui("代码提交编号")}<input id="deliveryCommits" placeholder="abc1234, def5678" autocomplete="off"></label>
  </details></div>`;
}
function selectedFiles() {
  const text = $("#deliveryPanel").textFile;
  return [
    ...$("#deliveryFiles").files,
    ...$("#deliveryFolder").files,
    ...(text ? [text] : []),
  ];
}
function initDelivery() {
  const panel = $("#deliveryPanel");
  if (!panel) return;
  if ($("#chooseFiles"))
    $("#chooseFiles").onclick = () => $("#deliveryFiles").click();
  $("#chooseFolder").onclick = () => $("#deliveryFolder").click();
  panel.oninput = () => {
    const files = selectedFiles();
    $("#deliveryNames").textContent = files
      .map((f) => f.webkitRelativePath || f.name)
      .join(" · ");
    const count = $("#deliveryCount");
    if (count)
      count.textContent = files.length
        ? ` · ${files.length} ${ui("附件")}`
        : "";
  };
}
function draftDelivery() {
  const delivery = {};
  for (const field of document.querySelectorAll("[data-evidence]")) {
    if (field.value.trim()) delivery[field.dataset.evidence] = field.value;
  }
  const commits = ($("#deliveryCommits")?.value || "")
    .split(/[,，\s]+/)
    .filter(Boolean);
  if (commits.length) delivery.commits = commits;
  const files = selectedFiles();
  return files.length || Object.keys(delivery).length
    ? { delivery, files }
    : null;
}
function readTaskFile(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () =>
      resolve({
        name: file.name,
        content: reader.result.split(",")[1],
        relative: file.webkitRelativePath?.split("/").slice(1).join("/"),
      });
    reader.onerror = reader.onabort = () => reject(Error(ui("文件读取失败")));
    reader.readAsDataURL(file);
  });
}
async function submitDelivery(kind, fields, draft) {
  const { delivery, files } = draft;
  if (files.reduce((sum, f) => sum + f.size, 0) > 20 * 1024 * 1024) {
    $("#error").textContent = ui(
      "网页每次合计最多 20 MiB，更多文件可用命令行分项指定。",
    );
    return;
  }
  busy = true;
  dialog.inert = true;
  document.body.setAttribute("aria-busy", "true");
  try {
    delivery.files = await Promise.all(files.map(readTaskFile));
    busy = false;
    await api(
      kind,
      kind === "create"
        ? { ...fields, files: delivery.files }
        : { ...fields, delivery },
    );
  } catch (e) {
    $("#error").textContent = e.message;
  } finally {
    busy = false;
    dialog.inert = false;
    document.body.removeAttribute("aria-busy");
  }
}
function deliveryMarkup(record) {
  const d = record.delivery;
  const links = fileBatch(workspace.batchIndex.get(record.id));
  if (!d) return links;
  const fields = Object.entries(evidenceLabels)
    .filter(([key]) => d[key])
    .map(([key, label]) => `<strong>${ui(label)}</strong>${markdown(d[key])}`)
    .join("");
  const code = d.commits?.length
    ? `<strong>${ui("代码提交编号")}</strong>
    <div>${[d.repository, d.branch].filter(Boolean).map(esc).join(" / ")}</div>
    ${d.commits.map((hash) => `<code>${esc(hash)}</code>`).join(" ")}
    ${d.changed_files?.length ? `<details><summary>${ui("变更文件")} · ${d.changed_files.length}${d.files_truncated ? "+" : ""}</summary><pre>${esc(d.changed_files.join("\n"))}</pre></details>` : ""}`
    : "";
  return fields || code || links
    ? `<div class="deliveryEvidence">${fields}${code}${links}</div>`
    : "";
}
