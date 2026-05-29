const state = {
  activeTab: "overview",
  health: null,
  events: [],
  people: [],
  queue: [],
};

const qs = (selector, root = document) => root.querySelector(selector);
const qsa = (selector, root = document) => Array.from(root.querySelectorAll(selector));

async function apiJson(path, options = {}) {
  const headers = {
    Accept: "application/json",
    "Content-Type": "application/json",
    ...(options.headers || {}),
  };
  const response = await fetch(path, { ...options, headers });
  const payload = await response.json();

  if (!response.ok) {
    throw new Error(payload.error || `Request failed with status ${response.status}`);
  }
  if (payload && payload.ok === false) {
    throw new Error(payload.error || "Request failed");
  }
  return payload;
}

function setText(selector, value) {
  const element = qs(selector);
  if (element) {
    element.textContent = value;
  }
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

function setActiveTab(tab) {
  state.activeTab = tab;
  qsa(".nav-tabs [data-tab]").forEach((button) => {
    button.classList.toggle("active", button.dataset.tab === tab);
  });
  qsa(".page").forEach((page) => {
    page.classList.toggle("active", page.id === tab);
  });
}

function initTabs() {
  qsa(".nav-tabs [data-tab]").forEach((button) => {
    button.addEventListener("click", () => setActiveTab(button.dataset.tab));
  });
}

function renderOverview() {
  const health = state.health || {};
  const face = health.face || {};
  const ha = health.homeassistant || {};
  const device = health.orange_pi || {};

  setText("#faceStatus", face.status || "待检测");
  setText("#haStatus", ha.status || "待检测");
  setText("#knownPeople", String(face.known_people || 0));
  setText("#pendingEvents", String(state.queue.length || face.unknown_events || 0));
  setText("#deviceIp", device.ip || "未知");
  setText("#deviceUptime", device.uptime || "未知");
  setText("#lastRefresh", `刷新于 ${formatRefreshTime()}`);
}

async function initOverview() {
  updateConnectionStatus("muted", "连接中");
  try {
    state.health = await apiJson("/api/console/health");
    updateConnectionStatus(state.health.ok ? "success" : "warning", state.health.ok ? "运行正常" : "状态异常");
  } catch (error) {
    state.health = null;
    updateConnectionStatus("danger", "连接失败");
    setText("#lastRefresh", error.message);
  }
  renderOverview();
}

document.addEventListener("DOMContentLoaded", () => {
  initTabs();
  setActiveTab(state.activeTab);
  initOverview();
});
