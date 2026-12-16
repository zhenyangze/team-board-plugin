// Notifications never change the read receipt or replace an open editor.
const alertBox = $("#inboxAlert");
const alertDialog = $("#alertSettings");
let pendingNotice,
  noticeTimeout,
  desktopPolling = false;
function clearNotice() {
  clearTimeout(noticeTimeout);
  pendingNotice = null;
  alertBox.hidden = true;
  alertBox.replaceChildren();
}
function receiveNotice(info, connection) {
  if (!info || data?.connection !== connection) return;
  desktopPolling = info.desktop && !info.background;
  if (info.warning) toast(serverMessage(info.warning));
  if (!info.notice) return;
  const n = info.notice;
  const prior =
    pendingNotice?.connection === connection ? pendingNotice.count : 0;
  pendingNotice = { ...n, connection, count: prior + n.count };
  presentNotice();
}
function presentNotice() {
  if (!pendingNotice) return;
  if (pendingNotice.connection !== data?.connection) return clearNotice();
  if (document.hidden || $("dialog[open]") || busy) return;
  const n = pendingNotice;
  const subject =
    n.count === 1
      ? [n.author, n.task_title].filter(Boolean).join(" · ")
      : t("打开收件箱");
  alertBox.innerHTML = `<button type="button" class="plain alertLink"><strong>${t("新消息")} · ${n.count}</strong><span>${esc(subject)}</span></button><button class="plain" type="button" aria-label="${t("关闭")}">×</button>`;
  alertBox.hidden = false;
  alertBox.lastElementChild.onclick = clearNotice;
  alertBox.firstElementChild.onclick = async () => {
    if (busy || $("dialog[open]")) return;
    clearNotice();
    if (n.count > 1) {
      mailQuery = mailProject = "";
      unreadOnly = archivedMail = false;
      $("#nav [data-id=inbox]").click();
    } else if (n.discussion) await openComment(n.id, n);
    else if (n.task_title && n.task_archived)
      await openArchivedTask(n.task || n.id);
    else if (n.task_title) await api("detail", { task: n.task || n.id });
    else await api("mail", { message: n.id }, n);
  };
  clearTimeout(noticeTimeout);
  noticeTimeout = setTimeout(clearNotice, 10000);
}
document.addEventListener("close", presentNotice, true);
document.addEventListener("visibilitychange", presentNotice);

async function alertRequest(kind, fields = {}) {
  const response = await fetch("/api", {
    method: "POST",
    headers: { "X-Board": token, "Content-Type": "application/json" },
    body: JSON.stringify({
      kind,
      connection: data.connection,
      lang: locale,
      ...fields,
    }),
  });
  const result = await response.json();
  if (result.error || !response.ok)
    throw Error(serverMessage(result.error || t("提醒检查失败，请查看收件箱")));
  return result;
}
async function checkHiddenAlerts() {
  polling = true;
  const connection = data.connection;
  try {
    const result = await alertRequest("watch-alerts", { hidden: true });
    receiveNotice(result.alerts, connection);
  } catch {
    // Retry on the next check. The visible sync shows network errors.
  } finally {
    polling = false;
  }
}
async function configureAlerts() {
  const connection = data.connection;
  let info;
  try {
    info = await alertRequest("alerts");
  } catch (error) {
    toast(error.message);
    return;
  }
  if (connection !== data.connection || $("dialog[open]")) return;
  const opts = info.options;
  const types = {
    direct: "定向消息",
    mention: "提到我",
    assignment: "任务分配",
    comment: "评论与回复",
    update: "任务更新",
  };
  const toggle = (name, label, checked = opts[name]) =>
    `<label><input type="checkbox" name="${name}" ${checked ? "checked" : ""}>${t(label)}</label>`;
  const [start, end] = (opts.quiet || "22:00-08:00").split("-");
  alertDialog.innerHTML = `<form>
    <div class="between"><h2 id="alertHeading">${t("提醒设置")}</h2><button class="plain" type="button" aria-label="${t("关闭")}">×</button></div>
    <div class="alertBody"><div class="alertChoices">${toggle("in_app", "站内提醒")}${toggle("sound", "提示音")}${toggle("desktop", "系统通知")}${toggle("background", "后台监听")}</div>
    <small>${t("后台监听每 30 秒拉取一次，关闭网页后仍可收到系统通知。系统通知仅显示数量。")}</small>
    <fieldset><legend>${t("提醒类型")}</legend><div class="alertChoices">${Object.entries(
      types,
    )
      .map(([key, label]) => toggle(key, label, opts.types.includes(key)))
      .join("")}</div></fieldset>
    <div class="quietRow">${toggle("quiet", "免打扰时段", opts.quiet)}
    <input type="time" aria-label="${t("开始时间")}" name="start" value="${esc(start)}" required> – <input type="time" aria-label="${t("结束时间")}" name="end" value="${esc(end)}" required></div>
    <small>${t("仅此设备和当前连接生效。静音期间的消息保留在收件箱。")}</small>
    <p role="status">${esc(serverMessage(info.warning))}</p>
    </div><div class="between"><button type="button" id="testAlert">${t("测试系统通知")}</button><button type="submit" class="primary">${t("保存设置")}</button></div></form>`;
  const form = alertDialog.querySelector("form"),
    controls = form.elements;
  const status = alertDialog.querySelector('[role="status"]');
  alertDialog.querySelector("button").onclick = () => alertDialog.close();
  controls.background.onchange = () => {
    if (controls.background.checked) controls.desktop.checked = true;
  };
  controls.desktop.onchange = () => {
    if (!controls.desktop.checked) controls.background.checked = false;
  };
  controls.quiet.onchange = () => {
    controls.start.disabled = controls.end.disabled = !controls.quiet.checked;
  };
  controls.quiet.onchange();
  $("#testAlert").onclick = async (e) => {
    const button = e.currentTarget;
    button.disabled = true;
    try {
      await alertRequest("alert-test", { sound: controls.sound.checked });
      status.textContent = t("已请求测试通知，如未显示请检查系统权限。");
    } catch (error) {
      status.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  };
  form.onsubmit = async (e) => {
    e.preventDefault();
    const options = Object.fromEntries(
      ["in_app", "desktop", "background", "sound"].map((k) => [
        k,
        controls[k].checked,
      ]),
    );
    options.types = Object.keys(types).filter((k) => controls[k].checked);
    options.quiet = controls.quiet.checked
      ? controls.start.value + "-" + controls.end.value
      : "";
    const save = form.querySelector(".primary");
    save.disabled = true;
    try {
      const saved = await alertRequest("alerts", { options, connection });
      desktopPolling = saved.options.desktop && !saved.options.background;
      clearNotice();
      alertDialog.close();
      toast(t("提醒设置已保存"));
    } catch (error) {
      status.textContent = error.message;
    } finally {
      save.disabled = false;
    }
  };
  alertDialog.showModal();
}
