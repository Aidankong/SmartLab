const state = {
  activeTab: "overview",
  health: null,
  events: [],
  people: [],
  announcements: {},
  queue: [],
  selectedEventId: null,
  applyingQueue: false,
};

const WEB_ANNOTATION_ACTIONS = new Set([
  "assign_existing",
  "create_person",
  "reassign",
  "keep_unknown",
  "delete_event",
  "mark_false_positive",
]);

const qs = (selector, root = document) => root.querySelector(selector);
const qsa = (selector, root = document) =>
  root && root.querySelectorAll ? Array.from(root.querySelectorAll(selector)) : [];

async function apiJson(path, options = {}, allowNotOk = false) {
  const headers = {
    Accept: "application/json",
    "Content-Type": "application/json",
    ...(options.headers || {}),
  };
  const response = await fetch(path, { ...options, headers });
  const bodyText = await response.text();
  let payload = null;

  if (bodyText) {
    try {
      payload = JSON.parse(bodyText);
    } catch (_error) {
      payload = null;
    }
  }

  if (!response.ok) {
    throw new Error(payload?.error || `请求失败: HTTP ${response.status}`);
  }
  if (!payload) {
    throw new Error("响应不是有效 JSON");
  }
  if (!allowNotOk && payload && payload.ok === false) {
    throw new Error(payload.error || "请求失败");
  }
  return payload;
}

function setText(selector, value) {
  const element = qs(selector);
  if (element) {
    element.textContent = value;
  }
}

