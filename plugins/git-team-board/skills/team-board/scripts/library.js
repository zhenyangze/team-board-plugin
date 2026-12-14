// Index the immutable metadata once per snapshot. File contents stay in Git until opened.
let indexedLibrary, resourceIndex, folderIndex, projectIndex;
function indexLibrary() {
  if (indexedLibrary === data.library) return;
  indexedLibrary = data.library;
  resourceIndex = new Map();
  folderIndex = new Map();
  projectIndex = new Map();
  for (const item of indexedLibrary) {
    resourceIndex.set(item.id, item);
    const key = item.project + "/" + item.folder;
    if (!folderIndex.has(key)) folderIndex.set(key, []);
    folderIndex.get(key).push(item);
    if (!projectIndex.has(item.project)) projectIndex.set(item.project, []);
    projectIndex.get(item.project).push(item);
  }
}
function resource(id) {
  if (!id) return;
  indexLibrary();
  return resourceIndex.get(id);
}
function libraryTrail(item) {
  const trail = [],
    seen = new Set();
  while (item && !seen.has(item.id)) {
    seen.add(item.id);
    trail.push(item);
    item = resource(item.folder);
  }
  return trail.reverse();
}
function pathLabel(item) {
  return libraryTrail(item)
    .map((e) => e.name)
    .join(" / ");
}

const fileGroups = {
  doc: ["文档", "md txt doc docx pdf rtf odt ppt pptx pages"],
  sheet: ["表格", "xls xlsx csv tsv ods numbers"],
  image: ["图片", "jpg jpeg png webp gif avif bmp svg heic tiff"],
  video: ["视频", "mp4 m4v ogv webm mov avi mkv"],
  audio: ["音频", "mp3 wav ogg m4a aac flac opus oga weba"],
  code: [
    "代码",
    "html htm css js jsx ts tsx py json xml yaml yml go sql sh rs java vue",
  ],
  zip: ["压缩包", "zip tar gz rar 7z bz2 xz"],
  other: ["其他文件", ""],
};
const extensions = new Map();
for (const [kind, [, exts]] of Object.entries(fileGroups)) {
  if (exts) for (const ext of exts.split(" ")) extensions.set(ext, kind);
}
const fileExt = (e) =>
  e.name.match(/\.([a-z0-9]{1,10})$/i)?.[1].toLowerCase() || "";
const fileType = (e) =>
  e.kind === "mkdir" ? "folder" : extensions.get(fileExt(e)) || "other";
const fileLabel = (e) =>
  e.kind === "mkdir" ? t("文件夹") : fileExt(e).toUpperCase() || t("文件");
function fileIcon(e) {
  const kind = fileType(e);
  if (kind === "folder")
    return '<svg class="fileIcon folder" aria-hidden="true" viewBox="0 0 32 28"><path fill="#d69935" d="M2 6q0-3 3-3h7l3 3h12q3 0 3 3v14H2z"/><path fill="#fff0bd" d="M4 8h24v10H4z"/><path fill="#f6bd52" stroke="#da9b32" stroke-width=".7" d="M1.5 12q0-2 2-2h25q2 0 2 2l-1 11q0 2-2 2h-23q-2 0-2-2z"/></svg>';
  const marks = {
    image: "M8 21l6-6 4 4 2-2 4 4M12 12a1 1 0 1 0 0 .1",
    sheet: "M10 12h12v9H10zM16 12v9M10 16h12",
    code: "M13 13l-4 4 4 4m6-8 4 4-4 4",
    video: "M13 12v10l8-5z",
    audio: "M18 19V12l4 1m-4 6a3 2 0 1 0 0 .1",
    zip: "M14 5h3m-2 4h3m-4 4h3m-2 4h3v4h-3z",
  };
  return `<svg aria-hidden="true" class="fileIcon ${fileExt(e) === "pdf" ? "pdf" : kind}" viewBox="0 0 32 28"><path fill="currentColor" fill-opacity=".1" d="M6 2h13l7 7v17H6z"/><path d="M6 4q0-2 2-2h11l7 7v15q0 2-2 2H8q-2 0-2-2zM19 2v7h7${marks[kind] || "M11 13h10m-10 4h10m-10 4h6"}" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linejoin="round" stroke-linecap="round"/></svg>`;
}
function libraryState() {
  return { q: "", scope: "here", type: "", sort: "name", page: 1, scroll: 0 };
}
let listing = libraryState(),
  libraryHistory = [];
