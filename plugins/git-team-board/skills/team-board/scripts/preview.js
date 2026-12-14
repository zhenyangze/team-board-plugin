// A second modal leaves the open task form, selection and draft intact.
const drawer = $("#preview");
const previewBody = $("#fileBody");
const previewStatus = $("#fileStatus");
let previewRequest, previewUrl;
const mediaTypes = new Map(
  Object.entries({
    jpg: "image/jpeg",
    jpeg: "image/jpeg",
    png: "image/png",
    webp: "image/webp",
    gif: "image/gif",
    avif: "image/avif",
    bmp: "image/bmp",
    mp3: "audio/mpeg",
    wav: "audio/wav",
    ogg: "audio/ogg",
    m4a: "audio/mp4",
    aac: "audio/aac",
    flac: "audio/flac",
    opus: "audio/ogg",
    oga: "audio/ogg",
    weba: "audio/webm",
    mp4: "video/mp4",
    m4v: "video/mp4",
    ogv: "video/ogg",
    webm: "video/webm",
    mov: "video/quicktime",
    pdf: "application/pdf",
  }),
);

function resetPreview() {
  previewRequest?.abort();
  $("#fileModes").replaceChildren();
  previewBody.replaceChildren();
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = null;
  previewStatus.textContent = "";
}
drawer.onclose = () => {
  if (!drawer.open) resetPreview();
};
$("#closePreview").onclick = () => drawer.close();
drawer.onclick = (e) => {
  if (e.target === drawer && e.clientX < drawer.getBoundingClientRect().left)
    drawer.close();
};

function textBlock(parent, tag, text) {
  const node = document.createElement(tag);
  node.textContent = text;
  parent.append(node);
  return node;
}

