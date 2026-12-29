"use strict";

let backend = null;
let stations = [];
let catalog = [];
let selected = null;
let primaryStationKey = "";
let currentModel = "";
let currentColor = "Серый";
let currentState = null;
let lastCoverPlaying = null;
let actualVolume = null;
let volumeTimer = null;
let volumePending = false;
let volumeDragging = false;
let seekTimer = null;
let seekDragging = false;
let seekPending = false;
let seekOptimisticPosition = null;
let seekOptimisticAt = 0;
let seekOptimisticTrackKey = "";
let playbackPending = false;
let optimisticPlaybackUntil = 0;
let optimisticPlaybackTrackKey = "";
let optimisticPlaybackValue = null;
let pendingPlaybackAction = "";
let stateReceivedAt = 0;
let progressPaintAt = 0;
let statePosition = null;
let stateDuration = null;
let coverSequence = 0;
let coverRenderSequence = 0;
let activeCoverId = "";
let pendingCoverUrl = "";
let displayedCoverUrl = "";
let coverTrackKey = "";
let coverByUrl = new Map();
let coverFallbackAttempted = new Map();
let libraryCoverRequests = new Map();
let libraryCoverSequence = 0;
const libraryCoverItems = new WeakMap();
const libraryCoverObserver = typeof IntersectionObserver !== "undefined" ? new IntersectionObserver((entries, observer) => {
  entries.forEach((entry) => {
    if (!entry.isIntersecting) return;
    observer.unobserve(entry.target);
    const item = libraryCoverItems.get(entry.target);
    libraryCoverItems.delete(entry.target);
    if (item && backend) requestLibraryCover(entry.target, item);
  });
}, { rootMargin: "180px 0px" }) : null;
let pendingCoverKind = "";
let pendingCoverTrackKey = "";
let pendingCoverSourceUrl = "";
let displayedCoverTrackKey = "";
let failedCoverUrl = "";
let authConnected = false;
let toastTimer = 0;
let toastExitTimer = 0;
let toastQueue = [];
let toastActiveMessage = "";
let refreshTimer = 0;
let refreshAnimationTimer = 0;
let discoveryTimer = 0;
let scanTimer = 0;
let recognition = null;
let renderer = null;
let ambientRendererTarget = null;
let ambientRendererReadAt = 0;

let renderLoopActive = false;
let modelLoadSequence = 0;
let timerQuestionPending = false;
let timerQuestionTimer = 0;
let availableUpdate = null;
let downloadedInstaller = "";
let appPreferences = { animations: true, graphics: "balanced", notifications: true, show3DStage: true, theme: "main", winterMode: false, winterTheme: "frost", winterSnowIntensity: "medium", winterLights: true };
let musicLibrary = null;
let activeArtistProfile = null;
let artistPickerReturnFocus = null;
let artistProfileReturnFocus = null;
const artistProfileRequests = new Map();
const artistProfileCache = new Map();
let activeLibraryTab = "likedTracks";
let likedViewMode = "tracks";
let likedSortMode = "recent";
let feedbackBusy = false;
let feedbackQueue = [];
let feedbackInFlight = false;
let feedbackHadError = false;
let expandedPlayerOpen = false;
let hasDeviceSnapshot = false;
let previousOnlineState = new Map();
let pcPlaybackMode = false;
let pcPlaying = false;
let outputSwitchPending = false;
let lyricsData = null;
let lyricsUnavailableTrackKey = "";
let lyricsTrackKey = "";
let lyricsRequestedTrackKey = "";
let lyricsRequestId = "";
let lyricsRequestSequence = 0;
let lyricsOverlayOpen = false;
let lyricsPreviousFocus = null;
let lyricsActiveLine = -1;
let lyricsLineNodes = [];
let lyricsInlineLineNodes = { stage: [], music: [] };
let lyricsFontScale = 1;
let lyricsAutoScroll = true;

const pageNames = {
  overview: ["Твоя экосистема", "ОБЗОР"],
  stations: ["Мои станции", "МОИ СТАНЦИИ"],
  "smart-home": ["Умный дом", "УМНЫЙ ДОМ"],
  music: ["Музыка", "МУЗЫКА"],
  liked: ["Моё", "МОЯ МУЗЫКА"],
  alice: ["Алиса", "АЛИСА"],
  settings: ["Настройки", "НАСТРОЙКИ"],
  history: ["История прослушиваний", "МОЯ МУЗЫКА"],
};

const palette = {
  "Чёрный": "#30303b", "Серый": "#90909b", "Лиловый": "#9b789f",
  "Бирюзовый": "#408d84", "Синий": "#173f9b", "Красный": "#b20f1b",
  "Фиолетовый": "#5b197f", "Белый": "#e9e7e2", "Жёлтый": "#c2a756",
  "Мятный": "#7eb4a3", "Розовый": "#bf7b98", "Зелёный": "#57846c",
  "Изумрудный": "#236f5b", "Изумруд": "#236f5b", "Оранжевый": "#bd6a3e", "Малиновый": "#9e4869",
};

function el(id) { return document.getElementById(id); }
function stationKey(device) { return device.device_id || device.ip; }
function selectedDevice() { return stations.find((device) => stationKey(device) === selected) || null; }
function stateHasTrack(state) {
  return !!(state && (String(state.title || "").trim() || String(state.artist || "").trim() || String(state.album || "").trim() || String(state.track_id || "").trim()));
}
function trackSignature(state) {
  if (!stateHasTrack(state)) return "";
  const metadata = [state.title, state.artist, state.album, state.version, state.duration]
    .map((part) => String(part || "").trim().toLowerCase().replace(/\s+/g, " "));
  // Glagol may expose a request/session ID that changes between state polls.
  // Artwork requests must remain attached to the playing track, not that transient ID.
  if (metadata.some(Boolean)) return metadata.join("\u001f");
  return String(state.track_id || "").trim();
}

function showNextToast() {
  const node = el("toast");
  if (!node || toastActiveMessage || !toastQueue.length) return;
  if (node.parentElement !== document.body) document.body.append(node);
  const message = toastQueue.shift();
  toastActiveMessage = message;
  node.textContent = message;
  node.classList.remove("is-leaving");
  node.classList.add("show");
  node.setAttribute("aria-hidden", "false");
  toastTimer = window.setTimeout(() => {
    node.classList.add("is-leaving");
    toastExitTimer = window.setTimeout(() => {
      node.classList.remove("show", "is-leaving");
      node.setAttribute("aria-hidden", "true");
      toastActiveMessage = "";
      toastTimer = 0;
      toastExitTimer = 0;
      showNextToast();
    }, 320);
  }, 3000);
}
function toast(message) {
  const text = String(message || "").trim();
  if (!text) return;
  if (text !== toastActiveMessage && toastQueue[toastQueue.length - 1] !== text) toastQueue.push(text);
  showNextToast();
}

function applyTheme() {
  const allowedThemes = new Set(["main", "dark", "light"]);
  const theme = allowedThemes.has(appPreferences.theme) ? appPreferences.theme : "main";
  appPreferences.theme = theme;
  document.documentElement.dataset.theme = theme;
  document.querySelectorAll("[data-theme-choice]").forEach((button) => {
    const active = button.dataset.themeChoice === theme;
    button.classList.toggle("selected", active);
    button.setAttribute("aria-pressed", String(active));
  });
}

function renderPreferences() {
  applyTheme();
  for (const [id, key] of [["notificationsToggle", "notifications"], ["animationsToggle", "animations"]]) {
    const button = el(id);
    const enabled = appPreferences[key] === true;
    button.classList.toggle("enabled", enabled);
    button.setAttribute("aria-checked", String(enabled));
  }
  document.documentElement.classList.toggle("animations-off", appPreferences.animations !== true);
  const winterEnabled = appPreferences.winterMode === true;
  const winterThemes = new Set(["frost", "cozy", "aurora", "silver"]);
  const winterIntensities = new Set(["light", "medium", "heavy"]);
  if (!winterThemes.has(appPreferences.winterTheme)) appPreferences.winterTheme = "frost";
  if (!winterIntensities.has(appPreferences.winterSnowIntensity)) appPreferences.winterSnowIntensity = "medium";
  appPreferences.winterLights = appPreferences.winterLights !== false;
  const root = document.documentElement;
  root.classList.toggle("winter-mode", winterEnabled);
  root.classList.toggle("winter-lights-on", winterEnabled && appPreferences.winterLights);
  root.dataset.winterTheme = appPreferences.winterTheme;
  root.dataset.winterSnow = appPreferences.winterSnowIntensity;
  const winterPanel = el("winterSettingsPanel");
  if (winterPanel) {
    winterPanel.classList.toggle("is-enabled", winterEnabled);
    winterPanel.setAttribute("aria-expanded", String(winterEnabled));
  }
  const winterToggle = el("winterModeToggle");
  if (winterToggle) {
    winterToggle.classList.toggle("enabled", winterEnabled);
    winterToggle.setAttribute("aria-checked", String(winterEnabled));
  }
  const lightsToggle = el("winterLightsToggle");
  if (lightsToggle) {
    lightsToggle.classList.toggle("enabled", appPreferences.winterLights);
    lightsToggle.setAttribute("aria-checked", String(appPreferences.winterLights));
  }
  document.querySelectorAll("[data-winter-theme]").forEach((button) => {
    const active = button.dataset.winterTheme === appPreferences.winterTheme;
    button.classList.toggle("selected", active);
    button.setAttribute("aria-pressed", String(active));
  });
  document.querySelectorAll("[data-winter-snow]").forEach((button) => {
    const active = button.dataset.winterSnow === appPreferences.winterSnowIntensity;
    button.classList.toggle("selected", active);
    button.setAttribute("aria-pressed", String(active));
  });
  let snowLayer = document.getElementById("winterSnow");
  if (winterEnabled && !snowLayer) {
    snowLayer = document.createElement("div");
    snowLayer.id = "winterSnow";
    snowLayer.setAttribute("aria-hidden", "true");
    const flakes = Array.from({ length: appPreferences.winterSnowIntensity === "heavy" ? 92 : appPreferences.winterSnowIntensity === "light" ? 34 : 62 }, (_, index) => {
      const flake = document.createElement("i");
      flake.className = "winter-flake";
      flake.setAttribute("aria-hidden", "true");
      flake.style.setProperty("--flake-x", `${Math.random() * 100}%`);
      flake.style.setProperty("--flake-size", `${1.5 + Math.random() * (index % 7 === 0 ? 4 : 2.2)}px`);
      flake.style.setProperty("--flake-duration", `${11 + Math.random() * 17}s`);
      flake.style.setProperty("--flake-delay", `${-Math.random() * 26}s`);
      flake.style.setProperty("--flake-drift", `${-70 + Math.random() * 140}px`);
      flake.style.setProperty("--flake-sway", `${18 + Math.random() * 54}px`);
      flake.style.setProperty("--flake-opacity", `${.25 + Math.random() * .7}`);
      snowLayer.appendChild(flake);
      return flake;
    });
    snowLayer.dataset.flakeCount = String(flakes.length);
    document.body.appendChild(snowLayer);
  } else if (!winterEnabled && snowLayer) {
    snowLayer.remove();
  }
  if (snowLayer) {
    const expectedCount = appPreferences.winterSnowIntensity === "heavy" ? 92 : appPreferences.winterSnowIntensity === "light" ? 34 : 62;
    if (Number(snowLayer.dataset.flakeCount) !== expectedCount) {
      snowLayer.querySelectorAll(".winter-flake").forEach((flake) => flake.remove());
      for (let index = 0; index < expectedCount; index += 1) {
        const flake = document.createElement("i");
        flake.className = "winter-flake";
        flake.setAttribute("aria-hidden", "true");
        flake.style.setProperty("--flake-x", `${Math.random() * 100}%`);
        flake.style.setProperty("--flake-size", `${1.5 + Math.random() * (index % 7 === 0 ? 4 : 2.2)}px`);
        flake.style.setProperty("--flake-duration", `${11 + Math.random() * 17}s`);
        flake.style.setProperty("--flake-delay", `${-Math.random() * 26}s`);
        flake.style.setProperty("--flake-drift", `${-70 + Math.random() * 140}px`);
        flake.style.setProperty("--flake-sway", `${18 + Math.random() * 54}px`);
        flake.style.setProperty("--flake-opacity", `${.25 + Math.random() * .7}`);
        snowLayer.appendChild(flake);
      }
      snowLayer.dataset.flakeCount = String(expectedCount);
    }
    let garland = snowLayer.querySelector(".winter-garland");
    let tree = snowLayer.querySelector(".winter-tree");
    if (appPreferences.winterLights) {
      if (!garland) {
        garland = document.createElement("div");
        garland.className = "winter-garland";
        garland.setAttribute("aria-hidden", "true");
        snowLayer.appendChild(garland);
      }
      if (!tree) {
        tree = document.createElement("div");
        tree.className = "winter-tree";
        tree.setAttribute("aria-hidden", "true");
        tree.innerHTML = '<svg viewBox="0 0 80 110" focusable="false"><path d="M40 5 27 27h8L20 48h11L13 72h54L49 48h11L45 27h8Z" fill="currentColor"/><path d="M35 72h10v15H35z" fill="#9a7658"/><path d="M25 47c8 6 22 6 30 0M17 70c12 7 34 7 46 0" fill="none" stroke="#d7eaff" stroke-width="1.5" opacity=".8"/><g fill="#f7d98a"><circle cx="31" cy="32" r="2"/><circle cx="49" cy="43" r="2"/><circle cx="26" cy="62" r="2"/><circle cx="53" cy="65" r="2"/><circle cx="40" cy="19" r="2"/></g><path d="m40 0 2 4 5 1-4 4 1 5-4-2-4 2 1-5-4-4 5-1z" fill="#f8df9b"/></svg>';
        snowLayer.appendChild(tree);
      }
    } else {
      garland?.remove();
      tree?.remove();
    }
  }
  document.documentElement.dataset.graphicsQuality = appPreferences.graphics || "balanced";
  const showStage = appPreferences.show3DStage !== false;
  const overviewGrid = document.querySelector("#page-overview .overview-grid");
  overviewGrid?.classList.toggle("stage-hidden", !showStage);
  const stageToggle = el("stageVisibilityToggle");
  if (stageToggle) {
    stageToggle.setAttribute("aria-pressed", String(showStage));
    stageToggle.setAttribute("aria-label", showStage ? "Скрыть аудиосферу" : "Показать аудиосферу");
    stageToggle.innerHTML = showStage
      ? '<svg><use href="#i-eye-off"/></svg><span>Скрыть визуализацию</span>'
      : '<svg><use href="#i-speaker"/></svg><span>Показать визуализацию</span>';
  }
  document.querySelectorAll("[data-graphics-quality]").forEach((button) => {
    const selectedQuality = button.dataset.graphicsQuality === appPreferences.graphics;
    button.classList.toggle("selected", selectedQuality);
    button.setAttribute("aria-pressed", String(selectedQuality));
  });
}

function persistPreferences() {
  if (!backend) return;
  el("preferencesStatus").textContent = "Сохраняем настройки…";
  window.clearTimeout(preferenceSaveTimer);
  preferenceSaveTimer = window.setTimeout(() => {
    backend.savePreferences(JSON.stringify(appPreferences), (raw) => {
      let result;
      try { result = JSON.parse(raw); } catch { result = { ok: false }; }
      el("preferencesStatus").textContent = result.ok ? "Настройки сохранены на этом компьютере." : "Не удалось сохранить настройки. Попробуй ещё раз.";
    });
  }, 180);
}

function loadPreferences() {
  backend.getPreferences((raw) => {
    try { appPreferences = { ...appPreferences, ...JSON.parse(raw) }; } catch { /* Оставляем безопасные значения по умолчанию. */ }
    renderPreferences();
  });
  backend.getAutoStart((raw) => {
    let result;
    try { result = JSON.parse(raw); } catch { result = { enabled: false, error: "Не удалось прочитать состояние автозапуска." }; }
    const button = el("autoStartToggle");
    button.disabled = false;
    button.classList.toggle("enabled", result.enabled === true);
    button.setAttribute("aria-checked", String(result.enabled === true));
    el("autoStartHint").textContent = result.error || (result.enabled ? "Alice Control запускается при входе в Windows." : "Приложение запускается только по твоему выбору.");
  });
}

let preferenceSaveTimer = 0;

document.querySelectorAll("[data-theme-choice]").forEach((button) => button.addEventListener("click", () => {
  appPreferences.theme = button.dataset.themeChoice;
  renderPreferences();
  persistPreferences();
}));

el("notificationsToggle").addEventListener("click", () => {
  appPreferences.notifications = !appPreferences.notifications;
  renderPreferences();
  persistPreferences();
});
el("animationsToggle").addEventListener("click", () => {
  appPreferences.animations = !appPreferences.animations;
  renderPreferences();
  persistPreferences();
});
el("winterModeToggle").addEventListener("click", () => {
  appPreferences.winterMode = appPreferences.winterMode !== true;
  renderPreferences();
  persistPreferences();
  toast(appPreferences.winterMode ? "Зимняя сказка включена ❄" : "Зимнее оформление выключено.");
});
el("winterLightsToggle")?.addEventListener("click", () => {
  appPreferences.winterLights = appPreferences.winterLights === false;
  renderPreferences();
  persistPreferences();
});
document.querySelectorAll("[data-winter-theme]").forEach((button) => button.addEventListener("click", () => {
  appPreferences.winterTheme = button.dataset.winterTheme;
  renderPreferences();
  persistPreferences();
}));
document.querySelectorAll("[data-winter-snow]").forEach((button) => button.addEventListener("click", () => {
  appPreferences.winterSnowIntensity = button.dataset.winterSnow;
  renderPreferences();
  persistPreferences();
}));
el("stageVisibilityToggle")?.addEventListener("click", () => {
  appPreferences.show3DStage = appPreferences.show3DStage === false;
  renderPreferences();
  persistPreferences();
});
document.querySelectorAll("[data-graphics-quality]").forEach((button) => button.addEventListener("click", () => {
  appPreferences.graphics = button.dataset.graphicsQuality;
  renderPreferences();
  persistPreferences();
}));
el("autoStartToggle").addEventListener("click", () => {
  const button = el("autoStartToggle");
  const enabled = button.getAttribute("aria-checked") !== "true";
  button.disabled = true;
  backend.setAutoStart(enabled, (raw) => {
    let result;
    try { result = JSON.parse(raw); } catch { result = { enabled: !enabled, error: "Не удалось изменить автозапуск Windows." }; }
    button.disabled = false;
    button.classList.toggle("enabled", result.enabled === true);
    button.setAttribute("aria-checked", String(result.enabled === true));
    el("autoStartHint").textContent = result.error || (result.enabled ? "Alice Control запускается при входе в Windows." : "Приложение запускается только по твоему выбору.");
    el("preferencesStatus").textContent = result.error || "Настройка автозапуска сохранена.";
  });
});

function updateMiniPlayerVisibility(page) {
  const player = el("globalMiniPlayer");
  if (!player) return;
  const hasTrack = stateHasTrack(currentState);
  const shouldShow = page !== "overview" && page !== "music" && (hasTrack || currentState?.playing === true);
  player.hidden = !shouldShow;
  player.classList.toggle("is-visible", shouldShow);
  document.body.classList.toggle("mini-player-open", shouldShow);
}
el("miniPlayPause")?.addEventListener("click", () => performPlayback("toggle"));
el("miniPlayerDislike")?.addEventListener("click",event=>sendTrackFeedback("dislike",event.currentTarget));
el("miniPlayerLike")?.addEventListener("click",event=>sendTrackFeedback("like",event.currentTarget));
["expandedAddPlaylist","musicAddPlaylistButton","overviewAddPlaylistButton"].forEach(id => el(id)?.addEventListener("click", openCurrentTrackPlaylistPicker));
function toggleInlineLyrics(context) {
  if (!stateHasTrack(currentState)) { toast("Сначала включи музыку."); return; }
  if (lyricsUnavailableTrackKey === trackSignature(currentState)) { toast("Для этого трека текст песни не найден."); return; }
  const isStage = context.startsWith("stage");
  const host = isStage ? el("speakerStage") : el("musicKaraokeLayout");
  const panel = isStage ? el("stageLyricsPanel") : el("musicLyricsInline");
  const button = isStage ? (context === "stage-compact" ? el("overviewLyricsCompactButton") : el("stageLyricsButton")) : el("musicLyricsButton");
  if (!host || !panel) return;
  const opening = !host.classList.contains("is-lyrics-open");
  if (opening) panel.hidden = false;
  host.classList.toggle("is-lyrics-open", opening);
  panel.setAttribute("aria-hidden", opening ? "false" : "true");
  button?.setAttribute("aria-pressed", opening ? "true" : "false");
  const buttonLabel = button?.querySelector("span");
  if (buttonLabel) buttonLabel.textContent = context === "stage-compact"
    ? (opening ? "Скрыть текст" : "Текст песни")
    : (opening ? (isStage ? "Вернуть 3D" : "Скрыть текст") : (isStage ? "Текст" : "Текст песни"));
  if (context === "stage-compact") {
    el("stageLyricsButton")?.setAttribute("aria-pressed", opening ? "true" : "false");
  } else if (context === "stage") {
    el("overviewLyricsCompactButton")?.setAttribute("aria-pressed", opening ? "true" : "false");
  }
  if (!opening) {
    window.setTimeout(() => {
      if (!host.classList.contains("is-lyrics-open")) panel.hidden = true;
    }, appPreferences.animations === false ? 0 : 480);
  }
  if (opening) {
    updateLyricsTrack(currentState, trackSignature(currentState));
    ensureLyrics();
    renderLyricsAtPosition(estimatedPlaybackPosition(), true);
  }
}
function openLyricsOverlay() {
  if (!stateHasTrack(currentState)) { toast("Сначала включи музыку."); return; }
  const overlay = el("lyricsOverlay");
  lyricsPreviousFocus = document.activeElement;
  lyricsOverlayOpen = true;
  overlay.hidden = false;
  overlay.setAttribute("aria-hidden", "false");
  document.body.classList.add("lyrics-open");
  updateLyricsTrack(currentState, trackSignature(currentState));
  updateLyricsAvailability();
  ensureLyrics();
  renderLyricsAtPosition(estimatedPlaybackPosition());
  el("lyricsClose").focus();
}
function closeLyricsOverlay() {
  const overlay = el("lyricsOverlay");
  if (!overlay || overlay.hidden) return;
  lyricsOverlayOpen = false;
  overlay.hidden = true;
  overlay.setAttribute("aria-hidden", "true");
  document.body.classList.remove("lyrics-open");
  const focusTarget = lyricsPreviousFocus && lyricsPreviousFocus.isConnected ? lyricsPreviousFocus : el("musicLyricsButton");
  lyricsPreviousFocus = null;
  focusTarget?.focus();
}
el("musicLyricsButton")?.addEventListener("click", () => toggleInlineLyrics("music"));
el("stageLyricsButton")?.addEventListener("click", () => toggleInlineLyrics("stage"));
el("musicLyricsExpand")?.addEventListener("click", openLyricsOverlay);
el("stageLyricsExpand")?.addEventListener("click", openLyricsOverlay);
el("overviewLyricsCompactButton")?.addEventListener("click", () => toggleInlineLyrics("stage-compact"));
el("expandedLyricsButton")?.addEventListener("click", openLyricsOverlay);
el("lyricsClose")?.addEventListener("click", closeLyricsOverlay);
el("lyricsOverlay")?.addEventListener("click", event => {
  if (event.target === el("lyricsOverlay") || event.target.matches("[data-lyrics-close]")) closeLyricsOverlay();
});
el("lyricsToggle")?.addEventListener("click", () => performPlayback("toggle"));
el("lyricsRetry")?.addEventListener("click", () => ensureLyrics(true));
document.addEventListener("keydown", event => { if (event.key === "Escape" && lyricsOverlayOpen) closeLyricsOverlay(); });

function openExpandedPlayer() {
  const overlay = el("expandedPlayer");
  if (!overlay || !stateHasTrack(currentState)) return;
  expandedPlayerOpen = true;
  overlay.hidden = false;
  overlay.setAttribute("aria-hidden", "false");
  document.body.classList.add("player-expanded");
  el("expandedClose").focus();
}
function closeExpandedPlayer() {
  const overlay = el("expandedPlayer");
  if (!overlay || overlay.hidden) return;
  expandedPlayerOpen = false;
  overlay.hidden = true;
  overlay.setAttribute("aria-hidden", "true");
  document.body.classList.remove("player-expanded");
  el("miniPlayerCoverButton")?.focus();
}
el("miniPlayerCoverButton")?.addEventListener("click", openExpandedPlayer);
el("expandedClose")?.addEventListener("click", closeExpandedPlayer);
el("expandedPlayer")?.addEventListener("click", event => { if (event.target === el("expandedPlayer") || event.target.matches("[data-expanded-close]")) closeExpandedPlayer(); });
document.addEventListener("keydown", event => { if (event.key === "Escape" && expandedPlayerOpen) closeExpandedPlayer(); });


function go(page) {
  if (!pageNames[page]) return;
  const target = el(`page-${page}`);
  if (!target || target.classList.contains("active")) return;
  document.querySelectorAll(".page").forEach((section) => section.classList.remove("active"));
  target.classList.remove("page-arriving");
  void target.offsetWidth;
  target.classList.add("active", "page-arriving");
  window.setTimeout(() => target.classList.remove("page-arriving"), 420);
  document.querySelectorAll(".nav-item[data-page]").forEach((button) => {
    const active = button.dataset.page === page;
    button.classList.toggle("active", active);
    if (active) { button.classList.remove("nav-arrive"); void button.offsetWidth; button.classList.add("nav-arrive"); }
  });
  el("pageTitle").textContent = pageNames[page][0];
  el("crumb").textContent = pageNames[page][1];
  updateMiniPlayerVisibility(page);
  if (page === "history") loadListeningHistory();
  if (page === "smart-home" && backend && smartHomeConnected) backend.refreshSmartHome();
  if (page === "liked" && backend && authConnected && !musicLibrary) {
    el("likedSyncStatus").textContent = "Загружаем любимые треки…";
    backend.loadMusicLibrary(false);
  }
}

document.querySelectorAll(".nav-item[data-page]").forEach((button) => button.addEventListener("click", () => go(button.dataset.page)));

document.querySelectorAll("[data-open-liked]").forEach((button) => button.addEventListener("click", () => go("liked")));

function setNetworkStatus(message, online = null) {
  // Network discovery runs quietly; status is intentionally not shown in the UI.
  const dot = el("networkDot");
  const side = document.querySelector(".status-pulse");
  dot.classList.toggle("playing", online === true);
  dot.classList.toggle("offline", online === false);
  side?.classList.toggle("online", online === true);
}

function scan() {
  if (!backend) return;
  const controls = [el("scanButton"), el("scanAgain")].filter(Boolean);
  controls.forEach((button) => {
    button.classList.add("scan-button", "is-loading");
    window.clearTimeout(button._scanAnimationTimer);
    button._scanAnimationTimer = window.setTimeout(() => button.classList.remove("is-loading"), 560);
  });
  window.clearTimeout(scanTimer);
  scanTimer = 0;
  backend.scan();
}

el("scanButton").addEventListener("click", scan);
el("scanAgain").addEventListener("click", scan);
el("refreshButton").addEventListener("click", refresh);
el("musicRefresh").addEventListener("click", refresh);
el("loginButton").addEventListener("click", () => backend && backend.startQrLogin());
el("logoutButton").addEventListener("click", () => backend && backend.logout());
el("updateCheckButton").addEventListener("click", () => {
  if (!backend) { toast("Сервис обновлений ещё не готов."); return; }
  animateRefresh(el("updateCheckButton"));
  el("updateCheckStatus").textContent = "Запрашиваем список релизов GitHub…";
  backend.checkForUpdates(true);
});

// A refresh animation is a short click acknowledgement, never a request spinner.
const refreshButtons = ["refreshButton", "musicRefresh", "updateCheckButton"].map(el).filter(Boolean);
function animateRefresh(button) {
  if (!button) return;
  button.classList.add("refresh-animated");
  button.classList.remove("is-refreshing");
  void button.offsetWidth;
  button.classList.add("is-refreshing");
  window.clearTimeout(button._refreshAnimationTimer);
  button._refreshAnimationTimer = window.setTimeout(() => button.classList.remove("is-refreshing"), 620);
}
refreshButtons.forEach((button) => {
  button.addEventListener("click", () => animateRefresh(button));
});


el("updateAction").addEventListener("click", () => {
  if (!backend) return;
  if (downloadedInstaller) {
    el("updateAction").disabled = true;
    el("updateSummary").textContent = "Открываем мастер установки…";
    backend.installUpdate(downloadedInstaller);
    return;
  }
  if (!availableUpdate) return;
  el("updateAction").disabled = true;
  el("updateAction").querySelector("span").textContent = "Подготовка…";
  el("updateBanner").classList.add("is-updating");
  el("updateProgress").hidden = false;
  el("updateProgressFill").style.width = "0%";
  el("updateSummary").textContent = `Загружаем версию ${availableUpdate.version} и проверяем файл.`;
  el("updateCheckStatus").textContent = `Загрузка ${availableUpdate.version}…`;
  backend.downloadUpdate(availableUpdate.downloadUrl, availableUpdate.digest, availableUpdate.assetName);
});

function renderUpdateCheckStarted(manual) {
  el("updateCheckButton").disabled = true;
  el("updateCheckButton").querySelector("span").textContent = "Проверяем…";
  el("updateStatus").textContent = "Проверяем версию приложения…";
  el("updateCheckStatus").textContent = manual ? "Подключаемся к GitHub…" : "Тихо проверяем релизы GitHub…";
}

