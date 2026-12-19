// Delivery evidence belongs to the same form and Git commit as the state change.
const evidenceLabels = {
  context: "交付说明",
  decisions: "关键决策",
  verification: "验证结果",
  remaining: "遗留问题",
  next_steps: "下一步",
};
const taskFileLimit = 20 * 1024 * 1024;
const droppedPaths = new WeakMap();
function attachmentPath(file) {
  return (
    droppedPaths.get(file) ||
    file.webkitRelativePath?.split("/").slice(1).join("/") ||
    file.name
  );
}
function taskFilesForm() {
  return `<section id="deliveryPanel" class="taskDrop" aria-labelledby="taskFilesLabel">
    <div class="between"><strong id="taskFilesLabel">${ui("任务附件")}</strong>
      <small id="deliveryCount" role="status"></small></div>
    <div class="dropTarget">
      <button type="button" id="chooseFiles" class="plain">${icon("upload")}${ui("拖入文件或点击选择")}</button>
      <button type="button" id="chooseFolder" class="plain">${ui("附加文件夹")}</button>
    </div>
    <input hidden type="file" id="deliveryFiles" multiple>
    <input hidden type="file" id="deliveryFolder" webkitdirectory multiple>
    <div id="deliveryNames"></div>
    <small id="dropStatus" role="status"></small>
    <small>${ui("创建时上传，合计最多 20 MiB。仓库成员可见，请排除私密文件。")}</small>
    <span class="dropOverlay" hidden>${ui("松开以添加任务附件")}</span>
  </section>`;
}

// Read all batches from a directory. Like the folder picker, strip only the
// selected root so that HTML, CSS and JS keep their relative links.
async function readDroppedFolder(entry, add, signal, prefix = "") {
  const reader = entry.createReader();
  while (true) {
    const batch = await new Promise((ok, fail) => reader.readEntries(ok, fail));
    if (!batch.length) return;
    for (const child of batch) {
      if (signal.aborted) return;
      const path = prefix + child.name;
      if (child.isDirectory)
        await readDroppedFolder(child, add, signal, path + "/");
      else {
        const file = await new Promise((ok, fail) => child.file(ok, fail));
        droppedPaths.set(file, path);
        add(file);
      }
    }
  }
}