function displayMarkdown(text) {
  // Text nodes only. Embedded HTML, URLs, and remote images stay inert.
  const article = document.createElement("article");
  let code = false,
    lines = [],
    paragraphs = [];
  const flush = () => {
    if (paragraphs.length) textBlock(article, "p", paragraphs.join("\n"));
    paragraphs = [];
  };
  for (const line of text.split(/\r?\n/)) {
    if (article.childElementCount >= 1500) {
      previewStatus.textContent = t("仅显示部分内容，下载可查看完整文件。");
      break;
    }
    if (/^\s*```/.test(line)) {
      flush();
      if (code) textBlock(article, "pre", lines.join("\n"));
      lines = [];
      code = !code;
    } else if (code) lines.push(line);
    else {
      const heading = line.match(/^(#{1,6})\s+(.+)/);
      if (heading) {
        flush();
        textBlock(
          article,
          "h" + Math.min(heading[1].length + 1, 4),
          heading[2],
        );
      } else if (!line.trim()) flush();
      else paragraphs.push(line.replace(/^[-*] /, "• "));
    }
  }
  flush();
  if (code) textBlock(article, "pre", lines.join("\n"));
  previewBody.append(article);
}

function displayHtml(source) {
  const modes = $("#fileModes");
  const pageButton = textBlock(modes, "button", t("页面"));
  const sourceButton = textBlock(modes, "button", t("源码"));
  textBlock(modes, "small", t("已禁用脚本与外部资源"));
  function select(button) {
    for (const tab of [pageButton, sourceButton]) {
      tab.classList.toggle("chosen", tab === button);
      tab.setAttribute("aria-pressed", String(tab === button));
    }
    previewBody.replaceChildren();
    previewBody.scrollTop = 0;
    if (button === sourceButton) {
      textBlock(previewBody, "pre", source);
      return;
    }
    // Template contents are inert. Discard navigations and active elements
    // before placing the static document inside a unique-origin sandbox.
    const template = document.createElement("template");
    template.innerHTML = source;
    const elements = template.content.querySelectorAll("*");
    for (const element of elements) {
      if (
        element.namespaceURI !== "http://www.w3.org/1999/xhtml" ||
        element.matches(
          "script,link,meta,base,iframe,object,embed,form,template,frame,frameset,noscript,portal,fencedframe",
        )
      ) {
        element.remove();
        continue;
      }
      for (const attr of Array.from(element.attributes)) {
        if (
          ![
            "class",
            "style",
            "id",
            "alt",
            "title",
            "width",
            "height",
            "colspan",
            "rowspan",
            "dir",
            "lang",
          ].includes(attr.name) &&
          !(
            element.localName === "img" &&
            attr.name === "src" &&
            /^data:image\/(png|jpeg|webp|gif);base64,/i.test(attr.value)
          )
        ) {
          element.removeAttribute(attr.name);
        }
      }
    }
    const frame = document.createElement("iframe");
    frame.setAttribute("sandbox", "");
    frame.title = t("页面");
    frame.referrerPolicy = "no-referrer";
    frame.srcdoc =
      `<!doctype html><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; img-src data:; form-action 'none'; base-uri 'none'"><style>body{font:15px/1.6 system-ui;overflow-wrap:anywhere;margin:20px}img{max-width:100%}</style>` +
      template.innerHTML;
    previewBody.append(frame);
  }
  pageButton.onclick = () => select(pageButton);
  sourceButton.onclick = () => select(sourceButton);
  select(pageButton);
}

function displayContent(result, ext) {
  if (result.kind === "unsupported") return unavailable();
  if (result.truncated)
    previewStatus.textContent = t("仅显示部分内容，下载可查看完整文件。");
  else if (["docx", "pptx", "xlsx"].includes(ext))
    previewStatus.textContent = t("文档内容预览，部分排版和图表已省略。");
  if (["html", "htm"].includes(ext)) displayHtml(result.text);
  else if (result.kind === "table") {
    const table = document.createElement("table");
    for (const [i, row] of result.rows.entries()) {
      const tr = document.createElement("tr");
      for (const value of row) textBlock(tr, i ? "td" : "th", value);
      table.append(tr);
    }
    previewBody.append(table);
  } else if (result.kind === "markdown") displayMarkdown(result.text);
  else textBlock(previewBody, "pre", result.text);
}

function unavailable() {
  previewBody.replaceChildren();
  previewStatus.textContent = "";
  textBlock(
    previewBody,
    "p",
    t("无法预览此文件，请下载原文件查看。"),
  ).className = "empty";
}

async function displayMedia(blob, type, name, signal) {
  const pdf = type === "application/pdf";
  if (pdf) {
    if (
      !navigator.pdfViewerEnabled ||
      (await blob.slice(0, 5).text()) !== "%PDF-"
    )
      return signal.aborted || unavailable();
  }
  if (signal.aborted) return;
  const tag = pdf
    ? "iframe"
    : type.startsWith("image/")
      ? "img"
      : type.split("/")[0];
  const media = document.createElement(tag);
  media.title = name;
  if (tag === "img") media.alt = name;
  if (tag === "video" || tag === "audio") {
    media.controls = true;
    media.preload = "metadata";
  }
  media.onerror = () => {
    if (!signal.aborted) unavailable();
  };
  previewUrl = URL.createObjectURL(blob.slice(0, blob.size, type));
  media.src = previewUrl;
  previewBody.append(media);
}

async function previewFile(id, trail = []) {
  const file = resource(id);
  if (!file) return;
  resetPreview();
  previewRequest = new AbortController();
  const { signal } = previewRequest;
  const dir = file.kind === "mkdir";
  const ext = file.name.split(".").pop().toLowerCase();
  $("#fileTitle").textContent = file.name;
  $("#fileKind").textContent = dir
    ? t("文件夹")
    : t("预览") +
      " · " +
      (ext.length <= 8 ? ext.toUpperCase() + " · " : "") +
      sizeText(file.size);
  $("#fileMeta").textContent = [
    pathLabel(resource(file.folder)),
    file.author,
    when(file),
    "#" + file.id,
  ]
    .filter(Boolean)
    .join(" · ");
  $("#closePreview").setAttribute("aria-label", t("关闭"));
  const back = $("#previewBack");
  back.hidden = !trail.length;
  back.setAttribute("aria-label", t("返回文件夹"));
  back.onclick = () => previewFile(trail[trail.length - 1], trail.slice(0, -1));
  const save = $("#saveFile");
  save.hidden = dir;
  save.textContent = t("下载");
  save.onclick = () => download(file.id);
  if (!drawer.open) drawer.showModal();
  $("#closePreview").focus();
  previewBody.scrollTop = 0;
  previewBody.scrollLeft = 0;
  if (dir) {
    const children = data.library.filter(
      (e) => e.project === file.project && e.folder === id,
    );
    if (!children.length)
      textBlock(previewBody, "p", t("此文件夹为空")).className = "empty";
    for (const entry of children) {
      const button = document.createElement("button");
      button.className = "previewEntry";
      textBlock(button, "span", entry.name);
      textBlock(
        button,
        "small",
        entry.kind === "mkdir" ? t("文件夹") : sizeText(entry.size),
      );
      button.onclick = () => previewFile(entry.id, [...trail, id]);
      previewBody.append(button);
    }
    return;
  }
  const type = mediaTypes.get(ext);
  previewStatus.textContent = t("正在加载预览…");
  try {
    const response = await fileRequest(
      id,
      type ? "download" : "preview",
      signal,
    );
    const content = type ? await response.blob() : await response.json();
    if (signal.aborted) return;
    previewStatus.textContent = "";
    if (type) await displayMedia(content, type, file.name, signal);
    else displayContent(content, ext);
  } catch {
    if (!signal.aborted) unavailable();
  }
}
