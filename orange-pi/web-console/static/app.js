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
  if (payload && payload.ok === false) {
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

function renderOverview(lastRefreshText) {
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
  if (lastRefreshText) {
    setText("#lastRefresh", lastRefreshText);
  }
}

async function initOverview() {
  updateConnectionStatus("muted", "连接中");
  try {
    state.health = await apiJson("/api/console/health");
    updateConnectionStatus(state.health.ok ? "success" : "warning", state.health.ok ? "运行正常" : "状态异常");
    renderOverview(`刷新于 ${formatRefreshTime()}`);
  } catch (error) {
    state.health = null;
    updateConnectionStatus("danger", "连接失败");
    renderOverview(error.message);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  initTabs();
  setActiveTab(state.activeTab);
  initOverview();
});
