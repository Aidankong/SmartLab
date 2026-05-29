const state = {
  activeTab: "overview",
  health: null,
  events: [],
  people: [],
  queue: [],
};

const qs = (selector, root = document) => root.querySelector(selector);
const qsa = (selector, root = document) => Array.from(root.querySelectorAll(selector));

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

document.addEventListener("DOMContentLoaded", () => {
  initTabs();
  setActiveTab(state.activeTab);
  qs("#refreshHealth")?.addEventListener("click", refreshHealth);
  qs("#refreshDiagnostics")?.addEventListener("click", refreshDiagnostics);
  refreshHealth();
});