function initTaskDrop(panel) {
  const listeners = new AbortController();
  const names = panel.querySelector("#deliveryNames");
  const status = panel.querySelector("#dropStatus");
  const overlay = panel.querySelector(".dropOverlay");
  const save = $("#actions .primary");
  const queue = (panel.attachments = []);
  function render() {
    const files = selectedFiles();
    const size = files.reduce((sum, file) => sum + file.size, 0);
    $("#deliveryCount").textContent = files.length
      ? ui("文件数量") + " " + files.length + " · " + sizeText(size)
      : "";
    names.replaceChildren();
    for (const file of files) {
      const row = document.createElement("div");
      const path = attachmentPath(file);
      row.innerHTML = `<span title="${esc(path)}">${esc(path)}</span><small>${sizeText(file.size)}</small>`;
      // A converted description has its own undo control in the editor.
      if (file !== panel.textFile) {
        const remove = document.createElement("button");
        remove.type = "button";
        remove.className = "plain";
        remove.textContent = "×";
        remove.setAttribute("aria-label", ui("移除附件") + " " + path);
        remove.onclick = () => {
          queue.splice(queue.indexOf(file), 1);
          status.textContent = "";
          render();
        };
        row.append(remove);
      }
      names.append(row);
    }
  }
  panel.oninput = (e) => {
    if (e.target === panel) render();
  };
  async function append(files, folders = []) {
    if (panel.loading || busy) return;
    panel.loading = true;
    save.disabled = true;
    panel.querySelector(".dropTarget").inert = true;
    status.textContent = folders.length ? ui("正在读取文件夹…") : "";
    const pending = [];
    const existing = selectedFiles();
    const paths = new Set();
    const dirs = new Set();
    // ZIP extraction also treats file names as case-insensitive on macOS and Windows.
    function reserve(file) {
      const key = attachmentPath(file).normalize("NFC").toLowerCase();
      const parents = key.split("/");
      parents.pop();
      let dir = "";
      for (const name of parents) {
        dir = dir ? dir + "/" + name : name;
        if (paths.has(dir)) return false;
        dirs.add(dir);
      }
      if (paths.has(key) || dirs.has(key)) return false;
      paths.add(key);
      return true;
    }
    existing.forEach(reserve);
    let total = existing.reduce((sum, f) => sum + f.size, 0);
    let duplicate = false;
    function add(file) {
      if (!reserve(file)) {
        duplicate = true;
        return;
      }
      total += file.size;
      if (total > taskFileLimit) throw Error("limit");
      pending.push(file);
    }
    try {
      for (const file of files) add(file);
      for (const folder of folders) {
        if (listeners.signal.aborted) return;
        await readDroppedFolder(folder, add, listeners.signal);
      }
      if (!dialog.open || !panel.isConnected) return;
      for (const file of pending) queue.push(file);
      if (pending.length) dialog.dataset.dirty = "1";
      render();
      status.textContent = duplicate
        ? ui("已跳过同路径文件。要替换，请先移除原附件。")
        : pending.length
          ? ""
          : ui("没有可添加的文件");
      if (pending.length) names.scrollTop = names.scrollHeight;
    } catch (error) {
      status.textContent = ui(
        error.message === "limit"
          ? "附件合计超过 20 MiB，本次未添加。"
          : "文件夹读取失败，请使用「附加文件夹」。",
      );
    } finally {
      panel.loading = false;
      save.disabled = false;
      panel.querySelector(".dropTarget").inert = false;
      if (panel.isConnected && dialog.open)
        panel.scrollIntoView({ block: "nearest" });
    }
  }
  for (const input of panel.querySelectorAll("input[type=file]")) {
    input.onchange = () => {
      const files = Array.from(input.files);
      input.value = "";
      if (files.length) append(files);
    };
  }
  // Bind only for this creation form. Later dialogs must not inherit the draft.
  function listen(type, handler) {
    document.addEventListener(type, handler, { signal: listeners.signal });
  }
  dialog.addEventListener(
    "close",
    () => {
      listeners.abort();
      queue.length = 0;
      panel.textFile = null;
      names.replaceChildren();
    },
    { once: true },
  );
  function inside(e) {
    if (!dialog.open || !dialog.contains(e.target) || !panel.isConnected)
      return false;
    // Modal backdrops retarget pointer events to the dialog itself.
    if (e.target !== dialog) return true;
    const r = dialog.getBoundingClientRect();
    return (
      e.clientX >= r.left &&
      e.clientX <= r.right &&
      e.clientY >= r.top &&
      e.clientY <= r.bottom
    );
  }
  listen("dragover", (e) => {
    if (!e.dataTransfer.types.includes("Files")) return;
    e.preventDefault();
    const allowed = inside(e) && !panel.loading && !busy;
    e.dataTransfer.dropEffect = allowed ? "copy" : "none";
    overlay.hidden = !allowed;
  });
  listen("dragleave", (e) => {
    if (!dialog.contains(e.relatedTarget)) overlay.hidden = true;
  });
  listen("dragend", () => (overlay.hidden = true));
  listen("drop", (e) => {
    overlay.hidden = true;
    const data = e.dataTransfer;
    if (!data.types.includes("Files")) return;
    e.preventDefault();
    if (!inside(e) || panel.loading || busy) return;
    // Capture entries and File objects synchronously, while the drop is readable.
    const items = Array.from(data.items).filter((item) => item.kind === "file");
    const files = [],
      folders = [];
    for (const item of items) {
      const entry = item.webkitGetAsEntry?.();
      if (entry?.isDirectory) folders.push(entry);
      else {
        const file = item.getAsFile();
        if (!file) {
          status.textContent = ui("文件夹读取失败，请使用「附加文件夹」。");
          return;
        }
        files.push(file);
      }
    }
    append(items.length ? files : Array.from(data.files), folders);
  });
}

function deliveryForm(review = false) {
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
      .filter(
        ([key]) => !review || !["verification", "remaining"].includes(key),
      )
      .map(
        ([key, label]) =>
          `<label>${ui(label)}<textarea data-evidence="${key}" rows="2"></textarea></label>`,
      )
      .join("")}
    <label>${ui("代码提交编号")}<input id="deliveryCommits" placeholder="abc1234, def5678" autocomplete="off"></label>
  </details></div>`;
}
function selectedFiles() {
  const { textFile: text, attachments } = $("#deliveryPanel");
  if (attachments) return text ? [...attachments, text] : [...attachments];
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
  if (panel.classList.contains("taskDrop")) return initTaskDrop(panel);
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
    if (!field.closest("[hidden]") && field.value.trim())
      delivery[field.dataset.evidence] = field.value;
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
        relative:
          droppedPaths.get(file) ||
          file.webkitRelativePath?.split("/").slice(1).join("/"),
      });
    reader.onerror = reader.onabort = () => reject(Error(ui("文件读取失败")));
    reader.readAsDataURL(file);
  });
}
async function submitDelivery(kind, fields, draft) {
  const { delivery, files } = draft;
  if (files.reduce((sum, f) => sum + f.size, 0) > taskFileLimit) {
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
  const fields = Object.entries({
    ...evidenceLabels,
    changes: "修改文件及改动说明",
  })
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