function escapeHtml(value) {
  return String(value ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function formatRefreshTime(date = new Date()) {
  return date.toLocaleTimeString("zh-CN", {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

function updateConnectionStatus(kind, text) {
  const badge = qs("#connectionStatus");
  if (!badge) {
    return;
  }
  badge.className = `badge badge-${kind}`;
  badge.textContent = text;
}

function statusText(status) {
  if (status === "ok") {
    return "正常";
  }
  if (status === "down") {
    return "离线";
  }
  if (status === "degraded") {
    return "降级";
  }
  return status || "未知";
}

function badge(status) {
  const badgeClass =
    status === "ok" ? "badge-ok" : status === "down" ? "badge-danger" : "badge-warning";
  return `<span class="badge ${badgeClass}">${escapeHtml(statusText(status))}</span>`;
}

function faceStatusText(status) {
  const labels = {
    unknown: "未知",
    known: "已知",
    ignored: "忽略",
    deleted: "删除",
    all: "全部",
  };
  return labels[status] || status || "未知";
}

function faceStatusBadge(status) {
  const badgeClass =
    status === "known"
      ? "badge-ok"
      : status === "deleted"
        ? "badge-danger"
        : status === "ignored"
          ? "badge-muted"
          : "badge-warning";
  return `<span class="badge ${badgeClass}">${escapeHtml(faceStatusText(status))}</span>`;
}

function setActiveTab(tab) {
  state.activeTab = tab;
  qsa(".nav-tabs [data-tab]").forEach((button) => {
    const isActive = button.dataset.tab === tab;
    button.classList.toggle("active", isActive);
    button.setAttribute("aria-selected", String(isActive));
    button.tabIndex = isActive ? 0 : -1;
  });
  qsa(".page").forEach((page) => {
    const isActive = page.id === tab;
    page.classList.toggle("active", isActive);
    page.hidden = !isActive;
  });
}

function focusTabByIndex(tabs, index) {
  const nextTab = tabs[index];
  if (!nextTab) {
    return;
  }
  setActiveTab(nextTab.dataset.tab);
  nextTab.focus();
}

function handleTabKeydown(event, tabs, currentIndex) {
  if (event.key === "ArrowRight") {
    event.preventDefault();
    focusTabByIndex(tabs, (currentIndex + 1) % tabs.length);
  } else if (event.key === "ArrowLeft") {
    event.preventDefault();
    focusTabByIndex(tabs, (currentIndex - 1 + tabs.length) % tabs.length);
  } else if (event.key === "Home") {
    event.preventDefault();
    focusTabByIndex(tabs, 0);
  } else if (event.key === "End") {
    event.preventDefault();
    focusTabByIndex(tabs, tabs.length - 1);
  }
}

function initTabs() {
  const tabs = qsa(".nav-tabs [data-tab]");
  tabs.forEach((button, index) => {
    button.addEventListener("click", () => setActiveTab(button.dataset.tab));
    button.addEventListener("keydown", (event) => handleTabKeydown(event, tabs, index));
  });
}

function renderMetric(label, value) {
  const displayValue = value === undefined || value === null || value === "" ? "未知" : value;
  return `
    <div>
      <dt>${escapeHtml(label)}</dt>
      <dd>${escapeHtml(displayValue)}</dd>
    </div>
  `;
}

function renderCard(title, status, metrics) {
  return `
    <article class="panel">
      <div class="section-heading">
        <h3>${escapeHtml(title)}</h3>
        ${badge(status)}
      </div>
      <dl class="metric-list">
        ${metrics.map(([label, value]) => renderMetric(label, value)).join("")}
      </dl>
    </article>
  `;
}

function renderOverview(health, lastRefreshText) {
  const overview = health || {};
  state.health = overview;
  const face = overview.face || {};
  const ha = overview.homeassistant || {};
  const device = overview.orange_pi || {};
  const detector = face.detector || {};
  const grid = qs("#overviewGrid");
  const recentEvents = qs("#recentEvents");

  if (grid) {
    grid.innerHTML = [
      renderCard("Orange Pi", device.status, [
        ["IP", device.ip],
        ["运行时间", device.uptime],
      ]),
      renderCard("Home Assistant", ha.status, [["URL", ha.url]]),
      renderCard("人脸服务", face.status, [
        ["已知人员", face.known_people],
        ["样本数量", face.known_samples],
        ["陌生事件", face.unknown_events],
        ["检测后端", detector.backend],
      ]),
      renderCard("摄像头", face.status, [
        ["帧率", face.camera_fps],
        ["检测后端", detector.backend],
      ]),
    ].join("");
  }

  if (recentEvents) {
    recentEvents.textContent = "事件列表稍后加载";
  }
  renderDeviceSummary(overview);
  if (lastRefreshText) {
    setText("#lastRefresh", lastRefreshText);
  }
}

async function refreshHealth() {
  updateConnectionStatus("muted", "连接中");
  try {
    state.health = await apiJson("/api/console/health", {}, true);
    updateConnectionStatus(state.health.ok ? "ok" : "warning", state.health.ok ? "运行正常" : "状态异常");
    renderOverview(state.health, `刷新于 ${formatRefreshTime()}`);
  } catch (error) {
    state.health = null;
    updateConnectionStatus("danger", "连接失败");
    renderOverview(
      {
        ok: false,
        orange_pi: { status: "down", error: error.message },
        homeassistant: { status: "down", error: error.message },
        face: { status: "down", error: error.message },
      },
      `刷新失败：${error.message}`
    );
  }
}

async function refreshDiagnostics() {
  const output = qs("#diagnosticsOutput");
  if (!output) {
    return;
  }
  output.textContent = "正在生成诊断...";
  try {
    const diagnostics = await apiJson("/api/console/diagnostics", {}, true);
    output.textContent = JSON.stringify(diagnostics, null, 2);
  } catch (error) {
    output.textContent = `诊断失败：${error.message}`;
  }
}

function adminTokenHeaders() {
  const token = qs("#adminToken")?.value.trim() || "";
  return token ? { "X-SmartLab-Admin-Token": token } : {};
}

function setAnnouncementStatus(kind, text) {
  const status = qs("#announcementStatus");
  if (!status) {
    return;
  }
  status.className = `badge badge-${kind}`;
  status.textContent = text;
}

function setServiceRestartStatus(text) {
  setText("#serviceRestartStatus", text);
}

function personName(person) {
  return String(person?.name ?? person?.display_name ?? person?.person_id ?? person?.id ?? "").trim();
}

function personGreeting(person) {
  return String(person?.greeting ?? person?.announcement ?? person?.spoken_text ?? "").trim();
}

function renderAnnouncementConfig(config = {}) {
  const normalized = config || {};
  const defaultKnownText = qs("#defaultKnownText");
  const strangerEnabled = qs("#strangerEnabled");
  const strangerText = qs("#strangerText");
  if (defaultKnownText) {
    defaultKnownText.value = normalized.default_known_text || "欢迎回来";
  }
  if (strangerEnabled) {
    strangerEnabled.checked = normalized.stranger_enabled !== false;
  }
  if (strangerText) {
    strangerText.value = normalized.stranger_text || "检测到陌生人";
  }

  const container = qs("#personAnnouncements");
  if (!container) {
    return;
  }
  const people = Array.isArray(state.people) ? state.people : [];
  if (!people.length) {
    container.className = "person-announcements empty-state";
    container.textContent = "暂无已注册人员";
    return;
  }

  const personConfig = normalized.people || {};
  container.className = "person-announcements";
  container.innerHTML = people
    .map((person) => {
      const name = personName(person);
      if (!name) {
        return "";
      }
      const override = personConfig[name] || {};
      const hasOverride = Object.prototype.hasOwnProperty.call(personConfig, name);
      const enabled = hasOverride ? Boolean(override.enabled) : false;
      const text = hasOverride ? override.text || "" : personGreeting(person);
      const escapedName = escapeHtml(name);
      return `
        <div class="person-announcement-row">
          <strong class="person-name">${escapedName}</strong>
          <label class="checkbox-line">
            <input type="checkbox" data-person-override="${escapedName}" aria-label="启用 ${escapedName} 专属播报" ${enabled ? "checked" : ""}>
            <span>启用专属</span>
          </label>
          <input type="text" data-person-announcement="${escapedName}" value="${escapeHtml(text)}" placeholder="留空使用默认文案" aria-label="${escapedName} 专属播报文案">
          <button type="button" class="button" data-clear-person-announcement="${escapedName}" aria-label="清除 ${escapedName} 专属播报">清除</button>
        </div>
      `;
    })
    .join("");
}

async function loadAnnouncements() {
  setAnnouncementStatus("muted", "正在读取");
  try {
    const [configPayload, peoplePayload] = await Promise.all([
      apiJson("/api/console/announcements", {}, true),
      apiJson("/api/console/faces/people", {}, true),
    ]);
    state.people = peoplePayload.people || peoplePayload.items || [];
    state.announcements = configPayload.config || configPayload || {};
    renderAnnouncementConfig(state.announcements);
    setAnnouncementStatus("ok", "已读取");
  } catch (error) {
    setAnnouncementStatus("danger", "读取失败");
    setText("#personAnnouncements", `读取播报配置失败：${error.message}`);
  }
}

function personOverrideEnabled(name) {
  const override = qsa("[data-person-override]").find(
    (input) => input.dataset.personOverride === name
  );
  return Boolean(override?.checked);
}

async function saveAnnouncements() {
  const people = {};
  qsa("[data-person-announcement]").forEach((input) => {
    const name = input.dataset.personAnnouncement;
    const text = input.value.trim();
    if (name && personOverrideEnabled(name) && text) {
      people[name] = { enabled: true, text };
    }
  });
  const payload = {
    default_known_text: qs("#defaultKnownText")?.value.trim() || "",
    stranger_enabled: Boolean(qs("#strangerEnabled")?.checked),
    stranger_text: qs("#strangerText")?.value.trim() || "",
    people,
  };

  setAnnouncementStatus("muted", "正在保存");
  try {
    await apiJson(
      "/api/console/announcements",
      {
        method: "POST",
        headers: adminTokenHeaders(),
        body: JSON.stringify(payload),
      },
      true
    );
    setAnnouncementStatus("ok", "保存成功");
    await loadAnnouncements();
  } catch (error) {
    setAnnouncementStatus("danger", "保存失败");
    setText("#announcementStatus", `保存失败`);
    setText("#personAnnouncements", `保存播报配置失败：${error.message}`);
  }
}

async function previewAnnouncement() {
  const text =
    qs("#previewAnnouncementText")?.value.trim() ||
    qs("#defaultKnownText")?.value.trim() ||
    "";
  if (!text) {
    setAnnouncementStatus("warning", "请输入测试文案");
    return;
  }
  setAnnouncementStatus("muted", "正在测试");
  try {
    await apiJson("/api/console/announcements/preview", {
        method: "POST",
        headers: adminTokenHeaders(),
        body: JSON.stringify({ text }),
      },
      true
    );
    setAnnouncementStatus("ok", "测试播报已发送");
  } catch (error) {
    setAnnouncementStatus("danger", "测试失败");
  }
}

function renderSummaryRows(rows) {
  return rows
    .map(
      ([label, value]) => `
        <div>
          <span>${escapeHtml(label)}</span>
          <strong>${escapeHtml(value === undefined || value === null || value === "" ? "未知" : value)}</strong>
        </div>
      `
    )
    .join("");
}

function renderDeviceSummary(health = state.health || {}) {
  const device = health.orange_pi || {};
  const face = health.face || {};
  const detector = face.detector || {};
  const cameraStatus = face.camera_status || face.camera || face.status || "未知";
  const fps = face.camera_fps || face.target_fps || 5;
  const network = qs("#networkSummary");
  const camera = qs("#cameraSummary");
  if (network) {
    network.innerHTML = renderSummaryRows([
      ["状态", device.status || health.status || "未知"],
      ["IP", device.ip],
      ["运行时间", device.uptime],
    ]);
  }
  if (camera) {
    camera.innerHTML = renderSummaryRows([
      ["目标帧率", `${fps} FPS`],
      ["摄像头", cameraStatus],
      ["检测后端", detector.backend],
    ]);
  }
}

async function refreshDevice() {
  setServiceRestartStatus("正在刷新设备状态");
  try {
    const health = await apiJson("/api/console/health", {}, true);
    state.health = health;
    renderDeviceSummary(health);
    setServiceRestartStatus(`设备状态已刷新 ${formatRefreshTime()}`);
  } catch (error) {
    setServiceRestartStatus(`设备状态刷新失败：${error.message}`);
  }
}

async function restartService(serviceName) {
  const labels = {
    face: "人脸服务",
    "web-console": "Web 控制台",
  };
  const label = labels[serviceName] || serviceName;
  if (!confirm(`确认重启 ${label}？`)) {
    return;
  }
  setServiceRestartStatus(`正在请求重启 ${label}`);
  try {
    await apiJson("/api/console/service/restart", {
        method: "POST",
        headers: adminTokenHeaders(),
        body: JSON.stringify({ service: serviceName }),
      },
      true
    );
    setServiceRestartStatus(`${label} 重启请求已发送`);
    await refreshDevice();
  } catch (error) {
    setServiceRestartStatus(`${label} 重启失败：${error.message}`);
  }
}

function selectedEvent() {
  return state.events.find((event) => String(event.event_id) === String(state.selectedEventId)) || null;
}

function renderPeople() {
  const select = qs("#existingPerson");
  if (!select) {
    return;
  }
  const people = Array.isArray(state.people) ? state.people : [];
  select.innerHTML = [
    '<option value="">请选择人员</option>',
    ...people.map((person) => {
      const value = person.id ?? person.person_id ?? person.name ?? "";
      const label = person.name ?? person.display_name ?? value;
      return `<option value="${escapeHtml(value)}">${escapeHtml(label)}</option>`;
    }),
  ].join("");
}

function eventConfidence(event) {
  const confidence = event.confidence ?? event.score ?? event.similarity;
  if (confidence === undefined || confidence === null || confidence === "") {
    return "置信度未知";
  }
  const numberValue = Number(confidence);
  if (Number.isFinite(numberValue)) {
    return `置信度 ${(numberValue * 100).toFixed(1)}%`;
  }
  return `置信度 ${confidence}`;
}

function renderEvents() {
  const container = qs("#faceEvents");
  if (!container) {
    return;
  }
  const events = Array.isArray(state.events) ? state.events : [];
  if (!events.length) {
    container.className = "empty-state";
    container.textContent = "暂无事件数据";
    state.selectedEventId = null;
    selectFaceEvent(null);
    return;
  }

  container.className = "event-list";
  container.innerHTML = events
    .map((event) => {
      const eventId = String(event.event_id ?? "");
      const encodedEventId = encodeURIComponent(eventId);
      const person = event.person ?? event.person_name ?? event.subject ?? "未归档";
      const timestamp = event.timestamp ?? event.created_at ?? event.time ?? "时间未知";
      const isActive = String(state.selectedEventId) === eventId;
      const activeClass = isActive ? " active" : "";
      return `
        <button type="button" class="event-row${activeClass}" data-event-id="${escapeHtml(eventId)}" aria-pressed="${isActive}">
          <img class="event-thumb" src="/api/console/faces/events/${encodedEventId}/thumb" alt="" onerror="this.hidden=true">
          <span class="event-main">
            <span class="event-title">${escapeHtml(person)}</span>
            <span class="event-meta">${escapeHtml(timestamp)} · ${escapeHtml(eventConfidence(event))}</span>
          </span>
          ${faceStatusBadge(event.status)}
        </button>
      `;
    })
    .join("");

  qsa(".event-row", container).forEach((row) => {
    row.addEventListener("click", () => selectFaceEvent(row.dataset.eventId));
  });
}

function selectFaceEvent(eventId) {
  state.selectedEventId = eventId;
  const preview = qs("#facePreview");
  if (!preview) {
    return;
  }
  const event = selectedEvent();
  qsa(".event-row", qs("#faceEvents")).forEach((row) => {
    const isActive = String(row.dataset.eventId) === String(eventId);
    row.classList.toggle("active", isActive);
    row.setAttribute("aria-pressed", String(isActive));
  });

  if (!event) {
    preview.className = "face-preview empty-state";
    preview.textContent = "请选择事件";
    return;
  }

  const eventIdText = String(event.event_id ?? "");
  const encodedEventId = encodeURIComponent(eventIdText);
  const timestamp = event.timestamp ?? event.created_at ?? event.time ?? "时间未知";
  const person = event.person ?? event.person_name ?? event.subject ?? "未归档";
  preview.className = "face-preview";
  preview.innerHTML = `
    <img src="/api/console/faces/events/${encodedEventId}/image" alt="人脸事件预览" onerror="this.replaceWith('图片加载失败')">
    <div class="preview-meta">
      <div>事件：${escapeHtml(eventIdText)}</div>
      <div>状态：${escapeHtml(faceStatusText(event.status))}</div>
      <div>人员：${escapeHtml(person)}</div>
      <div>时间：${escapeHtml(timestamp)}</div>
      <div>${escapeHtml(eventConfidence(event))}</div>
    </div>
  `;
}

function isAssignedFaceEvent(event) {
  if (!event) {
    return false;
  }
  const status = String(event.status ?? "").toLowerCase();
  if (["known", "assigned", "recognized"].includes(status)) {
    return true;
  }
  return Boolean(
    event.person_id ||
      event.person ||
      event.person_name ||
      event.subject ||
      event.assigned_person ||
      event.assigned_person_id
  );
}

function queueAnnotation(action) {
  if (!WEB_ANNOTATION_ACTIONS.has(action)) {
    renderQueue(`Unsupported annotation action: ${action || "unknown"}`);
    return;
  }

  const event = selectedEvent();
  if (!event) {
    renderQueue("请先选择事件");
    return;
  }

  let person = "";
  if (action === "assign_existing" || action === "reassign") {
    person = qs("#existingPerson")?.value.trim() || "";
    if (!person) {
      renderQueue("请选择已有人员");
      return;
    }
    if (action === "assign_existing" && isAssignedFaceEvent(event)) {
      action = "reassign";
    }
  } else if (action === "create_person") {
    person = qs("#newPerson")?.value.trim() || "";
    if (!person) {
      renderQueue("请输入新人员名称");
      return;
    }
  }

  const item = {
    event_id: event.event_id,
    action,
  };
  if (person) {
    item.person = person;
  }
  state.queue.push(item);
  renderQueue();
}

function removeQueuedAnnotation(index) {
  const itemIndex = Number(index);
  if (!Number.isInteger(itemIndex) || itemIndex < 0 || itemIndex >= state.queue.length) {
    return;
  }
  state.queue.splice(itemIndex, 1);
  renderQueue();
}

function renderQueue(message = "") {
  const container = qs("#annotationQueue");
  if (!container) {
    return;
  }
  if (!state.queue.length) {
    container.className = "empty-state";
    container.textContent = message || "队列为空";
    return;
  }
  container.className = "queue-list";
  const messageHtml = message ? `<div class="queue-message">${escapeHtml(message)}</div>` : "";
  container.innerHTML = messageHtml + state.queue
    .map((item, index) => {
      const person = item.person ? ` · ${item.person}` : "";
      const label = `移除队列项 ${index + 1}: ${item.event_id}`;
      return `
        <div class="queue-item">
          <span>${index + 1}. ${escapeHtml(item.event_id)} · ${escapeHtml(item.action)}${escapeHtml(person)}</span>
          <button type="button" class="queue-remove" data-remove-queue-item="${index}" aria-label="${escapeHtml(label)}">移除</button>
        </div>
      `;
    })
    .join("");
}

function setApplyQueueBusy(isBusy) {
  state.applyingQueue = isBusy;
  const button = qs("#applyQueue");
  if (!button) {
    return;
  }
  button.disabled = isBusy;
  if (isBusy) {
    button.setAttribute("aria-busy", "true");
  } else if (button.removeAttribute) {
    button.removeAttribute("aria-busy");
  } else {
    button.setAttribute("aria-busy", "false");
  }
}

function activeFaceStatus() {
  const activeButton =
    qsa("#faceFilters [data-status]").find((button) => button.classList.contains("active")) ||
    qs("#faceFilters [data-status]");
  return activeButton?.dataset.status || "unknown";
}

function setActiveFaceFilter(button) {
  qsa("#faceFilters [data-status]").forEach((item) => {
    const isActive = item === button;
    item.classList.toggle("active", isActive);
    item.setAttribute("aria-pressed", String(isActive));
  });
}

async function refreshFaces() {
  const status = activeFaceStatus();
  const eventsPath = `/api/console/faces/events?status=${status}&limit=50`;
  try {
    const [eventsPayload, peoplePayload] = await Promise.all([
      apiJson(eventsPath, {}, true),
      apiJson("/api/console/faces/people", {}, true),
    ]);
    state.events = eventsPayload.events || eventsPayload.items || [];
    state.people = peoplePayload.people || peoplePayload.items || [];
    const selectedEventId = selectedEvent() ? state.selectedEventId : null;
    state.selectedEventId = selectedEventId;
    renderPeople();
    renderEvents();
    selectFaceEvent(selectedEventId);
    renderQueue();
  } catch (error) {
    state.events = [];
    renderEvents();
    renderQueue(`人脸事件加载失败：${error.message}`);
  }
}

function annotationSucceeded(result) {
  return result && (result.ok === true || ["applied", "success", "ok"].includes(result.status));
}

function annotationItemKey(item) {
  return [item.event_id, item.action, item.person || ""].map((part) => String(part ?? "")).join("\u001f");
}

function mergeWithLateQueuedItems(submittedItems, retainedItems = submittedItems) {
  const submittedKeys = new Set(submittedItems.map(annotationItemKey));
  const mergedItems = retainedItems.slice();
  const mergedKeys = new Set(mergedItems.map(annotationItemKey));
  state.queue.forEach((item) => {
    const key = annotationItemKey(item);
    if (!submittedKeys.has(key) && !mergedKeys.has(key)) {
      mergedItems.push(item);
      mergedKeys.add(key);
    }
  });
  return mergedItems;
}

async function applyQueue() {
  if (state.applyingQueue) {
    return;
  }
  if (!state.queue.length) {
    renderQueue("队列为空");
    return;
  }
  const items = state.queue.slice();
  let queueMessage = "";
  setApplyQueueBusy(true);
  try {
    const payload = await apiJson(
      "/api/console/faces/annotations/apply",
      {
        method: "POST",
        headers: adminTokenHeaders(),
        body: JSON.stringify({ items }),
      },
      true
    );
    const results = Array.isArray(payload.results) ? payload.results : [];
    let failedItems = [];
    if (payload.ok === true && !results.length) {
      failedItems = [];
    } else if (payload.ok === false && !results.length) {
      throw new Error(payload.error || "同步失败");
    } else if (results.length) {
      const failedMessages = [];
      failedItems = items.filter((item) => {
        const result = results.find(
          (candidate) =>
            String(candidate.event_id) === String(item.event_id) &&
            (!candidate.action || candidate.action === item.action)
        );
        const failed = !annotationSucceeded(result);
        if (failed) {
          const reason = result?.error || result?.status || "同步失败";
          failedMessages.push(`${item.event_id}: ${reason}`);
        }
        return failed;
      });
      if (failedMessages.length) {
        queueMessage = `同步失败：${failedMessages.join("；")}`;
      }
    }
    state.queue = mergeWithLateQueuedItems(items, failedItems);
    await refreshFaces();
    if (queueMessage) {
      renderQueue(queueMessage);
    }
  } catch (error) {
    state.queue = mergeWithLateQueuedItems(items);
    renderQueue(`同步失败：${error.message}`);
  } finally {
    setApplyQueueBusy(false);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  initTabs();
  setActiveTab(state.activeTab);
  qs("#refreshHealth")?.addEventListener("click", refreshHealth);
  qs("#refreshDiagnostics")?.addEventListener("click", refreshDiagnostics);
  qs("#refreshFaces")?.addEventListener("click", refreshFaces);
  qs("#loadAnnouncements")?.addEventListener("click", loadAnnouncements);
  qs("#saveAnnouncements")?.addEventListener("click", saveAnnouncements);
  qs("#previewAnnouncement")?.addEventListener("click", previewAnnouncement);
  qs("#refreshDevice")?.addEventListener("click", refreshDevice);
  qsa("[data-service]").forEach((button) => {
    button.addEventListener("click", () => restartService(button.dataset.service));
  });
  qs("#personAnnouncements")?.addEventListener("click", (event) => {
    const button = event.target.closest("[data-clear-person-announcement]");
    if (!button) {
      return;
    }
    const name = button.dataset.clearPersonAnnouncement;
    const input = qsa("[data-person-announcement]").find(
      (item) => item.dataset.personAnnouncement === name
    );
    const override = qsa("[data-person-override]").find(
      (item) => item.dataset.personOverride === name
    );
    if (input) {
      input.value = "";
    }
    if (override) {
      override.checked = false;
    }
  });
  qs("#faceFilters")?.addEventListener("click", (event) => {
    const button = event.target.closest("[data-status]");
    if (!button) {
      return;
    }
    setActiveFaceFilter(button);
    refreshFaces();
  });
  qsa("[data-action]").forEach((button) => {
    button.addEventListener("click", () => queueAnnotation(button.dataset.action));
  });
  qs("#applyQueue")?.addEventListener("click", applyQueue);
  qs("#clearQueue")?.addEventListener("click", () => {
    state.queue = [];
    renderQueue();
  });
  qs("#annotationQueue")?.addEventListener("click", (event) => {
    const button = event.target.closest("[data-remove-queue-item]");
    if (!button) {
      return;
    }
    removeQueuedAnnotation(button.dataset.removeQueueItem);
  });
  refreshHealth();
});