function renderUpdateCheck(raw) {
  let result;
  try { result = JSON.parse(raw); } catch { result = { available: false, error: "Не удалось прочитать ответ GitHub." }; }
  el("updateCheckButton").disabled = false;
  el("updateCheckButton").querySelector("span").textContent = "Проверить обновления";
  const currentVersion = result.currentVersion || "3.0.0";
  if (!result.available) {
    availableUpdate = null;
    downloadedInstaller = "";
    el("updateBanner").hidden = true;
    el("updateStatus").textContent = `Установлена версия ${currentVersion}`;
    el("updateCheckStatus").textContent = result.error || "Установлена последняя версия.";
    if (result.manual) toast(result.error || "У тебя установлена последняя версия.");
    return;
  }
  availableUpdate = result;
  downloadedInstaller = "";
  el("updateTitle").textContent = `Доступно обновление ${result.version}`;
  const notes = String(result.notes || "").replace(/[`*_>#]/g, " ").replace(/\s+/g, " ").trim();
  el("updateSummary").textContent = notes ? notes.slice(0, 210) : "Новая версия Alice Control уже вышла. Её можно скачать прямо здесь.";
  el("updateAction").disabled = false;
  el("updateAction").querySelector("span").textContent = "Обновить сейчас";
  el("updateBanner").classList.remove("is-updating");
  el("updateProgress").hidden = true;
  el("updateBanner").hidden = false;
  el("updateStatus").textContent = `Найдена версия ${result.version} · установлена ${currentVersion}`;
  el("updateCheckStatus").textContent = "Доступна новая версия.";
  const notifiedVersionKey = "aliceControl.notifiedUpdateVersion";
  let notifiedVersion = "";
  try { notifiedVersion = localStorage.getItem(notifiedVersionKey) || ""; } catch { /* Локальная плашка обновления всё равно работает. */ }
  if (notifiedVersion !== result.version) {
    backend.notifyUser("Доступно обновление Alice Control", `Вышла версия ${result.version}. Открой приложение, чтобы установить её.`);
    try { localStorage.setItem(notifiedVersionKey, result.version); } catch { /* Повторное уведомление при новой проверке допустимо. */ }
  }
}

function renderUpdateProgress(percent) {
  const safePercent = Math.max(0, Math.min(100, Number(percent) || 0));
  const message = safePercent >= 100 ? "Проверяем безопасность файла…" : `Загружаем обновление… ${safePercent}%`;
  el("updateProgress").hidden = false;
  el("updateProgressFill").style.width = `${safePercent}%`;
  el("updateSummary").textContent = message;
  el("updateCheckStatus").textContent = message;
}

function renderUpdateDownload(raw) {
  let result;
  try { result = JSON.parse(raw); } catch { result = { error: "Не удалось подготовить установщик." }; }
  if (result.error) {
    el("updateAction").disabled = false;
    el("updateAction").querySelector("span").textContent = "Повторить";
    el("updateBanner").classList.remove("is-updating");
    el("updateProgress").hidden = true;
    el("updateSummary").textContent = result.error;
    el("updateCheckStatus").textContent = result.error;
    toast(result.error);
    return;
  }
  downloadedInstaller = result.path;
  el("updateTitle").textContent = `Устанавливаем Alice Control ${result.version}`;
  el("updateSummary").textContent = "Файл проверен. Закрываем приложение и устанавливаем обновление…";
  el("updateProgressFill").style.width = "100%";
  el("updateAction").disabled = true;
  el("updateAction").querySelector("span").textContent = "Перезапуск…";
  el("updateCheckStatus").textContent = "Проверка пройдена. Alice Control перезапустится автоматически.";
  toast(`Устанавливаем Alice Control ${result.version}.`);
  backend.installUpdate(downloadedInstaller);
}

function renderDevices(raw) {
  try { stations = JSON.parse(raw) || []; } catch { stations = []; }
  const onlineState = new Map(stations.map((device) => [stationKey(device), device.online === true]));
  if (hasDeviceSnapshot) {
    for (const device of stations) {
      const key = stationKey(device);
      if (!previousOnlineState.has(key) || previousOnlineState.get(key) === device.online) continue;
      const stateText = device.online ? "снова в сети" : "потеряла связь";
      backend?.notifyUser("Состояние Яндекс Станции изменилось", `${device.model || "Станция"} ${stateText}.`);
    }
  }
  previousOnlineState = onlineState;
  hasDeviceSnapshot = true;
  const activeCount = stations.filter((device) => device.online).length;
  setNetworkStatus(`В сети: ${activeCount}`, activeCount > 0);
  renderStationLists();
  window.clearTimeout(scanTimer);
  document.querySelectorAll(".scan-button").forEach((button) => button.classList.remove("is-loading"));
  if (!primaryStationKey && backend) primaryStationKey = String(backend.getPrimaryStation() || "");
  if (!selected || !stations.some((device) => stationKey(device) === selected)) {
    const primary = stations.find(device => stationKey(device) === primaryStationKey);
    const first = primary || stations.find((device) => device.online) || stations[0];
    if (first) selectDevice(stationKey(first), false);
  } else {
    updateStationSelection();
  }
}

function renderStationLists() {
  const strip = el("stationStrip");
  strip.replaceChildren();
  if (!stations.length) {
    const empty = document.createElement("span");
    empty.className = "subtle";
    empty.textContent = "Станции появятся после поиска.";
    strip.append(empty);
  }
  for (const device of stations) {
    const key = stationKey(device);
    const button = document.createElement("button");
    button.className = `station-chip${selected === key ? " selected" : ""}${device.online ? "" : " offline"}`;
    button.type = "button";
    button.textContent = device.model || "Яндекс Станция";
    button.title = `${device.model || "Яндекс Станция"} · ${device.ip}`;
    button.dataset.stationKey = key;
    button.addEventListener("click", () => selectDevice(key));
    strip.append(button);
  }

  const list = el("stationList");
  list.replaceChildren();
  if (!stations.length) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    empty.textContent = "Станции не найдены. Проверь, что компьютер и колонка подключены к одной сети.";
    list.append(empty);
    return;
  }
  for (const device of stations) {
    const key = stationKey(device);
    const row = document.createElement("article");
    row.className = `station-row${selected === key ? " selected" : ""}`;
    row.dataset.stationKey = key;
    const main = document.createElement("div");
    main.className = "station-main";
    const avatar = document.createElement("div");
    avatar.className = "station-avatar";
    avatar.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="2.5" width="14" height="19" rx="6"/><path d="M8 7h8M9 17h6"/></svg>';
    const meta = document.createElement("div");
    meta.className = "station-meta";
    const name = document.createElement("strong");
    name.textContent = device.model || "Яндекс Станция";
    const details = document.createElement("small");
    details.textContent = `${device.ip} · ${device.platform || "модель не определена"}`;
    meta.append(name, details);
    main.append(avatar, meta);
    const status = document.createElement("span");
    status.className = `station-status${device.online ? "" : " offline"}`;
    status.innerHTML = `<span class="tiny-dot ${device.online ? "playing" : "offline"}"></span>${device.online ? "В сети" : "Не в сети"}`;
    const choose = document.createElement("button");
    choose.type = "button";
    choose.className = `button ${selected === key ? "primary" : "quiet"} station-select`;
    choose.setAttribute("aria-pressed", String(selected === key));
    choose.textContent = selected === key ? "Выбрана" : "Выбрать";
    choose.addEventListener("click", () => selectDevice(key));
    const primary = document.createElement("button");
    primary.type = "button";
    primary.className = "button quiet station-primary";
    primary.textContent = primaryStationKey === key ? "Основная" : "Сделать основной";
    primary.setAttribute("aria-pressed", String(primaryStationKey === key));
    primary.disabled = primaryStationKey === key;
    primary.addEventListener("click", () => {
      if (primary.disabled || primary.classList.contains("is-saving")) return;
      primary.disabled = true;
      primary.classList.add("is-saving");
      primary.textContent = "Сохраняем…";
      try {
        const result = JSON.parse(backend.setPrimaryStation(key));
        if (!result.ok) throw new Error(result.error || "Не удалось сохранить основную станцию.");
        primaryStationKey = key;
        renderStationLists();
        toast("Основная станция сохранена и будет выбрана при следующем запуске.");
      } catch (error) {
        primary.disabled = false;
        primary.classList.remove("is-saving");
        primary.textContent = "Сделать основной";
        toast(error.message || "Не удалось сохранить основную станцию.");
      }
    });
    row.append(main, status, choose, primary);
    list.append(row);
  }
}

function selectDevice(key, notify = true) {
  selected = key;
  currentState = null;
  actualVolume = null;
  const device = selectedDevice();
  if (!device) return;
  const savedModel = findCatalogModel(device.model);
  currentModel = savedModel ? savedModel.name : (catalog[0] && catalog[0].name) || device.model;
  currentColor = (savedModel && savedModel.colors.includes(device.color) && device.color) || (device.color && palette[device.color] ? device.color : "Серый");
  if (savedModel) currentModel = savedModel.name;
  updateStationSelection();
  renderDevicesStateForSelected();
  if (notify) toast(`Выбрана станция: ${device.model || device.ip}`);
  refresh();
}

function updateStationSelection() {
  const device = selectedDevice();
  const isOnline = !!(device && device.online);
  const name = device ? (device.model || "Яндекс Станция") : "Выбери станцию";
  el("overviewDeviceTitle").textContent = name;
  el("speakerName").textContent = device ? `${name} · ${device.ip}` : "Выбери станцию";
  const badge = el("connectionBadge");
  badge.className = `connection-badge ${device ? (isOnline ? "online" : "offline") : "unknown"}`;
  badge.querySelector("b").textContent = device ? (isOnline ? "В сети" : "Не в сети") : "Не выбрана";
  el("musicStation").textContent = device ? `${name} · ${device.ip}` : "Станция не выбрана";
  el("volume").disabled = !device;
  document.querySelectorAll("[data-playback], #playPause, [data-music-toggle], #overviewSeek, #musicSeek, #expandedSeek").forEach((button) => { button.disabled = !device || !isOnline || !authConnected; });
  updateModelPicker();
  renderStationStripSelection();
  document.querySelectorAll(".station-row").forEach((row) => {
    const active = row.dataset.stationKey === selected;
    row.classList.toggle("selected", active);
    const choose = row.querySelector(".station-select");
    if (choose) {
      choose.classList.toggle("primary", active);
      choose.classList.toggle("quiet", !active);
      choose.setAttribute("aria-pressed", String(active));
      choose.textContent = active ? "Выбрана" : "Выбрать";
    }
  });
  renderColorSwatches();
  updatePlayButtons(currentState && currentState.playing);
  updateSeekJumps(false);
  updateVolumeControls();
  loadModel(currentModel);
}

function renderStationStripSelection() {
  document.querySelectorAll(".station-chip").forEach((button) => {
    button.classList.toggle("selected", button.dataset.stationKey === selected);
  });
}

function renderDevicesStateForSelected() {
  if (currentState && currentState.device_key === selected) {
    renderStateObject(currentState);
    return;
  }
  clearPlayerState();
}

function clearPlayerState() {
  if (lyricsOverlayOpen) closeLyricsOverlay();
  lyricsData = null;
  lyricsTrackKey = "";
  lyricsRequestedTrackKey = "";
  lyricsRequestId = "";
  lyricsLineNodes = [];
  lyricsInlineLineNodes = { stage: [], music: [] };
  lyricsActiveLine = -1;
  el("lyricsLines").replaceChildren();
  el("stageLyricsLines")?.replaceChildren();
  el("musicLyricsLines")?.replaceChildren();
  el("speakerStage")?.classList.remove("is-lyrics-open");
  el("musicKaraokeLayout")?.classList.remove("is-lyrics-open");
  for (const [panelId, buttonId] of [["stageLyricsPanel", "stageLyricsButton"], ["musicLyricsInline", "musicLyricsButton"]]) {
    const panel = el(panelId);
    if (panel) { panel.hidden = true; panel.setAttribute("aria-hidden", "true"); }
    el(buttonId)?.setAttribute("aria-pressed", "false");
    const label = el(buttonId)?.querySelector("span");
    if (label) label.textContent = panelId === "stageLyricsPanel" ? "Текст" : "Текст песни";
  }
  el("lyricsStatus").textContent = "Текст появится, когда начнёт играть песня.";
  el("lyricsRetry").hidden = true;
  currentState = null;
  if (expandedPlayerOpen) closeExpandedPlayer();
  coverTrackKey = "";
  el("trackTitle").textContent = "Сейчас ничего не играет";
  el("trackArtist").textContent = "Исполнитель не определён";
  el("trackAlbum").textContent = "";
  el("lastUpdate").textContent = "Станция ещё не ответила";
  el("playStatus").textContent = "Статус неизвестен";
  el("musicTitle").textContent = "Сейчас ничего не играет";
  el("musicArtist").textContent = "Исполнитель не определён";
  el("expandedTitle").textContent = "Сейчас ничего не играет";
  el("expandedArtist").textContent = "Яндекс Станция";
  el("musicAlbum").textContent = "";
  el("positionText").textContent = "—:—";
  el("durationText").textContent = "—:—";
  el("musicPosition").textContent = "—:—";
  el("musicDuration").textContent = "—:—";
  el("expandedPosition").textContent = "—:—";
  el("expandedDuration").textContent = "—:—";
  el("expandedProgressFill").style.width = "0%";
  el("expandedSeek").hidden = true;
  el("expandedSeek").value = "0";
  el("progressFill").style.width = "0%";
  el("musicProgressFill").style.width = "0%";
  el("overviewSeek").hidden = true;
  el("musicSeek").hidden = true;
  el("musicSeekHint").hidden = true;
  el("overviewSeek").value = "0";
  el("musicSeek").value = "0";
  if (volumeTimer !== null) window.clearTimeout(volumeTimer);
  volumeTimer = null;
  volumePending = false;
  volumeDragging = false;
  if (seekTimer !== null) window.clearTimeout(seekTimer);
  seekTimer = null;
  seekDragging = false;
  seekPending = false;
  seekOptimisticPosition = null;
  seekOptimisticAt = 0;
  seekOptimisticTrackKey = "";
  playbackPending = false;
  pendingPlaybackAction = "";
  statePosition = null;
  stateDuration = null;
  el("speakerStage").classList.remove("is-playing", "is-listening", "is-processing", "is-speaking");
  document.documentElement.classList.remove("music-playing");
  if (renderer) renderer.mode = 0;
  el("playDot").className = "tiny-dot unknown";
  renderTrackFeedback();
  el("musicPlayDot").className = "tiny-dot unknown";
  el("playStatus").textContent = "Статус неизвестен";
  el("musicPlayStatus").textContent = "Статус неизвестен";
  el("volumeValue").textContent = "—";
  el("volume").value = "0";
  if (el("musicVolume")) { el("musicVolume").value = "0"; el("musicVolumeValue").textContent = "—"; }
  if (el("expandedVolume")) { el("expandedVolume").value = "0"; el("expandedVolumeValue").textContent = "—"; }
  if (el("lyricsVolume")) { el("lyricsVolume").value = "0"; el("lyricsVolumeValue").textContent = "—"; }
  el("volumeHint").textContent = "Текущее значение появится после ответа станции.";
  showCover(null);
  pendingCoverUrl = "";
  activeCoverId = "";
  coverSequence++;
  document.querySelectorAll(".cover-art").forEach((cover) => cover.classList.remove("is-playing"));
  el("timerSummary").textContent = "Станция не передала состояние таймера.";
  timerQuestionPending = false;
  window.clearTimeout(timerQuestionTimer);
  updatePlayButtons(null);
  updateSeekJumps(false);
  updateVolumeControls();
  updateMiniPlayerVisibility(document.querySelector(".page.active")?.id?.replace("page-", "") || "overview");
  el("miniPlayerTitle").textContent = "Сейчас ничего не играет";
  el("miniPlayerArtist").textContent = "Яндекс Станция";
  setAliceState("Ожидание", false);
}

function refresh() {
  const button = el("refreshButton");
  if (!backend || !selected || document.hidden) {
    if (!selected) el("lastUpdate").textContent = "Сначала выбери Яндекс Станцию.";
    return;
  }
  if (!authConnected) {
    el("lastUpdate").textContent = "Подключи аккаунт Яндекса в настройках, чтобы читать состояние станции.";
    return;
  }
  animateRefresh(button);
  el("lastUpdate").textContent = "Обновляем состояние станции…";
  backend.refreshState(selected);
}

function renderState(raw) {
  let state;
  try { state = JSON.parse(raw); } catch { return; }
  if (pcPlaybackMode || !state || state.device_key !== selected) return;
  const incomingTrackKey = trackSignature(state);
  if (optimisticPlaybackValue !== null && performance.now() < optimisticPlaybackUntil
      && incomingTrackKey === optimisticPlaybackTrackKey) {
    state = { ...state, playing: optimisticPlaybackValue };
  } else if (performance.now() >= optimisticPlaybackUntil) {
    optimisticPlaybackValue = null;
  }
  currentState = state;
  stateReceivedAt = performance.now();
  renderStateObject(state);
  if (document.querySelector("#page-history.active") && incomingTrackKey && incomingTrackKey !== lastHistoryRefreshTrack) { lastHistoryRefreshTrack = incomingTrackKey; loadListeningHistory(); }
}

function renderStateObject(state) {
  const playing = state.playing;
  updateAmbientVisualizer(playing);
  const title = String(state.title || "").trim();
  const hasTrack = stateHasTrack(state);
  const trackKey = trackSignature(state);
  updateLyricsTrack(state, trackKey);
  if (trackKey !== coverTrackKey) {
    if (activeCoverId && backend) backend.cancelCover(activeCoverId);
    coverTrackKey = trackKey;
    coverFallbackAttempted.delete(trackKey);
    pendingCoverUrl = "";
    pendingCoverKind = "";
    pendingCoverTrackKey = "";
    pendingCoverSourceUrl = "";
    activeCoverId = "";
    displayedCoverUrl = "";
    displayedCoverTrackKey = "";
    failedCoverUrl = "";
    coverSequence++;
    showCover(null);
  }
  const waiting = !hasTrack && playing !== true;
  const statusText = playing === true ? "Воспроизводится" : hasTrack ? "На паузе" : waiting ? "Ожидание" : "Статус неизвестен";
  el("playStatus").textContent = statusText;
  el("musicPlayStatus").textContent = statusText;
  el("playDot").className = `tiny-dot ${playing === true ? "playing" : playing === false ? "" : "unknown"}`;
  el("musicPlayDot").className = `tiny-dot ${playing === true ? "playing" : playing === false ? "" : "unknown"}`;
  el("miniPlayerTitle").textContent = title || (hasTrack ? "Без названия" : "Сейчас ничего не играет");
  makeArtistLinks(el("miniPlayerArtist"), state.artist || state.album || "Яндекс Станция", state);
  ["expandedAddPlaylist","musicAddPlaylistButton","overviewAddPlaylistButton"].forEach(id => {
    const button=el(id); if(button) button.disabled=!authConnected||!hasTrack;
  });
  el("expandedTitle").textContent = title || (hasTrack ? "Без названия" : "Сейчас ничего не играет");
  makeArtistLinks(el("expandedArtist"), state.artist || state.album || "Яндекс Станция", state);
  el("trackTitle").textContent = title || (hasTrack ? "Без названия" : waiting ? "Сейчас ничего не играет" : "Название трека не передано");
  makeArtistLinks(el("trackArtist"), state.artist || (waiting ? "Попроси Алису включить музыку" : "Исполнитель не передан станцией"), state);
  el("trackAlbum").textContent = state.album || "";
  el("musicTitle").textContent = title || (hasTrack ? "Без названия" : waiting ? "Сейчас ничего не играет" : "Название трека не передано");
  makeArtistLinks(el("musicArtist"), state.artist || (waiting ? "Можно попросить Алису включить музыку" : "Исполнитель не передан станцией"), state);
  el("musicAlbum").textContent = state.album || "";
  el("lastUpdate").textContent = "";
  const duration = hasTrack && Number.isFinite(state.duration) && state.duration > 0 ? state.duration : null;
  let position = duration && Number.isFinite(state.position) ? Math.min(duration, Math.max(0, state.position)) : null;
  if (seekOptimisticPosition !== null) {
    if (trackKey !== seekOptimisticTrackKey) {
      seekOptimisticPosition = null;
    } else {
      const age = Math.max(0, (performance.now() - seekOptimisticAt) / 1000);
      const activeDuration = duration || stateDuration;
      const expected = activeDuration ? Math.min(activeDuration, seekOptimisticPosition + (playing === true ? age : 0)) : seekOptimisticPosition;
      if ((position !== null && Math.abs(position - expected) <= 3) || age >= 12) {
        seekOptimisticPosition = null;
      } else {
        position = expected;
      }
    }
  }
  statePosition = position;
  stateDuration = duration;
  progressPaintAt = performance.now();
  if (!seekDragging && !seekPending) updateProgress(position, duration, hasTrack && state.seekable === true);
  renderLyricsAtPosition(position);
  el("durationText").textContent = duration === null ? "—:—" : formatTime(duration);
  el("musicDuration").textContent = duration === null ? "—:—" : formatTime(duration);
  if (lastCoverPlaying !== playing) {
    document.querySelectorAll(".cover-art").forEach((cover) => cover.classList.toggle("is-playing", playing === true && !cover.classList.contains("has-image")));
    lastCoverPlaying = playing;
  }
  setModelAnimation(state);
  updatePlayButtons(playing);
  setAliceStateFromStation(state.alice_state);
  renderTimerState(state);
  if (state.cover) {
    if (displayedCoverTrackKey !== trackKey && pendingCoverTrackKey !== trackKey) {
      if (state.cover === failedCoverUrl) startCoverFallback(state);
      else requestCover(state.cover, trackKey);
    }
  } else if (hasTrack) {
    if (displayedCoverTrackKey !== trackKey && pendingCoverTrackKey !== trackKey) startCoverFallback(state);
  } else {
    pendingCoverUrl = "";
    pendingCoverKind = "";
    pendingCoverTrackKey = "";
    pendingCoverSourceUrl = "";
    activeCoverId = "";
    displayedCoverUrl = "";
    displayedCoverTrackKey = "";
    coverTrackKey = "";
    failedCoverUrl = "";
    showCover(null);
  }
  if (!pcPlaybackMode && state.volume !== null && state.volume !== undefined) {
    actualVolume = state.volume;
    if (!volumePending && !volumeDragging) {
      el("volumeValue").textContent = `${state.volume}%`;
      el("volume").value = String(Math.round(state.volume / 5) * 5);
      if (el("musicVolume")) { el("musicVolume").value = String(Math.round(state.volume / 5) * 5); el("musicVolumeValue").textContent = `${state.volume}%`; }
      if (el("expandedVolume")) { el("expandedVolume").value = String(Math.round(state.volume / 5) * 5); el("expandedVolumeValue").textContent = `${state.volume}%`; }
      el("volumeHint").textContent = "Синхронизировано с фактическим значением станции.";
    }
  } else if (!volumePending && actualVolume === null) {
    el("volumeValue").textContent = "—";
    el("volumeHint").textContent = "Станция не передала значение громкости.";
  }
  updateVolumeControls();
  renderTrackFeedback();
  updateMiniPlayerVisibility(document.querySelector(".page.active")?.id?.replace("page-", "") || "overview");
}

function updateLyricsTrack(state, trackKey) {
  const nextKey = stateHasTrack(state) ? trackKey : "";
  if (nextKey !== lyricsTrackKey) {
    lyricsTrackKey = nextKey;
    lyricsRequestedTrackKey = "";
    lyricsRequestId = "";
    lyricsData = null;
    lyricsUnavailableTrackKey = "";
    lyricsActiveLine = -1;
    lyricsLineNodes = [];
    lyricsInlineLineNodes = { stage: [], music: [] };
    el("lyricsLines").replaceChildren();
    el("stageLyricsLines")?.replaceChildren();
    el("musicLyricsLines")?.replaceChildren();
    el("lyricsStatus").textContent = nextKey ? "Найдем текст этой песни…" : "Текст появится, когда начнёт играть песня.";
    el("lyricsRetry").hidden = true;
    el("lyricsSyncBadge").textContent = "LYRICS";
  }
  updateLyricsAvailability();
  if (!nextKey) return;
  el("lyricsTitle").textContent = String(state.title || "Без названия");
  el("lyricsArtist").textContent = String(state.artist || state.album || "Неизвестный исполнитель");
  if (el("stageLyricsStatus")) el("stageLyricsStatus").textContent = lyricsData ? "" : "Ищем текст песни…";
  if (el("musicLyricsStatus")) el("musicLyricsStatus").textContent = lyricsData ? "" : "Ищем текст песни…";
  if ((lyricsOverlayOpen || el("speakerStage")?.classList.contains("is-lyrics-open") || el("musicKaraokeLayout")?.classList.contains("is-lyrics-open")) && !lyricsData && lyricsRequestedTrackKey !== nextKey) ensureLyrics();
}

function ensureLyrics(force = false) {
  if (!backend || !stateHasTrack(currentState)) return;
  const key = trackSignature(currentState);
  if (!key) return;
  if (!force && lyricsData && lyricsTrackKey === key) {
    renderLyricsAtPosition(estimatedPlaybackPosition());
    return;
  }
  if (!force && lyricsRequestedTrackKey === key) return;
  lyricsRequestedTrackKey = key;
  lyricsData = null;
  lyricsUnavailableTrackKey = "";
  lyricsActiveLine = -1;
  lyricsLineNodes = [];
  lyricsInlineLineNodes = { stage: [], music: [] };
  el("lyricsLines").replaceChildren();
  el("stageLyricsLines")?.replaceChildren();
  el("musicLyricsLines")?.replaceChildren();
  el("lyricsStatus").textContent = "Ищем синхронизированный текст…";
  if (el("stageLyricsStatus")) el("stageLyricsStatus").textContent = "Ищем синхронизированный текст…";
  if (el("musicLyricsStatus")) el("musicLyricsStatus").textContent = "Ищем синхронизированный текст…";
  el("lyricsRetry").hidden = true;
  el("lyricsSyncBadge").textContent = "SEARCHING";
  const requestId = "lyrics-" + (++lyricsRequestSequence);
  lyricsRequestId = requestId;
  backend.loadLyrics(
    requestId,
    String(currentState.track_id || ""),
    String(currentState.title || ""),
    String(currentState.artist || ""),
    String(currentState.album || ""),
    String(currentState.duration || "")
  );
}

function updateLyricsAvailability() {
  const hasTrack = stateHasTrack(currentState);
  const knownNoLyrics = lyricsTrackKey === trackSignature(currentState) && (lyricsUnavailableTrackKey === lyricsTrackKey || (Array.isArray(lyricsData?.lines) && lyricsData.lines.length === 0));
  const pending = hasTrack && lyricsTrackKey !== trackSignature(currentState);
  const available = hasTrack && !knownNoLyrics;
  for (const button of [el("stageLyricsButton"), el("overviewLyricsCompactButton"), el("musicLyricsButton"), el("expandedLyricsButton")].filter(Boolean)) {
    button.disabled = !available;
    button.classList.toggle("is-unavailable", !available);
    button.title = !hasTrack ? "Нет активного трека" : knownNoLyrics ? "Для этого трека текст не найден" : pending ? "Проверяем наличие текста" : "Открыть текст песни";
  }
}
function renderLyricsResult(raw) {
  let result;
  try { result = JSON.parse(raw); } catch { return; }
  if (result.requestId !== lyricsRequestId || lyricsTrackKey !== trackSignature(currentState)) return;
  if (!result.ok) {
    lyricsData = null;
    lyricsUnavailableTrackKey = lyricsTrackKey;
    el("lyricsStatus").textContent = result.error || "Текст песни не найден.";
    if (el("stageLyricsStatus")) el("stageLyricsStatus").textContent = result.error || "Текст песни не найден.";
    if (el("musicLyricsStatus")) el("musicLyricsStatus").textContent = result.error || "Текст песни не найден.";
    el("lyricsRetry").hidden = false;
    updateLyricsAvailability();
    el("lyricsSyncBadge").textContent = "NOT FOUND";
    el("lyricsFooterStatus").textContent = "Можно попробовать поискать ещё раз";
    return;
  }
  lyricsData = result;
  lyricsLineNodes = [];
  lyricsInlineLineNodes = { stage: [], music: [] };
  el("lyricsLines").replaceChildren();
  el("stageLyricsLines")?.replaceChildren();
  el("musicLyricsLines")?.replaceChildren();
  const lines = Array.isArray(result.lines) ? result.lines : [];
  if (!lines.length) {
    lyricsUnavailableTrackKey = lyricsTrackKey;
    const emptyMessage = result.instrumental ? "Инструментальная композиция" : "Для этой песни пока нет текста.";
    el("lyricsStatus").textContent = emptyMessage;
    if (el("stageLyricsStatus")) el("stageLyricsStatus").textContent = emptyMessage;
    if (el("musicLyricsStatus")) el("musicLyricsStatus").textContent = emptyMessage;
    el("lyricsRetry").hidden = false;
    updateLyricsAvailability();
    return;
  }
  lyricsUnavailableTrackKey = "";
  updateLyricsAvailability();
  el("lyricsStatus").textContent = "";
  if (el("stageLyricsStatus")) el("stageLyricsStatus").textContent = "";
  if (el("musicLyricsStatus")) el("musicLyricsStatus").textContent = "";
  el("lyricsRetry").hidden = true;
  el("lyricsSyncBadge").textContent = result.synced ? "SYNCED LYRICS" : "PLAIN LYRICS";
  el("lyricsFooterStatus").textContent = result.synced
    ? "Построчная синхронизация · " + String(result.provider || "LRCLIB")
    : "Обычный текст · точные тайминги недоступны";
  ["lyricsLines", "stageLyricsLines", "musicLyricsLines"].forEach(id => {
    el(id)?.classList.toggle("is-plain", !result.synced);
  });
  lyricsLineNodes = renderLyricsList("lyricsLines", "karaoke-line");
  lyricsInlineLineNodes.stage = renderLyricsList("stageLyricsLines", "karaoke-line inline-lyric-line");
  lyricsInlineLineNodes.music = renderLyricsList("musicLyricsLines", "karaoke-line inline-lyric-line");
  renderLyricsAtPosition(estimatedPlaybackPosition());
}

function renderLyricsList(containerId, className) {
  const container = el(containerId);
  if (!container) return [];
  const fragment = document.createDocumentFragment();
  const nodes = [];
  (lyricsData?.lines || []).forEach((line, index) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = className;
    button.dataset.lyricsIndex = String(index);
    button.textContent = String(line.text || "");
    button.disabled = !lyricsData?.synced || !currentState?.seekable;
    if (lyricsData?.synced) button.title = "Перейти к этой строке";
    button.addEventListener("click", () => {
      if (lyricsData?.synced && currentState?.seekable) sendSeek(Number(line.time) || 0);
    });
    fragment.append(button);
    nodes.push(button);
  });
  container.replaceChildren(fragment);
  return nodes;
}

function centerLyricsLine(containerId, node) {
  const container = el(containerId);
  if (!container || !node || !container.offsetHeight) return;
  const containerRect = container.getBoundingClientRect();
  const nodeRect = node.getBoundingClientRect();
  const target = Math.max(0, container.scrollTop + nodeRect.top - containerRect.top - (container.clientHeight - nodeRect.height) / 2);
  if (!lyricsAutoScroll) return;
  const behavior = appPreferences.animations === false ? "auto" : "smooth";
  container.scrollTo({ top: target, behavior });
}

function renderLyricsAtPosition(position, forceCenter = false) {
  if (!lyricsData?.synced || !Number.isFinite(position)) return;
  const lines = lyricsData.lines || [];
  let low = 0, high = lines.length - 1, active = -1;
  while (low <= high) {
    const mid = (low + high) >> 1;
    if (Number(lines[mid].time) <= position + 0.045) { active = mid; low = mid + 1; }
    else high = mid - 1;
  }
  const activeChanged = active !== lyricsActiveLine;
  if (!activeChanged && !forceCenter) return;
  lyricsActiveLine = active;
  const allViews = [
    { id: "lyricsLines", nodes: lyricsLineNodes, open: lyricsOverlayOpen },
    { id: "stageLyricsLines", nodes: lyricsInlineLineNodes.stage, open: el("speakerStage")?.classList.contains("is-lyrics-open") },
    { id: "musicLyricsLines", nodes: lyricsInlineLineNodes.music, open: el("musicKaraokeLayout")?.classList.contains("is-lyrics-open") },
  ];
  allViews.forEach(view => {
    if (activeChanged) view.nodes.forEach((node, index) => {
      node.classList.toggle("is-active", index === active);
      node.classList.toggle("is-previous", index < active);
      node.classList.toggle("is-next", index > active && index <= active + 2);
      node.classList.toggle("is-distant", index > active + 2);
    });
    if (view.open && active >= 0) centerLyricsLine(view.id, view.nodes[active]);
  });
}


function formatHistoryDate(value){const date=new Date(value);if(Number.isNaN(date.getTime()))return "Дата неизвестна";const today=new Date(),yesterday=new Date(today);yesterday.setDate(today.getDate()-1);const same=(a,b)=>a.getFullYear()===b.getFullYear()&&a.getMonth()===b.getMonth()&&a.getDate()===b.getDate();const day=same(date,today)?"Сегодня":same(date,yesterday)?"Вчера":date.toLocaleDateString("ru-RU",{day:"numeric",month:"long",year:date.getFullYear()===today.getFullYear()?undefined:"numeric"});return day+" · "+date.toLocaleTimeString("ru-RU",{hour:"2-digit",minute:"2-digit"});}
let listeningHistoryItems=[];
let listeningHistoryQuery="";
let listeningHistorySort="newest";
let listeningHistoryView="tracks";
let listeningHistoryPeriod="all";
let selectedHistoryArtist="";
let historyCoverSequence=0;
const historyCoverItems=new WeakMap();
const historyCoverQueue=[];
const historyCoverInFlight=new Map();
const historyCoverCache=new Map();
let historyCoverActive=0;
const HISTORY_COVER_CONCURRENCY=4;
const HISTORY_COVER_CACHE_LIMIT=300;
const historyCoverObserver=typeof IntersectionObserver!=="undefined"?new IntersectionObserver(entries=>{
  entries.forEach(entry=>{
    if(!entry.isIntersecting)return;
    historyCoverObserver.unobserve(entry.target);
    const item=historyCoverItems.get(entry.target);
    historyCoverItems.delete(entry.target);
    if(item)queueHistoryCover(entry.target,item);
  });
},{rootMargin:"320px 0px",threshold:0.01}):null;
function applyArtworkAccent(image){
  const host=image?.closest?.(".artist-card-cover,.artist-profile-cover,.history-artist-cover");
  if(!host||!image.complete||!image.naturalWidth)return;
  try{
    const canvas=document.createElement("canvas"),context=canvas.getContext("2d",{willReadFrequently:true});
    canvas.width=12;canvas.height=12;context.drawImage(image,0,0,12,12);
    const pixels=context.getImageData(0,0,12,12).data;let r=0,g=0,b=0,count=0;
    for(let i=0;i<pixels.length;i+=16){if(pixels[i+3]<100)continue;r+=pixels[i];g+=pixels[i+1];b+=pixels[i+2];count++;}
    if(!count)return;
    r=Math.round(r/count);g=Math.round(g/count);b=Math.round(b/count);
    host.style.setProperty("--artist-accent",`rgba(${r},${g},${b},.48)`);
    host.style.setProperty("--artist-accent-soft",`rgba(${r},${g},${b},.20)`);
    const hero=host.closest(".artist-profile-hero");
    if(hero){hero.style.setProperty("--artist-accent",`rgba(${r},${g},${b},.34)`);hero.style.setProperty("--artist-accent-soft",`rgba(${r},${g},${b},.18)`);}
    host.classList.add("has-artwork-accent");
  }catch{}
}
document.addEventListener("load",event=>{
  if(event.target instanceof HTMLImageElement)applyArtworkAccent(event.target);
},true);

function historyCoverKey(item){return [item.title,item.artist,item.album].map(value=>String(value||"").trim().toLocaleLowerCase("ru-RU")).join("\\u0000");}
function applyHistoryCover(image,data){
  if(!image?.isConnected||!data)return;
  image.onload=()=>{if(image.naturalWidth>0){image.parentElement?.classList.remove("no-cover");image.parentElement?.classList.add("has-cover");applyArtworkAccent(image);}};
  image.onerror=()=>{image.removeAttribute("src");image.parentElement?.classList.add("no-cover");image.parentElement?.classList.remove("has-cover");};
  image.src=data;
}
function pumpHistoryCoverQueue(){
  while(historyCoverActive<HISTORY_COVER_CONCURRENCY&&historyCoverQueue.length){
    const job=historyCoverQueue.shift();
    if(historyCoverInFlight.get(job.key)!==job)continue;
    job.targets=job.targets.filter(target=>target.image?.isConnected&&target.image.dataset.historyCoverRequest===target.requestId);
    if(!job.targets.length){historyCoverInFlight.delete(job.key);continue;}
    historyCoverActive++;
    job.active=true;
    libraryCoverRequests.set(job.id,{image:job.targets[0].image,item:job.item,source:"history",job});
    backend.resolveCover(job.id,String(job.item.title||""),String(job.item.artist||""),String(job.item.album||""),"","",String(job.item.cover||""));
  }
}
function queueHistoryCover(image,item){
  if(!backend||!image?.isConnected||!item)return;
  const key=historyCoverKey(item);
  const cached=historyCoverCache.get(key);
  if(cached){applyHistoryCover(image,cached);return;}
  const target={image,requestId:image.dataset.historyCoverRequest};
  const existing=historyCoverInFlight.get(key);
  if(existing){existing.targets.push(target);return;}
  const job={id:"history-cover-"+(++historyCoverSequence),key,item:{title:item.title||"",artist:item.artist||"",album:item.album||"",cover:item.cover||""},targets:[target],active:false};
  historyCoverInFlight.set(key,job);
  historyCoverQueue.push(job);
  pumpHistoryCoverQueue();
}
function formatHistoryDuration(value){const seconds=Math.max(0,Math.floor(Number(value)||0));if(!seconds)return "Длительность неизвестна";return seconds>=3600?Math.floor(seconds/3600)+" ч "+Math.floor(seconds%3600/60)+" мин":Math.floor(seconds/60)+" мин";}
function historyArtistName(value){return String(value||"").split(/[,;·]/).map(name=>name.trim()).filter(Boolean)[0]||"Неизвестный исполнитель";}
function historyCover(image,item,kind="track"){
  if(!backend||!image||!item)return;
  const requestId="history-cover-target-"+(++historyCoverSequence);
  image.dataset.historyCoverRequest=requestId;
  const coverItem={title:item.title||"",artist:item.artist||"",album:item.album||"",cover:item.cover||""};
  historyCoverItems.set(image,coverItem);
  if(historyCoverObserver)historyCoverObserver.observe(image);
  else queueHistoryCover(image,coverItem);
}
function renderHistoryCoverResult(request,result){
  const job=request.job;
  if(!job)return;
  if(result.data){
    historyCoverCache.delete(job.key);
    historyCoverCache.set(job.key,result.data);
    while(historyCoverCache.size>HISTORY_COVER_CACHE_LIMIT)historyCoverCache.delete(historyCoverCache.keys().next().value);
    job.targets.forEach(target=>{if(target.image?.dataset.historyCoverRequest===target.requestId)applyHistoryCover(target.image,result.data);});
  }else{
    job.targets.forEach(target=>{if(target.image?.dataset.historyCoverRequest===target.requestId){target.image.removeAttribute("src");target.image.parentElement?.classList.add("no-cover");}});
  }
  historyCoverInFlight.delete(job.key);
  if(job.active)historyCoverActive=Math.max(0,historyCoverActive-1);
  pumpHistoryCoverQueue();
}
function renderListeningHistory(raw){let result;try{result=typeof raw==="string"?JSON.parse(raw):raw;}catch{result=null;}const list=el("historyList");if(!list)return;const items=result?.ok&&Array.isArray(result.items)?result.items:[];listeningHistoryItems=items;renderListeningStats(items);el("historyCount").textContent=String(items.length);el("historyStatus").textContent=result?.error||(items.length?"Последние "+items.length+" прослушиваний · история хранится локально.":"Здесь появятся треки после начала воспроизведения.");renderFilteredListeningHistory();renderHistoryArtistGrid();renderHistoryActivity();if(selectedHistoryArtist){const match=historyArtists().find(item=>item.name.toLocaleLowerCase("ru-RU")===selectedHistoryArtist.toLocaleLowerCase("ru-RU"));if(match)openHistoryArtist(match.name);else closeHistoryArtist();}}
function historyTrackCard(item,index,container){
  const card=document.createElement("article");card.className="history-card";
  const art=document.createElement("div");art.className="history-art no-cover";
  const image=document.createElement("img");image.alt="";image.loading="lazy";image.decoding="async";art.append(image);
  const fallback=document.createElement("span");fallback.className="history-art-fallback";fallback.textContent="♪";art.append(fallback);
  const copy=document.createElement("div");copy.className="history-copy";
  const title=document.createElement("strong");title.textContent=item.title||"Без названия";
  const artist=document.createElement("span");artist.className="history-artist";makeArtistLinks(artist,item.artist,item);
  const album=document.createElement("small");album.className="history-album";album.textContent=item.album||"Альбом не указан";
  const meta=document.createElement("small");meta.className="history-meta";meta.textContent=[formatHistoryDate(item.playedAt),formatHistoryDuration(item.duration),item.station||"Устройство не указано"].filter(Boolean).join("  ·  ");
  copy.append(title,artist,album,meta);const number=document.createElement("span");number.className="history-index";number.textContent=String(index+1).padStart(2,"0");
  card.append(art,copy,number);container.append(card);if(item.title||item.artist)historyCover(image,item);
}
function sortedHistoryItems(items){const copy=[...items];if(listeningHistorySort==="oldest")copy.reverse();else if(listeningHistorySort==="title")copy.sort((a,b)=>String(a.title||"").localeCompare(String(b.title||""),"ru"));return copy;}
function historyArtists(){const artists=new Map();listeningHistoryItems.forEach(item=>{const name=historyArtistName(item.artist),key=name.toLocaleLowerCase("ru-RU");const entry=artists.get(key)||{name,count:0,tracks:[],coverTrack:null,lastPlayed:item.playedAt||""};entry.count++;entry.tracks.push(item);if(!entry.coverTrack&&item.title)entry.coverTrack=item;if(String(item.playedAt||"")>String(entry.lastPlayed||""))entry.lastPlayed=item.playedAt||"";artists.set(key,entry);});return [...artists.values()].sort((a,b)=>b.count-a.count||a.name.localeCompare(b.name,"ru"));}
function renderHistoryArtistGrid(){
  const grid=el("historyArtistGrid");if(!grid)return;grid.replaceChildren();
  const artists=historyArtists();const count=el("historyArtistCount");if(count)count.textContent=artists.length+" "+(artists.length===1?"артист":artists.length<5?"артиста":"артистов");
  if(!artists.length){const empty=document.createElement("div");empty.className="history-empty";empty.innerHTML='<span class="history-empty-icon">♫</span><strong>Исполнители появятся здесь</strong><small>Когда в истории накопятся прослушивания, здесь появятся отдельные карточки артистов.</small>';grid.append(empty);return;}
  const fragment=document.createDocumentFragment();
  artists.forEach((artist,index)=>{const card=document.createElement("button");card.type="button";card.className="artist-card history-artist-card";card.style.setProperty("--liked-order",String(Math.min(index,18)));card.dataset.artistName=artist.name;card.setAttribute("aria-label","Открыть профиль исполнителя "+artist.name);
    const cover=document.createElement("span");cover.className="artist-card-cover history-artist-cover no-cover";const img=document.createElement("img");img.alt=artist.name;img.loading="lazy";img.decoding="async";img.referrerPolicy="no-referrer";cover.append(img);
    const copy=document.createElement("span");copy.className="artist-card-copy history-artist-copy";const name=document.createElement("strong");name.textContent=artist.name;const count=document.createElement("small");count.textContent=artist.count+" "+(artist.count===1?"прослушивание":artist.count<5?"прослушивания":"прослушиваний");copy.append(name,count);card.append(cover,copy);card.addEventListener("click",()=>openHistoryArtist(artist.name));fragment.append(card);
    const profile=artistByName(artist.name);const cached=artistProfileCache.get(artistIdentity(profile));const imageItem={...(cached||profile||{}),name:artist.name,artist:artist.name,kind:"artist"};requestLibraryCover(img,imageItem);
  });
  grid.append(fragment);
}
function openHistoryArtist(name){
  selectedHistoryArtist=name;const artist=historyArtists().find(item=>item.name.toLocaleLowerCase("ru-RU")===name.toLocaleLowerCase("ru-RU"));if(!artist)return;
  el("historyArtistDetail").hidden=false;el("historyTracksView").hidden=true;el("historyArtistsView").hidden=true;el("historyInsightsPanel").hidden=true;el("historyViewTabs").hidden=true;
  el("historyArtistName").textContent=artist.name;el("historyArtistMeta").textContent=artist.count+" прослушиваний · "+artist.tracks.length+" записей в истории";
  const hero=el("historyArtistHero");hero.replaceChildren();hero.classList.add("no-cover");const image=document.createElement("img");image.alt=artist.name;image.loading="eager";image.decoding="async";image.referrerPolicy="no-referrer";hero.append(image);const profile=artistByName(artist.name);const cached=artistProfileCache.get(artistIdentity(profile));requestLibraryCover(image,{...(cached||profile||{}),name:artist.name,artist:artist.name,kind:"artist"});
  const tracks=el("historyArtistTracks");tracks.replaceChildren();sortedHistoryItems(artist.tracks).forEach((item,index)=>historyTrackCard(item,index,tracks));
}
function historyPeriodMatches(item){
  if(listeningHistoryPeriod==="all")return true;
  const date=new Date(item.playedAt);if(Number.isNaN(date.getTime()))return false;
  const now=new Date(),start=new Date(now.getFullYear(),now.getMonth(),now.getDate());
  if(listeningHistoryPeriod==="today")return date>=start;
  if(listeningHistoryPeriod==="week"){const week=new Date(start);week.setDate(week.getDate()-6);return date>=week;}
  if(listeningHistoryPeriod==="month"){const month=new Date(start);month.setDate(month.getDate()-29);return date>=month;}
  return true;
}
function filteredHistoryItems(){
  const query=listeningHistoryQuery.trim().toLocaleLowerCase("ru-RU");
  return sortedHistoryItems(listeningHistoryItems.filter(item=>historyPeriodMatches(item)&&[item.title,item.artist,item.album,item.station].some(value=>String(value||"").toLocaleLowerCase("ru-RU").includes(query))));
}
function renderHistoryPeriod(){
  document.querySelectorAll("[data-history-period]").forEach(button=>{const active=button.dataset.historyPeriod===listeningHistoryPeriod;button.classList.toggle("is-active",active);button.setAttribute("aria-pressed",String(active));});
}
function renderHistoryActivity(){
  const chart=el("historyActivityChart");if(!chart)return;chart.replaceChildren();
  const today=new Date(),days=[];
  for(let offset=6;offset>=0;offset--){const date=new Date(today.getFullYear(),today.getMonth(),today.getDate()-offset);days.push({date,key:[date.getFullYear(),date.getMonth(),date.getDate()].join("-"),label:date.toLocaleDateString("ru-RU",{weekday:"short"}),count:0});}
  listeningHistoryItems.forEach(item=>{const date=new Date(item.playedAt);if(Number.isNaN(date.getTime()))return;const day=days.find(entry=>entry.date.getFullYear()===date.getFullYear()&&entry.date.getMonth()===date.getMonth()&&entry.date.getDate()===date.getDate());if(day)day.count++;});
  const max=Math.max(1,...days.map(day=>day.count)),total=days.reduce((sum,day)=>sum+day.count,0),totalNode=el("historyActivityTotal");if(totalNode)totalNode.textContent=total+" за 7 дней";
  days.forEach(day=>{const column=document.createElement("div");column.className="history-activity-day";column.title=day.date.toLocaleDateString("ru-RU",{day:"numeric",month:"long"})+": "+day.count+" прослушиваний";const value=document.createElement("strong");value.textContent=day.count?String(day.count):" ";const track=document.createElement("div");track.className="history-activity-bar";const fill=document.createElement("i");fill.style.height=(day.count?Math.max(7,day.count/max*100):3)+"%";track.append(fill);const label=document.createElement("small");label.textContent=day.label;column.append(value,track,label);chart.append(column);});
}
function closeHistoryArtist(){
  selectedHistoryArtist="";el("historyArtistDetail").hidden=true;el("historyViewTabs").hidden=false;
  el("historyTracksView").hidden=listeningHistoryView!=="tracks";
  el("historyArtistsView").hidden=listeningHistoryView!=="artists";
  el("historyInsightsPanel").hidden=listeningHistoryView!=="insights";
}
function renderFilteredListeningHistory(){
  const list=el("historyList");if(!list)return;list.replaceChildren();
  const items=filteredHistoryItems(),count=el("historyVisibleCount");
  if(count)count.textContent=items.length===listeningHistoryItems.length?String(items.length):items.length+" из "+listeningHistoryItems.length;
  if(!items.length){const empty=document.createElement("div");empty.className="history-empty";const query=listeningHistoryQuery.trim();empty.innerHTML=query?'<span class="history-empty-icon">⌕</span><strong>Ничего не найдено</strong><small>Попробуй изменить запрос: ищем по треку, исполнителю, альбому и устройству.</small>':'<span class="history-empty-icon">◷</span><strong>За этот период записей нет</strong><small>Выбери другой период или продолжай слушать музыку. Новые треки появятся здесь автоматически.</small>';list.append(empty);return;}
  items.forEach((item,index)=>historyTrackCard(item,index,list));
}
function setHistoryView(view){
  listeningHistoryView=["tracks","artists","insights"].includes(view)?view:"tracks";closeHistoryArtist();
  document.querySelectorAll("[data-history-view]").forEach(button=>{const active=button.dataset.historyView===listeningHistoryView;button.classList.toggle("is-active",active);button.setAttribute("aria-pressed",String(active));});
}
document.querySelectorAll("[data-history-period]").forEach(button=>button.addEventListener("click",()=>{listeningHistoryPeriod=button.dataset.historyPeriod||"all";renderHistoryPeriod();renderFilteredListeningHistory();}));
renderHistoryPeriod();
el("historySearch")?.addEventListener("input",event=>{listeningHistoryQuery=event.target.value||"";renderFilteredListeningHistory();});
document.querySelectorAll("[data-history-view]").forEach(button=>button.addEventListener("click",()=>setHistoryView(button.dataset.historyView)));
setHistoryView('tracks');
el("historyArtistBack")?.addEventListener("click",closeHistoryArtist);
const historySortOptions=[["newest","Сначала новые"],["oldest","Сначала старые"],["title","По названию"]];
function renderHistorySort(){const menu=el("historySortMenu"),trigger=el("historySortTrigger"),label=el("historySortLabel");if(!menu||!trigger||!label)return;const selected=historySortOptions.find(([value])=>value===listeningHistorySort)||historySortOptions[0];label.textContent=selected[1];menu.replaceChildren();historySortOptions.forEach(([value,text])=>{const option=document.createElement("button");option.type="button";option.className="history-sort-option"+(value===listeningHistorySort?" is-selected":"");option.setAttribute("role","option");option.setAttribute("aria-selected",String(value===listeningHistorySort));option.textContent=text;option.addEventListener("click",()=>{listeningHistorySort=value;renderHistorySort();menu.hidden=true;trigger.setAttribute("aria-expanded","false");renderFilteredListeningHistory();});menu.append(option);});}
el("historySortTrigger")?.addEventListener("click",()=>{const menu=el("historySortMenu"),trigger=el("historySortTrigger");menu.hidden=!menu.hidden;trigger.setAttribute("aria-expanded",String(!menu.hidden));});
document.addEventListener("click",event=>{const wrap=el("historySortControl");if(wrap&&!wrap.contains(event.target)){el("historySortMenu").hidden=true;el("historySortTrigger").setAttribute("aria-expanded","false");}});
document.addEventListener("keydown",event=>{if(event.key==="Escape"&&el("historySortMenu")&&!el("historySortMenu").hidden){el("historySortMenu").hidden=true;el("historySortTrigger").setAttribute("aria-expanded","false");el("historySortTrigger").focus();}});
renderHistorySort();
function renderListeningStats(items){
  const valid=Array.isArray(items)?items:[];
  const unique=new Set(valid.map(x=>(String(x.title||"").trim()+"|"+String(x.artist||"").trim()).toLocaleLowerCase("ru-RU")));
  const artists=new Map(),tracks=new Map();let seconds=0;
  valid.forEach(x=>{const artist=String(x.artist||"Неизвестный исполнитель").trim();artists.set(artist,(artists.get(artist)||0)+1);const key=(String(x.title||"")+"|"+artist).toLocaleLowerCase("ru-RU");const item=tracks.get(key)||{title:String(x.title||"Без названия"),artist,count:0};item.count++;tracks.set(key,item);seconds+=Math.max(0,Math.min(86400,Number(x.duration)||0));});
  const set=(id,value)=>{const node=el(id);if(node)node.textContent=String(value);};
  set("statsTotal",valid.length);set("statsUnique",unique.size);set("statsArtists",artists.size);
  const hours=Math.floor(seconds/3600),minutes=Math.floor(seconds%3600/60);set("statsTime",hours?hours+" ч "+minutes+" мин":minutes+" мин");
  const render=(id,rows)=>{const root=el(id);if(!root)return;root.replaceChildren();if(!rows.length){const p=document.createElement("p");p.className="insight-empty";p.textContent="Пока недостаточно данных";root.append(p);return;}const max=rows[0].count;rows.slice(0,5).forEach((row,index)=>{const item=document.createElement("div");item.className="insight-bar-row";const label=document.createElement("div");label.className="insight-bar-label";const name=document.createElement("strong");name.textContent=row.name;const count=document.createElement("small");count.textContent=row.count+" раз";label.append(name,count);const track=document.createElement("div");track.className="insight-bar-track";const fill=document.createElement("i");fill.style.width=Math.max(8,row.count/max*100)+"%";fill.style.setProperty("--rank",String(index));track.append(fill);item.append(label,track);root.append(item);});};
  render("statsTopArtists",[...artists].map(([name,count])=>({name,count})).sort((a,b)=>b.count-a.count||a.name.localeCompare(b.name,"ru")));
  render("statsTopTracks",[...tracks.values()].map(x=>({name:x.title+" · "+x.artist,count:x.count})).sort((a,b)=>b.count-a.count||a.name.localeCompare(b.name,"ru")));
}
function updateAmbientVisualizer(playing){const node=el("overviewVisualizer");if(!node)return;node.dataset.state=playing===true?"playing":playing===false?"paused":"idle";const label=el("visualizerState");if(label)label.textContent=playing===true?"ВОСПРОИЗВЕДЕНИЕ":playing===false?"ПАУЗА":"ОЖИДАНИЕ";}

function loadListeningHistory(){
  if(!backend)return;
  el("historyStatus").textContent="Загружаем историю…";
  try{
    backend.getListeningHistory((raw)=>renderListeningHistory(raw));
  }catch(error){
    console.warn("Не удалось запросить историю прослушиваний.",error);
    el("historyStatus").textContent="Не удалось загрузить историю прослушиваний.";
  }
}
el("historyRefresh")?.addEventListener("click",loadListeningHistory);
el("historyClear")?.addEventListener("click",()=>{
  if(!backend||!window.confirm("Очистить всю историю прослушиваний? Это действие нельзя отменить."))return;
  try{
    backend.clearListeningHistory((raw)=>{
      let result;
      try{result=typeof raw==="string"?JSON.parse(raw):raw;}catch{result={ok:false};}
      if(result?.ok){loadListeningHistory();toast("История прослушиваний очищена.");}
      else toast(result?.error||"Не удалось очистить историю.");
    });
  }catch(error){
    console.warn("Не удалось очистить историю прослушиваний.",error);
    toast("Не удалось очистить историю.");
  }
});
function applyKaraokePreferences(){document.documentElement.style.setProperty("--karaoke-font-scale",String(lyricsFontScale));const button=el("lyricsAutoScrollToggle");if(button){button.setAttribute("aria-pressed",String(lyricsAutoScroll));button.classList.toggle("is-active",lyricsAutoScroll);button.title=lyricsAutoScroll?"Автопрокрутка включена":"Автопрокрутка выключена";}}
el("lyricsFontDown")?.addEventListener("click",()=>{lyricsFontScale=Math.max(.75,Math.round((lyricsFontScale-.1)*100)/100);applyKaraokePreferences();});
el("lyricsFontUp")?.addEventListener("click",()=>{lyricsFontScale=Math.min(1.5,Math.round((lyricsFontScale+.1)*100)/100);applyKaraokePreferences();});
el("lyricsAutoScrollToggle")?.addEventListener("click",()=>{lyricsAutoScroll=!lyricsAutoScroll;applyKaraokePreferences();if(lyricsAutoScroll)renderLyricsAtPosition(estimatedPlaybackPosition(),true);});
applyKaraokePreferences();

function libraryItemCover(item) { return String(item.cover || "").replace(/^http:\/\//i, "https://"); }

function requestLibraryCover(image, item) {
  if (item?.kind === "artist" && !item.cover) {
    const cached = artistProfileCache.get(artistIdentity(item));
    if (cached?.cover) {
      Object.assign(item, cached);
      requestLibraryCover(image, { ...item, kind: "artist", cover: cached.cover });
    } else {
      requestArtistProfile(item);
    }
    return;
  }
  const coverUri = libraryItemCover(item);
  if (item.kind === "artist") image.dataset.artistPhotoUrl = coverUri;
  const requestId = `library-cover-${++libraryCoverSequence}`;
  libraryCoverRequests.set(requestId, { image, item: item.kind === "artist" ? { ...item, cover: coverUri } : item, source: item.cover ? "direct" : (item.kind === "album" ? "album" : "fallback") });
  if (item.kind === "album") {
    if (item.cover) backend.loadCover(requestId, libraryItemCover(item));
    else if (item.id && backend.loadAlbumCover) backend.loadAlbumCover(requestId, String(item.id));
    else image.parentElement?.classList.add("no-cover");
    return;
  }
  if (item.cover) { backend.loadCover(requestId, libraryItemCover(item)); return; }
  backend.resolveCover(requestId, String(item.title || ""), String(item.artist || ""), String(item.album || ""), "", "", "");
}
function renderMusicLibrary(raw) {
  let result; try { result = typeof raw === "string" ? JSON.parse(raw) : raw; } catch { result = null; }
  el("likedLibraryRefresh")?.classList.remove("is-loading");
  if (!result || !result.ok) {
    el("likedSyncStatus").textContent = result?.error || "Не удалось загрузить любимые треки.";
    el("likedTracksGrid").innerHTML = '<div class="empty-state">Музыкальная библиотека временно недоступна. Попробуй синхронизировать ещё раз.</div>';
    el("likedArtistsGrid").innerHTML = '<div class="empty-state">Не удалось загрузить исполнителей.</div>'; el("likedDislikedTracksGrid").innerHTML = '<div class="empty-state">Не удалось загрузить дизлайки.</div>'; return;
  }
  musicLibrary=result; feedbackQueue.forEach(operation => applyFeedbackToLibrary(musicLibrary, operation)); renderLikedPage(); if(activeArtistProfile)renderArtistProfile(activeArtistProfile); renderTrackFeedback();
}
function artistNameParts(value) {
  return [...new Set(String(value || "").replace(/\s+(?:feat(?:uring)?\.?|ft\.?|with|x|×|&)\s+/gi, ",").split(",").map(name => name.trim()).filter(Boolean))];
}
function artistIdentity(artist) {
  const id = String(artist?.id || "").trim();
  return id ? "id:" + id : "name:" + String(artist?.name || "").trim().toLocaleLowerCase("ru-RU");
}
function artistByName(name, track = null) {
  const clean = String(name || "").trim();
  if (!clean) return null;
  const names = artistNameParts(track?.artist || "");
  const index = names.findIndex(value => value.toLocaleLowerCase("ru-RU") === clean.toLocaleLowerCase("ru-RU"));
  const id = String(track?.artistIds?.[index] || "").trim();
  return (musicLibrary?.artists || []).find(item => (id && String(item.id || "") === id) || String(item.name || "").trim().toLocaleLowerCase("ru-RU") === clean.toLocaleLowerCase("ru-RU")) || { id, name: clean, cover: "", kind: "artist", trackCount: 0 };
}
function artistEntriesFromTrack(value, track = null) {
  const names = artistNameParts(value), ids = Array.isArray(track?.artistIds) ? track.artistIds : [];
  return names.map((name, index) => artistByName(name, track) || { id: String(ids[index] || ""), name, cover: "", kind: "artist" });
}
function requestArtistProfile(artist, retry = false) {
  if (!artist?.name) return;
  const identity = artistIdentity(artist), cached = artistProfileCache.get(identity);
  if (!retry && cached) { Object.assign(artist, cached); if (activeArtistProfile && artistIdentity(activeArtistProfile) === identity) { activeArtistProfile = artist; renderArtistProfile(artist); } return; }
  if ([...artistProfileRequests.values()].some(entry => entry.identity === identity)) return;
  if (!backend) { el("artistProfileStatus").textContent = "Профиль доступен после подключения приложения к Яндекс Музыке."; return; }
  const requestId = "artist-profile-" + (++libraryCoverSequence);
  artistProfileRequests.set(requestId, { artist, identity });
  el("artistProfileStatus").textContent = "Загружаем фотографии, дискографию и популярные треки…";
  el("artistProfileRetry").hidden = true;
  backend.loadArtistProfile(requestId, String(artist.id || ""), String(artist.name || ""));
}
function renderArtistProfileResult(raw) {
  let result; try { result = typeof raw === "string" ? JSON.parse(raw) : raw; } catch { return; }
  const pending = artistProfileRequests.get(result?.requestId);
  if (!pending) return;
  artistProfileRequests.delete(result.requestId);
  if (!result.ok || !result.artist) {
    if (activeArtistProfile && artistIdentity(activeArtistProfile) === pending.identity) {
      el("artistProfileStatus").textContent = result?.error || "Не удалось загрузить профиль исполнителя.";
      el("artistProfileRetry").hidden = false;
    }
    return;
  }
  const profile = { ...pending.artist, ...result.artist, kind: "artist", profileLoaded: true,
    profileAlbums: Array.isArray(result.albums) ? result.albums : [],
    profileAlsoAlbums: Array.isArray(result.alsoAlbums) ? result.alsoAlbums : [],
    profileTopTracks: Array.isArray(result.topTracks) ? result.topTracks : [],
    profileAllTracks: Array.isArray(result.allTracks) ? result.allTracks : (Array.isArray(result.topTracks) ? result.topTracks : []),
    profileAlsoTracks: Array.isArray(result.alsoTracks) ? result.alsoTracks : [],
    profilePlaylistsWithArtist: Array.isArray(result.playlistsWithArtist) ? result.playlistsWithArtist : [],
    profileFreshRelease: result.freshRelease && typeof result.freshRelease === "object" ? result.freshRelease : null,
    profileCatalogComplete: result.catalogComplete === true,
    profileSectionErrors: Array.isArray(result.sectionErrors) ? result.sectionErrors : [] };
  Object.assign(pending.artist, profile);
  artistProfileCache.set(artistIdentity(profile), profile);
  artistProfileCache.set(pending.identity, profile);
  if (activeArtistProfile && (artistIdentity(activeArtistProfile) === pending.identity ||
    String(activeArtistProfile.name || "").toLocaleLowerCase("ru-RU") === String(profile.name || "").toLocaleLowerCase("ru-RU"))) {
    activeArtistProfile = pending.artist;
    renderArtistProfile(activeArtistProfile);
  }
  document.querySelectorAll(".artist-card[data-artist-name]").forEach(card => {
    if (card.dataset.artistName !== profile.name) return;
    const image = card.querySelector("img");
    if (image && profile.cover) requestArtistPortrait(image, profile.cover, profile);
  });
}
const artistLinkRenderCache = new WeakMap();
function makeArtistLinks(element, value, track = null) {
  if (!element) return;
  const raw = String(value || "").trim();
  const renderKey = raw + "\\u0000" + (track ? trackSignature(track) : "");
  if (artistLinkRenderCache.get(element) === renderKey) return;
  artistLinkRenderCache.set(element, renderKey);
  if (!raw || /^(исполнитель не указан|исполнитель не передан станцией|яндекс станция|попроси алису|можно попросить алису)/i.test(raw)) {
    element.textContent = raw;
    return;
  }
  const artists = artistEntriesFromTrack(raw, track);
  element.replaceChildren();
  if (!artists.length) { element.textContent = String(value || ""); return; }
  if (artists.length === 1) {
    const button = document.createElement("button");
    button.type = "button"; button.className = "artist-name-link";
    button.dataset.artistName = artists[0].name; button.textContent = artists[0].name;
    button.addEventListener("click", event => { event.stopPropagation(); openArtistProfile(artists[0]); });
    element.append(button); return;
  }
  const button = document.createElement("button");
  button.type = "button"; button.className = "artist-credit-trigger";
  button.textContent = artists.map(item => item.name).join(" · ");
  button.setAttribute("aria-haspopup", "dialog");
  button.setAttribute("aria-label", "Выбрать исполнителя: " + button.textContent);
  button.addEventListener("click", event => { event.stopPropagation(); openArtistPicker(artists, button); });
  element.append(button);
}
function openArtistPicker(artists, trigger = null) {
  const options = el("artistPickerOptions");
  if (!options) return;
  options.replaceChildren(); artistPickerReturnFocus = trigger || document.activeElement;
  artists.forEach(artist => {
    const choice = document.createElement("button"); choice.type = "button"; choice.className = "artist-picker-option";
    const avatar = document.createElement("span"); avatar.className = "artist-picker-avatar";
    avatar.textContent = String(artist.name || "♪").trim().slice(0, 1).toUpperCase();
    if (artist.cover) { const image = document.createElement("img"); image.alt = ""; image.loading = "lazy"; avatar.append(image); requestLibraryCover(image, { ...artist, kind: "artist" }); }
    const copy = document.createElement("span"); copy.className = "artist-picker-option-copy";
    const name = document.createElement("strong"); name.textContent = artist.name;
    const hint = document.createElement("small"); hint.textContent = "Открыть профиль исполнителя";
    copy.append(name, hint);
    const arrow = document.createElement("span"); arrow.className = "artist-picker-option-arrow"; arrow.textContent = "›";
    choice.append(avatar, copy, arrow);
    choice.addEventListener("click", () => { const returnFocus = artistPickerReturnFocus; closeArtistPicker(false); openArtistProfile(artist, returnFocus); });
    options.append(choice);
  });
  const overlay = el("artistPickerOverlay"); overlay.hidden = false; overlay.setAttribute("aria-hidden", "false");
  document.body.classList.add("artist-picker-open"); options.querySelector("button")?.focus();
}
function closeArtistPicker(restoreFocus = true) {
  const overlay = el("artistPickerOverlay");
  if (!overlay || overlay.hidden) return;
  overlay.hidden = true; overlay.setAttribute("aria-hidden", "true"); document.body.classList.remove("artist-picker-open");
  if (restoreFocus && artistPickerReturnFocus?.isConnected) artistPickerReturnFocus.focus();
  artistPickerReturnFocus = null;
}
function artistTracksForProfile(artist) {
  const tracks = musicLibrary?.likedTracks || [], id = String(artist?.id || ""), name = String(artist?.name || "").toLocaleLowerCase("ru-RU");
  return tracks.filter(track => {
    const ids = Array.isArray(track.artistIds) ? track.artistIds.map(String) : [];
    return (id && ids.includes(id)) || artistNameParts(track.artist).some(value => value.toLocaleLowerCase("ru-RU") === name);
  });
}
function renderArtistAlbumCards(container, albums, artist) {
  if (!container) return;
  container.replaceChildren();
  if (!albums.length) { const empty = document.createElement("div"); empty.className = "artist-profile-empty"; empty.textContent = "Пока нет доступных релизов в каталоге."; container.append(empty); return; }
  albums.forEach(album => {
    const card = document.createElement("button"); card.type = "button"; card.className = "artist-profile-album";
    const cover = createLibraryCover({ ...album, kind: "album" }, "artist-profile-album-cover");
    const copy = document.createElement("span"); copy.className = "artist-profile-album-copy";
    const title = document.createElement("strong"); title.textContent = album.title || "Без названия";
    const meta = document.createElement("small"); meta.textContent = [album.year, album.type, album.trackCount ? album.trackCount + " треков" : ""].filter(Boolean).join(" · ") || "Релиз";
    copy.append(title, meta);
    const play = document.createElement("span"); play.className = "artist-profile-album-play"; play.textContent = "▶";
    card.append(cover, copy, play);
    card.addEventListener("click", () => {
      if (!backend || !selected || !authConnected || !selectedDevice()?.online) { toast("Выбери доступную станцию и подключи аккаунт Яндекса."); return; }
      backend.playLibraryItem(selected, "album", String(album.id || ""), String(album.title || ""), String(album.artist || artist.name));
    });
    container.append(card);
  });
}
function renderArtistPlaylistMatches(container, playlists) {
  if (!container) return;
  container.replaceChildren();
  if (!Array.isArray(playlists) || !playlists.length) {
    const empty = document.createElement("div");
    empty.className = "empty-state";
    empty.textContent = "В твоих плейлистах пока не найдено треков этого исполнителя.";
    container.append(empty);
    return;
  }
  playlists.forEach(playlist => {
    const card = document.createElement("article");
    card.className = "artist-playlist-match";
    const cover = createLibraryCover({ ...playlist, kind: "playlist" }, "artist-playlist-match-cover");
    const copy = document.createElement("div");
    copy.className = "artist-playlist-match-copy";
    const title = document.createElement("strong");
    title.textContent = playlist.title || "Плейлист";
    const meta = document.createElement("span");
    meta.textContent = (Number(playlist.artistTrackCount) || 0) + " треков исполнителя";
    copy.append(title, meta);
    const tracks = document.createElement("div");
    tracks.className = "artist-playlist-match-tracks";
    (playlist.matchedTracks || []).slice(0, 5).forEach(track => {
      const line = document.createElement("span");
      line.textContent = track.title || "Трек";
      tracks.append(line);
    });
    card.append(cover, copy, tracks);
    card.addEventListener("click", () => {
      if (!backend) return;
      backend.loadPlaylistTracks(String(playlist.id || ""), String(playlist.ownerId || ""));
    });
    container.append(card);
  });
}
function setArtistProfileTab(tab = "overview") {
  const valid = ["overview", "tracks", "albums", "featured", "collection", "playlists"];
  const active = valid.includes(tab) ? tab : "overview";
  document.querySelectorAll("[data-artist-tab]").forEach(button => {
    const selected = button.dataset.artistTab === active;
    button.classList.toggle("is-active", selected);
    button.setAttribute("aria-selected", String(selected));
  });
  document.querySelectorAll("[data-artist-panel]").forEach(panel => {
    const panelName = panel.dataset.artistPanel;
    panel.hidden = active !== "overview" && panelName !== active;
    if (active === "overview") panel.hidden = panelName === "featured" || panelName === "collection";
  });
  const spotlight = el("artistProfileSpotlight");
  if (spotlight) spotlight.hidden = active !== "overview";
  const about = document.querySelector(".artist-profile-about");
  if (about) about.hidden = active !== "overview";
  const fullTrackCatalog = el("artistProfileAllTracksWrap");
  if (fullTrackCatalog) fullTrackCatalog.hidden = active !== "tracks";
}
document.querySelectorAll("[data-artist-tab]").forEach(button => {
  button.addEventListener("click", () => setArtistProfileTab(button.dataset.artistTab));
});
function renderArtistProfileSpotlight(albums, artist) {
  const body = el("artistProfileSpotlightBody");
  if (!body) return;
  body.replaceChildren();
  const album = albums?.[0];
  if (!album) {
    const placeholder = document.createElement("div");
    placeholder.className = "artist-profile-spotlight-placeholder";
    placeholder.textContent = "Новый релиз появится здесь после загрузки каталога.";
    body.append(placeholder);
    return;
  }
  const cover = createLibraryCover({ ...album, kind: "album" }, "artist-profile-spotlight-cover");
  const copy = document.createElement("div");
  copy.className = "artist-profile-spotlight-copy";
  const title = document.createElement("strong");
  title.textContent = album.title || "Последний релиз";
  const meta = document.createElement("span");
  meta.textContent = [album.year, album.type, album.trackCount ? album.trackCount + " треков" : ""].filter(Boolean).join(" · ") || "Релиз в каталоге";
  const play = document.createElement("button");
  play.type = "button";
  play.className = "artist-profile-spotlight-play";
  play.setAttribute("aria-label", "Воспроизвести альбом " + title.textContent);
  play.innerHTML = '<svg><use href="#i-play"/></svg>';
  play.addEventListener("click", () => {
    if (!backend || !selected || !authConnected || !selectedDevice()?.online) {
      toast("Выбери доступную станцию и подключи аккаунт Яндекса.");
      return;
    }
    backend.playLibraryItem(selected, "album", String(album.id || ""), String(album.title || ""), String(album.artist || artist.name));
  });
  copy.append(title, meta);
  body.append(cover, copy, play);
}
const artistPhotoIndexes = new Map();
function requestArtistPortrait(image, photoUrl, artist) {
  const uri = String(photoUrl || "").replace(/^http:\/\//i, "https://");
  if (!image || !uri) return;
  if (image.dataset.artistPhotoUrl === uri && (!image.complete || image.naturalWidth > 0)) return;
  image.dataset.artistPhotoUrl = uri;
  image.classList.add("is-switching");
  requestLibraryCover(image, { ...artist, cover: uri, kind: "artist", artist: artist?.name || "" });
}

function renderArtistPhotoControls(cover, photos, artist) {
  cover.querySelectorAll(".artist-photo-controls, .artist-photo-thumbnails").forEach(node => node.remove());
  if (!photos || photos.length < 2) return;
  let index = Math.min(photos.length - 1, artistPhotoIndexes.get(artistIdentity(artist)) || 0);
  const image = cover.querySelector("img");
  const controls = document.createElement("div");
  controls.className = "artist-photo-controls";
  const selectPhoto = nextIndex => {
    index = (nextIndex + photos.length) % photos.length;
    artistPhotoIndexes.set(artistIdentity(artist), index);
    if (image) requestArtistPortrait(image, photos[index], artist);
    controls.querySelector(".artist-photo-count").textContent = (index + 1) + " / " + photos.length;
    thumbnails.querySelectorAll("button").forEach((button, i) => {
      button.classList.toggle("is-active", i === index);
      button.setAttribute("aria-pressed", String(i === index));
    });
  };
  const makeArrow = (direction, label) => {
    const button = document.createElement("button");
    button.type = "button"; button.className = "artist-photo-arrow " + direction;
    button.setAttribute("aria-label", label); button.textContent = direction === "previous" ? "‹" : "›";
    button.addEventListener("click", event => {
      event.preventDefault(); event.stopPropagation();
      selectPhoto(index + (direction === "next" ? 1 : -1));
    });
    return button;
  };
  const count = document.createElement("span");
  count.className = "artist-photo-count";
  count.textContent = (index + 1) + " / " + photos.length;
  controls.append(makeArrow("previous", "Предыдущее фото"), count, makeArrow("next", "Следующее фото"));
  const thumbnails = document.createElement("div");
  thumbnails.className = "artist-photo-thumbnails";
  photos.forEach((url, photoIndex) => {
    const button = document.createElement("button");
    button.type = "button"; button.className = "artist-photo-thumbnail" + (photoIndex === index ? " is-active" : "");
    button.setAttribute("aria-label", "Показать фото " + (photoIndex + 1));
    button.setAttribute("aria-pressed", String(photoIndex === index));
    const thumb = document.createElement("img"); thumb.alt = ""; thumb.loading = "lazy"; thumb.decoding = "async";
    button.append(thumb);
    button.addEventListener("click", event => { event.preventDefault(); event.stopPropagation(); selectPhoto(photoIndex); });
    thumbnails.append(button);
    requestArtistPortrait(thumb, url, artist);
  });
  cover.append(controls, thumbnails);
  if (!cover.dataset.photoSwipeBound) {
    cover.dataset.photoSwipeBound = "1";
    let startX = 0, startY = 0;
    cover.addEventListener("pointerdown", event => {
      if (event.pointerType === "mouse" && event.button !== 0) return;
      startX = event.clientX; startY = event.clientY;
    }, { passive: true });
    cover.addEventListener("pointerup", event => {
      if (!photos || photos.length < 2) return;
      const dx = event.clientX - startX, dy = event.clientY - startY;
      if (Math.abs(dx) < 48 || Math.abs(dx) < Math.abs(dy) * 1.25) return;
      event.preventDefault();
      cover._artistPhotoSwipe?.(dx < 0 ? 1 : -1);
    });
  }
  cover._artistPhotoSwipe = delta => {
    const current = artistPhotoIndexes.get(artistIdentity(artist)) || 0;
    selectPhoto(current + delta);
  };
}
function renderArtistProfile(artist) {
  if (!artist) return;
  el("artistProfileName").textContent = artist.name || "Исполнитель";
  const saved = artistTracksForProfile(artist), counts = artist.counts || {};
  const albums = artist.profileAlbums || [], alsoAlbums = artist.profileAlsoAlbums || [];
  const topTracks = artist.profileTopTracks || [];
  const allTracks = artist.profileAllTracks || topTracks;
  const alsoTracks = artist.profileAlsoTracks || [];
  const totalAlbums = Math.max(Number(counts.directAlbums) || 0, albums.length);
  el("artistProfileMeta").textContent = [
    Number(counts.tracks) > 0 ? Number(counts.tracks).toLocaleString("ru-RU") + " треков" : "",
    totalAlbums > 0 ? totalAlbums.toLocaleString("ru-RU") + " релизов" : "",
    saved.length ? saved.length + " в твоей коллекции" : "",
  ].filter(Boolean).join("  ·  ") || "Профиль исполнителя в Яндекс Музыке";
  el("artistProfileStatTracks").textContent = Number(counts.tracks) > 0 ? Number(counts.tracks).toLocaleString("ru-RU") : topTracks.length ? String(topTracks.length) : "—";
  el("artistProfileStatAlbums").textContent = totalAlbums ? totalAlbums.toLocaleString("ru-RU") : albums.length ? String(albums.length) : "—";
  el("artistProfileStatSaved").textContent = saved.length.toLocaleString("ru-RU");
  const cover = el("artistProfileCover");
  const photos = Array.isArray(artist.photos) ? artist.photos.filter(value => typeof value === "string" && /^https:\/\//i.test(value)) : [];
  const photoList = photos.length ? photos : (artist.cover && /^https:\/\//i.test(artist.cover) ? [artist.cover] : []);
  if (!cover.querySelector("img") || cover.dataset.artistIdentity !== artistIdentity(artist)) {
    cover.replaceChildren();
    const fallback = document.createElement("span"); fallback.textContent = "♪"; cover.append(fallback);
    const image = document.createElement("img");
    image.alt = artist.name || "Фото исполнителя"; image.loading = "eager"; image.decoding = "async"; image.classList.add("artist-profile-portrait");
    image.dataset.artistIdentity = artistIdentity(artist);
    cover.append(image);
    cover.dataset.artistIdentity = artistIdentity(artist);
  }
  const portrait = cover.querySelector("img");
  const photoKey = artistIdentity(artist);
  if (!artistPhotoIndexes.has(photoKey)) artistPhotoIndexes.set(photoKey, 0);
  const photoIndex = photoList.length ? Math.min(artistPhotoIndexes.get(photoKey) || 0, photoList.length - 1) : 0;
  const selectedPhoto = photoList[photoIndex] || "";
  if (selectedPhoto) requestArtistPortrait(portrait, selectedPhoto, artist);
  else {
    portrait.removeAttribute("src");
    portrait.dataset.artistPhotoUrl = "";
    cover.classList.add("no-cover");
  }
  renderArtistPhotoControls(cover, photoList, artist);
  const bio = el("artistProfileBio");
  bio.textContent = String(artist.description || "").trim() || "Подробная информация об исполнителе пока недоступна.";
  const genres = el("artistProfileGenres"); genres.replaceChildren();
  (artist.genres || []).forEach(value => {
    const chip = document.createElement("span"); chip.className = "artist-profile-genre"; chip.textContent = value; genres.append(chip);
  });
  genres.hidden = !genres.childElementCount;
  el("artistProfilePlay").disabled = !authConnected || !selectedDevice()?.online;
  renderLikedTrackList(el("artistProfileTopTracks"), topTracks, "Популярные треки пока не удалось загрузить.");
  renderLikedTrackList(el("artistProfileAllTracks"), allTracks, "Полный список треков пока недоступен.");
  renderArtistAlbumCards(el("artistProfileAlbums"), albums, artist);
  renderArtistAlbumCards(el("artistProfileAlsoAlbums"), alsoAlbums, artist);
  renderLikedTrackList(el("artistProfileAlsoTracks"), alsoTracks, "Совместные треки пока не удалось загрузить.");
  renderLikedTrackList(el("artistProfileSavedTracks"), saved, "В твоей коллекции пока нет треков этого исполнителя.");
  renderArtistPlaylistMatches(el("artistProfilePlaylists"), artist.profilePlaylistsWithArtist || []);
  renderArtistProfileSpotlight(artist.profileFreshRelease ? [artist.profileFreshRelease] : albums, artist);
  if (artist.profileLoaded) {
    const hasCatalog = allTracks.length || topTracks.length || albums.length || alsoAlbums.length || alsoTracks.length;
    const missing = [];
    const expectedTracks = Number(counts.tracks) || 0;
    const expectedAlbums = Number(counts.directAlbums) || 0;
    const expectedFeatures = Number(counts.alsoAlbums) || 0;
    if (!allTracks.length && expectedTracks > 0) missing.push("полный список треков");
    if (!albums.length && expectedAlbums > 0) missing.push("дискография");
    if (!alsoAlbums.length && expectedFeatures > 0) missing.push("совместные релизы");
    if (!artist.profileCatalogComplete || artist.profileSectionErrors?.length) missing.push("часть данных каталога");
    el("artistProfileStatus").textContent = hasCatalog
      ? (missing.length ? "Каталог загружен частично: " + [...new Set(missing)].join(", ") + "." : "Каталог Яндекс Музыки загружен полностью.")
      : "Яндекс Музыка не вернула каталог. Проверь подключение аккаунта и повтори загрузку.";
    el("artistProfileRetry").hidden = missing.length === 0;
  }
}
function openArtistProfile(artist, returnFocus = null) {
  if (!artist?.name) return;
  if (returnFocus || !activeArtistProfile) artistProfileReturnFocus = returnFocus || document.activeElement;
  activeArtistProfile = artist;
  setArtistProfileTab("overview");
  const overlay = el("artistProfileOverlay"); overlay.hidden = false; overlay.setAttribute("aria-hidden", "false");
  document.body.classList.add("artist-profile-open");
  el("artistProfileName").textContent = artist.name;
  el("artistProfileMeta").textContent = "Подготавливаем профиль исполнителя…";
  el("artistProfileStatus").textContent = "Загружаем фотографии, дискографию и популярные треки…";
  el("artistProfileRetry").hidden = true;
  renderArtistProfile(artist); requestArtistProfile(artist); el("artistProfileClose").focus();
}
function closeArtistProfile(restoreFocus = true) {
  const overlay = el("artistProfileOverlay");
  if (!overlay || overlay.hidden) return;
  overlay.hidden = true; overlay.setAttribute("aria-hidden", "true"); document.body.classList.remove("artist-profile-open");
  activeArtistProfile = null;
  if (restoreFocus && artistProfileReturnFocus?.isConnected) artistProfileReturnFocus.focus();
  artistProfileReturnFocus = null;
}
el("artistProfileClose")?.addEventListener("click", () => closeArtistProfile());
el("artistProfileOverlay")?.addEventListener("click", event => {
  if (event.target === el("artistProfileOverlay") || event.target.matches("[data-artist-profile-close]")) closeArtistProfile();
});
el("artistPickerOverlay")?.addEventListener("click", event => {
  if (event.target === el("artistPickerOverlay") || event.target.matches("[data-artist-picker-close]")) closeArtistPicker();
});
el("artistProfileRetry")?.addEventListener("click", () => { if (activeArtistProfile) requestArtistProfile(activeArtistProfile, true); });
el("artistProfilePlay")?.addEventListener("click", () => { if (activeArtistProfile) sendStationMusicCommand("Включи исполнителя " + activeArtistProfile.name); });
document.addEventListener("keydown", event => { if (event.key !== "Escape") return; if (!el("artistPickerOverlay").hidden) closeArtistPicker(); else closeArtistProfile(); });
function createLibraryCover(item,className="library-cover") {
  const box=document.createElement("div");box.className=className+(item.cover?"":" no-cover");
  if(item.cover||item.kind==="track"||item.kind==="album"||item.kind==="artist"){
    const img=document.createElement("img");img.loading="lazy";img.decoding="async";img.alt=item.kind==="artist"?(item.name||"Исполнитель"):"";
    img.onerror=()=>{if(item.kind==="artist"){box.classList.add("no-cover");img.classList.add("is-unavailable");return;}img.remove();box.classList.add("no-cover");};
    img.onload=()=>{if(img.naturalWidth>0){box.classList.remove("no-cover");img.classList.remove("is-unavailable");}};
    box.append(img);
    const coverItem=item.kind==="artist"?{...item,artist:item.name}:item;
    if(backend){if(libraryCoverObserver){libraryCoverItems.set(img,coverItem);libraryCoverObserver.observe(img);}else requestLibraryCover(img,coverItem);}
  }else{const fallback=document.createElement("span");fallback.textContent=(item.name||item.title||"♪").trim().slice(0,1).toUpperCase();box.append(fallback);}
  return box;
}
function createLibraryFeedbackButton(item, kind) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "library-card-feedback " + (kind === "like" ? "like-feedback" : "dislike-feedback");
  const active = (kind === "like" ? musicLibrary?.likedTracks : musicLibrary?.dislikedTracks) || [];
  const selected = active.some(entry => feedbackTrackMatches(entry, item));
  button.classList.toggle("selected", selected);
  button.setAttribute("aria-pressed", String(selected));
  button.setAttribute("aria-label", kind === "like" ? (selected ? "Убрать лайк" : "Поставить лайк") : (selected ? "Снять дизлайк" : "Дизлайк"));
  button.title = button.getAttribute("aria-label");
  button.innerHTML = kind === "like"
    ? '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1.1-1.1a5.5 5.5 0 0 0-7.8 7.8l1.1 1.1L12 21l7.8-7.5 1.1-1.1a5.5 5.5 0 0 0-.1-7.8Z"/></svg>'
    : '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M17 14V2"/><path d="M9 18.12 10 14H4.17a2 2 0 0 1-1.92-2.56l2.33-8A2 2 0 0 1 6.5 2h8.26a2 2 0 0 1 1.6.8L20 7.5V14l-3.64 5.46A2 2 0 0 1 14.7 20h-3.25A2.5 2.5 0 0 1 9 17.5v.62Z"/></svg>';
  button.disabled = !authConnected;
  button.addEventListener("click", event => {
    event.stopPropagation();
    enqueueTrackFeedback(item, kind, null, button);
  });
  return button;
}
function openArtistFromTrack(name,track){const artist=artistByName(name,track);if(artist)openArtistProfile(artist);}
let activePlaylistDetail=false;
let activePlaylistContext=null;
function ensurePlaylistDetailDialog(){
  const overlay=el("likedPlaylistDetailOverlay");
  if(!overlay){ throw new Error("Playlist detail dialog markup is missing."); }
  // Keep the modal at document level, exactly like the album dialog. A nested
  // fixed element inherits transformed/stacking ancestors and can sit behind
  // the sticky library tabs or be clipped by the library surface.
  if(overlay.parentElement!==document.body)document.body.append(overlay);
  const back=el("likedPlaylistModalBack");
  if(back&&!back.dataset.bound){
    back.dataset.bound="true";
    back.addEventListener("click",event=>{event.preventDefault();event.stopPropagation();closePlaylistDetail();});
  }
  if(!overlay.dataset.bound){
    overlay.dataset.bound="true";
    overlay.addEventListener("click",event=>{if(event.target===overlay)closePlaylistDetail();});
  }
  return overlay;
}
function closePlaylistDetail(){
  const overlay=el("likedPlaylistDetailOverlay");if(!overlay||overlay.hidden)return;
  overlay.hidden=true;overlay.setAttribute("aria-hidden","true");document.body.classList.remove("playlist-detail-open");activePlaylistContext=null;activePlaylistDetail=false;
}
function openPlaylistDetail(item){
  if(!authConnected){toast("Сначала подключи аккаунт Яндекса.");return;}
  activePlaylistContext={...item};activePlaylistDetail=true;
  const overlay=ensurePlaylistDetailDialog();
  el("likedPlaylistModalTitle").textContent=item.title||"Плейлист";
  el("likedPlaylistModalMeta").textContent=(Number(item.trackCount)||0)+" треков";
  const hero=el("likedPlaylistModalCover");hero.replaceChildren();
  hero.append(createLibraryCover({...item,kind:"playlist"},"playlist-detail-cover"));
  el("likedPlaylistModalTracks").innerHTML='<div class="empty-state">Загружаем треки плейлиста…</div>';
  overlay.hidden=false;overlay.setAttribute("aria-hidden","false");document.body.classList.add("playlist-detail-open");
  if(backend?.loadPlaylistTracks)backend.loadPlaylistTracks(String(item.id),String(item.ownerId));
  else el("likedPlaylistModalTracks").innerHTML='<div class="empty-state">Эта версия приложения не поддерживает просмотр плейлистов.</div>';
}
function renderLikedPlaylists(playlists){
  const grid=el("likedPlaylistsGrid");if(!grid)return;
  grid.hidden=false;grid.replaceChildren();
  if(!playlists.length){const empty=document.createElement("div");empty.className="empty-state";empty.textContent="Плейлисты из твоего аккаунта появятся здесь после синхронизации.";grid.append(empty);return;}
  for(const item of playlists){
    const card=document.createElement("button");card.type="button";card.className="library-card playlist-library-card";
    const cover=createLibraryCover({...item,kind:"playlist"},"playlist-library-cover");
    const copy=document.createElement("span");copy.className="library-card-copy";
    const title=document.createElement("strong");title.textContent=item.title||"Без названия";
    const subtitle=document.createElement("small");subtitle.textContent=(Number(item.trackCount)||0)+" треков";
    copy.append(title,subtitle);card.append(cover,copy);
    card.addEventListener("click",()=>openPlaylistDetail(item));
    grid.append(card);
  }
}
let playlistPickerTrack=null;
function openPlaylistPicker(track){
  if(!authConnected){toast("Сначала подключи аккаунт Яндекса.");return;}
  playlistPickerTrack=track;
  const overlay=el("playlistPicker"),list=el("playlistPickerList");
  if(overlay.parentElement!==document.body)document.body.append(overlay);
  el("playlistPickerTrack").textContent=(track.title||"Трек")+" · "+(track.artist||"");
  el("playlistPickerStatus").textContent="";
  list.replaceChildren();
  const playlists=Array.isArray(musicLibrary?.playlists)?musicLibrary.playlists:[];
  if(!playlists.length){const empty=document.createElement("div");empty.className="empty-state";empty.textContent="Плейлисты не найдены. Нажми «Синхронизировать» и попробуй снова.";list.append(empty);}
  else playlists.forEach(playlist=>{
    const button=document.createElement("button");button.type="button";button.className="playlist-picker-item";
    const cover=createLibraryCover({...playlist,kind:"playlist"},"playlist-picker-cover");
    const copy=document.createElement("span");copy.className="playlist-picker-copy";
    const title=document.createElement("strong");title.textContent=playlist.title||"Без названия";
    const count=document.createElement("small");count.textContent=(Number(playlist.trackCount)||0)+" треков";
    const add=document.createElement("span");add.className="playlist-picker-add";add.textContent="+";
    copy.append(title,count);button.append(cover,copy,add);
    button.addEventListener("click",()=>addTrackToSelectedPlaylist(playlist,button));list.append(button);
  });
  overlay.hidden=false;overlay.setAttribute("aria-hidden","false");document.body.classList.add("playlist-picker-open");
  overlay.style.zIndex="2400";
  el("playlistPickerClose").focus();
}
function openCurrentTrackPlaylistPicker(){
  if(!stateHasTrack(currentState)){toast("Сейчас нет трека, который можно добавить.");return;}
  const title=String(currentState.title||"").trim(),artist=String(currentState.artist||"").trim(),album=String(currentState.album||"").trim();
  const rawId=String(currentState.track_id||"");
  const known=[...(musicLibrary?.likedTracks||[]),...(musicLibrary?.dislikedTracks||[])]
    .find(item=>feedbackTrackMatches(item,{title,artist})&&item.id&&item.albumId);
  openPlaylistPicker({id:known?.id||rawId,albumId:known?.albumId||"",title,artist,album,resolveCurrent:true});
}
function renderPlaylistTracksResult(raw){
  let result;try{result=JSON.parse(raw);}catch{result={ok:false,error:"Не удалось прочитать ответ Яндекс Музыки."};}
  const grid=el("likedPlaylistModalTracks");if(!grid||!activePlaylistDetail)return;
  if(!result.ok){grid.replaceChildren();const empty=document.createElement("div");empty.className="empty-state";empty.textContent=result.error||"Не удалось загрузить треки.";grid.append(empty);return;}
  const playlist=result.playlist||{};
  activePlaylistContext={...(activePlaylistContext||{}),...playlist};
  el("likedPlaylistModalTitle").textContent=playlist.title||activePlaylistContext.title||"Плейлист";
  el("likedPlaylistModalMeta").textContent=(Number(playlist.trackCount)||Number(activePlaylistContext.trackCount)||0)+" треков";
  renderLikedTrackList(grid,result.tracks||[],"В этом плейлисте пока нет треков.");
}
document.addEventListener("keydown",event=>{if(event.key==="Escape"&&!el("likedPlaylistDetailOverlay")?.hidden){event.preventDefault();closePlaylistDetail();}});

function closePlaylistPicker(){
  const overlay=el("playlistPicker");if(!overlay||overlay.hidden)return;
  overlay.hidden=true;overlay.setAttribute("aria-hidden","true");document.body.classList.remove("playlist-picker-open");playlistPickerTrack=null;
}
function addTrackToSelectedPlaylist(playlist,button){
  if(!playlistPickerTrack||!backend)return;
  const track=playlistPickerTrack;
  document.querySelectorAll(".playlist-picker-item").forEach(item=>item.disabled=true);
  button.classList.add("is-loading");
  el("playlistPickerStatus").textContent="Добавляем трек в «"+(playlist.title||"плейлист")+"»…";
  if(track.resolveCurrent){
    backend.addCurrentTrackToPlaylist(String(playlist.id),String(playlist.ownerId),String(track.id||""),String(track.title||""),String(track.artist||""),String(track.album||""));
    return;
  }
  if(!track.id||!track.albumId){el("playlistPickerStatus").textContent="У этой композиции нет полного идентификатора каталога Яндекс Музыки.";document.querySelectorAll(".playlist-picker-item").forEach(item=>item.disabled=false);button.classList.remove("is-loading");return;}
  backend.addTrackToPlaylist(String(playlist.id),String(playlist.ownerId),String(track.id),String(track.albumId));
}
function renderPlaylistActionResult(raw){
  let result;try{result=JSON.parse(raw);}catch{result={ok:false,error:"Не удалось прочитать ответ Яндекс Музыки."};}
  document.querySelectorAll(".playlist-picker-item").forEach(item=>{item.disabled=false;item.classList.remove("is-loading");});
  if(!result.ok){el("playlistPickerStatus").textContent=result.error||"Не удалось добавить трек.";return;}
  const playlist=musicLibrary?.playlists?.find(item=>String(item.id)===String(result.playlistId));
  if(playlist&&!result.alreadyPresent)playlist.trackCount=(Number(playlist.trackCount)||0)+1;
  el("playlistPickerStatus").textContent=result.alreadyPresent?"Этот трек уже есть в плейлисте.":"Трек добавлен в плейлист.";
  if(playlist)renderLikedPlaylists(musicLibrary.playlists);
  if(activePlaylistDetail&&activePlaylistContext&&String(activePlaylistContext.id)===String(result.playlistId)){
    backend.loadPlaylistTracks(String(activePlaylistContext.id),String(activePlaylistContext.ownerId));
  }
  toast(result.alreadyPresent?"Трек уже находится в этом плейлисте.":"Добавлено в «"+(playlist?.title||"плейлист")+"». Плейлист обновлён.");
}
el("playlistPickerClose")?.addEventListener("click",closePlaylistPicker);
el("playlistPicker")?.addEventListener("click",event=>{if(event.target===el("playlistPicker"))closePlaylistPicker();});
document.addEventListener("keydown",event=>{if(event.key==="Escape"&&!el("playlistPicker")?.hidden)closePlaylistPicker();});

function renderLikedTrackList(container,tracks,emptyLabel="Здесь пока нет любимых треков.",albumId=""){
  if(!container)return;
  const oldMore=container.nextElementSibling;if(oldMore?.classList.contains("library-load-more"))oldMore.remove();
  container.replaceChildren();
  if(!tracks.length){const empty=document.createElement("div");empty.className="empty-state";empty.textContent=emptyLabel;container.append(empty);return;}
  let offset=0;const pageSize=72;
  const appendNextPage=()=>{
    const fragment=document.createDocumentFragment(),end=Math.min(offset+pageSize,tracks.length);
    for(;offset<end;offset++){const source=tracks[offset]||{},item={...source,albumId:String(source.albumId||albumId||"")},card=document.createElement("div");card.className="library-card";
      const main=document.createElement("button");main.type="button";main.className="library-card-main";main.setAttribute("aria-label","Воспроизвести "+(item.title||"трек"));
      const cover=createLibraryCover(item),copy=document.createElement("div");copy.className="library-card-copy";
      const title=document.createElement("strong");title.textContent=item.title||"Без названия";const subtitle=document.createElement("small");subtitle.className="library-card-artists";
      makeArtistLinks(subtitle, item.artist || "Исполнитель не указан", item);
      const play=document.createElement("span");play.className="library-card-play";play.textContent="▶";copy.append(title,subtitle);main.append(cover,copy,play);main.addEventListener("click",()=>playLikedTrack(item,main));
      const actions=document.createElement("div");actions.className="library-card-actions";
      const menu=document.createElement("button");menu.type="button";menu.className="library-card-more";menu.textContent="···";menu.title="Добавить в плейлист";menu.setAttribute("aria-label","Добавить «"+(item.title||"трек")+"» в плейлист");menu.disabled=!item.id||!item.albumId||!authConnected;menu.addEventListener("click",event=>{event.preventDefault();event.stopPropagation();openPlaylistPicker(item);});
      actions.append(createLibraryFeedbackButton(item,"like"),createLibraryFeedbackButton(item,"dislike"),menu);card.append(main,actions);fragment.append(card);}
    container.append(fragment);
    const previous=container.nextElementSibling;if(previous?.classList.contains("library-load-more"))previous.remove();
    if(offset<tracks.length){const more=document.createElement("button");more.type="button";more.className="button quiet library-load-more";more.textContent=`Показать ещё · ${Math.min(pageSize,tracks.length-offset)} из ${tracks.length-offset}`;more.addEventListener("click",()=>{more.remove();appendNextPage();});container.after(more);}
  };
  appendNextPage();
}
function likedArtistsFromTracks(library) {
  const map=new Map();
  for(const track of library?.likedTracks||[]){
    const names=artistNameParts(track.artist),ids=Array.isArray(track.artistIds)?track.artistIds:[];
    names.forEach((name,index)=>{
      const key=name.toLocaleLowerCase("ru-RU");
      const artist=map.get(key)||{id:String(ids[index]||""),name,cover:"",kind:"artist",trackCount:0};
      if(!artist.id&&ids[index])artist.id=String(ids[index]);
      artist.trackCount+=1;map.set(key,artist);
    });
  }
  for(const supplied of Array.isArray(library?.artists)?library.artists:[]){
    const name=String(supplied?.name||"").trim();if(!name)continue;
    const key=name.toLocaleLowerCase("ru-RU"),current=map.get(key);
    if(current)map.set(key,{...supplied,...current,id:current.id||String(supplied.id||""),cover:supplied.cover||current.cover||"",trackCount:current.trackCount||Number(supplied.trackCount)||0,kind:"artist"});
    else map.set(key,{...supplied,name,id:String(supplied.id||""),kind:"artist",trackCount:Number(supplied.trackCount)||0});
  }
  return [...map.values()].sort((a,b)=>a.name.localeCompare(b.name,"ru"));
}


let activeAlbumContext = null;
function ensureAlbumDetailDialog(){
  let overlay=el("likedAlbumDetailOverlay");
  if(!overlay){
    overlay=document.createElement("div");overlay.id="likedAlbumDetailOverlay";overlay.className="album-detail-overlay";overlay.hidden=true;
    overlay.innerHTML='<section class="album-detail-dialog" role="dialog" aria-modal="true" aria-labelledby="likedAlbumDetailTitle"><header class="album-detail-header"><button type="button" class="album-detail-back" id="likedAlbumDetailBack" aria-label="Назад к альбомам">‹</button><div class="album-detail-heading"><span class="eyebrow">АЛЬБОМ</span><h2 id="likedAlbumDetailTitle">Альбом</h2><div id="likedAlbumDetailArtist" class="album-detail-artist"></div><small id="likedAlbumDetailMeta"></small></div><div id="likedAlbumDetailCover" class="album-detail-hero-cover"></div></header><div id="likedAlbumTracksGrid" class="album-detail-tracks"><div class="empty-state">Загружаем треки альбома…</div></div></section>';
    document.body.append(overlay);
  }
  // The dialog is also rendered statically in index.html. Bind handlers in both
  // cases instead of returning early and leaving the visible back button inert.
  if(!overlay.dataset.albumDetailHandlersBound){
    overlay.addEventListener("click",event=>{if(event.target===overlay)closeAlbumDetail();});
    overlay.querySelector("#likedAlbumDetailBack")?.addEventListener("click",event=>{event.preventDefault();event.stopPropagation();closeAlbumDetail();});
    overlay.dataset.albumDetailHandlersBound="true";
  }
  return overlay;
}
function setAlbumDetailCover(album,cardCoverSource=""){
  const cover=el("likedAlbumDetailCover");if(!cover)return;
  const wanted=String(cardCoverSource||"");
  cover.classList.remove("is-empty");
  const current=cover.querySelector("img");
  if(wanted&&current?.dataset.coverSource===wanted)return;
  cover.replaceChildren();
  const frame=document.createElement("div");frame.className="album-detail-cover-image";
  const image=document.createElement("img");image.alt="Обложка альбома";image.loading="eager";image.decoding="async";
  image.onerror=()=>cover.classList.add("is-empty");
  frame.append(image);cover.append(frame);
  if(wanted){image.dataset.coverSource=wanted;image.src=wanted;return;}
  if(album?.cover){
    const requestId="album-detail-cover-"+(++libraryCoverSequence);
    libraryCoverRequests.set(requestId,{image,item:{...album,kind:"album"},source:"direct"});
    backend.loadCover(requestId,libraryItemCover(album));return;
  }
  if(album?.id&&backend?.loadAlbumCover){
    const requestId="album-detail-cover-"+(++libraryCoverSequence);
    libraryCoverRequests.set(requestId,{image,item:{...album,kind:"album"},source:"album"});
    backend.loadAlbumCover(requestId,String(album.id));return;
  }
  cover.classList.add("is-empty");
}
function closeAlbumDetail(){
  const overlay=el("likedAlbumDetailOverlay");if(!overlay||overlay.hidden)return;
  overlay.hidden=true;overlay.setAttribute("aria-hidden","true");
  document.body.classList.remove("album-detail-open");activeAlbumContext=null;
}
function openAlbumDetail(album,cardCoverSource=""){
  if(!authConnected){toast("Сначала подключи аккаунт Яндекса.");return;}
  activeAlbumContext={...album};activeAlbumContext._cardCoverSource=String(cardCoverSource||"");const overlay=ensureAlbumDetailDialog();
  el("likedAlbumDetailTitle").textContent=album.title||"Альбом";
  el("likedAlbumDetailMeta").textContent=[album.year,album.trackCount?album.trackCount+" треков":""].filter(Boolean).join(" · ")||"Альбом";
  const artist=el("likedAlbumDetailArtist");makeArtistLinks(artist,album.artist||"Исполнитель не указан",{artistIds:album.artistIds||[]});
  setAlbumDetailCover(activeAlbumContext,activeAlbumContext._cardCoverSource);
  el("likedAlbumTracksGrid").innerHTML='<div class="empty-state">Загружаем треки альбома…</div>';
  overlay.hidden=false;overlay.setAttribute("aria-hidden","false");document.body.classList.add("album-detail-open");
  if(backend?.loadAlbumTracks)backend.loadAlbumTracks(String(album.id||""));
  else el("likedAlbumTracksGrid").innerHTML='<div class="empty-state">Эта версия приложения не поддерживает просмотр треков альбома.</div>';
}
function renderAlbumTracksResult(raw){
  let result;try{result=JSON.parse(raw);}catch{result={ok:false,error:"Не удалось прочитать ответ Яндекс Музыки."};}
  const grid=el("likedAlbumTracksGrid");if(!grid)return;
  if(!result.ok){grid.innerHTML="";const empty=document.createElement("div");empty.className="empty-state";empty.textContent=result.error||"Не удалось загрузить треки альбома.";grid.append(empty);return;}
  const responseAlbum=result.album||{};
  const album={...(activeAlbumContext||{}),...responseAlbum,cover:responseAlbum.cover||activeAlbumContext?.cover||""};
  activeAlbumContext=album;
  el("likedAlbumDetailTitle").textContent=album.title||"Альбом";
  el("likedAlbumDetailMeta").textContent=[album.year,album.trackCount?album.trackCount+" треков":""].filter(Boolean).join(" · ")||"Альбом";
  const artist=el("likedAlbumDetailArtist");makeArtistLinks(artist,album.artist||"Исполнитель не указан",{artistIds:album.artistIds||[]});
  // Never use a track's image as the album artwork: singles and track-level
  // artwork can differ from the actual album cover.
  setAlbumDetailCover(album,activeAlbumContext?._cardCoverSource||"");
  renderLikedTrackList(grid,result.tracks||[],"В этом альбоме пока нет доступных треков.",String(album.id||activeAlbumContext?.id||""));
}
document.addEventListener("keydown",event=>{
  if(event.key!=="Escape")return;
  if(!el("likedPlaylistDetailOverlay")?.hidden){event.preventDefault();closePlaylistDetail();return;}
  if(!el("likedAlbumDetailOverlay")?.hidden){event.preventDefault();closeAlbumDetail();}
});

function renderLikedAlbums(albums){
  const grid=el("likedAlbumsGrid");if(!grid)return;grid.replaceChildren();
  if(!albums.length){const empty=document.createElement("div");empty.className="empty-state";empty.textContent="Понравившиеся альбомы появятся здесь после синхронизации с Яндекс Музыкой.";grid.append(empty);return;}
  const fragment=document.createDocumentFragment();
  albums.forEach(album=>{
    const card=document.createElement("button");card.type="button";card.className="liked-album-card";card.dataset.albumId=String(album.id||"");
    const cover=createLibraryCover({...album,kind:"album"},"liked-album-cover");
    const copy=document.createElement("span");copy.className="liked-album-copy";
    const title=document.createElement("strong");title.textContent=album.title||"Без названия";
    const artist=document.createElement("small");artist.className="liked-album-artist";makeArtistLinks(artist,album.artist||"Исполнитель не указан",{artistIds:album.artistIds||[]});
    const meta=document.createElement("small");meta.textContent=album.year?String(album.year):"Альбом";
    copy.append(title,artist,meta);card.append(cover,copy);
    card.addEventListener("click",()=>{
      const coverImage=card.querySelector(".liked-album-cover img");
      const coverSource=coverImage&&coverImage.complete&&coverImage.naturalWidth>0?coverImage.currentSrc||coverImage.src:"";
      openAlbumDetail(album,coverSource);
    });
    fragment.append(card);
  });
  grid.append(fragment);
}
function setLikedView(mode){
  if(!["tracks","albums","artists","disliked","playlists"].includes(mode))return;
  likedViewMode=mode;
  document.querySelectorAll("[data-liked-view]").forEach(button=>{
    const active=button.dataset.likedView===mode;
    button.classList.toggle("is-active",active);
    button.setAttribute("aria-selected",String(active));
  });
  document.querySelectorAll("[data-liked-panel]").forEach(panel=>{panel.hidden=panel.dataset.likedPanel!==mode;});
  const search=el("likedSearch"),sort=el("likedSort");
  if(search)search.hidden=mode==="disliked"||mode==="playlists";
  if(sort)sort.closest(".liked-sort-label").hidden=mode==="disliked"||mode==="artists"||mode==="albums"||mode==="playlists";
}
function renderLikedPage(){
  if(!musicLibrary)return;
  const tracks=musicLibrary.likedTracks||[],disliked=musicLibrary.dislikedTracks||[],albums=musicLibrary.likedAlbums||[],artists=likedArtistsFromTracks(musicLibrary);
  el("likedCount").textContent=String(tracks.length);
  el("likedQuickTrackCount").textContent=String(tracks.length);
  el("likedQuickArtistCount").textContent=String(artists.length);
  el("likedQuickDislikedCount").textContent=String(disliked.length);
  el("likedDislikedCount").textContent=disliked.length+" "+(disliked.length===1?"трек":"треков");
  el("likedSyncStatus").textContent=musicLibrary.cached?"Мгновенно загружено из локального кэша · нажми «Синхронизировать» для обновления":(musicLibrary.user?("Аккаунт: "+musicLibrary.user+" · синхронизировано с Яндекс Музыкой"):"Синхронизировано с Яндекс Музыкой");
  el("likedArtistCount").textContent=artists.length+" "+(artists.length===1?"исполнитель":"исполнителей");
  el("likedTabTrackCount").textContent=String(tracks.length);
  if(el("likedTabAlbumCount"))el("likedTabAlbumCount").textContent=String(albums.length);
  if(el("likedAlbumCount"))el("likedAlbumCount").textContent=albums.length+" "+(albums.length===1?"альбом":"альбомов");
  el("likedTabArtistCount").textContent=String(artists.length);
  el("likedTabDislikedCount").textContent=String(disliked.length);
  const playlists=Array.isArray(musicLibrary.playlists)?musicLibrary.playlists:[];
  el("likedTabPlaylistCount").textContent=String(playlists.length);
  el("likedPlaylistCount").textContent=playlists.length+" "+(playlists.length===1?"плейлист":"плейлистов");
  renderLikedPlaylists(playlists);
  el("likedPlayAll").disabled=!authConnected||!selectedDevice()?.online;
  const grid=el("likedArtistsGrid");grid.replaceChildren();
  if(!artists.length){const empty=document.createElement("div");empty.className="empty-state";empty.textContent="Исполнители появятся здесь, когда в любимых треках будет доступна информация об артистах.";grid.append(empty);}
  else for(const artist of artists){
    const card=document.createElement("button");card.type="button";card.className="artist-card";card.dataset.artistName=artist.name;card.dataset.artistId=String(artist.id||"");
    const cover=createLibraryCover({...artist,kind:"artist"},"artist-card-cover");
    const copy=document.createElement("span");copy.className="artist-card-copy";
    const name=document.createElement("strong");name.textContent=artist.name;
    const count=document.createElement("small");count.textContent=(artist.trackCount||0)+" "+((artist.trackCount||0)===1?"трек":"треков");
    copy.append(name,count);card.append(cover,copy);card.setAttribute("aria-label","Открыть профиль исполнителя "+artist.name);
    card.addEventListener("click",event=>{event.preventDefault();event.stopPropagation();openArtistProfile(artist);});grid.append(card);
  }
  const query=String(el("likedSearch")?.value||"").trim().toLocaleLowerCase();
  let filtered=query?tracks.filter(item=>(String(item.title||"")+" "+String(item.artist||"")+" "+String(item.album||"")).toLocaleLowerCase().includes(query)):tracks.slice();
  if(likedSortMode==="title")filtered.sort((a,b)=>String(a.title||"").localeCompare(String(b.title||""),"ru"));
  else if(likedSortMode==="artist")filtered.sort((a,b)=>String(a.artist||"").localeCompare(String(b.artist||""),"ru")||String(a.title||"").localeCompare(String(b.title||""),"ru"));
  renderLikedTrackList(el("likedTracksGrid"),filtered);
  renderLikedTrackList(el("likedDislikedTracksGrid"),disliked,"Пока нет треков с дизлайком.");
  renderLikedAlbums(albums);
  const summary=el("likedTrackSummary");if(summary)summary.textContent=query?("Найдено: "+filtered.length+" из "+tracks.length):("Всего: "+tracks.length);
  if(likedViewMode==="artists"&&query){
    const cards=[...grid.querySelectorAll(".artist-card")];
    cards.forEach(card=>{card.hidden=!card.dataset.artistName.toLocaleLowerCase().includes(query);});
  }else grid.querySelectorAll(".artist-card").forEach(card=>{card.hidden=false;});
  
  setLikedView(likedViewMode);
}
function sendStationMusicCommand(command){
  if(!backend||!selected||!authConnected||!selectedDevice()?.online){toast("Выбери доступную станцию и подключи аккаунт Яндекса.");return;}
  backend.sendText(selected,command);
}
function playLikedTrack(item,card=null){
  if(!backend||!selected||!authConnected||!selectedDevice()?.online){toast("Выбери доступную станцию и подключи аккаунт Яндекса.");return;}
  if(card){card.disabled=true;card.classList.add("is-playing-request");}
  backend.playLibraryItem(selected,"track",String(item.id||"")+(item.albumId?":"+item.albumId:""),String(item.title||""),String(item.artist||""));
}
function startLikedQueue(tracks){
  if(!tracks.length){toast("В «Мне нравится» пока нет треков.");return;}
  if(!backend||!selected||!authConnected||!selectedDevice()?.online){toast("Выбери доступную станцию и подключи аккаунт Яндекса.");return;}
  likedPlayQueue=tracks.slice();likedPlayQueueIndex=0;playNextLikedQueueTrack();
}
function playNextLikedQueueTrack(){
  if(!likedPlayQueue)return;
  if(likedPlayQueueIndex>=likedPlayQueue.length){likedPlayQueue=null;el("likedPlayAll").disabled=false;el("likedPlayAll").querySelector("span").textContent="Включить всё";toast("Все любимые треки проиграны по очереди. ❤️");return;}
  const item=likedPlayQueue[likedPlayQueueIndex];el("likedPlayAll").disabled=true;el("likedPlayAll").querySelector("span").textContent=`${likedPlayQueueIndex+1} / ${likedPlayQueue.length}`;
  backend.playLibraryItem(selected,"track",String(item.id||"")+(item.albumId?":"+item.albumId:""),String(item.title||""),String(item.artist||""));
}
function renderLibraryPlaybackResult(raw){
  let result;try{result=JSON.parse(raw);}catch{result={ok:false,error:"Не удалось прочитать ответ станции."};}
  document.querySelectorAll(".library-card.is-playing-request").forEach(card=>{card.disabled=false;card.classList.remove("is-playing-request");});
  if(likedPlayQueue){if(!result.ok){likedPlayQueue=null;el("likedPlayAll").disabled=false;el("likedPlayAll").querySelector("span").textContent="Включить всё";toast(result.error||"Не удалось продолжить очередь.");return;}likedPlayQueueIndex+=1;playNextLikedQueueTrack();return;}
  if(!result.ok){toast(result.error||"Станция не подтвердила запуск.");return;}toast("Запущен трек «"+result.title+"».");window.setTimeout(refresh,900);
}

function renderTrackFeedback() {
  const like = el("trackLikeButton"), dislike = el("trackDislikeButton"); if (!like || !dislike) return;
  const state = currentState || {}, trackId = String(state.track_id || "");
  const hasTrack = !!(state.title || state.artist || trackId);
  const normalize = (value) => String(value || "").trim().toLocaleLowerCase().replace(/\s+/g, " ");
  const matches = (item) => item.id === trackId || item.id === trackId.split(":")[0] ||
    (normalize(item.title) === normalize(state.title) && normalize(item.artist) === normalize(state.artist));
  const liked = !!(musicLibrary?.likedTracks || []).some(matches);
  const disliked = !!(musicLibrary?.dislikedTracks || []).some(matches);
  const miniLike=el("miniPlayerLike"),miniDislike=el("miniPlayerDislike");
  const buttons = [like, dislike, el("overviewLikeButton"), el("overviewDislikeButton"),miniLike,miniDislike].filter(Boolean);
  buttons.forEach((button) => { button.disabled = !authConnected || !hasTrack; button.setAttribute("aria-busy", String(feedbackBusy)); });
  [[miniLike,liked],[miniDislike,disliked]].forEach(([button,selected])=>{
    if(!button)return;
    button.classList.toggle("selected",selected);
    button.setAttribute("aria-pressed",String(selected));
  });
  const overviewLike = el("overviewLikeButton"), overviewDislike = el("overviewDislikeButton");
  if (overviewLike && overviewDislike) {
    overviewLike.classList.toggle("selected", liked); overviewDislike.classList.toggle("selected", disliked);
    overviewLike.setAttribute("aria-pressed", String(liked)); overviewDislike.setAttribute("aria-pressed", String(disliked));
  }
  like.classList.toggle("selected", liked); dislike.classList.toggle("selected", disliked);
  like.setAttribute("aria-pressed", String(liked)); dislike.setAttribute("aria-pressed", String(disliked));
  el("trackFeedbackHint").textContent = feedbackBusy ? `Синхронизируем отметки с Яндекс Музыкой · ${feedbackQueue.length} в очереди.` : !authConnected ? "Подключи аккаунт Яндекса." : !hasTrack ? "Включи трек, чтобы поставить отметку." : liked ? "Трек уже в твоих любимых." : disliked ? "Трек отмечен как нежелательный." : "Лайк или дизлайк сразу синхронизируется с Яндекс Музыкой.";
}
function playHeartBurst(button) {
  if (!button || appPreferences.animations === false || window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
  button.querySelectorAll(".heart-particle").forEach((particle) => particle.remove());
  button.classList.remove("heart-burst");
  void button.offsetWidth;
  button.classList.add("heart-burst");
  const trajectories = [
    [-30, -34, -28, 10], [-18, -48, -16, 12], [-5, -57, 8, 11],
    [13, -51, 22, 10], [30, -35, 38, 12], [-35, -10, -44, 9],
    [35, -9, 45, 10], [-14, -25, -12, 8], [17, -27, 16, 9],
    [1, -66, 2, 10],
  ];
  const fragment = document.createDocumentFragment();
  trajectories.forEach(([x, y, rotation, size], index) => {
    const particle = document.createElement("span");
    particle.className = "heart-particle";
    particle.setAttribute("aria-hidden", "true");
    particle.textContent = index % 3 === 0 ? "♥" : "♡";
    particle.style.setProperty("--heart-x", `${x}px`);
    particle.style.setProperty("--heart-y", `${y}px`);
    particle.style.setProperty("--heart-rotate", `${rotation}deg`);
    particle.style.setProperty("--heart-size", `${size}px`);
    particle.style.setProperty("--heart-delay", `${(index % 3) * 24}ms`);
    fragment.append(particle);
  });
  button.append(fragment);
  window.clearTimeout(button._heartBurstTimer);
  button._heartBurstTimer = window.setTimeout(() => {
    button.classList.remove("heart-burst");
    button.querySelectorAll(".heart-particle").forEach((particle) => particle.remove());
  }, 1120);
}

function feedbackTrackMatches(item, track) {
  const normalize = (value) => String(value || "").trim().toLocaleLowerCase().replace(/\s+/g, " ");
  const itemId = normalize(item?.id).split(":")[0], trackId = normalize(track?.id).split(":")[0];
  if (itemId && trackId && itemId === trackId) return true;
  return !!(normalize(item?.title) && normalize(item?.title) === normalize(track?.title)
    && normalize(item?.artist) === normalize(track?.artist));
}
function applyFeedbackToLibrary(library, operation) {
  if (!library) return;
  const target = operation.kind === "like" ? "likedTracks" : "dislikedTracks";
  const opposite = operation.kind === "like" ? "dislikedTracks" : "likedTracks";
  for (const key of [target, opposite]) {
    library[key] = (library[key] || []).filter(item => !feedbackTrackMatches(item, operation.item));
  }
  if (operation.enabled) {
    library[target].unshift({ ...operation.item, id: operation.trackId || operation.item.id || "",
      title: operation.title, artist: operation.artist, feedback: operation.kind });
  }
  library.counts = { ...(library.counts || {}),
    likedTracks: (library.likedTracks || []).length, dislikedTracks: (library.dislikedTracks || []).length };
}
function dispatchNextTrackFeedback() {
  if (feedbackInFlight || !feedbackQueue.length || !backend) return;
  feedbackInFlight = true;
  feedbackBusy = true;
  const operation = feedbackQueue[0];
  renderTrackFeedback();
  el("trackFeedbackHint").textContent = `Сохраняем отметку в Яндекс Музыке · в очереди ${feedbackQueue.length}…`;
  backend.setTrackFeedback(operation.trackId, operation.title, operation.artist, operation.album, operation.kind, operation.enabled);
}
function enqueueTrackFeedback(track, kind, enabled = null, sourceButton = null) {
  if (!backend || !authConnected) { toast("Сначала подключи аккаунт Яндекса."); return; }
  const trackId = String(track?.id || track?.track_id || "");
  const title = String(track?.title || "");
  const artist = String(track?.artist || "");
  const album = String(track?.album || "");
  if (!trackId && !title) { toast("Не удалось определить трек."); return; }
  if (!musicLibrary) musicLibrary = { likedTracks: [], dislikedTracks: [], artists: [] };
  const liked = (musicLibrary.likedTracks || []).some(item => feedbackTrackMatches(item, {id:trackId,title,artist}));
  const disliked = (musicLibrary.dislikedTracks || []).some(item => feedbackTrackMatches(item, {id:trackId,title,artist}));
  const nextEnabled = enabled === null ? !(kind === "like" ? liked : disliked) : !!enabled;
  const operation = { trackId, title, artist, album, kind, enabled: nextEnabled,
    item: { ...track, id: trackId, title, artist, kind: "track" } };
  applyFeedbackToLibrary(musicLibrary, operation);
  feedbackQueue.push(operation);
  feedbackBusy = true;
  renderTrackFeedback();
  renderLikedPage();
  if (nextEnabled && kind === "like") playHeartBurst(sourceButton || el("trackLikeButton"));
  dispatchNextTrackFeedback();
}
function sendTrackFeedback(kind, sourceButton = null) {
  if (!currentState) return;
  const title = String(currentState.title || ""), artist = String(currentState.artist || "");
  const rawId = String(currentState.track_id || "");
  const validCatalogId = /^\d+(?::\d+)?$/.test(rawId);
  const known = [...(musicLibrary?.likedTracks || []), ...(musicLibrary?.dislikedTracks || [])]
    .find(item => feedbackTrackMatches(item, {title, artist}));
  const trackId = validCatalogId ? rawId : (known?.id || rawId);
  enqueueTrackFeedback({ id: trackId, title, artist, album: String(currentState.album || "") }, kind, null, sourceButton);
}
function renderTrackFeedbackResult(raw) {
  let result; try { result = JSON.parse(raw); } catch { result = { ok: false, error: "Не удалось прочитать ответ Яндекс Музыки." }; }
  const operation = feedbackQueue.shift();
  feedbackInFlight = false;
  feedbackBusy = feedbackQueue.length > 0;
  if (!result.ok) {
    feedbackHadError = true;
    toast(result.error || "Не удалось изменить отметку.");
  }
  renderTrackFeedback();
  renderLikedPage();
  if (feedbackQueue.length) {
    dispatchNextTrackFeedback();
    return;
  }
  feedbackBusy = false;
  if (activePlaylistContext && activePlaylistDetail) {
    backend.loadPlaylistTracks(String(activePlaylistContext.id), String(activePlaylistContext.ownerId));
  }
  const hadError = feedbackHadError;
  feedbackHadError = false;
  backend.loadMusicLibrary(true);
  if (!hadError && operation) {
    toast(operation.enabled ? (operation.kind === "like" ? "Добавлено в «Мне нравится»." : "Трек больше не будет рекомендоваться.")
      : (operation.kind === "like" ? "Лайк убран." : "Дизлайк снят."));
  }
  renderTrackFeedback();
}
el("likedLibraryRefresh")?.addEventListener("click",()=>{if(!backend||!authConnected){toast("Сначала подключи аккаунт Яндекса.");return;}el("likedSyncStatus").textContent="Синхронизируем любимые треки…";el("likedLibraryRefresh").classList.add("is-loading");backend.loadMusicLibrary(true);});
el("likedSearch")?.addEventListener("input",renderLikedPage);
const likedSortTrigger=el("likedSortTrigger"),likedSortMenu=el("likedSortMenu");
function closeLikedSortMenu(){if(!likedSortMenu||!likedSortTrigger)return;likedSortMenu.hidden=true;likedSortTrigger.setAttribute("aria-expanded","false");}
function setLikedSort(value){
  if(!["recent","title","artist"].includes(value))return;
  likedSortMode=value;
  const labels={recent:"Недавно добавленные",title:"По названию",artist:"По исполнителю"};
  if(el("likedSort"))el("likedSort").value=value;
  if(el("likedSortValue"))el("likedSortValue").textContent=labels[value];
  document.querySelectorAll("[data-sort-value]").forEach(option=>{const active=option.dataset.sortValue===value;option.classList.toggle("is-selected",active);option.setAttribute("aria-selected",String(active));});
  closeLikedSortMenu();
  renderLikedPage();
}
likedSortTrigger?.addEventListener("click",()=>{const open=likedSortMenu.hidden;likedSortMenu.hidden=!open;likedSortTrigger.setAttribute("aria-expanded",String(open));});
document.querySelectorAll("[data-sort-value]").forEach(option=>option.addEventListener("click",()=>setLikedSort(option.dataset.sortValue)));
document.addEventListener("pointerdown",event=>{if(!event.target.closest("#likedSortControl"))closeLikedSortMenu();});
document.addEventListener("keydown",event=>{if(event.key==="Escape")closeLikedSortMenu();});
document.querySelectorAll("[data-liked-view]").forEach(button=>button.addEventListener("click",()=>{setLikedView(button.dataset.likedView);renderLikedPage();}));
el("likedPlayAll")?.addEventListener("click",()=>sendStationMusicCommand("Включи мою музыку"));
document.querySelectorAll("[data-my-wave]").forEach(button=>button.addEventListener("click",()=>sendStationMusicCommand("Включи мою волну")));
el("trackLikeButton").addEventListener("click", (event) => sendTrackFeedback("like", event.currentTarget));
el("trackDislikeButton").addEventListener("click", (event) => sendTrackFeedback("dislike", event.currentTarget));
el("overviewLikeButton")?.addEventListener("click", (event) => sendTrackFeedback("like", event.currentTarget));
el("overviewDislikeButton")?.addEventListener("click", (event) => sendTrackFeedback("dislike", event.currentTarget));

function updateSeekJumps(seekable) {
  const canSeek = !!(seekable && (pcPlaybackMode || (authConnected && selectedDevice()?.online)) && !seekPending && !playbackPending);
  document.querySelectorAll("[data-seek-offset]").forEach((button) => {
    button.hidden = !seekable;
    button.disabled = !canSeek;
  });
}

function updateProgress(position, duration, seekable) {
  const valid = Number.isFinite(duration) && duration > 0;
  const available = !!(valid && seekable);
  const current = valid && Number.isFinite(position) ? Math.min(duration, Math.max(0, position)) : null;
  for (const [rangeId, fillId, positionId, durationId] of [
    ["overviewSeek", "progressFill", "positionText", "durationText"],
    ["musicSeek", "musicProgressFill", "musicPosition", "musicDuration"],
    ["expandedSeek", "expandedProgressFill", "expandedPosition", "expandedDuration"],
    ["lyricsSeek", "lyricsProgressFill", "lyricsPosition", "lyricsDuration"],
  ]) {
    const range = el(rangeId);
    el(positionId).textContent = current === null ? "—:—" : formatTime(current);
    if (durationId) el(durationId).textContent = duration === null ? "—:—" : formatTime(duration);
    el(fillId).style.width = current === null ? "0%" : `${Math.min(100, current / duration * 100)}%`;
    range.hidden = !available;
    range.disabled = !available || seekPending || (!pcPlaybackMode && (!authConnected || !selectedDevice()?.online));
    if (available) {
      range.max = String(Math.floor(duration));
      range.value = String(Math.floor(current ?? 0));
    }
  }
  const miniRange = el("miniPlayerSeek");
  const miniFill = el("miniPlayerProgressFill");
  if (miniRange && miniFill) {
    miniRange.disabled = !available || seekPending || (!pcPlaybackMode && (!authConnected || !selectedDevice()?.online));
    if (valid) { miniRange.max = String(Math.floor(duration)); miniRange.value = String(Math.floor(current ?? 0)); }
    miniFill.style.width = current === null ? "0%" : `${Math.min(100, current / duration * 100)}%`;
  }
  updateSeekJumps(available);
  if (lyricsData?.synced) renderLyricsAtPosition(estimatedPlaybackPosition());
  el("musicSeekHint").textContent = "Потяни ползунок, чтобы перемотать трек.";
  el("musicSeekHint").hidden = !available;
}

function renderTimerState(state) {
  if (state.timer_active === true) {
    const remaining = Number.isFinite(state.timer_remaining) ? ` · осталось ${formatTime(state.timer_remaining)}` : "";
    el("timerSummary").textContent = `По состоянию станции активен${remaining}.`;
  } else if (state.timer_active === false) {
    el("timerSummary").textContent = "Активный таймер не обнаружен.";
  } else {
    el("timerSummary").textContent = "Станция не передаёт таймер. Можно спросить Алису.";
  }
}

function formatTime(seconds) {
  const value = Math.max(0, Math.floor(seconds));
  const minutes = Math.floor(value / 60);
  return `${String(minutes).padStart(2, "0")}:${String(value % 60).padStart(2, "0")}`;
}

let lastPlayButtonRenderKey = "";
function updatePlayButtons(playing) {
  if (pcPlaybackMode) playing = pcPlaying;
  const hasTrack = stateHasTrack(currentState);
  const device = selectedDevice();
  const renderKey = [playing,hasTrack,pcPlaybackMode,device?.key||device?.id||"",device?.online,authConnected].join("|");
  if (renderKey === lastPlayButtonRenderKey) return;
  lastPlayButtonRenderKey = renderKey;
  const label = playing === true ? "Пауза" : hasTrack ? "Продолжить" : "Включить музыку";
  const icon = playing === true ? "#i-pause" : "#i-play";
  for (const button of [el("playPause"), el("miniPlayPause"), el("lyricsToggle"), ...document.querySelectorAll("[data-music-toggle]")].filter(Boolean)) {
    const iconOnly = ["playPause", "miniPlayPause", "lyricsToggle"].includes(button.id) || button.hasAttribute("data-music-toggle");
    button.innerHTML = iconOnly ? `<svg><use href="${icon}"/></svg>` : `<svg><use href="${icon}"/></svg><span>${label}</span>`;
    button.setAttribute("aria-label", label);
    button.setAttribute("aria-pressed", String(playing === true));
    button.disabled = pcPlaybackMode ? false : (!device || !device.online || !authConnected);
  }
  document.querySelectorAll("[data-playback]").forEach((button) => {
    button.disabled = pcPlaybackMode ? false : (!device || !device.online || !authConnected);
  });
}

let lastModelAnimationKey = "";
function setModelAnimation(state) {
  const alice = (state.alice_state || "").toUpperCase();
  const animationKey = alice + "|" + String(state.playing === true);
  if (animationKey === lastModelAnimationKey && renderer) return;
  lastModelAnimationKey = animationKey;
  const listening = ["LISTENING", "RECOGNIZING", "LISTEN"].includes(alice);
  const processing = ["THINKING", "PROCESSING", "COMPUTING"].includes(alice);
  const speaking = ["SPEAKING", "RESPONDING", "TALKING"].includes(alice);
  const stage = el("speakerStage");
  document.documentElement.classList.toggle("music-playing", state.playing === true);
  stage.classList.toggle("is-playing", state.playing === true);
  stage.classList.toggle("is-listening", listening);
  stage.classList.toggle("is-processing", processing);
  stage.classList.toggle("is-speaking", speaking);
  if (renderer) renderer.mode = listening ? 2 : processing ? 4 : speaking ? 3 : state.playing === true ? 1 : 0;
}

function showCover(dataUrl, options = {}) {
  const renderId = ++coverRenderSequence;
  const trackKey = String(options.trackKey || trackSignature(currentState) || "");
  const kind = options.kind || "fallback";
  const sourceUrl = String(options.sourceUrl || "");

  if (!dataUrl) {
    activeCoverId = "";
    displayedCoverUrl = "";
    displayedCoverTrackKey = "";
    pendingCoverUrl = "";
    pendingCoverKind = "";
    pendingCoverTrackKey = "";
    pendingCoverSourceUrl = "";
    if (stateHasTrack(currentState)) {
      const hue = fallbackCoverHue(currentState);
      document.documentElement.style.setProperty("--cover-accent", `hsl(${hue} 52% 48%)`);
    } else {
      document.documentElement.style.removeProperty("--cover-accent");
    }
    for (const imageId of ["cover", "musicCover"]) {
      const image = el(imageId);
      const frame = image.closest(".cover-art");
      const placeholder = frame.querySelector(".cover-placeholder");
      const hasTrack = stateHasTrack(currentState);
      const title = String(currentState && currentState.title || "").trim();
      const artist = String(currentState && currentState.artist || "").trim();
      const fallbackTitle = placeholder.querySelector(".cover-fallback-title");
      const fallbackArtist = placeholder.querySelector(".cover-fallback-artist");
      placeholder.classList.toggle("has-track", hasTrack);
      if (fallbackTitle) fallbackTitle.textContent = title || artist || "Сейчас играет";
      if (fallbackArtist) fallbackArtist.textContent = artist || "Alice Control";
      placeholder.style.setProperty("--cover-hue", String(hasTrack ? fallbackCoverHue(currentState) : 273));
      image.onload = null;
      image.onerror = null;
      image.removeAttribute("src");
      delete image.dataset.coverData;
      frame.classList.remove("has-image");
    }
    const expandedCover = el("expandedCover");
    if (expandedCover) expandedCover.removeAttribute("src");
    for (const id of ["lyricsCover", "lyricsBackdropArt"]) { const image = el(id); if (image) image.removeAttribute("src"); }
    const miniCover = el("miniPlayerCover");
    if (miniCover) {
      miniCover.onload = null;
      miniCover.onerror = null;
      miniCover.removeAttribute("src");
      delete miniCover.dataset.coverData;
      miniCover.classList.remove("is-loaded");
    }
    return true;
  }

  if (!trackKey || trackKey !== trackSignature(currentState)) return false;

  const markImageLoaded = (image, frame, imageId) => {
    if (renderId !== coverRenderSequence || trackKey !== trackSignature(currentState)) return;
    if (!image.naturalWidth || !image.naturalHeight) return;
    frame.classList.add("has-image");
    if (imageId === "cover") {
      displayedCoverTrackKey = trackKey;
      setCoverDiagnostic("Обложка загружена", "success");
      displayedCoverUrl = sourceUrl || `fallback:${trackKey}`;
      failedCoverUrl = "";
      if (kind === "direct" && sourceUrl) {
        rememberCover(sourceUrl, dataUrl);
      }
      if (pendingCoverKind === "rendering" && pendingCoverTrackKey === trackKey) {
        pendingCoverUrl = "";
        pendingCoverKind = "";
        pendingCoverTrackKey = "";
        pendingCoverSourceUrl = "";
      }
      tintFromCover(image);
    }
  };

  const markImageFailed = (frame, imageId) => {
    if (renderId !== coverRenderSequence || trackKey !== trackSignature(currentState)) return;
    frame.classList.remove("has-image");
    if (imageId === "cover") {
      displayedCoverTrackKey = "";
      setCoverDiagnostic("Браузер не смог отобразить изображение", "render_error");
      displayedCoverUrl = "";
      if (pendingCoverKind === "rendering" && pendingCoverTrackKey === trackKey) {
        pendingCoverUrl = "";
        pendingCoverKind = "";
        pendingCoverTrackKey = "";
        pendingCoverSourceUrl = "";
      }
      if (kind === "direct" && sourceUrl) {
        failedCoverUrl = sourceUrl;
        startCoverFallback(currentState);
      } else {
        // Do not hammer a broken provider response; the polling loop retries after the cooldown.
        coverFallbackAttempted.set(trackKey, Date.now());
      }
    }
  };

  for (const imageId of ["cover", "musicCover"]) {
    const image = el(imageId);
    const frame = image.closest(".cover-art");
    const placeholder = frame.querySelector(".cover-placeholder");
    const hasTrack = stateHasTrack(currentState);
    const title = String(currentState && currentState.title || "").trim();
    const artist = String(currentState && currentState.artist || "").trim();
    const fallbackTitle = placeholder.querySelector(".cover-fallback-title");
    const fallbackArtist = placeholder.querySelector(".cover-fallback-artist");
    placeholder.classList.toggle("has-track", hasTrack);
    if (fallbackTitle) fallbackTitle.textContent = title || artist || "Сейчас играет";
    if (fallbackArtist) fallbackArtist.textContent = artist || "Alice Control";
    placeholder.style.setProperty("--cover-hue", String(hasTrack ? fallbackCoverHue(currentState) : 273));

    if (image.dataset.coverData === dataUrl && frame.classList.contains("has-image")) {
      markImageLoaded(image, frame, imageId);
      continue;
    }
    image.onload = () => markImageLoaded(image, frame, imageId);
    image.onerror = () => markImageFailed(frame, imageId);
    image.dataset.coverData = dataUrl;
    image.src = dataUrl;
  }
  const expandedCover = el("expandedCover");
  if (expandedCover) expandedCover.src = dataUrl;
  for (const id of ["lyricsCover", "lyricsBackdropArt"]) { const image = el(id); if (image) image.src = dataUrl; }
  const miniCover = el("miniPlayerCover");
  if (miniCover) {
    miniCover.onload = () => {
      if (renderId !== coverRenderSequence || trackKey !== trackSignature(currentState)) return;
      if (miniCover.naturalWidth > 0) miniCover.classList.add("is-loaded");
    };
    miniCover.onerror = () => {
      if (renderId !== coverRenderSequence || trackKey !== trackSignature(currentState)) return;
      miniCover.removeAttribute("src");
      miniCover.classList.remove("is-loaded");
    };
    miniCover.dataset.coverData = dataUrl;
    miniCover.src = dataUrl;
  }
  return true;
}

function presentCoverData(dataUrl, trackKey, kind, sourceUrl = "") {
  if (!dataUrl || !trackKey || trackKey !== trackSignature(currentState)) return false;
  pendingCoverUrl = `rendering:${trackKey}`;
  pendingCoverKind = "rendering";
  pendingCoverTrackKey = trackKey;
  pendingCoverSourceUrl = sourceUrl;
  return showCover(dataUrl, { trackKey, kind, sourceUrl });
}
function fallbackCoverHue(state) {
  const source = `${state && state.title || ""}|${state && state.artist || ""}|${state && state.album || ""}`;
  let hash = 0;
  for (const character of source) hash = (Math.imul(hash, 31) + character.codePointAt(0)) | 0;
  return Math.abs(hash) % 360;
}

function tintFromCover(image) {
  try {
    // Sample a small image and favour vivid mid-tone pixels. This avoids
    // black borders and white text washing the ambient lighting out.
    const sample = document.createElement("canvas");
    sample.width = 24; sample.height = 24;
    const context = sample.getContext("2d", { willReadFrequently: true });
    if (!context) return;
    context.drawImage(image, 0, 0, sample.width, sample.height);
    const pixels = context.getImageData(0, 0, sample.width, sample.height).data;
    let r = 0, g = 0, b = 0, total = 0;
    for (let i = 0; i < pixels.length; i += 4) {
      const alpha = pixels[i + 3] / 255;
      if (alpha < .4) continue;
      const red = pixels[i], green = pixels[i + 1], blue = pixels[i + 2];
      const max = Math.max(red, green, blue), min = Math.min(red, green, blue);
      const saturation = max ? (max - min) / max : 0;
      const luminance = (red * .2126 + green * .7152 + blue * .0722) / 255;
      if (luminance < .07 || luminance > .94) continue;
      const weight = alpha * (.35 + saturation * 1.8) * (.55 + (1 - Math.abs(luminance - .52)) * .7);
      r += red * weight; g += green * weight; b += blue * weight; total += weight;
    }
    if (!total) return;
    const color = `rgb(${Math.round(r / total)} ${Math.round(g / total)} ${Math.round(b / total)})`;
    document.documentElement.style.setProperty("--cover-accent", color);
  } catch { /* The artwork still appears if colour sampling is unavailable. */ }
}

function rememberCover(url, data) {
  if (coverByUrl.has(url)) coverByUrl.delete(url);
  coverByUrl.set(url, data);
  while (coverByUrl.size > 24) coverByUrl.delete(coverByUrl.keys().next().value);
}

function setCoverDiagnostic(message, state = "info") {
  const node = el("coverDiagnostic");
  if (!node) return;
  node.textContent = String(message || "");
  node.dataset.state = state;
}
function renderCoverDiagnostic(raw) {
  let result;
  try { result = JSON.parse(raw); } catch { return; }
  if (!result || result.id !== activeCoverId) return;
  setCoverDiagnostic(result.message || "Обработка обложки…", result.stage || "info");
}

function requestCover(url, trackKey) {
  if (!url || !trackKey) return;
  if (displayedCoverTrackKey === trackKey || pendingCoverTrackKey === trackKey) return;
  if (url === failedCoverUrl) {
    startCoverFallback(currentState);
    return;
  }
  if (coverByUrl.has(url)) {
    const cached = coverByUrl.get(url);
    coverByUrl.delete(url);
    coverByUrl.set(url, cached);
    if (cached) {
      presentCoverData(cached, trackKey, "direct", url);
    } else {
      failedCoverUrl = url;
      startCoverFallback(currentState);
    }
    return;
  }
  if (!backend) { showCover(null); return; }
  const id = `cover-${++coverSequence}`;
  setCoverDiagnostic("Проверяем обложку станции и каталоги…", "searching");
  activeCoverId = id;
  pendingCoverUrl = url;
  pendingCoverKind = "direct";
  pendingCoverTrackKey = trackKey;
  pendingCoverSourceUrl = url;
  const track = currentState || {};
  backend.resolveCover(
    id, String(track.title || track.album || ""), String(track.artist || ""),
    String(track.album || ""), String(track.duration || ""), String(track.version || ""), url
  );
}

function startCoverFallback(state) {
  const stateKey = trackSignature(state);
  const title = String(state && (state.title || state.album) || "").trim();
  const artist = String(state && state.artist || "").trim();
  const album = String(state && state.album || "").trim();
  if (!backend || !title || !stateKey) {
    setCoverDiagnostic("Нет данных трека для поиска обложки.", "not_found");
    return false;
  }
  if (displayedCoverTrackKey === stateKey) return false;
  if (pendingCoverTrackKey === stateKey) return true;
  // Do not leave a stale "checking sources" message when a retry is throttled.
  const lastAttempt = coverFallbackAttempted.get(stateKey) || 0;
  if (Date.now() - lastAttempt < 60000) {
    setCoverDiagnostic("Обложка пока не найдена. Повторим поиск автоматически.", "not_found");
    return false;
  }
  coverFallbackAttempted.set(stateKey, Date.now());
  if (coverFallbackAttempted.size > 300) {
    const oldest = coverFallbackAttempted.keys().next().value;
    coverFallbackAttempted.delete(oldest);
  }
  const fallbackId = `cover-fallback-${++coverSequence}`;
  setCoverDiagnostic("Ищем обложку в каталогах…", "searching");
  activeCoverId = fallbackId;
  pendingCoverUrl = `fallback:${stateKey}`;
  pendingCoverKind = "fallback";
  pendingCoverTrackKey = stateKey;
  pendingCoverSourceUrl = "";
  backend.resolveCover(fallbackId, title, artist, album, String(state.duration || ""), String(state.version || ""), "");
  return true;
}

function renderCoverReady(raw) {
  let result;
  try { result = JSON.parse(raw); } catch { return; }
  if (!result) return;
  const libraryRequest = libraryCoverRequests.get(result.id);
  if (libraryRequest) {
    libraryCoverRequests.delete(result.id);
    if (libraryRequest.source === "history") {
      renderHistoryCoverResult(libraryRequest, result);
      return;
    }
    if (!libraryRequest.image?.isConnected) return;
    // A profile photo can be changed while an earlier network request is still
    // running. Never let the stale response replace the currently selected portrait.
    if (libraryRequest.item.kind === "artist" &&
        libraryRequest.image.dataset.artistPhotoUrl !== libraryRequest.item.cover) return;
    if (result.data) {
      libraryRequest.image.onload = () => {
        if (libraryRequest.image.naturalWidth > 0) {
          libraryRequest.image.parentElement?.classList.remove("no-cover");
          libraryRequest.image.classList.remove("is-switching");
          applyArtworkAccent(libraryRequest.image);
          const atmosphere = el("artistProfileAtmosphereImage");
          if (atmosphere && libraryRequest.image.classList.contains("artist-profile-portrait") && libraryRequest.image.currentSrc) {
            atmosphere.classList.add("is-transitioning");
            const nextAtmosphere = libraryRequest.image.currentSrc;
            atmosphere.onload = () => atmosphere.classList.remove("is-transitioning");
            atmosphere.src = nextAtmosphere;
            if (atmosphere.complete) atmosphere.classList.remove("is-transitioning");
          }
        }
      };
      libraryRequest.image.onerror = () => {
        libraryRequest.image.parentElement?.classList.add("no-cover");
        libraryRequest.image.classList.remove("is-switching");
      };
      libraryRequest.image.src = result.data;
    } else if (libraryRequest.item.kind === "artist") {
      // Do not substitute an artist portrait with an unrelated track/album cover.
      libraryRequest.image.parentElement?.classList.add("no-cover");
      libraryRequest.image.classList.remove("is-switching");
    } else if (libraryRequest.item.kind === "album" && libraryRequest.source !== "album" && libraryRequest.item.id && backend.loadAlbumCover) {
      const fallbackId = `library-album-cover-${++libraryCoverSequence}`;
      libraryCoverRequests.set(fallbackId, { image: libraryRequest.image, item: libraryRequest.item, source: "album" });
      backend.loadAlbumCover(fallbackId, String(libraryRequest.item.id));
    } else if (libraryRequest.source === "direct" && libraryRequest.item.kind !== "playlist") {
      const item = libraryRequest.item;
      const fallbackId = `library-cover-fallback-${++libraryCoverSequence}`;
      libraryCoverRequests.set(fallbackId, { image: libraryRequest.image, item, source: "fallback" });
      backend.resolveCover(fallbackId, String(item.title || ""), String(item.artist || ""), String(item.album || ""), "", "", "");
    } else {
      libraryRequest.image.parentElement?.classList.add("no-cover");
    }
    return;
  }
  if (result.id !== activeCoverId) return;
  const requestKind = pendingCoverKind;
  const requestTrackKey = pendingCoverTrackKey || trackSignature(currentState);
  const sourceUrl = String(result.source_url || pendingCoverSourceUrl || "");
  const state = currentState;
  if (requestTrackKey && requestTrackKey !== trackSignature(state)) return;

  pendingCoverUrl = "";
  pendingCoverKind = "";
  pendingCoverTrackKey = "";
  pendingCoverSourceUrl = "";

  if (result.data) {
    setCoverDiagnostic("Изображение получено, отображаем…", "rendering");
    presentCoverData(result.data, requestTrackKey, requestKind, sourceUrl);
  } else {
    if (requestKind === "direct" && sourceUrl) {
      failedCoverUrl = sourceUrl;
      showCover(null);
      if (!startCoverFallback(state)) {
        setCoverDiagnostic("Обложка пока не найдена. Повторим поиск автоматически.", "not_found");
      }
      return;
    }
    showCover(null);
    setCoverDiagnostic("Каталоги не нашли обложку для этого трека. Повторим поиск позже.", "not_found");
  }
}
function performPlayback(action) {
  if (pcPlaybackMode) {
    backend.pcPlayback(action === "toggle" ? "toggle" : action);
    return;
  }
  if (!canControl()) return;
  if (playbackPending) return;
  if (action === "toggle") {
    if (currentState && currentState.playing === true) action = "pause";
    else if (stateHasTrack(currentState)) action = "play";
    else {
      sendText("Включи музыку", "quickResult");
      setAliceState("Включаем музыку", true);
      window.setTimeout(refresh, 1200);
      return;
    }
  }
  playbackPending = true;
  pendingPlaybackAction = action;
  if (currentState && (action === "pause" || action === "play")) {
    optimisticPlaybackValue = action === "play";
    optimisticPlaybackTrackKey = trackSignature(currentState);
    optimisticPlaybackUntil = performance.now() + 3500;
    currentState = { ...currentState, playing: optimisticPlaybackValue, updated: Date.now() / 1000 };
    stateReceivedAt = performance.now();
    renderStateObject(currentState);
  }
  updatePlayButtons(currentState && currentState.playing);
  setAliceState(action === "pause" ? "Пауза" : action === "play" ? "Воспроизведение" : "Управляем плеером", true);
  backend.playback(selected, action);
}

function canControl() {
  const device = selectedDevice();
  if (!backend || !device) { toast("Сначала выбери станцию."); return false; }
  if (!authConnected) { toast("Подключи аккаунт Яндекса в настройках."); go("settings"); return false; }
  if (!device.online) { toast("Станция сейчас не в сети."); return false; }
  return true;
}

document.querySelectorAll("[data-playback]").forEach((button) => button.addEventListener("click", () => performPlayback(button.dataset.playback)));
for (const button of [el("playPause"), ...document.querySelectorAll("[data-music-toggle]")]) {
  button.addEventListener("click", () => performPlayback("toggle"));
}

function renderTransportFinished(raw) {
  let result;
  try { result = JSON.parse(raw); } catch { return; }
  if (!result || result.device_key !== selected) return;
  playbackPending = false;
  pendingPlaybackAction = "";
  if (result.error) {
    optimisticPlaybackValue = null;
    optimisticPlaybackUntil = 0;
  }
  seekPending = false;
  seekDragging = false;
  const completedAction = result.action;
  updatePlayButtons(currentState && currentState.playing);
  // The transport command has been sent. Keep controls responsive and refresh state in the background.
  setAliceState(result.error ? "Команда не подтверждена" : "Готово", !result.error);
  if (!result.error) window.setTimeout(refresh, completedAction === "seek" ? 250 : 450);
  window.setTimeout(() => { if (!playbackPending) updatePlayButtons(currentState && currentState.playing); }, 0);
}

function previewSeek(range) {
  if (!range || !Number.isFinite(stateDuration) || !stateDuration) return;
  seekDragging = true;
  const position = Math.max(0, Math.min(stateDuration, Number(range.value)));
  const ratio = position / stateDuration * 100;
  for (const [rangeId, fillId, positionId] of [
    ["overviewSeek", "progressFill", "positionText"],
    ["musicSeek", "musicProgressFill", "musicPosition"],
    ["expandedSeek", "expandedProgressFill", "expandedPosition"],
  ]) {
    if (rangeId !== range.id) el(rangeId).value = String(Math.floor(position));
    el(positionId).textContent = formatTime(position);
    el(fillId).style.width = `${ratio}%`;
  }
  if (seekTimer !== null) window.clearTimeout(seekTimer);
  seekTimer = window.setTimeout(() => { seekTimer = null; sendSeek(position); }, 650);
}

function sendSeek(position) {
  if (seekTimer !== null) window.clearTimeout(seekTimer);
  seekTimer = null;
  if ((!pcPlaybackMode && !canControl()) || !currentState || (!pcPlaybackMode && currentState.seekable !== true) || !Number.isFinite(stateDuration) || stateDuration <= 0) {
    seekDragging = false;
    updateProgress(statePosition, stateDuration, currentState && currentState.seekable === true);
    if (currentState) renderStateObject(currentState);
    return;
  }
  seekDragging = false;
  seekPending = true;
  seekOptimisticPosition = Math.max(0,Math.min(stateDuration,position));
  seekOptimisticAt = performance.now();
  seekOptimisticTrackKey = trackSignature(currentState);
  statePosition = seekOptimisticPosition;
  progressPaintAt = performance.now();
  playbackPending = true;
  pendingPlaybackAction = "seek";
  updatePlayButtons(currentState && currentState.playing);
  updateProgress(position, stateDuration, true);
  setAliceState("Перематываем трек", true);
  backend.seek(selected, Math.round(position));
}

function seekByOffset(offset) {
  if (!currentState || (!pcPlaybackMode && currentState.seekable !== true) || !Number.isFinite(statePosition) || !Number.isFinite(stateDuration) || stateDuration <= 0) return;
  if (!pcPlaybackMode && !canControl()) return;
  const elapsed = currentState.playing === true ? Math.max(0, (performance.now() - stateReceivedAt) / 1000) : 0;
  const current = Math.min(stateDuration, Math.max(0, statePosition + elapsed));
  sendSeek(Math.min(stateDuration, Math.max(0, current + offset)));
}

for (const range of [el("overviewSeek"), el("musicSeek"), el("expandedSeek"), el("lyricsSeek"), el("miniPlayerSeek")].filter(Boolean)) {
  range.addEventListener("input", () => previewSeek(range));
  range.addEventListener("change", () => {
    if (seekTimer !== null) sendSeek(Number(range.value));
  });
}

document.querySelectorAll("[data-seek-offset]").forEach((button) => button.addEventListener("click", () => {
  const offset = Number(button.dataset.seekOffset);
  if (Number.isFinite(offset)) seekByOffset(offset);
}));

el("checkTimerButton").addEventListener("click", () => sendText("Сколько осталось до таймера?"));

let aliceTypingTimer = null;

function addAliceBubble(role, content) {
  const conversation = el("aliceConversation");
  if (!conversation) return null;
  el("aliceWelcome")?.remove();
  const bubble = document.createElement("article");
  bubble.className = "alice-message " + (role === "user" ? "from-user" : "from-alice");
  const avatar = document.createElement("span");
  avatar.className = "alice-message-avatar";
  avatar.textContent = role === "user" ? "Я" : "A";
  const body = document.createElement("div");
  body.className = "alice-message-body";
  const label = document.createElement("small");
  label.textContent = role === "user" ? "ТЫ" : "АЛИСА";
  const textNode = document.createElement("p");
  textNode.className = "alice-message-text";
  textNode.textContent = String(content || "");
  body.append(label, textNode);
  bubble.append(avatar, body);
  conversation.append(bubble);
  conversation.scrollTop = conversation.scrollHeight;
  return textNode;
}

function revealAliceAnswer(node, answer) {
  const value = String(answer || "");
  if (!node) return;
  if (aliceTypingTimer !== null) window.clearInterval(aliceTypingTimer);
  let index = 0;
  const step = Math.max(2, Math.ceil(value.length / 95));
  aliceTypingTimer = window.setInterval(() => {
    index = Math.min(value.length, index + step);
    node.textContent = value.slice(0, index);
    const conversation = el("aliceConversation");
    if (conversation) conversation.scrollTop = conversation.scrollHeight;
    if (index >= value.length) {
      window.clearInterval(aliceTypingTimer);
      aliceTypingTimer = null;
    }
  }, 24);
}

function sendText(text, resultTarget = "aliceResult") {
  const command = String(text || "").trim();
  if (!command) return;
  if (!canControl()) return;
  if (aliceTypingTimer !== null) { window.clearInterval(aliceTypingTimer); aliceTypingTimer = null; }
  if (/сколько осталось.*таймер|таймер.*осталось/i.test(command)) {
    timerQuestionPending = true;
    window.clearTimeout(timerQuestionTimer);
    timerQuestionTimer = window.setTimeout(() => {
      if (timerQuestionPending) {
        timerQuestionPending = false;
        el("timerSummary").textContent = "Станция не передала ответ о таймере.";
      }
    }, 16000);
  }
  addAliceBubble("user", command);
  const conversation = el("aliceConversation");
  const pending = document.createElement("article");
  pending.className = "alice-message from-alice alice-pending";
  pending.innerHTML = '<span class="alice-message-avatar">A</span><div class="alice-message-body"><small>АЛИСА</small><p class="alice-message-text"><span class="alice-typing-dots"><i></i><i></i><i></i></span> Станция думает…</p></div>';
  conversation?.append(pending);
  if (conversation) conversation.scrollTop = conversation.scrollHeight;
  el(resultTarget).textContent = "Отправляем команду. Ждём ответа станции…";
  setAliceState("Обрабатывает команду", true);
  backend.sendText(selected, command);
}

el("quickCommandForm").addEventListener("submit", (event) => {
  event.preventDefault();
  const input = el("quickCommand");
  sendText(input.value, "quickResult");
  input.value = "";
});
el("aliceCommandForm").addEventListener("submit", (event) => {
  event.preventDefault();
  const input = el("aliceCommand");
  sendText(input.value);
  input.value = "";
});
document.querySelectorAll("[data-command]").forEach((button) => button.addEventListener("click", () => sendText(button.dataset.command)));

function previewVolume() {
  const slider = el("volume");
  const step = pcPlaybackMode ? 1 : 5;
  const value = pcPlaybackMode ? Math.max(0,Math.min(100,Math.round(Number(slider.value)))) : Math.round(Number(slider.value) / step) * step;
  slider.value = String(value);
  el("volumeValue").textContent = `${value}%`;
  el("volumeHint").textContent = pcPlaybackMode ? "Громкость наушников изменяется сразу." : "Новое значение отправится после короткой паузы.";
  volumeDragging = true;
  updateVolumeControls();
  if (volumeTimer !== null) window.clearTimeout(volumeTimer);
  if (pcPlaybackMode) {
    volumeTimer = null;
    volumeDragging = false;
    backend?.setPcVolume(value);
    volumePending = false;
    mirrorVolumeSlider(slider);
    return;
  }
  volumeTimer = window.setTimeout(sendVolume, 160);
}

function sendVolume() {
  if (volumeTimer !== null) window.clearTimeout(volumeTimer);
  volumeTimer = null;
  volumeDragging = false;
  const step = pcPlaybackMode ? 1 : 5;
  const value = pcPlaybackMode ? Math.max(0,Math.min(100,Math.round(Number(el("volume").value)))) : Math.round(Number(el("volume").value) / step) * step;
  if (pcPlaybackMode) {
    backend.setPcVolume(value);
    volumePending = false;
    el("volumeValue").textContent = String(value) + "%";
    el("volumeHint").textContent = "Громкость аудиоустройства изменена.";
    updateVolumeControls();
    return;
  }
  if (!canControl()) {
    el("volumeValue").textContent = actualVolume === null ? "—" : String(actualVolume) + "%";
    if (actualVolume !== null) el("volume").value = String(Math.round(actualVolume / 5) * 5);
    return;
  }
  volumePending = true;
  updateVolumeControls();
  el("volumeHint").textContent = `Отправляем ${value}%. Ожидаем фактическое значение от станции…`;
  backend.setVolume(selected, value);
}

function mirrorVolumeSlider(source) {
  for (const target of [el("volume"), el("musicVolume"), el("miniVolume"), el("expandedVolume"), el("lyricsVolume")].filter(Boolean)) {
    if (target !== source) { target.value = source.value; target.style.setProperty("--volume-progress", String(source.value) + "%"); }
  }
  el("volumeValue").textContent = String(source.value) + "%";
  el("musicVolumeValue").textContent = String(source.value) + "%";
  if (el("lyricsVolumeValue")) el("lyricsVolumeValue").textContent = String(source.value) + "%";
}
function previewAnyVolume(event) {
  const source = event.currentTarget;
  el("volume").value = source.value;
  mirrorVolumeSlider(source);
  previewVolume();
}
el("volume").addEventListener("input", previewAnyVolume);
el("musicVolume").addEventListener("input", previewAnyVolume);
el("miniVolume").addEventListener("input", previewAnyVolume);
el("expandedVolume")?.addEventListener("input", previewAnyVolume);
el("lyricsVolume")?.addEventListener("input", previewAnyVolume);
for (const slider of [el("volume"), el("musicVolume"), el("miniVolume"), el("expandedVolume"), el("lyricsVolume")].filter(Boolean)) slider.addEventListener("change", () => { if (volumeTimer !== null) sendVolume(); });

function syncEqualizerBars() {
  const value = Number(el("volume").value) || 0;
  document.querySelectorAll(".equalizer-volume").forEach((wrap) => {
    const bars = [...wrap.querySelectorAll(".equalizer-bars i")];
    bars.forEach((bar, index) => {
      const threshold = ((index + 1) / bars.length) * 100;
      bar.classList.toggle("filled", value >= threshold - 2);
    });
    wrap.style.setProperty("--eq-level", value + "%");
  });
}

function updateVolumeControls() {
  const online = !!selectedDevice()?.online;
  const slider = el("volume");
  slider.disabled = pcPlaybackMode ? false : (!online || !authConnected);
  slider.step = "5";
  slider.style.setProperty("--volume-progress", `${Math.max(0, Math.min(100, Number(slider.value) || 0))}%`);
  syncEqualizerBars();
  const musicSlider = el("musicVolume"), miniSlider = el("miniVolume"), expandedSlider = el("expandedVolume"), lyricsSlider = el("lyricsVolume");
  for (const mirror of [musicSlider, miniSlider, expandedSlider, lyricsSlider].filter(Boolean)) {
    mirror.disabled = slider.disabled; mirror.value = slider.value; mirror.step = slider.step;
    mirror.style.setProperty("--volume-progress", String(slider.value) + "%");
  }
  if (el("lyricsVolumeValue")) el("lyricsVolumeValue").textContent = actualVolume === null ? "—" : `${actualVolume}%`;
  slider.classList.toggle("is-changing", volumeDragging || volumePending);
  el("quickVolumeButton").disabled = pcPlaybackMode ? volumePending : (!online || !authConnected || volumePending);
}

function renderVolumeResult(raw) {
  let result;
  try { result = JSON.parse(raw); } catch { return; }
  if (!result || result.device_key !== selected) return;
  volumePending = false;
  const keepOptimisticValue = volumeTimer !== null || volumeDragging || Number(el("volume").value) !== Number(result.requested);
  if (!keepOptimisticValue) volumeDragging = false;
  updateVolumeControls();
  if (result.actual !== null && result.actual !== undefined) {
    actualVolume = result.actual;
    el("volumeValue").textContent = `${result.actual}%`;
    if (!keepOptimisticValue) {
      el("volume").value = String(Math.round(result.actual / 5) * 5);
      el("musicVolume").value = el("volume").value;
      el("miniVolume").value = el("volume").value;
      if (el("expandedVolume")) el("expandedVolume").value = el("volume").value;
      if (el("lyricsVolume")) el("lyricsVolume").value = el("volume").value;
      el("miniVolume").style.setProperty("--volume-progress", el("volume").value + "%");
    }
    el("musicVolumeValue").textContent = `${result.actual}%`;
    el("expandedVolumeValue").textContent = `${result.actual}%`;
    if (el("lyricsVolumeValue")) el("lyricsVolumeValue").textContent = `${result.actual}%`;
    el("volumeHint").textContent = result.confirmed
      ? `Станция подтвердила громкость ${result.actual}%.`
      : `Станция сообщила ${result.actual}%; запрос на ${result.requested}% не подтверждён.`;
  } else {
    el("volumeValue").textContent = actualVolume === null ? "—" : `${actualVolume}%`;
    if (actualVolume !== null && volumeTimer === null && !volumeDragging && Number(el("volume").value) === Number(result.requested)) { el("volume").value = String(Math.round(actualVolume / 5) * 5); el("musicVolume").value = el("volume").value; el("miniVolume").value = el("volume").value; if (el("expandedVolume")) el("expandedVolume").value = el("volume").value; el("musicVolumeValue").textContent = `${actualVolume}%`; el("expandedVolumeValue").textContent = `${actualVolume}%`; }
    el("expandedVolumeValue").textContent = actualVolume === null ? "—" : `${actualVolume}%`;
    if (el("lyricsVolumeValue")) el("lyricsVolumeValue").textContent = actualVolume === null ? "—" : `${actualVolume}%`;
    el("volumeHint").textContent = "Станция не подтвердила изменение. Показано последнее известное значение.";
  }
  updateVolumeControls();
}

el("quickVolumeButton").addEventListener("click", () => {
  const requested = Number(el("quickVolume").value);
  if (!Number.isInteger(requested) || requested < 0 || requested > 100 || requested % 5 !== 0) {
    toast("Укажи громкость от 0 до 100 с шагом 5.");
    return;
  }
  if (!canControl()) return;
  el("volume").value = String(requested);
  el("volumeValue").textContent = `${requested}%`;
  volumePending = true;
  updateVolumeControls();
  el("volumeHint").textContent = `Отправляем ${requested}%. Ожидаем подтверждение станции…`;
  backend.setVolume(selected, requested);
});

function setAliceState(label, active) {
  el("aliceState").textContent = label;
  el("assistantOrb").classList.toggle("active", !!active);
  el("assistantOrb").classList.toggle("playing", !!(currentState && currentState.playing === true));
  const stage = el("speakerStage");
  const listening = /слушает|слушаю микрофон/i.test(label);
  const processing = !!active && /обрабатывает|отправляем|ожидаем.*ответ|включаем музыку|ставим на паузу|продолжаем музыку|перематываем трек/i.test(label);
  const speaking = /отвечает/i.test(label);
  stage.classList.toggle("is-listening", listening);
  stage.classList.toggle("is-processing", processing);
  stage.classList.toggle("is-speaking", speaking);
  if (renderer && (listening || processing || speaking || !active)) {
    renderer.mode = listening ? 2 : processing ? 4 : speaking ? 3 : currentState && currentState.playing === true ? 1 : 0;
  }
}

function setAliceStateFromStation(value) {
  const state = String(value || "").toUpperCase();
  if (["LISTENING", "RECOGNIZING", "LISTEN"].includes(state)) setAliceState("Слушает", true);
  else if (["THINKING", "PROCESSING", "COMPUTING"].includes(state)) setAliceState("Обрабатывает", true);
  else if (["SPEAKING", "RESPONDING", "TALKING"].includes(state)) setAliceState("Отвечает", true);
  else if (["IDLE", "NONE", ""].includes(state)) setAliceState("Ожидание", false);
  else setAliceState("Состояние не определено", false);
}

function setupMicrophone() {
  const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
  const button = el("micButton");
  const status = el("micStatus");
  if (!Recognition) {
    button.disabled = true;
    button.title = "В этой сборке Qt WebEngine нет Web Speech API";
    status.textContent = "Распознавание речи недоступно. Введи команду текстом.";
    return;
  }
  try {
    recognition = new Recognition();
    recognition.lang = "ru-RU";
    recognition.continuous = false;
    recognition.interimResults = false;
    recognition.onstart = () => { status.textContent = "Слушаю микрофон компьютера…"; button.setAttribute("aria-pressed", "true"); setAliceState("Слушает", true); };
    recognition.onresult = (event) => {
      const transcript = event.results && event.results[0] && event.results[0][0] ? event.results[0][0].transcript : "";
      el("aliceCommand").value = transcript;
      status.textContent = transcript ? "Речь распознана; отправляем команду Алисе." : "Не удалось распознать речь.";
      if (transcript) sendText(transcript);
    };
    recognition.onerror = (event) => {
      status.textContent = event.error === "not-allowed" ? "Доступ к микрофону запрещён." : `Ошибка распознавания: ${event.error || "неизвестно"}.`;
      setAliceState("Ошибка микрофона", false);
    };
    recognition.onend = () => {
      button.setAttribute("aria-pressed", "false");
      if (status.textContent.includes("Слушаю")) status.textContent = "Микрофон не активен.";
      setAliceState("Ожидание", false);
    };
    button.addEventListener("click", () => {
      try {
        recognition.start();
      } catch (error) {
        status.textContent = error && error.name === "InvalidStateError" ? "Распознавание уже запущено." : "Не удалось запустить микрофон. Проверь разрешения Windows.";
        button.setAttribute("aria-pressed", "false");
      }
    });
    window.addEventListener("pagehide", () => { try { recognition.abort(); } catch {} });
  } catch (error) {
    button.disabled = true;
    status.textContent = "Микрофон недоступен. Используй ввод команды текстом.";
    console.warn("Speech recognition initialization failed", error);
  }
}

function renderAuthStatus(message) {
  el("authText").textContent = message;
  const wasConnected = authConnected;
  authConnected = /аккаунт яндекса подключён/i.test(message) && !/не подключён|отключён/i.test(message);
  if (authConnected && el("qrRow")) el("qrRow").hidden = true;
  const authChecking = /проверяем|создаём QR-код|авторизация уже запущена/i.test(message);
  el("loginButton").hidden = authConnected || authChecking;
  el("logoutButton").hidden = !authConnected;
  el("qrRow").hidden = authConnected || !el("qr").getAttribute("src");
  el("authBanner").hidden = authConnected;
  updatePlayButtons(currentState && currentState.playing);
  updateVolumeControls();
  if (wasConnected !== authConnected) {
    if (authConnected) { refresh(); backend?.loadMusicLibrary(); }
    else { clearPlayerState(); musicLibrary = null; likedPlayQueue = null; el("likedSyncStatus").textContent = "Подключи аккаунт Яндекса, чтобы увидеть любимые треки."; renderLikedTrackList(el("likedTracksGrid"), []); el("likedArtistsGrid").innerHTML = '<div class="empty-state">Подключи аккаунт Яндекса, чтобы увидеть исполнителей.</div>'; renderTrackFeedback(); }
  }
}

el("uninstallButton").addEventListener("click", () => {
  if (!backend) return;
  const accepted = window.confirm("Удалить Alice Control и локальные данные приложения? Отменить это действие будет нельзя.");
  if (accepted) backend.openUninstaller();
});

el("overviewLoginButton").addEventListener("click", () => {
  go("settings");
  if (backend) backend.startQrLogin();
});

function renderCommandResult(raw) {
  let result;
  try { result = JSON.parse(raw); } catch { return; }
  if (!result || result.device_key !== selected) return;
  const text = result.result || "Ответ станции недоступен.";
  const message = `${result.device}: ${text}`;
  el("quickResult").textContent = message;
  el("aliceResult").textContent = message;
  const conversation = el("aliceConversation");
  const pending = conversation?.querySelector(".alice-pending");
  let answerNode;
  if (pending) {
    pending.classList.remove("alice-pending");
    answerNode = pending.querySelector(".alice-message-text");
    answerNode.textContent = "";
  } else {
    answerNode = addAliceBubble("alice", "");
  }
  revealAliceAnswer(answerNode, text);
  if (timerQuestionPending && /сколько осталось.*таймер|таймер.*осталось/i.test(String(result.text || ""))) {
    timerQuestionPending = false;
    window.clearTimeout(timerQuestionTimer);
    el("timerSummary").textContent = `Ответ Алисы: ${text}`;
  }
  if (/ответ недоступен|подтверждение .*не получено|не прислала/i.test(text)) {
    setAliceState("Ответ не подтверждён", false);
  } else {
    setAliceState("Ответ получен", false);
  }
  window.setTimeout(refresh, 1100);
}

function handleError(message) {
  el("quickResult").textContent = message;
  el("aliceResult").textContent = message;
  const pending = el("aliceConversation")?.querySelector(".alice-pending");
  if (pending) {
    pending.classList.remove("alice-pending");
    const text = pending.querySelector(".alice-message-text");
    if (text) text.textContent = message;
  }
  if (aliceTypingTimer !== null) { window.clearInterval(aliceTypingTimer); aliceTypingTimer = null; }
  if (volumePending) {
    if (volumeTimer !== null) window.clearTimeout(volumeTimer);
    volumeTimer = null;
    volumePending = false;
    volumeDragging = false;
    el("volumeValue").textContent = actualVolume === null ? "—" : `${actualVolume}%`;
    if (actualVolume !== null && !keepOptimisticValue) { el("volume").value = String(Math.round(actualVolume / 5) * 5); el("musicVolume").value = el("volume").value; el("miniVolume").value = el("volume").value; if (el("expandedVolume")) el("expandedVolume").value = el("volume").value; el("musicVolumeValue").textContent = `${actualVolume}%`; }
    el("volumeHint").textContent = "Не удалось подтвердить изменение громкости.";
    updateVolumeControls();
  }
  if (playbackPending || seekPending) {
    playbackPending = false;
    seekPending = false;
    seekDragging = false;
    seekOptimisticPosition = null;
    pendingPlaybackAction = "";
    updatePlayButtons(currentState && currentState.playing);
    if (currentState) renderStateObject(currentState);
  }
  setAliceState("Ошибка", false);
  toast(message);
}

function handleDeviceError(deviceKey, message) {
  if (deviceKey !== selected) return;
  if (String(message).startsWith("Состояние станции пока не получено")) {
    el("lastUpdate").textContent = message;
    return;
  }
  handleError(message);
}

function fillCatalog(raw) {
  try { catalog = JSON.parse(raw) || []; } catch { catalog = []; }
  const device = selectedDevice();
  currentModel = findCatalogModel(device && device.model)?.name || (catalog[0] && catalog[0].name) || "";
  currentColor = (device && palette[device.color] && device.color) || "Серый";
  updateModelPicker();
  renderColorSwatches();
  loadModel(currentModel);
}

function findCatalogModel(name) {
  if (!name) return null;
  return catalog.find((model) => model.name === name) || catalog.find((model) => model.device_name === name) || null;
}

function updateModelPicker() {
  const menu = el("modelPickerMenu");
  if (!menu) return;
  const button = el("modelPickerButton");
  const selectedModel = findCatalogModel(currentModel);
  el("modelPickerLabel").textContent = selectedModel ? (selectedModel.label || selectedModel.name) : "Выбрать модель";
  menu.replaceChildren();
  for (const model of catalog) {
    const option = document.createElement("button");
    option.type = "button";
    option.className = `model-picker-option${model.name === currentModel ? " selected" : ""}`;
    option.setAttribute("role", "option");
    option.setAttribute("aria-selected", String(model.name === currentModel));
    const swatch = document.createElement("span");
    swatch.className = "model-picker-swatch";
    swatch.style.background = palette[(model.colors || [])[0]] || "#8d8396";
    const label = document.createElement("span");
    label.textContent = model.label || model.name;
    const check = document.createElement("span");
    check.className = "model-picker-check";
    check.textContent = model.name === currentModel ? "✓" : "";
    option.append(swatch, label, check);
    option.addEventListener("click", () => {
      currentModel = model.name;
      if (!(model.colors || []).includes(currentColor)) currentColor = model.colors[0] || "Серый";
      closeModelPicker();
      updateModelPicker();
      renderColorSwatches();
      loadModel(currentModel);
    });
    menu.append(option);
  }
  button.disabled = !catalog.length;
}

function closeModelPicker() {
  el("modelPickerMenu").hidden = true;
  el("modelPickerButton").setAttribute("aria-expanded", "false");
}

el("modelPickerButton").addEventListener("click", () => {
  const menu = el("modelPickerMenu");
  const open = menu.hidden;
  menu.hidden = !open;
  el("modelPickerButton").setAttribute("aria-expanded", String(open));
  if (open) menu.querySelector(".selected")?.focus();
});
document.addEventListener("pointerdown", (event) => {
  if (!el("modelPicker").contains(event.target)) closeModelPicker();
});
document.addEventListener("keydown", (event) => { if (event.key === "Escape") closeModelPicker(); });

function renderColorSwatches() {
  const model = findCatalogModel(currentModel);
  const colors = model && model.colors && model.colors.length ? model.colors : Object.keys(palette).slice(0, 5);
  const exactSwatches=null;
  const root = el("colorSwatches");
  root.replaceChildren();
  if (!colors.includes(currentColor)) currentColor = colors[0];
  for (const color of colors) {
    const swatch = document.createElement("button");
    swatch.type = "button";
    swatch.className = `swatch${color === currentColor ? " selected" : ""}`;
    swatch.style.background = (exactSwatches&&exactSwatches[color])||palette[color]||"#8a7899";
    swatch.title = color;
    swatch.setAttribute("aria-label", `Цвет превью: ${color}`);
    swatch.addEventListener("click", () => {
      currentColor = color;
      el("colorName").textContent = `Цвет превью: ${color}`;
      root.querySelectorAll(".swatch").forEach((node) => node.classList.toggle("selected", node.title === color));
      if (renderer) renderer.tint = hexRgb(palette[color] || "#8a7899");
    });
    root.append(swatch);
  }
  el("colorName").textContent = `Цвет превью: ${currentColor}`;
  if (renderer) renderer.tint = hexRgb(palette[currentColor] || "#8a7899");
}

el("saveAppearance").addEventListener("click", () => {
  if (!backend || !selected) { toast("Сначала выбери станцию."); return; }
  backend.saveProfile(selected, `${currentModel}|${currentColor}`);
  const device = selectedDevice();
  if (device) { device.model = currentModel; device.color = currentColor; }
  el("overviewDeviceTitle").textContent = currentModel;
  el("speakerName").textContent = device ? `${currentModel} · ${device.ip}` : currentModel;
  el("musicStation").textContent = device ? `${currentModel} · ${device.ip}` : currentModel;
  renderStationLists();
  toast("Сохраняем оформление станции.");
});

function renderAudioOutputs(raw) {
  let devices = [];
  try { devices = JSON.parse(raw) || []; } catch { devices = []; }
  document.querySelectorAll(".desktop-audio-output").forEach(select => {
    const previous = select.value;
    select.innerHTML = '<option value="">Системное устройство по умолчанию</option>';
    for (const device of devices) {
      const option = document.createElement("option");
      option.value = device.id;
      option.textContent = device.name + (device.default ? " · по умолчанию" : "");
      select.appendChild(option);
    }
    if ([...select.options].some(option => option.value === previous)) select.value = previous;
  });
}

function estimatedPlaybackPosition() {
  if (!currentState) return 0;
  const base = Math.max(0, Number(currentState.position) || 0);
  const elapsed = currentState.playing === true ? Math.max(0, (performance.now() - stateReceivedAt) / 1000) : 0;
  return base + elapsed;
}
function renderPcPlayback(raw) {
  let result; try { result = JSON.parse(raw); } catch { return; }
  if (result.error) {
    outputSwitchPending = false;
    document.querySelectorAll('.desktop-output-toggle').forEach(btn => { btn.disabled = false; });
    document.querySelectorAll('.desktop-output-hint').forEach(n => n.textContent = pcPlaybackMode ? 'Звук продолжает играть через выбранное устройство.' : 'Не удалось переключить вывод. Попробуй ещё раз.');
    toast(result.error); return;
  }
  if (result.mode === 'starting') {
    outputSwitchPending = true;
    document.querySelectorAll('.desktop-output-hint').forEach(n => n.textContent = 'Синхронизируем позицию и подключаем аудиопоток…');
    return;
  }
  outputSwitchPending = false;
  pcPlaybackMode = result.mode === 'pc'; pcPlaying = pcPlaybackMode && result.playing !== false;
  document.documentElement.classList.toggle('pc-audio-mode', pcPlaybackMode);
  document.querySelectorAll('.desktop-output-title').forEach(n => n.textContent = pcPlaybackMode ? 'Воспроизведение на компьютере' : 'Слушать в наушниках');
  document.querySelectorAll('.desktop-output-hint').forEach(n => n.textContent = pcPlaybackMode ? 'Звук идёт через выбранное аудиоустройство. Позиция синхронизируется со станцией.' : 'Перенести текущий трек со станции на выбранное аудиоустройство.');
  document.querySelectorAll('.desktop-output-toggle').forEach(btn => {
    const icon = pcPlaybackMode ? '#i-speaker' : '#i-headphones';
    btn.innerHTML = '<svg><use href="' + icon + '"/></svg><span>' + (pcPlaybackMode ? 'Вернуть на станцию' : 'На наушники') + '</span>';
    btn.classList.toggle('is-active', pcPlaybackMode); btn.disabled = false;
  });
  if (pcPlaybackMode) {
    const nextTrackId = String(result.trackId || '');
    const trackChanged = !!(currentState && String(currentState.track_id || '') !== nextTrackId);
    currentState = { ...(currentState || {}), ...(trackChanged ? { cover: "" } : {}), device_key: selected, track_id: nextTrackId, title: result.title || '', artist: result.artist || '', album: result.album || '', playing: result.playing !== false, position: Number(result.position) || 0, duration: Number(result.duration) || 0, seekable: Number(result.duration) > 0 };
    statePosition = currentState.position; stateDuration = currentState.duration; stateReceivedAt = performance.now(); renderStateObject(currentState);
    if (backend) backend.pcVolume(value => {
      const pcValue = Math.max(0, Math.min(100, Number(value) || 0));
      for (const id of ["volume", "musicVolume", "miniVolume", "expandedVolume", "lyricsVolume"]) {
        const slider = el(id); if (slider) { slider.value = String(pcValue); slider.step = "1"; }
      }
      mirrorVolumeSlider(el("volume"));
      updateVolumeControls();
    });
    el('playStatus').textContent = result.playing === false ? 'На паузе · наушники' : 'Наушники · воспроизведение'; el('musicPlayStatus').textContent = el('playStatus').textContent;
    el('volumeHint').textContent = 'Громкость аудиоустройства регулируется плавно, без шагов.';
  } else {
    document.documentElement.classList.remove('pc-audio-mode');
    for (const id of ["volume","musicVolume","miniVolume","expandedVolume","lyricsVolume"]) { const slider=el(id); if(slider) slider.step="5"; }
    refresh();
  }
  updateVolumeControls(); updatePlayButtons(pcPlaying);
}
function initializeDesktopOutput() {
  const toggle = () => {
    if (!backend || outputSwitchPending) return;
    if (pcPlaybackMode) { outputSwitchPending = true; document.querySelectorAll('.desktop-output-toggle').forEach(btn => btn.disabled = true); backend.switchToStation(); return; }
    if (!canControl()) return;
    if (!stateHasTrack(currentState)) { toast('Сначала включи музыку на станции.'); return; }
    outputSwitchPending = true;
    document.querySelectorAll('.desktop-output-toggle').forEach(btn => btn.disabled = true);
    backend.switchToHeadphones(selected, String(currentState.track_id || ''), String(currentState.title || ''), String(currentState.artist || ''), estimatedPlaybackPosition());
    document.querySelectorAll('.desktop-output-hint').forEach(n => n.textContent = 'Синхронизируем позицию и подключаем аудиопоток…');
  };
  document.querySelectorAll('.desktop-output-toggle').forEach(btn => btn.addEventListener('click', toggle));
  document.querySelectorAll('.desktop-audio-output').forEach(select => select.addEventListener('change', event => {
    if (!backend) return;
    backend.setAudioOutput(event.target.value, raw => { let result; try { result = JSON.parse(raw); } catch { result = {ok:false}; }
      if (result.ok) { document.querySelectorAll('.desktop-audio-output').forEach(item => item.value = event.target.value); toast('Вывод звука: ' + result.name); }
      else toast(result.error || 'Не удалось выбрать устройство.');
    });
  }));
}
let smartHomeSnapshot = { rooms: [], groups: [], devices: [], scenarios: [], households: [] };
let smartHomeConnected = false;
let smartHomeConfigured = false;
let smartHomeRoom = "all";
let smartHomePendingAction = null;

function smartHomeEscape(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);
}
function smartHomeStatus(raw) {
  let result;
  try { result = typeof raw === "string" ? JSON.parse(raw) : raw; } catch { result = null; }
  if (!result) return;
  const status = el("smartHomeStatus");
  if (status) {
    status.textContent = result.message || "";
    status.dataset.kind = result.kind || "info";
  }
  if (result.kind === "connected") {
    smartHomeConnected = true;
    el("smartHomeOnboarding").hidden = true;
    el("smartHomeDashboard").hidden = false;
    el("smartHomeConnect").hidden = true;
    el("smartHomeRefresh").hidden = false;
    el("smartHomeDisconnect").hidden = false;
  } else if (result.kind === "disconnected") {
    smartHomeConnected = false;
    el("smartHomeOnboarding").hidden = false;
    el("smartHomeDashboard").hidden = true;
    el("smartHomeConnect").hidden = false;
    el("smartHomeRefresh").hidden = true;
    el("smartHomeDisconnect").hidden = true;
  } else if (result.kind === "loading" || result.kind === "busy") {
    el("smartHomeConnect").disabled = true;
    el("smartHomeConnect").classList.add("is-loading");
    if (smartHomeConnected) {
      el("smartHomeOnboarding").hidden = true;
      el("smartHomeDashboard").hidden = false;
      el("smartHomeConnect").hidden = true;
      el("smartHomeRefresh").hidden = false;
      el("smartHomeDisconnect").hidden = false;
    }
  } else {
    el("smartHomeConnect").disabled = false;
    el("smartHomeConnect").classList.remove("is-loading");
  }
  if (result.kind === "connected" || result.kind === "error" || result.kind === "setup" || result.kind === "disconnected") {
    el("smartHomeRefresh").disabled = false;
    el("smartHomeRefresh").classList.remove("is-loading");
    el("smartHomeConnect").disabled = false;
    el("smartHomeConnect").classList.remove("is-loading");
  }
}
function smartHomeCapabilityControls(device) {
  const capabilities = Array.isArray(device.capabilities) ? device.capabilities : [];
  const controls = [];
  for (const capability of capabilities) {
    const type = String(capability.type || "");
    const state = capability.state || {};
    if (type === "devices.capabilities.on_off") {
      const isOn = state.value === true || state.on === true;
      controls.push(`<button class="smart-device-toggle ${isOn ? "is-on" : ""}" type="button" data-smart-onoff data-device-id="${smartHomeEscape(device.id)}" data-capability="${smartHomeEscape(type)}" data-next="${isOn ? "false" : "true"}" aria-pressed="${isOn}"><i></i><span>${isOn ? "Включено" : "Выключено"}</span></button>`);
    } else if (type === "devices.capabilities.range") {
      const instance = String(capability.parameters?.instance || "");
      if (!["brightness", "temperature"].includes(instance)) continue;
      const range = capability.parameters?.range || {};
      const min = Number.isFinite(Number(range.min)) ? Number(range.min) : 0;
      const max = Number.isFinite(Number(range.max)) ? Number(range.max) : (instance === "brightness" ? 100 : 30);
      const value = Number.isFinite(Number(state.value)) ? Number(state.value) : min;
      const label = instance === "brightness" ? "Яркость" : "Температура";
      controls.push(`<label class="smart-device-range"><span><small>${label}</small><b data-range-value>${smartHomeEscape(value)}${instance === "brightness" ? "%" : "°"}</b></span><input type="range" min="${min}" max="${max}" step="${Number(range.precision) > 0 ? Number(range.precision) : 1}" value="${value}" data-confirmed-value="${value}" data-smart-range data-device-id="${smartHomeEscape(device.id)}" data-capability="${smartHomeEscape(type)}" data-instance="${instance}" aria-label="${label}"></label>`);
    }
  }
  return controls.length ? controls.join("") : '<div class="smart-device-no-controls"><span class="no-control-icon">ⓘ</span><span><b>Только просмотр</b><small>Для этого устройства Яндекс не передал доступных команд.</small></span></div>';
}
function smartHomeRoomKey(name) {
  return String(name || "Без комнаты").trim().replace(/\s+/g, " ").toLocaleLowerCase("ru-RU") || "без комнаты";
}
function smartHomeGetDeviceGroups() {
  const rooms = new Map((smartHomeSnapshot.rooms || []).filter((room) => room && room.id != null)
    .map((room) => [String(room.id), String(room.name || "Без названия").trim() || "Без названия"]));
  const groups = new Map();
  for (const device of smartHomeSnapshot.devices || []) {
    const roomId = device.room == null ? "" : String(device.room);
    const roomName = roomId ? (rooms.get(roomId) || "Без комнаты") : "Без комнаты";
    const key = roomId ? smartHomeRoomKey(roomName) : "__unassigned__";
    if (!groups.has(key)) groups.set(key, { name: roomName, devices: [] });
    groups.get(key).devices.push(device);
  }
  return [...groups.entries()].sort((left, right) => {
    if (left[0] === "__unassigned__") return 1;
    if (right[0] === "__unassigned__") return -1;
    return left[1].name.localeCompare(right[1].name, "ru");
  });
}
function renderSmartHomeDevices() {
  const root = el("smartHomeDeviceGrid");
  const count = el("smartHomeResultCount");
  const query = String(el("smartHomeSearch")?.value || "").trim().toLocaleLowerCase("ru-RU");
  const groups = smartHomeGetDeviceGroups().map(([id, group]) => [id, {
    ...group,
    devices: group.devices.filter((device) => {
      const searchText = [device.name, device.type, group.name].join(" ").toLocaleLowerCase("ru-RU");
      return !query || searchText.includes(query);
    }),
  }]).filter(([, group]) => group.devices.length);
  const total = groups.reduce((sum, [, group]) => sum + group.devices.length, 0);
  if (count) count.textContent = query ? `Найдено: ${total}` : `${total} ${total === 1 ? "устройство" : total >= 2 && total <= 4 ? "устройства" : "устройств"}`;
  if (!total) {
    root.innerHTML = '<div class="smart-home-empty"><span class="smart-home-empty-icon">⌕</span><b>Ничего не нашлось</b><small>Попробуй изменить запрос или выбрать другую комнату.</small></div>';
    return;
  }
  const visibleGroups = groups.filter(([id]) => smartHomeRoom === "all" || smartHomeRoom === id);
  if (!visibleGroups.length) {
    root.innerHTML = '<div class="smart-home-empty"><span class="smart-home-empty-icon">⌕</span><b>В этой комнате пока нет устройств</b><small>Выбери другую комнату или покажи все устройства.</small></div>';
    return;
  }
  let index = 0;
  root.innerHTML = visibleGroups.map(([roomId, group]) => {
    const cards = group.devices.map((device) => {
      const type = String(device.type || "").split(".").pop().replaceAll("_", " ");
      const capabilities = Array.isArray(device.capabilities) ? device.capabilities : [];
      const hasState = capabilities.some((capability) => capability.state && Object.keys(capability.state).length > 0);
      const stateLabel = hasState ? "Состояние получено" : "Нет данных о состоянии";
      const stateClass = hasState ? "is-reported" : "is-unknown";
      const glyph = /light|lamp/.test(device.type || "") ? "i-lamp" : /socket|switch/.test(device.type || "") ? "i-plug" : /climate|thermostat/.test(device.type || "") ? "i-thermometer" : /sensor/.test(device.type || "") ? "i-sparkles" : "i-smart-home";
      return `<article class="smart-device-card" style="--device-index:${Math.min(index++, 12)}"><div class="smart-device-card-top"><span class="smart-device-glyph"><svg aria-hidden="true"><use href="#${glyph}"/></svg></span><span class="smart-device-kind">${smartHomeEscape(type || "Устройство")}</span></div><div class="smart-device-meta"><span class="smart-device-state ${stateClass}"><i></i>${stateLabel}</span><span class="smart-device-capability-count">${capabilities.length ? `${capabilities.length} функций` : "Без команд"}</span></div><h4 title="${smartHomeEscape(device.name || "Устройство")}">${smartHomeEscape(device.name || "Устройство")}</h4><div class="smart-device-controls">${smartHomeCapabilityControls(device)}</div></article>`;
    }).join("");
    return `<section class="smart-home-room-group" data-room-group="${smartHomeEscape(roomId)}"><header class="smart-home-room-heading"><span class="smart-home-room-symbol"><svg><use href="#i-house"/></svg></span><div><h4>${smartHomeEscape(group.name)}</h4><small>${group.devices.length} ${group.devices.length === 1 ? "устройство" : group.devices.length >= 2 && group.devices.length <= 4 ? "устройства" : "устройств"}</small></div></header><div class="smart-home-room-device-grid">${cards}</div></section>`;
  }).join("");
}
function renderSmartHomeScenes() {
  const root = el("smartHomeScenarioGrid");
  const scenarios = smartHomeSnapshot.scenarios || [];
  if (!scenarios.length) {
    root.innerHTML = '<div class="smart-home-empty">Пока нет сценариев. Создай их в приложении «Дом с Алисой».</div>';
    return;
  }
  root.innerHTML = scenarios.map((scenario) => `<button class="smart-home-scene" type="button" data-smart-scenario="${smartHomeEscape(scenario.id)}"><span class="scene-glyph"><svg aria-hidden="true"><use href="#i-sparkles"/></svg></span><span><b>${smartHomeEscape(scenario.name || "Сценарий")}</b><small>Запустить сценарий</small></span><span class="scene-arrow">↗</span></button>`).join("");
}
function renderSmartHomeData(raw) {
  try { smartHomeSnapshot = typeof raw === "string" ? JSON.parse(raw) : raw; } catch { return; }
  if (!smartHomeSnapshot || typeof smartHomeSnapshot !== "object") return;
  smartHomeSnapshot.rooms ||= [];
  smartHomeSnapshot.devices ||= [];
  smartHomeSnapshot.scenarios ||= [];
  smartHomeSnapshot.groups ||= [];
  smartHomeSnapshot.households ||= [];
  smartHomeConnected = true;
  el("smartHomeRefresh").disabled = false;
  el("smartHomeRefresh").classList.remove("is-loading");
  el("smartHomeOnboarding").hidden = true;
  el("smartHomeDashboard").hidden = false;
  el("smartHomeConnect").hidden = true;
  el("smartHomeRefresh").hidden = false;
  el("smartHomeDisconnect").hidden = false;
  const roomGroups = smartHomeGetDeviceGroups();
  if (smartHomeRoom !== "all" && !roomGroups.some(([id]) => id === smartHomeRoom)) smartHomeRoom = "all";
  el("smartHomeDeviceCount").textContent = smartHomeSnapshot.devices.length;
  el("smartHomeRoomCount").textContent = roomGroups.length;
  el("smartHomeScenarioCount").textContent = smartHomeSnapshot.scenarios.length;
  const filters = [{ id: "all", name: "Все устройства" }, ...roomGroups.map(([id, group]) => ({ id, name: group.name }))];
  el("smartHomeRoomFilters").innerHTML = filters.map((room) => `<button class="smart-room-filter ${smartHomeRoom === room.id ? "active" : ""}" type="button" data-room-filter="${smartHomeEscape(room.id)}">${smartHomeEscape(room.name)}</button>`).join("");
  renderSmartHomeDevices();
  renderSmartHomeScenes();
}
function smartHomePatchSnapshot(pending) {
  if (!pending || !["toggle", "range"].includes(pending.kind)) return;
  const device = (smartHomeSnapshot.devices || []).find((item) => String(item.id) === String(pending.deviceId));
  const capability = device?.capabilities?.find((item) => item.type === pending.capability);
  if (!capability) return;
  capability.state ||= {};
  capability.state.value = pending.next;
}
function smartHomeActionResult(raw) {
  let result;
  try { result = typeof raw === "string" ? JSON.parse(raw) : raw; } catch { result = null; }
  const pending = smartHomePendingAction;
  if (pending?.element?.isConnected) {
    const element = pending.element;
    element.disabled = false;
    element.classList.remove("is-pending");
    element.removeAttribute("aria-busy");
    if (pending.kind === "toggle") {
      const accepted = !!result?.ok;
      const next = accepted ? pending.next : pending.previous;
      element.classList.toggle("is-on", next);
      element.dataset.next = next ? "false" : "true";
      element.setAttribute("aria-pressed", String(next));
      const label = element.querySelector("span");
      if (label) label.textContent = next ? "Включено" : "Выключено";
      if (accepted) smartHomePatchSnapshot(pending);
    } else if (pending.kind === "range") {
      const input = element;
      const next = result?.ok ? pending.next : pending.previous;
      input.value = String(next);
      input.dataset.confirmedValue = String(next);
      const label = input.closest(".smart-device-range")?.querySelector("[data-range-value]");
      if (label) label.textContent = next + (input.dataset.instance === "brightness" ? "%" : "°");
      if (result?.ok) smartHomePatchSnapshot(pending);
    } else if (pending.kind === "scenario") {
      const label = element.querySelector("small");
      if (label) label.textContent = result?.ok ? "Сценарий запущен" : "Запустить сценарий";
    }
  }
  smartHomePendingAction = null;
  if (result?.ok) {
    const status = el("smartHomeStatus");
    if (status) { status.textContent = "Команда принята Яндексом. Интерфейс обновлён без перезагрузки списка."; status.dataset.kind = "connected"; }
    toast("Команда отправлена.");
  } else if (result?.error) {
    const status = el("smartHomeStatus");
    if (status) { status.textContent = result.error; status.dataset.kind = "error"; }
    toast(result.error);
  }
}
function initSmartHome() {
  el("smartHomeConnect").addEventListener("click", () => {
    if (!backend) return;
    el("smartHomeConnect").disabled = true;
    el("smartHomeConnect").classList.add("is-loading");
    backend.startSmartHomeLogin();
  });
  el("smartHomeRefresh").addEventListener("click", () => {
    if (!backend) return;
    el("smartHomeRefresh").disabled = true;
    el("smartHomeRefresh").classList.add("is-loading");
    backend.refreshSmartHome();
  });
  el("smartHomeDisconnect").addEventListener("click", () => {
    if (backend && window.confirm("Отключить умный дом от Alice Control?")) backend.disconnectSmartHome();
  });
  el("smartHomeSearch").addEventListener("input", renderSmartHomeDevices);
  el("smartHomeRoomFilters").addEventListener("click", (event) => {
    const button = event.target.closest("[data-room-filter]");
    if (!button) return;
    smartHomeRoom = button.dataset.roomFilter;
    el("smartHomeRoomFilters").querySelectorAll("[data-room-filter]").forEach((item) => item.classList.toggle("active", item === button));
    renderSmartHomeDevices();
  });
  el("smartHomeDeviceGrid").addEventListener("click", (event) => {
    const button = event.target.closest("[data-smart-onoff]");
    if (!button || !backend || button.disabled || smartHomePendingAction) return;
    const next = button.dataset.next === "true";
    const previous = !next;
    const pending = { kind: "toggle", element: button, deviceId: button.dataset.deviceId, capability: button.dataset.capability, previous, next };
    smartHomePendingAction = pending;
    button.disabled = true;
    button.classList.add("is-pending");
    button.setAttribute("aria-busy", "true");
    button.classList.toggle("is-on", next);
    button.dataset.next = previous ? "true" : "false";
    button.setAttribute("aria-pressed", String(next));
    const label = button.querySelector("span");
    if (label) label.textContent = next ? "Включено" : "Выключено";
    const state = { instance: "on", value: next };
    backend.controlSmartHomeDevice(button.dataset.deviceId, button.dataset.capability, JSON.stringify(state));
  });
  el("smartHomeDeviceGrid").addEventListener("change", (event) => {
    const input = event.target.closest("[data-smart-range]");
    if (!input || !backend || input.disabled || smartHomePendingAction) return;
    const next = Number(input.value);
    const previous = Number(input.dataset.confirmedValue ?? input.defaultValue ?? input.value);
    const pending = { kind: "range", element: input, deviceId: input.dataset.deviceId, capability: input.dataset.capability, previous, next };
    smartHomePendingAction = pending;
    input.disabled = true;
    input.classList.add("is-pending");
    input.setAttribute("aria-busy", "true");
    const state = { instance: input.dataset.instance, value: next };
    backend.controlSmartHomeDevice(input.dataset.deviceId, input.dataset.capability, JSON.stringify(state));
  });
  el("smartHomeDeviceGrid").addEventListener("input", (event) => {
    const input = event.target.closest("[data-smart-range]");
    if (input) input.closest(".smart-device-range")?.querySelector("[data-range-value]")?.replaceChildren(document.createTextNode(input.value + (input.dataset.instance === "brightness" ? "%" : "°")));
  });
  el("smartHomeScenarioGrid").addEventListener("click", (event) => {
    const button = event.target.closest("[data-smart-scenario]");
    if (!button || !backend || button.disabled || smartHomePendingAction) return;
    smartHomePendingAction = { kind: "scenario", element: button };
    button.disabled = true;
    button.classList.add("is-pending");
    button.setAttribute("aria-busy", "true");
    const label = button.querySelector("small");
    if (label) label.textContent = "Выполняется…";
    backend.runSmartHomeScenario(button.dataset.smartScenario);
  });
}
function initializeBackend() {
  if (!(window.qt && window.QWebChannel)) {
    setNetworkStatus("Подключение интерфейса недоступно", false);
    toast("Не удалось подключить интерфейс к приложению.");
    return;
  }
  new QWebChannel(qt.webChannelTransport, (channel) => {
    backend = channel.objects.backend;
    backend.stationsFound.connect(renderDevices);
    backend.scanStatus.connect((message) => {
      if (message.includes("сохранено")) toast(message);
    });
    backend.authStatus.connect(renderAuthStatus);
    backend.smartHomeStatus.connect(smartHomeStatus);
    backend.smartHomeData.connect(renderSmartHomeData);
    backend.smartHomeActionFinished.connect(smartHomeActionResult);
    backend.authDone.connect((message) => {
      el("qr").removeAttribute("src");
      if (message) renderAuthStatus(message);
      else { renderAuthStatus("Аккаунт Яндекса не подключён."); musicLibrary = null; renderLikedTrackList(el("likedTracksGrid"), []); renderLikedPage(); renderTrackFeedback(); }
    });
    backend.qrReady.connect((dataUrl) => {
      const qr = el("qr");
      qr.src = dataUrl;
      el("qrRow").hidden = authConnected;
      go("settings");
    });
    backend.commandResult.connect(renderCommandResult);
    backend.stateUpdated.connect(renderState);
    backend.historyUpdated.connect((raw)=>{
      if(document.querySelector("#page-history.active"))renderListeningHistory(raw);
    });
    backend.volumeResult.connect(renderVolumeResult);
    backend.transportFinished.connect(renderTransportFinished);
    backend.coverReady.connect(renderCoverReady);
    backend.artistProfileReady.connect(renderArtistProfileResult);
    backend.coverDiagnostic.connect(renderCoverDiagnostic);
    backend.updateCheckStarted.connect(renderUpdateCheckStarted);
    backend.updateCheckFinished.connect(renderUpdateCheck);
    backend.updateDownloadProgress.connect(renderUpdateProgress);
    backend.updateDownloadFinished.connect(renderUpdateDownload);
    backend.musicLibraryUpdated.connect(renderMusicLibrary);
    backend.musicActionFinished.connect(renderTrackFeedbackResult);
    backend.playlistActionFinished.connect(renderPlaylistActionResult);
    backend.playlistTracksReady.connect(renderPlaylistTracksResult);
backend.albumTracksReady.connect(renderAlbumTracksResult);
    backend.lyricsResult.connect(renderLyricsResult);
    backend.libraryPlaybackFinished.connect(renderLibraryPlaybackResult);
    backend.pcPlaybackChanged.connect(renderPcPlayback);
    backend.getAudioOutputs(renderAudioOutputs);
    backend.profileSaved.connect((raw) => {
      let profile;
      try { profile = JSON.parse(raw); } catch { profile = null; }
      if (profile && profile.device_key === selected) toast("Оформление станции сохранено.");
    });
    backend.controlError.connect(handleError);
    backend.deviceError.connect(handleDeviceError);
    backend.getCatalog(fillCatalog);
    initializeDesktopOutput();
    backend.appVersion((version) => { const label = String(version || "4.0.0").replace(/\.0$/, "").toUpperCase(); el("updateStatus").textContent = `Установлена ${label}`; });
    const formatBytes = (bytes) => { const value = Math.max(0, Number(bytes) || 0); if (value < 1024) return value + " Б"; const units = ["КБ","МБ","ГБ","ТБ"]; let size = value / 1024, index = 0; while (size >= 1024 && index < units.length - 1) { size /= 1024; index++; } return size.toFixed(1).replace(".", ",") + " " + units[index]; };
    const renderStorageInfo = (raw) => { try { const info = typeof raw === "string" ? JSON.parse(raw) : raw; if (!info || info.error || !["appBytes","dataBytes","cacheBytes","totalBytes"].every((key) => Number.isFinite(Number(info[key])) && Number(info[key]) >= 0)) throw new Error(info?.error || "Некорректный ответ"); el("appSizeValue").textContent = formatBytes(info.appBytes); el("dataSizeValue").textContent = formatBytes(info.dataBytes); el("cacheSizeValue").textContent = formatBytes(info.cacheBytes); el("totalSizeValue").textContent = formatBytes(info.totalBytes); } catch (error) { for (const id of ["appSizeValue","dataSizeValue","cacheSizeValue","totalSizeValue"]) el(id).textContent = "Недоступно"; console.warn("Не удалось получить размер данных приложения", error); } };
    const refreshStorageInfo = () => backend.requestStorageInfo();
    backend.storageInfoReady.connect(renderStorageInfo);
    backend.cacheClearFinished.connect((raw) => { let result; try { result = JSON.parse(raw); } catch { result = { ok: false }; } const button = el("clearCacheButton"); if (button) button.disabled = false; if (result.ok) { toast("Кэш очищен."); refreshStorageInfo(); } else toast(result.error || "Не удалось очистить кэш."); });
    refreshStorageInfo();
    window.setInterval(() => { if (!document.hidden) refreshStorageInfo(); }, 60000);
    el("clearCacheButton").addEventListener("click", () => { el("clearCacheButton").disabled = true; backend.clearCacheAsync(); });
    backend.authState();
    initSmartHome();
    try {
      const smartHomeState = JSON.parse(backend.getSmartHomeState());
      smartHomeConfigured = smartHomeState.configured === true;
      if (smartHomeState.connected) {
        smartHomeConnected = true;
        smartHomeStatus({ kind: "loading", message: "Подключаемся к твоему дому…" });
        backend.refreshSmartHome();
      } else {
        smartHomeStatus({ kind: "disconnected", message: smartHomeConfigured ? "Подключи аккаунт Яндекса, чтобы загрузить устройства." : "Подключение умного дома пока настраивается." });
      }
    } catch (error) { console.warn("Не удалось прочитать состояние умного дома", error); }
    loadPreferences();
    backend.checkForUpdates(false);
    scan();
    // Keep playback metadata fresh without waiting for the old 15-second polling window.
    refreshTimer = window.setInterval(() => { if (!document.hidden && selected) refresh(); }, 4000);
    progressPaintAt = performance.now();
    window.setInterval(() => {
      if (!currentState) return;
      if (Number.isFinite(stateDuration) && Number.isFinite(statePosition) && !seekDragging && !seekPending) {
        const elapsed = currentState.playing === true ? (performance.now() - progressPaintAt) / 1000 : 0;
        const livePosition = Math.min(stateDuration, statePosition + elapsed);
        updateProgress(livePosition, stateDuration, stateHasTrack(currentState) && currentState.seekable === true);
      }
      if (!seekDragging && !seekPending) renderLyricsAtPosition(estimatedPlaybackPosition());
    }, 250);
    // Re-check releases periodically, and immediately after returning to the app if the interval elapsed.
    // This keeps update discovery automatic without adding network traffic to the playback loop.
    const updateCheckInterval = 4 * 60 * 60 * 1000;
    let lastAutomaticUpdateCheck = Date.now();
    window.setInterval(() => {
      if (document.hidden || !backend) return;
      lastAutomaticUpdateCheck = Date.now();
      backend.checkForUpdates(false);
    }, updateCheckInterval);
    document.addEventListener("visibilitychange", () => {
      if (document.hidden || !backend || Date.now() - lastAutomaticUpdateCheck < updateCheckInterval) return;
      lastAutomaticUpdateCheck = Date.now();
      backend.checkForUpdates(false);
    });
    // Discovery is deliberately less frequent than playback polling to avoid repeated UI churn.
    discoveryTimer = window.setInterval(() => { if (!document.hidden) backend.scan(); }, 60000);
  });
}

/* Minimal local glTF/GLB viewer. Assets are bundled with the app; no remote 3D service is used. */
function compileShader(gl, type, source) {
  const shader = gl.createShader(type);
  gl.shaderSource(shader, source);
  gl.compileShader(shader);
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) {
    const message = gl.getShaderInfoLog(shader);
    gl.deleteShader(shader);
    throw new Error(message || "Не удалось собрать шейдер.");
  }
  return shader;
}

function createRenderer(canvas) {
  const gl = canvas.getContext("webgl", {
    alpha: true,
    antialias: true,
    depth: true,
    stencil: false,
    premultipliedAlpha: true,
    preserveDrawingBuffer: false,
    powerPreference: "low-power",
    failIfMajorPerformanceCaveat: false,
  });
  if (!gl) throw new Error("WebGL недоступен в этой сборке.");
  // glTF exporters commonly write 32-bit indices even when each mesh is
  // small enough for 16-bit. WebGL 1 only accepts them with this extension.
  const uintIndexExtension = gl.getExtension("OES_element_index_uint");
  const vertexSource = `
    attribute vec3 aPosition; attribute vec3 aNormal; attribute vec2 aUv;
    uniform mat4 uMvp; uniform mat4 uModel;
    varying vec3 vNormal; varying vec2 vUv; varying vec3 vView;
    void main(){ vec4 world=uModel*vec4(aPosition,1.0); vNormal=mat3(uModel)*aNormal; vUv=aUv; vView=world.xyz; gl_Position=uMvp*vec4(aPosition,1.0); }
  `;
  const fragmentSource = `
    precision mediump float;
    uniform vec4 uColor; uniform float uSurface; uniform float uTime; uniform float uMode; uniform vec3 uTint; uniform float uMidiRing; uniform vec3 uAmbientTint; uniform float uAmbientStrength;
    uniform sampler2D uMap; uniform float uHasMap; uniform float uAlphaMode; uniform float uTintStrength;
    varying vec3 vNormal; varying vec2 vUv; varying vec3 vView;
    void main(){
      vec3 n=normalize(vNormal);
      vec3 viewDir=normalize(vec3(0.0,0.42,3.65)-vView);
      vec3 keyLight=normalize(vec3(-0.48,0.82,0.62));
      vec3 fillLight=normalize(vec3(0.72,0.24,0.58));
      vec3 edgeLight=normalize(vec3(0.18,0.22,-0.96));
      float diffuse=max(dot(n,keyLight),0.0);
      float fill=max(dot(n,fillLight),0.0);
      float edge=max(dot(n,edgeLight),0.0);
      float rim=pow(1.0-max(dot(n,viewDir),0.0),2.6);
      vec3 base=uColor.rgb;
      vec4 texel=mix(vec4(1.0),texture2D(uMap,vUv),uHasMap);
      base*=texel.rgb;
      if(uTintStrength>0.001){ base=mix(base,uTint,uTintStrength); }
      if(uSurface<1.5){
        float warp=sin(vUv.x*47.0);
        float weft=sin(vUv.y*35.0+sin(vUv.x*9.0)*0.45);
        float grain=sin(vUv.x*37.0+vUv.y*29.0);
        // Keep the weave fine and low contrast. Larger modulation aliases into
        // a checker pattern on small displays instead of reading as fabric.
        base*=0.985+0.012*warp*weft+0.004*grain;
      }
      float spec=pow(max(dot(reflect(-keyLight,n),viewDir),0.0),uSurface<1.5?13.0:42.0);
      float broadSpec=pow(max(dot(reflect(-fillLight,n),viewDir),0.0),7.0);
      vec3 color=base*(0.36+0.58*diffuse+0.13*fill+0.035*edge)
        +vec3(0.72,0.66,0.82)*spec*(uSurface<1.5?0.035:0.11)
        +vec3(0.36,0.28,0.48)*broadSpec*0.035
        +uAmbientTint*rim*0.075;
      float ambientBounce=(0.10+0.22*diffuse+0.18*rim)*uAmbientStrength;
      color+=uAmbientTint*base*ambientBounce;
      if(uSurface>3.5 && uSurface<5.5){
        float pulse=0.55+0.45*sin(uTime*(uMode>1.5?3.7:2.1)+vUv.x*8.0);
        if(uMidiRing>0.5 && uMode>0.5 && uMode<1.5){
          float hue=fract(vUv.x+uTime*0.09);
          vec3 rainbow=clamp(abs(mod(hue*6.0+vec3(0.0,4.0,2.0),6.0)-3.0)-1.0,0.0,1.0);
          rainbow=rainbow*rainbow*(3.0-2.0*rainbow);
          color+=rainbow*(0.12+0.10*pulse);
        } else if(uMidiRing>0.5 && uMode>1.5 && uMode<2.5){
          float sweep=exp(-pow(abs(fract(vUv.x-uTime*0.32+0.5)-0.5)*7.0,2.0));
          color+=vec3(0.62,0.18,1.0)*(0.05+0.18*sweep);
        } else if(uMidiRing>0.5 && uMode>3.5){
          float sweep=0.5+0.5*sin(vUv.x*12.566-uTime*5.0);
          color+=mix(vec3(0.58,0.12,1.0),vec3(0.22,0.48,1.0),sweep)*0.82;
        } else if(uMidiRing>0.5 && uMode>2.5 && uMode<3.5){
          float shimmer=0.4+0.6*abs(sin(vUv.x*21.0+uTime*4.0));
          color+=vec3(0.68,0.25,1.0)*(0.06+0.16*shimmer);
        } else {
          color+=uColor.rgb*(0.10+0.16*pulse)*(uMode>0.5?1.0:0.18);
        }
      }
      if(uSurface>5.5 && uSurface<6.5){ color+=uColor.rgb*0.3; }
      float alpha=uColor.a*texel.a;
      if(uAlphaMode>1.5 && alpha<0.5) discard;
      gl_FragColor=vec4(color,alpha);
    }
  `;
  const program = gl.createProgram();
  gl.attachShader(program, compileShader(gl, gl.VERTEX_SHADER, vertexSource));
  gl.attachShader(program, compileShader(gl, gl.FRAGMENT_SHADER, fragmentSource));
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program) || "Не удалось запустить 3D-сцену.");
  gl.useProgram(program);
  const locations = {
    position: gl.getAttribLocation(program, "aPosition"), normal: gl.getAttribLocation(program, "aNormal"), uv: gl.getAttribLocation(program, "aUv"),
    mvp: gl.getUniformLocation(program, "uMvp"), model: gl.getUniformLocation(program, "uModel"), color: gl.getUniformLocation(program, "uColor"),
    surface: gl.getUniformLocation(program, "uSurface"), time: gl.getUniformLocation(program, "uTime"), mode: gl.getUniformLocation(program, "uMode"), tint: gl.getUniformLocation(program, "uTint"), ambientTint: gl.getUniformLocation(program, "uAmbientTint"), ambientStrength: gl.getUniformLocation(program, "uAmbientStrength"),
    midiRing: gl.getUniformLocation(program, "uMidiRing"), map: gl.getUniformLocation(program, "uMap"),
    hasMap: gl.getUniformLocation(program, "uHasMap"), alphaMode: gl.getUniformLocation(program, "uAlphaMode"), tintStrength: gl.getUniformLocation(program, "uTintStrength"),
  };
  gl.enable(gl.DEPTH_TEST);
  gl.enable(gl.BLEND);
  gl.blendFunc(gl.SRC_ALPHA, gl.ONE_MINUS_SRC_ALPHA);
  const result = { gl, program, locations, uintIndexExtension, meshes: [], tint: hexRgb(palette[currentColor] || "#90909b"), ambientTint: hexRgb("#806b98"), ambientUpdatedAt: 0, mode: 0, angle: 0, tilt: -0.14, zoom: 3.65, dragging: false, visible: true, lastFrameAt: 0, lastX: 0, lastY: 0, start: performance.now() };
  let resizeTimer = 0;
  const resizeCanvas = () => {
    window.clearTimeout(resizeTimer);
    // Qt WebEngine can repeatedly invalidate a WebGL surface while the native
    // window is being resized. Resize the backing store once after the layout settles.
    result.resizing = true;
    resizeTimer = window.setTimeout(() => {
      if (!canvas.isConnected || !result.gl || result.gl.isContextLost()) return;
      const pixelRatioLimit = appPreferences.graphics === "economy" ? 0.65 : appPreferences.graphics === "high" ? 1.15 : 0.85;
      const ratio = Math.min(window.devicePixelRatio || 1, pixelRatioLimit);
      const width = Math.max(1, Math.floor(canvas.clientWidth * ratio));
      const height = Math.max(1, Math.floor(canvas.clientHeight * ratio));
      if (canvas.width !== width || canvas.height !== height) {
        canvas.width = width;
        canvas.height = height;
      }
      result.gl.viewport(0, 0, canvas.width, canvas.height);
      result.resizing = false;
      result.lastFrameAt = 0;
      queueRenderFrame();
    }, 140);
  };
  if (window.ResizeObserver) {
    result.resizeObserver = new ResizeObserver(resizeCanvas);
    result.resizeObserver.observe(canvas);
  } else {
    result.resizeHandler = resizeCanvas;
    window.addEventListener("resize", resizeCanvas, { passive: true });
  }
  if (window.IntersectionObserver) {
    result.visible = false;
    result.visibilityObserver = new IntersectionObserver((entries) => {
      result.visible = !!(entries[0] && entries[0].isIntersecting);
      if (result.visible) queueRenderFrame();
    });
    result.visibilityObserver.observe(canvas);
  }
  resizeCanvas();
  setupModelInput(canvas, result);
  return result;
}

function queueRenderFrame() {
  if (renderLoopActive || !renderer || !renderer.meshes.length || !renderer.visible || document.hidden) return;
  renderLoopActive = true;
  window.requestAnimationFrame(renderFrame);
}

async function decodeGlbImage(bytes, mimeType) {
  const blob = new Blob([bytes], { type: mimeType || "image/png" });
  if (window.createImageBitmap) return createImageBitmap(blob);
  return new Promise((resolve, reject) => {
    const image = new Image();
    const url = URL.createObjectURL(blob);
    image.onload = () => { URL.revokeObjectURL(url); resolve(image); };
    image.onerror = () => { URL.revokeObjectURL(url); reject(new Error("Не удалось прочитать текстуру модели.")); };
    image.src = url;
  });
}

function nodeMatrix(node) {
  if (node.matrix && node.matrix.length === 16) return new Float32Array(node.matrix);
  const [x,y,z,w] = node.rotation || [0,0,0,1];
  const [sx,sy,sz] = node.scale || [1,1,1];
  const [tx,ty,tz] = node.translation || [0,0,0];
  const xx=x*x, yy=y*y, zz=z*z, xy=x*y, xz=x*z, yz=y*z, wx=w*x, wy=w*y, wz=w*z;
  return new Float32Array([
    (1-2*(yy+zz))*sx, (2*(xy+wz))*sx, (2*(xz-wy))*sx, 0,
    (2*(xy-wz))*sy, (1-2*(xx+zz))*sy, (2*(yz+wx))*sy, 0,
    (2*(xz+wy))*sz, (2*(yz-wx))*sz, (1-2*(xx+yy))*sz, 0,
    tx,ty,tz,1,
  ]);
}

function transformMesh(mesh, matrix) {
  const positions = new Float32Array(mesh.positions.length);
  const normals = new Float32Array(mesh.normals.length);
  for (let i=0;i<positions.length;i+=3) {
    const x=mesh.positions[i], y=mesh.positions[i+1], z=mesh.positions[i+2];
    positions[i]=matrix[0]*x+matrix[4]*y+matrix[8]*z+matrix[12];
    positions[i+1]=matrix[1]*x+matrix[5]*y+matrix[9]*z+matrix[13];
    positions[i+2]=matrix[2]*x+matrix[6]*y+matrix[10]*z+matrix[14];
    const nx=matrix[0]*mesh.normals[i]+matrix[4]*mesh.normals[i+1]+matrix[8]*mesh.normals[i+2];
    const ny=matrix[1]*mesh.normals[i]+matrix[5]*mesh.normals[i+1]+matrix[9]*mesh.normals[i+2];
    const nz=matrix[2]*mesh.normals[i]+matrix[6]*mesh.normals[i+1]+matrix[10]*mesh.normals[i+2];
    const length=Math.hypot(nx,ny,nz)||1;
    normals[i]=nx/length; normals[i+1]=ny/length; normals[i+2]=nz/length;
  }
  return { ...mesh, positions, normals };
}

function midiClockMeshes(panel) {
  if (!panel) return [];
  const width=0.34, height=0.62, stroke=0.105, radius=0.042, gap=0.10, colonWidth=0.14;
  const total=width*4+colonWidth+gap*4, left=panel.center[0]-total/2, centerY=panel.center[1], z=panel.front+0.008;
  const output=[];
  const dotsMesh=(name,dots)=>{
    const positions=[],normals=[],uv=[],indices=[];
    for(const [x,y,r] of dots){
      const base=positions.length/3;
      positions.push(x-r,y-r,z,x+r,y-r,z,x+r,y+r,z,x-r,y+r,z);
      normals.push(0,0,1,0,0,1,0,0,1,0,0,1); uv.push(0,0,1,0,1,1,0,1);
      indices.push(base,base+1,base+2,base,base+2,base+3);
    }
    output.push({name,positions:new Float32Array(positions),normals:new Float32Array(normals),uv:new Float32Array(uv),indices:new Uint16Array(indices),color:[0.94,0.91,1,1],surface:"pixel",alphaMode:"OPAQUE",variants:{},texture:null});
  };
  const horizontal=(cx,cy)=>Array.from({length:5},(_,i)=>[cx+(i-2)*(width-stroke)/4,cy,radius]);
  const vertical=(cx,cy)=>Array.from({length:4},(_,i)=>[cx,cy+(i-1.5)*(height/2-stroke)/3,radius]);
  let cursor=left;
  for(let digit=0;digit<4;digit++){
    const cx=cursor+width/2, top=centerY+height/2-stroke/2, mid=centerY, bottom=centerY-height/2+stroke/2;
    const leftX=cx-width/2+stroke/2, rightX=cx+width/2-stroke/2;
    const segs={a:horizontal(cx,top),g:horizontal(cx,mid),d:horizontal(cx,bottom),f:vertical(leftX,(top+mid)/2),b:vertical(rightX,(top+mid)/2),e:vertical(leftX,(mid+bottom)/2),c:vertical(rightX,(mid+bottom)/2)};
    for(const [segment,dots] of Object.entries(segs)) dotsMesh(`clock-digit-${digit}-seg-${segment}`,dots);
    cursor+=width+gap;
    if(digit===1){
      const colonX=cursor+colonWidth/2;
      dotsMesh("clock-colon-0",[[colonX,centerY+0.13,radius],[colonX,centerY-0.13,radius]]);
      cursor+=colonWidth+gap;
    }
  }
  return output;
}

async function parseGlb(buffer) {
  const view = new DataView(buffer);
  if (view.getUint32(0, true) !== 0x46546c67) throw new Error("Файл модели повреждён.");
  let offset = 12, documentData = null, binary = null;
  while (offset + 8 <= buffer.byteLength) {
    const length = view.getUint32(offset, true);
    const type = view.getUint32(offset + 4, true);
    const start = offset + 8;
    if (type === 0x4e4f534a) documentData = JSON.parse(new TextDecoder().decode(new Uint8Array(buffer, start, length)).trim());
    if (type === 0x004e4942) binary = new Uint8Array(buffer, start, length);
    offset = start + length;
  }
  if (!documentData || !binary) throw new Error("В модели отсутствуют данные геометрии.");
  const access = (accessorIndex) => {
    const accessor = documentData.accessors[accessorIndex];
    const viewInfo = documentData.bufferViews[accessor.bufferView];
    const componentCount = accessor.type === "VEC3" ? 3 : accessor.type === "VEC2" ? 2 : 1;
    const componentBytes = ({5120:1,5121:1,5122:2,5123:2,5125:4,5126:4})[accessor.componentType];
    if (!componentBytes) throw new Error("Тип данных модели не поддерживается.");
    const start = (viewInfo.byteOffset || 0) + (accessor.byteOffset || 0);
    const count = accessor.count * componentCount, stride = viewInfo.byteStride || componentBytes * componentCount;
    const dataView = new DataView(binary.buffer, binary.byteOffset + start, Math.max(0, (accessor.count - 1) * stride + componentBytes * componentCount));
    const values = accessor.componentType === 5126 ? new Float32Array(count) : accessor.componentType === 5125 ? new Uint32Array(count) : accessor.componentType === 5123 ? new Uint16Array(count) : accessor.componentType === 5121 ? new Uint8Array(count) : accessor.componentType === 5122 ? new Int16Array(count) : new Int8Array(count);
    for (let i=0;i<accessor.count;i++) for (let c=0;c<componentCount;c++) {
      const offset=i*stride+c*componentBytes, out=i*componentCount+c;
      if (accessor.componentType === 5126) values[out]=dataView.getFloat32(offset,true);
      else if (accessor.componentType === 5125) values[out]=dataView.getUint32(offset,true);
      else if (accessor.componentType === 5123) values[out]=dataView.getUint16(offset,true);
      else if (accessor.componentType === 5121) values[out]=dataView.getUint8(offset);
      else if (accessor.componentType === 5122) values[out]=dataView.getInt16(offset,true);
      else values[out]=dataView.getInt8(offset);
    }
    if (accessor.normalized && accessor.componentType !== 5126) {
      const max = accessor.componentType === 5120 ? 127 : accessor.componentType === 5121 ? 255 : accessor.componentType === 5122 ? 32767 : accessor.componentType === 5123 ? 65535 : 4294967295;
      for (let i=0;i<values.length;i++) values[i]=Math.max(-1,values[i]/max);
    }
    return values;
  };
  const images = await Promise.all((documentData.images || []).map(async (image) => {
    const imageView=documentData.bufferViews[image.bufferView], start=imageView.byteOffset||0;
    return decodeGlbImage(binary.slice(start,start+imageView.byteLength),image.mimeType);
  }));
  const gltfTextures = (documentData.textures || []).map((texture) => ({image:images[texture.source], sampler:documentData.samplers?.[texture.sampler]||{}}));
  const materials = documentData.materials || [];
  const suffixColors={black:"Чёрный",white:"Белый",red:"Красный",blue:"Синий",purple:"Фиолетовый",gray:"Серый",orange:"Оранжевый",raspberry:"Малиновый",emerald:"Изумруд"};
  const materialData = materials.map((material) => {
    const pbr=material.pbrMetallicRoughness||{};
    const emissive=material.emissiveFactor||[0,0,0];
    const baseTexture=pbr.baseColorTexture;
    const texture=baseTexture ? gltfTextures[baseTexture.index] : null;
    const variants={};
    const prefix=material.name ? `${material.name}_` : "";
    if(prefix) for(const [suffix,colorName] of Object.entries(suffixColors)) {
      const variant=materials.find((candidate)=>candidate.name===prefix+suffix);
      if(!variant) continue;
      const variantPbr=variant.pbrMetallicRoughness||{};
      variants[colorName]={
        color:variantPbr.baseColorFactor||variant.baseColorFactor||[1,1,1,1],
        texture:variantPbr.baseColorTexture?gltfTextures[variantPbr.baseColorTexture.index]:texture,
      };
    }
    const materialName = String(material.name || "").toLowerCase();
    const inferredSurface = /fabric|woven|textile|cloth/.test(materialName) ? "fabric"
      : /polymer|plastic|rubber|soft touch/.test(materialName) ? "plastic"
      : /led|diffuser|emissive|pixel/.test(materialName) ? "light"
      : /display|inset|glass/.test(materialName) ? "display"
      : /touch|panel|marking/.test(materialName) ? "panel"
      : /metal|usb|shell/.test(materialName) ? "plastic"
      : (Math.max(...emissive)>0.01?"light":"imported");
    return {name:material.name||"",color:pbr.baseColorFactor||material.baseColorFactor||[1,1,1,1],texture,emissive,
      variants,surface:(material.extras&&material.extras.surface)||inferredSurface,alphaMode:material.alphaMode||"OPAQUE"};
  });
  const meshes=[];
  const visit=(nodeIndex,parentMatrix)=>{
    const node=(documentData.nodes||[])[nodeIndex]; if(!node) return;
    const matrix=matMultiply(parentMatrix,nodeMatrix(node));
    if(Number.isInteger(node.mesh)) {
      const sourceMesh=documentData.meshes[node.mesh];
      for(const primitive of sourceMesh.primitives||[]) {
        const material=materialData[primitive.material]||materialData[0]||{};
        const positions=access(primitive.attributes.POSITION);
        const normals=primitive.attributes.NORMAL!==undefined?access(primitive.attributes.NORMAL):new Float32Array(positions.length);
        const uv=primitive.attributes.TEXCOORD_0!==undefined?access(primitive.attributes.TEXCOORD_0):new Float32Array(positions.length/3*2);
        const indices=primitive.indices!==undefined?access(primitive.indices):new Uint16Array(positions.length/3).map((_,i)=>i);
        const mesh=transformMesh({positions,normals,uv,indices,name:sourceMesh.name||node.name||"",...material},matrix);
        meshes.push({...mesh,alphaMode:material.alphaMode});
      }
    }
    for(const child of node.children||[]) visit(child,matrix);
  };
  const scene=documentData.scenes?.[documentData.scene||0];
  if(scene?.nodes?.length) for(const nodeIndex of scene.nodes) visit(nodeIndex,matIdentity());
  else for(let i=0;i<(documentData.nodes||[]).length;i++) if(!(documentData.nodes||[]).some((node)=>node.children?.includes(i))) visit(i,matIdentity());
  return meshes;
}

function uploadModel(gl, meshes) {
  const textureCache=new Map();
  const uploadTexture=(source)=>{
    if(!source?.image) return null;
    if(textureCache.has(source.image)) return textureCache.get(source.image);
    const texture=gl.createTexture(); gl.bindTexture(gl.TEXTURE_2D,texture);
    gl.pixelStorei(gl.UNPACK_FLIP_Y_WEBGL,false); gl.pixelStorei(gl.UNPACK_PREMULTIPLY_ALPHA_WEBGL,false);
    gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,source.image);
    const sampler=source.sampler||{};
    const wrap=(value)=>value===33071?gl.CLAMP_TO_EDGE:value===33648?gl.MIRRORED_REPEAT:gl.REPEAT;
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_S,wrap(sampler.wrapS)); gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_WRAP_T,wrap(sampler.wrapT));
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MAG_FILTER,sampler.magFilter===9728?gl.NEAREST:gl.LINEAR);
    gl.texParameteri(gl.TEXTURE_2D,gl.TEXTURE_MIN_FILTER,gl.LINEAR_MIPMAP_LINEAR); gl.generateMipmap(gl.TEXTURE_2D);
    textureCache.set(source.image,texture);
    return texture;
  };
  return meshes.map((mesh) => {
    let indices = mesh.indices;
    if (!(indices instanceof Uint16Array)) {
      let maxIndex = 0;
      for (let i=0;i<indices.length;i++) maxIndex = Math.max(maxIndex, indices[i]);
      if (maxIndex <= 65535) indices = new Uint16Array(indices);
      else if (!(indices instanceof Uint32Array) || !gl.getExtension("OES_element_index_uint")) {
        throw new Error("Эта модель слишком велика для видеодрайвера.");
      }
    }
    const buffers = {};
    for (const [name, data] of [["position", mesh.positions], ["normal", mesh.normals], ["uv", mesh.uv]]) {
      buffers[name] = gl.createBuffer();
      gl.bindBuffer(gl.ARRAY_BUFFER, buffers[name]);
      gl.bufferData(gl.ARRAY_BUFFER, data, gl.STATIC_DRAW);
    }
    buffers.index = gl.createBuffer();
    gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, buffers.index);
    gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, indices, gl.STATIC_DRAW);
    const variants=Object.fromEntries(Object.entries(mesh.variants||{}).map(([name,variant])=>[name,{...variant,texture:uploadTexture(variant.texture)}]));
    return { ...mesh, indices, texture:uploadTexture(mesh.texture), variants, buffers, indexType: indices instanceof Uint32Array ? gl.UNSIGNED_INT : gl.UNSIGNED_SHORT };
  });
}

function disposeModel(scene) {
  if (!scene) return;
  const textures=new Set();
  for (const mesh of scene.meshes) {
    scene.gl.deleteBuffer(mesh.buffers.position); scene.gl.deleteBuffer(mesh.buffers.normal); scene.gl.deleteBuffer(mesh.buffers.uv); scene.gl.deleteBuffer(mesh.buffers.index);
    if(mesh.texture) textures.add(mesh.texture);
    for(const variant of Object.values(mesh.variants||{})) if(variant.texture) textures.add(variant.texture);
  }
  for(const texture of textures) scene.gl.deleteTexture(texture);
}

function matIdentity() { return new Float32Array([1,0,0,0, 0,1,0,0, 0,0,1,0, 0,0,0,1]); }
function matMultiply(a, b) {
  const out = new Float32Array(16);
  for (let col = 0; col < 4; col++) for (let row = 0; row < 4; row++) {
    out[col * 4 + row] = a[row] * b[col * 4] + a[4 + row] * b[col * 4 + 1] + a[8 + row] * b[col * 4 + 2] + a[12 + row] * b[col * 4 + 3];
  }
  return out;
}
function matPerspective(fov, aspect, near, far) {
  const f = 1 / Math.tan(fov / 2), nf = 1 / (near - far);
  return new Float32Array([f/aspect,0,0,0, 0,f,0,0, 0,0,(far+near)*nf,-1, 0,0,2*far*near*nf,0]);
}
function matLookAt(eye, center, up) {
  const normalize = (v) => { const length = Math.hypot(...v) || 1; return v.map((x) => x / length); };
  const cross = (a,b) => [a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0]];
  const dot = (a,b) => a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
  const z = normalize([eye[0]-center[0], eye[1]-center[1], eye[2]-center[2]]);
  const x = normalize(cross(up,z)); const y = cross(z,x);
  return new Float32Array([x[0],y[0],z[0],0, x[1],y[1],z[1],0, x[2],y[2],z[2],0, -dot(x,eye),-dot(y,eye),-dot(z,eye),1]);
}
function matRotationX(angle) { const c=Math.cos(angle),s=Math.sin(angle); return new Float32Array([1,0,0,0, 0,c,s,0, 0,-s,c,0, 0,0,0,1]); }
function matRotationY(angle) { const c=Math.cos(angle),s=Math.sin(angle); return new Float32Array([c,0,-s,0, 0,1,0,0, s,0,c,0, 0,0,0,1]); }
function matScale(scale) { return new Float32Array([scale,0,0,0, 0,scale,0,0, 0,0,scale,0, 0,0,0,1]); }
function matTranslate(x, y, z) { const out=matIdentity(); out[12]=x || 0; out[13]=y || 0; out[14]=z || 0; return out; }

function setupModelInput(canvas, scene) {
  let pointer = null;
  canvas.addEventListener("pointerdown", (event) => {
    if (event.button !== 0) return;
    pointer = { id: event.pointerId, x: event.clientX, y: event.clientY, lastX: event.clientX, lastY: event.clientY, moved: false };
    scene.dragging = false;
    canvas.setPointerCapture(event.pointerId);
  });
  canvas.addEventListener("pointermove", (event) => {
    if (!pointer || pointer.id !== event.pointerId) return;
    const dx = event.clientX - pointer.lastX;
    const dy = event.clientY - pointer.lastY;
    if (!pointer.moved && Math.hypot(event.clientX - pointer.x, event.clientY - pointer.y) < 4) return;
    pointer.moved = true;
    scene.dragging = true;
    scene.angle += dx * 0.008;
    scene.tilt = Math.max(-0.48, Math.min(0.42, scene.tilt + dy * 0.006));
    pointer.lastX = event.clientX;
    pointer.lastY = event.clientY;
  });
  const release = (event) => {
    if (pointer && (!event || event.pointerId === pointer.id)) pointer = null;
    scene.dragging = false;
  };
  canvas.addEventListener("pointerup", release);
  canvas.addEventListener("pointercancel", release);
  canvas.addEventListener("lostpointercapture", release);
  canvas.addEventListener("wheel", (event) => { event.preventDefault(); scene.zoom = Math.max(2.5, Math.min(5.5, scene.zoom + event.deltaY * 0.003)); }, { passive: false });
}

function initStageFx() { /* Replaced by a lightweight CSS stage glow in 1.6.5. */ }

function renderFrame(now) {
  if (!renderer || !renderer.meshes.length || !renderer.visible || document.hidden || renderer.resizing) {
    renderLoopActive = false;
    return;
  }
  {
    const frameInterval = appPreferences.graphics === "economy" ? 1000 / 12 : appPreferences.graphics === "high" ? 1000 / 24 : 1000 / 18;
    if (now - renderer.lastFrameAt < frameInterval) { window.requestAnimationFrame(renderFrame); return; }
    renderer.lastFrameAt = now;
    const { gl, program, locations } = renderer;
    const canvas = gl.canvas;
    const width = Math.max(1, canvas.width);
    const height = Math.max(1, canvas.height);
    gl.viewport(0,0,width,height); gl.clearColor(0,0,0,0); gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT); gl.useProgram(program);
    const elapsed=(now-renderer.start)/1000;
    const motionReduced = appPreferences.animations !== true || window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    // Slowly turn the station at rest; dragging always takes over immediately.
    const idleSway = motionReduced ? 0 : Math.sin(elapsed * 0.32) * 0.018;
    const idleTurn = motionReduced ? 0 : elapsed * 0.12;
    const bob = motionReduced ? 0 : renderer.mode===2 ? Math.sin(elapsed*2.4)*0.018 : renderer.mode===3 ? Math.sin(elapsed*1.8)*0.014 : 0;
    const rotation=matMultiply(matRotationY(renderer.angle + idleTurn + idleSway),matRotationX(renderer.tilt));
    const center = renderer.modelCenter || [0,0,0];
    const model=matMultiply(matMultiply(rotation,matScale(renderer.modelScale || 0.91)),matTranslate(-center[0],bob-center[1],-center[2]));
    const view=matLookAt([0,0.42,renderer.zoom],[0,0,0],[0,1,0]);
    const projection=matPerspective(0.66,width/height,0.1,30);
    const mvp=matMultiply(projection,matMultiply(view,model));
    gl.uniformMatrix4fv(locations.mvp,false,mvp); gl.uniformMatrix4fv(locations.model,false,model);
    gl.uniform3fv(locations.tint,renderer.tint);
    if (!ambientRendererTarget || now-ambientRendererReadAt>500) {
      const rootStyle=getComputedStyle(document.documentElement);
      const colorA=rootStyle.getPropertyValue("--ambient-a").trim();
      const colorB=rootStyle.getPropertyValue("--ambient-b").trim();
      const colorC=rootStyle.getPropertyValue("--ambient-c").trim();
      const rgbA=hexRgb(/^#[\da-f]{6}$/i.test(colorA)?colorA:"#806b98");
      const rgbB=hexRgb(/^#[\da-f]{6}$/i.test(colorB)?colorB:"#51465f");
      const rgbC=hexRgb(/^#[\da-f]{6}$/i.test(colorC)?colorC:"#9a86aa");
      ambientRendererTarget=rgbA.map((value,index)=>Math.min(1,value*.58+rgbB[index]*.24+rgbC[index]*.18));
      ambientRendererReadAt=now;
    }
    const ambientTarget=ambientRendererTarget;
    const ambientBlend=1-Math.exp(-Math.min(0.08,Math.max(0,now-renderer.ambientUpdatedAt))/650);
    renderer.ambientTint=renderer.ambientTint.map((value,index)=>value+(ambientTarget[index]-value)*ambientBlend);
    renderer.ambientUpdatedAt=now;
    gl.uniform3fv(locations.ambientTint,renderer.ambientTint);
    gl.uniform1f(locations.ambientStrength,renderer.mode===0?0.76:0.84);
    gl.uniform1f(locations.time,motionReduced?0:elapsed); gl.uniform1f(locations.mode,renderer.mode);
    const materialSurface={fabric:1,plastic:2,panel:3,display:4,light:5,pixel:5,lens:6,imported:7};
    const digits = [
      {a:1,b:1,c:1,d:1,e:1,f:1,g:0}, {a:0,b:1,c:1,d:0,e:0,f:0,g:0},
      {a:1,b:1,c:0,d:1,e:1,f:0,g:1}, {a:1,b:1,c:1,d:1,e:0,f:0,g:1},
      {a:0,b:1,c:1,d:0,e:0,f:1,g:1}, {a:1,b:0,c:1,d:1,e:0,f:1,g:1},
      {a:1,b:0,c:1,d:1,e:1,f:1,g:1}, {a:1,b:1,c:1,d:0,e:0,f:0,g:0},
      {a:1,b:1,c:1,d:1,e:1,f:1,g:1}, {a:1,b:1,c:1,d:1,e:0,f:1,g:1},
    ];
    const matrixDigits = [
      ["01110","10001","10011","10101","11001","10001","01110"],
      ["00100","01100","00100","00100","00100","00100","01110"],
      ["01110","10001","00001","00010","00100","01000","11111"],
      ["11110","00001","00001","01110","00001","00001","11110"],
      ["00010","00110","01010","10010","11111","00010","00010"],
      ["11111","10000","10000","11110","00001","00001","11110"],
      ["01110","10000","10000","11110","10001","10001","01110"],
      ["11111","00001","00010","00100","01000","01000","01000"],
      ["01110","10001","10001","01110","10001","10001","01110"],
      ["01110","10001","10001","01111","00001","00001","01110"],
    ];
    const segmentClock = ["clock-32", "clock-36", "midi-clock", "screen"].includes(renderer.display);
    const matrixClock = renderer.display === "matrix-clock";
    const nowDate = new Date();
    const timeText = `${String(nowDate.getHours()).padStart(2, "0")}${String(nowDate.getMinutes()).padStart(2, "0")}`;
    const clockColorOn = [0.92, 0.88, 1, 1], clockColorOff = [0.045, 0.04, 0.058, 1];
    for (const mesh of renderer.meshes) {
      const variant=mesh.variants?.[currentColor];
      let color = variant?.color||mesh.color;
      const texture=variant?.texture||mesh.texture;
      let surface = materialSurface[mesh.surface] || 2;
      const animatedLight = mesh.surface === "light" ? 1 : 0;
      let clockMatch = mesh.name.match(/^clock-digit-(\d)-seg-([a-g])$/);
      if (clockMatch) {
        if (!segmentClock) continue;
        const digitIndex = Number(clockMatch[1]), segment = clockMatch[2];
        color = digits[Number(timeText[digitIndex])][segment] ? clockColorOn : clockColorOff;
        surface = 5;
      } else if (mesh.name.startsWith("clock-colon-")) {
        if (!segmentClock) continue;
        color = nowDate.getSeconds() % 2 === 0 ? clockColorOn : clockColorOff;
        surface = 5;
      } else if (mesh.name.startsWith("matrix-digit-")) {
        if (!matrixClock) continue;
        clockMatch = mesh.name.match(/^matrix-digit-(\d)-pixel-(\d)-(\d)$/);
        if (!clockMatch) continue;
        const [, digit, row, col] = clockMatch.map(Number);
        color = matrixDigits[Number(timeText[digit])][row][col] === "1" ? clockColorOn : clockColorOff;
        surface = 5;
      } else if (mesh.name.startsWith("matrix-colon-")) {
        if (!matrixClock) continue;
        color = nowDate.getSeconds() % 2 === 0 ? clockColorOn : clockColorOff;
        surface = 5;
      } else if (mesh.name.startsWith("Clock LED ")) {
        if (renderer.display !== "midi-clock") continue;
        const match = mesh.name.match(/^Clock LED (\d)-(\d)-(\d)$/);
        if (!match) continue;
        const [, digitText, rowText, colText] = match;
        const digitIndex = Number(digitText), row = Number(rowText), col = Number(colText);
        const glyph = matrixDigits[Number(timeText[digitIndex])];
        color = glyph && glyph[row] && glyph[row][col] === "1" ? clockColorOn : clockColorOff;
        surface = 5;
      } else if (mesh.name.startsWith("Clock colon LED")) {
        if (renderer.display !== "midi-clock") continue;
        color = nowDate.getSeconds() % 2 === 0 ? clockColorOn : clockColorOff;
        surface = 5;
      } else if (mesh.name.startsWith("midi-emotion-pixel-")) {
        if (renderer.display !== "midi-clock") continue;
        const [, rowText, colText] = mesh.name.match(/^midi-emotion-pixel-(\d)-(\d)$/) || [];
        if (rowText === undefined) continue;
        const row = Number(rowText), col = Number(colText);
        let lit = false;
        if (renderer.mode === 1) {
          const height = 1 + Math.floor((1 + Math.sin(elapsed * 5 + col * 1.3)) * 1.15);
          lit = 2 - row < height;
        } else if (renderer.mode >= 2 && renderer.mode <= 4) {
          lit = ["10001", "00000", "01110"][row][col] === "1";
        }
        color = lit ? clockColorOn : clockColorOff;
        surface = 5;
      }
      gl.uniform4fv(locations.color, color);
      gl.uniform1f(locations.surface, surface);
      const tintStrength = renderer.loadedSlug === "midi" ? (surface === 1 ? 0.76 : 0) : (surface === 1 ? 0.76 : surface === 2 ? 0.66 : 0);
      gl.uniform1f(locations.tintStrength, tintStrength);
      gl.uniform1f(locations.midiRing, animatedLight);
      gl.uniform1f(locations.alphaMode,mesh.alphaMode==="MASK"?2:mesh.alphaMode==="BLEND"?1:0);
      gl.activeTexture(gl.TEXTURE0); gl.bindTexture(gl.TEXTURE_2D,texture||null);
      gl.uniform1i(locations.map,0); gl.uniform1f(locations.hasMap,texture?1:0);
      gl.bindBuffer(gl.ARRAY_BUFFER,mesh.buffers.position); gl.enableVertexAttribArray(locations.position); gl.vertexAttribPointer(locations.position,3,gl.FLOAT,false,0,0);
      gl.bindBuffer(gl.ARRAY_BUFFER,mesh.buffers.normal); gl.enableVertexAttribArray(locations.normal); gl.vertexAttribPointer(locations.normal,3,gl.FLOAT,false,0,0);
      gl.bindBuffer(gl.ARRAY_BUFFER,mesh.buffers.uv); gl.enableVertexAttribArray(locations.uv); gl.vertexAttribPointer(locations.uv,2,gl.FLOAT,false,0,0);
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER,mesh.buffers.index);
      gl.drawElements(gl.TRIANGLES,mesh.indices.length,mesh.indexType,0);
    }
  }
  const reducedMotion = appPreferences.animations !== true || window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  const clockDisplay = ["clock-32", "clock-36", "midi-clock", "screen", "matrix-clock"].includes(renderer.display);
  if (!reducedMotion) {
    window.requestAnimationFrame(renderFrame);
  } else if (clockDisplay) {
    renderLoopActive = false;
    window.setTimeout(() => queueRenderFrame(), 1000);
  } else {
    // Static preview: draw once and release the GPU instead of rendering 18–30 idle frames per second.
    renderLoopActive = false;
  }
}

function hexRgb(hex) {
  const value=parseInt(String(hex).replace("#",""),16);
  return new Float32Array([((value>>16)&255)/255,((value>>8)&255)/255,(value&255)/255]);
}

async function loadModel(name) {
  return; // The 3D product render is replaced by the lightweight Audio Sphere.
  const model = catalog.find((item) => item.name === name);
  if (!model || !backend) return;
  if (renderer && renderer.loadedSlug === model.slug && renderer.meshes.length) return;
  const loadId = ++modelLoadSequence;
  el("modelLoading").classList.remove("hidden");
  el("modelNote").textContent = model.source
    ? "Загружена исходная 3D-модель; время на Миди синхронизируется с компьютером, а цвет меняется только в превью."
    : "Модель показывает примерный внешний вид; цвет меняется только в превью.";
  try {
    if (!renderer) renderer = createRenderer(el("speakerCanvas"));
    const encoded = await new Promise((resolve) => { const handler = (raw) => { let result; try { result = JSON.parse(raw); } catch { result = null; } if (result?.slug !== model.slug) return; backend.modelReady.disconnect(handler); resolve(result.data || ""); }; backend.modelReady.connect(handler); backend.requestModel(model.slug); });
    if (loadId !== modelLoadSequence) return;
    if (!encoded) throw new Error("GLB-модель не найдена в приложении.");
    const binary = Uint8Array.from(atob(encoded), (character) => character.charCodeAt(0)).buffer;
    const parsedMeshes = await parseGlb(binary);
    if (loadId !== modelLoadSequence) { for(const mesh of parsedMeshes) mesh.texture?.image?.close?.(); return; }
    const bounds = { min: [Infinity,Infinity,Infinity], max: [-Infinity,-Infinity,-Infinity] };
    const meshBounds=[];
    for (const mesh of parsedMeshes) {
      const local={min:[Infinity,Infinity,Infinity],max:[-Infinity,-Infinity,-Infinity]};
      for (let i=0;i<mesh.positions.length;i+=3) {
      for (let axis=0;axis<3;axis++) {
        local.min[axis]=Math.min(local.min[axis],mesh.positions[i+axis]);
        local.max[axis]=Math.max(local.max[axis],mesh.positions[i+axis]);
        bounds.min[axis] = Math.min(bounds.min[axis], local.min[axis]);
        bounds.max[axis] = Math.max(bounds.max[axis], local.max[axis]);
      }
      }
      meshBounds.push(local);
    }
    const meshes = uploadModel(renderer.gl, parsedMeshes);
    for (const mesh of meshes) for (let i=0;i<mesh.positions.length;i+=3) for(let axis=0;axis<3;axis++) {
      bounds.min[axis]=Math.min(bounds.min[axis],mesh.positions[i+axis]);
      bounds.max[axis]=Math.max(bounds.max[axis],mesh.positions[i+axis]);
    }
    renderer.modelCenter = bounds.min.map((value, axis) => (value + bounds.max[axis]) * 0.5);
    renderer.modelScale = 1.68 / Math.max(...bounds.max.map((value, axis) => value - bounds.min[axis]));
    renderer.angle = 0;
    renderer.tilt = -0.14;
    disposeModel({ gl: renderer.gl, meshes: renderer.meshes });
    renderer.meshes = meshes;
    renderer.loadedSlug = model.slug;
    renderer.display = model.display || "none";
    renderer.tint = hexRgb(palette[currentColor] || "#90909b");
    el("modelLoading").classList.add("hidden");
    queueRenderFrame();
  } catch (error) {
    if (loadId !== modelLoadSequence) return;
    el("modelLoading").textContent = "3D-модель сейчас недоступна";
    el("modelLoading").classList.remove("hidden");
    console.error("Не удалось загрузить модель станции:", error);
  }
}

setupMicrophone();
initializeBackend();
document.addEventListener("visibilitychange", () => { if (!document.hidden) queueRenderFrame(); });