function resetLibrary() {
  listing = libraryState();
  libraryHistory = [];
  folder = "";
}
function enterFolder(id) {
  listing.scroll = $("#resourceRows").scrollTop;
  libraryHistory.push({ folder, listing });
  folder = id;
  listing = libraryState();
  libraryView(project(view));
}
function libraryView(p, added) {
  indexLibrary();
  if (folder && resource(folder)?.project !== p.id) resetLibrary();
  const trail = libraryTrail(resource(folder));
  const old = $("#resourceRows");
  if (old && old.dataset.folder === folder) listing.scroll = old.scrollTop;
  if (added) listing = libraryState();
  $("#page").innerHTML =
    tabs(p) +
    `
    <div class="between libHeading"><h1>${esc(p.name)}</h1>
    ${writable(p) ? '<div class="row">' + btn("mkdir", icon("newFolder") + t("新建文件夹")) + btn("upload", icon("upload") + t("上传文件"), "", "primary") + "</div>" : ""}</div>
    <div class="row libTrail">${libraryHistory.length ? btn("libBack", "← " + t("返回")) : ""}
    ${[{ name: t("项目资料库"), id: "" }, ...trail].map((e) => (e.id === folder ? `<strong>${esc(e.name)}</strong>` : btn("ancestor", esc(e.name), e.id, "plain"))).join('<span aria-hidden="true">›</span>')}</div>
    <div id="browserFiles"></div>`;
  showFiles($("#browserFiles"), p.id, folder, listing, null, added);
}
const filePageSize = 50;
function showFiles(mount, pid, dir, state, openPreview, added) {
  indexLibrary();
  const small = !!openPreview;
  const select = (key, label, options) =>
    `<select data-filter="${key}" aria-label="${t(label)}">${options.map(([v, name]) => opt(v, t(name), state[key])).join("")}</select>`;
  const search = t("搜索名称、编号或上传者");
  mount.innerHTML = `<div class="libTools">
    <div class="libSearch">${icon("find")}<input type="search" value="${esc(state.q)}" placeholder="${search}" aria-label="${search}"></div>
    ${
      small
        ? ""
        : select("scope", "搜索范围", [
            ["here", "当前目录"],
            ["all", "整个项目"],
          ])
    }
    ${select("type", "资料类型", [["", "全部类型"], ["folder", "仅文件夹"], ["files", "仅文件"], ...Object.entries(fileGroups).map(([k, [name]]) => [k, name])])}
    ${select("sort", "资料排序", [
      ["name", "名称顺序"],
      ["recent", "最新添加"],
      ["size", "大小降序"],
    ])}
    </div>
    <div class="libTable"><div class="libRows" ${small ? "" : 'id="resourceRows"'} data-folder="${esc(dir)}"></div>
    <div class="libFoot"></div></div>`;
  const rows = mount.querySelector(".libRows"),
    foot = mount.querySelector(".libFoot");
  const collator = new Intl.Collator(locale, {
    numeric: true,
    sensitivity: "base",
  });
  const fmt = new Intl.DateTimeFormat(locale, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
  let matches, folders, pages;
  function row(e) {
    const isDir = e.kind === "mkdir";
    const count = folderIndex.get(pid + "/" + e.id)?.length || 0;
    const location =
      state.scope === "all"
        ? pathLabel(resource(e.folder)) || t("项目资料库")
        : "";
    const op = isDir ? "folder" : "preview";
    const label = `<span class="libName">${esc(e.name)}</span>`;
    const open = `<button type="button" class="libOpen${small ? " previewEntry" : ""}" ${small ? "data-child" : 'data-op="' + op + '" data-id'}="${esc(e.id)}" title="${esc(e.name)} · #${esc(e.id)}">
      ${fileIcon(e)}${label}</button>`;
    const summary = isDir
      ? count + " " + (locale === "en" && count === 1 ? "item" : t("项"))
      : sizeText(e.size);
    return `<div class="libRow ${isDir ? "directory" : ""}" data-rid="${esc(e.id)}">
      <div class="libIdentity">${open}${location ? btn("folder", esc(location), e.folder, "libPath plain") : ""}</div>
      <span class="libKind">${esc(fileLabel(e))}</span><span class="libSize">${summary}</span>
      ${
        small
          ? ""
          : `<span class="libAuthor" title="${esc(e.author)}">${esc(e.author)}</span><time title="${when(e)}">${fmt.format(new Date(e.at))}</time>
      <div class="libActions">${isDir ? btn("folder", "<span>" + t("打开") + "</span> ›", e.id, "plain") : btn("preview", t("预览"), e.id, "plain") + btn("download", t("下载"), e.id, "plain")}</div>`
      }</div>`;
  }
  function draw() {
    const offset = (state.page - 1) * filePageSize;
    rows.innerHTML =
      (!small
        ? `<div class="libRow libHeader"><span>${t("名称")}</span><span>${t("类型")}</span><span>${t("大小或数量")}</span><span class="libAuthor">${t("上传者")}</span><time>${t("添加时间")}</time><span class="libActions">${t("操作")}</span></div>`
        : "") +
      (matches
        .slice(offset, offset + filePageSize)
        .map(row)
        .join("") ||
        `<div class="empty">${t(state.q || state.type ? "暂无匹配项" : "此文件夹为空")}</div>`);
    foot.innerHTML =
      `<span role="status">${t("文件夹")} ${folders} · ${t("文件")} ${matches.length - folders}</span>` +
      (pages > 1
        ? `<div class="row"><button type="button" data-step="-1" ${state.page === 1 ? "disabled" : ""}>${t("上一页")}</button>
      <input type="number" min="1" max="${pages}" value="${state.page}" aria-label="${t("页码")}"> / ${pages}
      <button type="button" data-step="1" ${state.page === pages ? "disabled" : ""}>${t("下一页")}</button></div>`
        : "");
    rows.scrollTop = state.scroll;
  }
  let sorted, previousSort, previousList;
  function filterFiles() {
    const list =
      (state.scope === "all"
        ? projectIndex.get(pid)
        : folderIndex.get(pid + "/" + dir)) || [];
    const needle = state.q
      .toLowerCase()
      .trim()
      .replace(/^#(?=[a-f0-9]{6})/, "");
    if (previousList !== list || previousSort !== state.sort) {
      previousList = list;
      previousSort = state.sort;
      sorted = list.slice().sort((a, b) => {
        if (a.kind !== b.kind) return a.kind === "mkdir" ? -1 : 1;
        const order =
          state.sort === "recent"
            ? b.at.localeCompare(a.at)
            : state.sort === "size"
              ? (b.size || 0) - (a.size || 0)
              : 0;
        return (
          order || collator.compare(a.name, b.name) || a.id.localeCompare(b.id)
        );
      });
    }
    folders = 0;
    matches = sorted.filter((e) => {
      if (
        state.type &&
        (state.type === "files"
          ? e.kind === "mkdir"
          : fileType(e) !== state.type)
      )
        return false;
      if (
        needle &&
        !e.name.toLowerCase().includes(needle) &&
        !e.id.includes(needle) &&
        !e.author.toLowerCase().includes(needle)
      )
        return false;
      if (e.kind === "mkdir") folders++;
      return true;
    });
    pages = Math.max(1, Math.ceil(matches.length / filePageSize));
    state.page = Math.min(state.page, pages);
    if (added)
      state.page =
        1 +
        Math.floor(
          Math.max(
            0,
            matches.findIndex((e) => e.id === added),
          ) / filePageSize,
        );
    draw();
    if (added) {
      const target = rows.querySelector(`[data-rid="${added}"]`);
      target?.scrollIntoView({ block: "nearest" });
      target?.classList.add("justAdded");
      added = null;
    }
  }
  function go(page) {
    state.scroll = 0;
    state.page = Math.max(1, Math.min(pages, Math.trunc(page) || 1));
    draw();
    rows.querySelector(".libOpen")?.focus({ preventScroll: true });
  }
  function reset() {
    state.page = 1;
    state.scroll = 0;
    filterFiles();
  }
  mount.querySelector('[type="search"]').oninput = (e) => {
    state.q = e.target.value;
    reset();
  };
  for (const select of mount.querySelectorAll("select"))
    select.onchange = () => {
      state[select.dataset.filter] = select.value;
      reset();
    };
  foot.onclick = (e) => {
    const step = e.target.dataset.step;
    if (step) go(state.page + Number(step));
  };
  foot.onchange = (e) => go(Number(e.target.value));
  foot.onkeydown = (e) => {
    if (e.key === "Enter" && e.target.type === "number") {
      e.preventDefault();
      go(Number(e.target.value));
    }
  };
  if (small)
    rows.onclick = (e) => {
      const next = e.target.closest("[data-child]");
      if (next) {
        state.scroll = rows.scrollTop;
        openPreview(next.dataset.child);
      }
    };
  filterFiles();
}
