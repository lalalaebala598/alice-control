import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import test from 'node:test';

const root = path.resolve(import.meta.dirname, '..');
const html = fs.readFileSync(path.join(root, 'ui', 'index.html'), 'utf8');
const app = fs.readFileSync(path.join(root, 'ui', 'app.js'), 'utf8');
const styles = fs.readFileSync(path.join(root, 'ui', 'styles.css'), 'utf8');
const sphere = fs.readFileSync(path.join(root, 'ui', 'audio-sphere.js'), 'utf8');
const sphereStyles = fs.readFileSync(path.join(root, 'ui', 'audio-sphere.css'), 'utf8');
const updater = fs.readFileSync(path.join(root, 'alice_control', 'updater.py'), 'utf8');
const installer = fs.readFileSync(path.join(root, 'installer', 'Setup.cs'), 'utf8');
const musicLibrary = fs.readFileSync(path.join(root, 'alice_control', 'music_library.py'), 'utf8');

test('all literal DOM ids referenced by the app exist in the page', () => {
  const ids = new Set([...html.matchAll(/\bid="([^"]+)"/g)].map((match) => match[1]));
  const references = [...app.matchAll(/\bel\("([^"]+)"\)/g)].map((match) => match[1]);
  const missing = [...new Set(references.filter((id) => !ids.has(id)))];
  assert.deepEqual(missing, []);
});

test('every backend slot called by the UI is exposed by the Python backend', () => {
  const backend = fs.readFileSync(path.join(root, 'main.py'), 'utf8');
  const calls = [...app.matchAll(/\bbackend\.([A-Za-z][A-Za-z0-9_]*)\s*\(/g)].map((match) => match[1]);
  const missing = [...new Set(calls.filter((name) => !new RegExp(`def ${name}\s*\\(`).test(backend)))];
  assert.deepEqual(missing, []);
});

test('major 4.0 UI exposes liked albums and primary station selection', () => {
  assert.match(html, /data-liked-view="albums"/);
  assert.match(html, /id="likedAlbumsGrid"/);
  assert.match(html, /id="winterSettingsPanel"/);
  assert.match(app, /function renderLikedAlbums\(/);
  assert.match(app, /setPrimaryStation\(key\)/);
  const backendSource = fs.readFileSync(path.join(root, 'main.py'), 'utf8');
  assert.match(backendSource, /def setPrimaryStation\(/);
});

test('headphone volume uses one-percent immediate control and persists on the backend', () => {
  assert.match(app, /const step = pcPlaybackMode \? 1 : 5/);
  assert.match(app, /backend\?\.setPcVolume\(value\)/);
  const backendSource = fs.readFileSync(path.join(root, 'main.py'), 'utf8');
  assert.match(backendSource, /"headphone_volume": headphone_volume/);
  assert.match(backendSource, /save_preferences\(self\.preferences\)/);
});

test('music UI uses the custom picker and exposes conditional station seeking', () => {
  assert.match(html, /id="modelPickerMenu"/);
  assert.doesNotMatch(html, /<select[^>]*id="modelSelect"/);
  assert.match(html, /id="overviewSeek"[^>]+type="range"/);
  assert.match(html, /id="musicSeek"[^>]+type="range"/);
  assert.equal([...html.matchAll(/data-seek-offset=/g)].length, 0);
  assert.match(app, /function updateSeekJumps\(seekable\)/);
  assert.match(app, /Math\.min\(stateDuration, Math\.max\(0, current \+ offset\)\)/);
  assert.match(app, /backend\.seek\(selected/);
  assert.match(app, /state\.seekable === true/);
  assert.match(app, /backend\.transportFinished\.connect/);
});

test('choosing a station updates selection in place and keeps the Ask Alice panel mounted', () => {
  const selection = app.match(/function selectDevice\([\s\S]*?\n\}/)?.[0] || '';
  assert.ok(selection);
  assert.doesNotMatch(selection, /renderStationLists\(/);
  assert.match(app, /button\.dataset\.stationKey = key/);
  assert.match(app, /button\.classList\.toggle\("selected", button\.dataset\.stationKey === selected\)/);
  assert.match(html, /<section class="surface quick-command-surface">[\s\S]*?id="quickCommandForm"[\s\S]*?id="quickResult"/);
  assert.doesNotMatch(selection, /quickCommandSurface|quickCommandForm\.remove|quickResult\.remove/);
});

test('Alice uses a triangular emblem and animates its violet fill for active states', () => {
  assert.match(html, /class="alice-hero-orb" id="assistantOrb"[\s\S]*?class="alice-orb-core"/);
  assert.match(html, /<symbol id="i-alice"[^>]*>[\s\S]*?L[0-9.]+ [0-9.]+/);
  assert.match(app, /assistantOrb"\)\.classList\.toggle\("active", !!active\)/);
  const styles = fs.readFileSync(path.join(root, 'ui', 'styles.css'), 'utf8');
  assert.match(styles, /\.alice-hero-orb\s*\{/);
  assert.match(styles, /prefers-reduced-motion:\s*reduce/);
});

test('Audio Sphere replaces the 3D speaker preview and keeps the music stage wired', () => {
  assert.match(html, /id="audioSphereCanvas"/);
  assert.match(html, /id="audioSphereMode"/);
  assert.match(html, /audio-sphere\.css/);
  assert.match(html, /audio-sphere\.js/);
  assert.match(sphere, /createRadialGradient/);
  assert.match(sphere, /stage\.classList\.contains\("is-playing"\)/);
  assert.match(sphere, /stage\.classList\.contains\("is-listening"\)/);
  assert.match(sphere, /getImageData/);
  assert.match(sphere, /scheduleDraw/);
  assert.match(sphereStyles, /#speakerStage #speakerCanvas/);
  assert.match(sphere, /function drawSphere/);
  assert.match(sphere, /bezierCurveTo/);
  assert.match(sphere, /paletteMix/);
  assert.match(html, /id="legacyAppearanceControls" hidden/);
  assert.doesNotMatch(html, /class="appearance-save-row"/);
  assert.doesNotMatch(html, /class="swatches"/);
  assert.match(sphereStyles, /linear-gradient\(145deg/);
  assert.match(app, /async function loadModel\(name\) \{\s*return;/);
});

test('QR login instructions disappear after the Yandex account connects', () => {
  assert.match(html, /class="settings-row qr-row" id="qrRow"/);
  assert.match(app, /el\("qrRow"\)\.hidden = authConnected/);
});

test('settings expose saved animation, graphics, notification, and autostart controls', () => {
  for (const id of ['autoStartToggle', 'notificationsToggle', 'animationsToggle', 'preferencesStatus']) assert.match(html, new RegExp(`id="${id}"`));
  for (const quality of ['economy', 'balanced', 'high']) assert.match(html, new RegExp(`data-graphics-quality="${quality}"`));
  for (const slot of ['getPreferences', 'savePreferences', 'getAutoStart', 'setAutoStart', 'notifyUser']) assert.match(app, new RegExp(`backend\.${slot}\s*\\(`));
  assert.match(app, /pixelRatioLimit = appPreferences\.graphics/);
  assert.match(app, /appPreferences\.animations !== true/);
  assert.match(app, /previousOnlineState\.get\(key\) === device\.online/);
});



test('playback refresh stays fast and transport commands do not wait for repeated state reads', () => {
  assert.match(app, /refreshTimer = window\.setInterval\(\(\) => \{ if \(!document\.hidden && selected\) refresh\(\); \}, 4000\)/);
  assert.match(app, /window\.setTimeout\(refresh, completedAction === "seek" \? 250 : 450\)/);
  assert.doesNotMatch(app, /window\.setTimeout\(refresh, 1000\)/);
  assert.doesNotMatch(app, /window\.setTimeout\(refresh, 2200\)/);
  assert.match(app, /1000 \/ 18/);
  assert.match(app, /preserveDrawingBuffer: false/);
});

test('optimistic play and pause state is protected from stale polling snapshots', () => {
  assert.match(app, /optimisticPlaybackUntil/);
  assert.match(app, /incomingTrackKey === optimisticPlaybackTrackKey/);
  assert.match(app, /optimisticPlaybackValue = action === "play"/);
});


test("automatic update checks are repeated periodically and on return to the app", () => {
  assert.match(app, /4 \* 60 \* 60 \* 1000/);
  assert.match(app, /visibilitychange/);
  assert.match(app, /backend\.checkForUpdates\(false\)/);
});

test("microphone initialization and runtime errors are guarded", () => {
  assert.match(app, /function setupMicrophone\(\)[\s\S]*?try \{[\s\S]*?recognition\.start\(\)/);
  assert.match(app, /recognition\.abort\(\)/);
  assert.match(app, /Используй ввод команды текстом/);
});

test("WebGL canvas backing store resizes after window layout settles", () => {
  assert.match(app, /new ResizeObserver\(resizeCanvas\)/);
  assert.match(app, /setTimeout\(\(\) => \{[\s\S]*?canvas\.width = width/);
  assert.match(app, /renderer\.resizing/);
  assert.doesNotMatch(app, /canvas\.width=width; canvas\.height=height;/);
});


test("artwork lookup identity ignores transient station request IDs", () => {
  const source = app.match(/function trackSignature\(state\) \{[\s\S]*?\n\}/)?.[0];
  assert.ok(source, "trackSignature must exist");
  const trackSignature = new Function("stateHasTrack", source + "; return trackSignature;")(
    (state) => !!(state && (String(state.title || "").trim() || String(state.artist || "").trim() || String(state.album || "").trim()))
  );
  const first = { track_id: "request-001", title: "Трек", artist: "Исполнитель", album: "Альбом" };
  const nextPoll = { ...first, track_id: "request-002" };
  assert.equal(trackSignature(first), trackSignature(nextPoll));
  assert.notEqual(trackSignature(first), trackSignature({ ...first, title: "Другой трек" }));
});

test("track artwork lookup runs both when station omits a cover URL and when image loading fails", () => {
  assert.match(app, /function startCoverFallback\(state\)/);
  assert.match(app, /Каталоги не нашли обложку для этого трека/);
  assert.match(app, /Обложка пока не найдена\. Повторим поиск автоматически/);
  assert.match(app, /else if \(hasTrack\)[\s\S]*?startCoverFallback\(state\)/);
  assert.match(app, /if \(requestKind === "direct" && sourceUrl\) \{\s*failedCoverUrl = sourceUrl;/);
  assert.match(app, /displayedCoverTrackKey = trackKey/);
  const ready = app.match(/function renderCoverReady\(raw\) \{[\s\S]*?\n\}/)?.[0] || '';
  assert.doesNotMatch(ready, /displayedCoverTrackKey = requestTrackKey/);
  assert.match(app, /backend\.resolveCover\(fallbackId, title, artist, album, String\(state\.duration \|\| ""\), String\(state\.version \|\| ""\), ""\)/);
  assert.match(app, /backend\.cancelCover\(activeCoverId\)/);
  assert.match(app, /function requestCover\(url, trackKey\)/);
});


test('cover artwork is marked visible only after the image loads and retries after a failed image', () => {
  const showCover = app.match(/function showCover\(dataUrl, options = \{\}\) \{[\s\S]*?\n\}/)?.[0] || '';
  const present = app.match(/function presentCoverData\([\s\S]*?\n\}/)?.[0] || '';
  const ready = app.match(/function renderCoverReady\(raw\) \{[\s\S]*?\n\}/)?.[0] || '';
  assert.ok(showCover);
  assert.match(showCover, /image\.onload\s*=\s*\(\)\s*=>/);
  assert.match(showCover, /image\.onerror\s*=\s*\(\)\s*=>/);
  assert.match(showCover, /displayedCoverTrackKey = trackKey/);
  assert.match(showCover, /startCoverFallback\(currentState\)/);
  assert.match(showCover, /renderId !== coverRenderSequence/);
  assert.ok(present);
  assert.match(ready, /presentCoverData\(result\.data, requestTrackKey, requestKind, sourceUrl\)/);
  assert.doesNotMatch(ready, /displayedCoverTrackKey = requestTrackKey/);
});

test('listening history is written only by the backend and read through QWebChannel callbacks', () => {
  const backend = fs.readFileSync(path.join(root, 'main.py'), 'utf8');
  assert.match(backend, /self\.listening_history\.record_station_state\(device_key, station, state\)/);
  assert.match(backend, /def getListeningHistory\(self\)/);
  assert.doesNotMatch(app, /recordListeningHistory/);
  assert.match(app, /backend\.getListeningHistory\(\(raw\)=>renderListeningHistory\(raw\)\)/);
  assert.match(app, /backend\.clearListeningHistory\(\(raw\)=>/);
  assert.match(app, /backend\.historyUpdated\.connect\(\(raw\)=>/);
  const history = fs.readFileSync(path.join(root, 'alice_control', 'listening_history.py'), 'utf8');
  assert.match(history, /def record_station_state\(/);
  assert.match(history, /os\.fsync/);
});

test('station polling does not start a second artwork lookup beside the frontend request', () => {
  const backend = fs.readFileSync(path.join(root, 'main.py'), 'utf8');
  const worker = backend.match(/def _state_worker\(self, key, device\):[\s\S]*?\n    @Slot/)?.[0] || '';
  assert.match(worker, /self\.glagol\.read_state\(device\)/);
  assert.doesNotMatch(worker, /resolve_track_cover/);
  const artwork = fs.readFileSync(path.join(root, 'alice_control', 'artwork.py'), 'utf8');
  assert.match(backend, /ArtworkEngine\(COVER_DIR, self\.glagol\.resolve_track_cover\)/);
  assert.match(backend, /self\.artwork\.resolve_track\(/);
  assert.match(artwork, /async def resolve_track\(/);
  assert.match(artwork, /allow_redirects=False/);
  assert.match(artwork, /self\._validate_url\(urljoin\(current_url, location\)\)/);
  assert.match(artwork, /self\._encode_image\(b"".join\(chunks\)\)/);
});

test("navigation uses requested section labels and hides noisy network/protocol status", () => {
  assert.match(app, /stations: \["Мои станции", "МОИ СТАНЦИИ"\]/);
  assert.match(app, /music: \["Музыка", "МУЗЫКА"\]/);
  assert.match(app, /alice: \["Алиса", "АЛИСА"\]/);
  assert.match(app, /settings: \["Настройки", "НАСТРОЙКИ"\]/);
  assert.doesNotMatch(html, /Сведения о протоколе/);
  assert.match(html, /id="qrRow" hidden/);
  assert.match(html, /class="network-pill" hidden/);
  assert.match(html, /class="network-indicator" hidden/);
  assert.match(app, /el\("lastUpdate"\)\.textContent = ""/);
});

test("3D model only rotates after a deliberate pointer drag", () => {
  const input = app.match(/function setupModelInput\(canvas, scene\) \{[\s\S]*?\n\}/)?.[0] || "";
  assert.match(input, /Math\.hypot\(event\.clientX - pointer\.x, event\.clientY - pointer\.y\) < 4/);
  assert.match(input, /pointer\.moved = true/);
  assert.match(input, /lostpointercapture/);
});

test("playback controls update immediately and refresh animation is click-only", () => {
  assert.match(app, /const icon = playing === true \? "#i-pause" : "#i-play"/);
  assert.doesNotMatch(app, /playbackPending;\s*$/m);
  assert.match(app, /setTimeout\(refresh, completedAction === "seek" \? 250 : 450\)/);
  assert.match(app, /setTimeout\(\(\) => button\.classList\.remove\("is-refreshing"\), 620\)/);
  assert.doesNotMatch(app, /refreshAnimationTimer = window\.setTimeout\(\(\) => setRefreshBusy/);
  const backend = fs.readFileSync(path.join(root, 'alice_control', 'glagol.py'), 'utf8');
  assert.match(backend, /if action in \{"play", "pause"\}:\s+return None/);
  assert.doesNotMatch(backend, /deadline = time\.monotonic\(\) \+ 2\.2/);
});



test("settings and refresh icons use balanced symbols and one-shot motion", () => {
  assert.ok(html.includes('id="i-settings"'));
  assert.ok(html.includes('id="i-refresh"'));
  assert.ok(html.includes('id="scanButton" class="scan-button"'));
  assert.ok(app.includes('button.classList.add("refresh-animated")'));
  assert.ok(app.includes('button._scanAnimationTimer = window.setTimeout(() => button.classList.remove("is-loading"), 560)'));
  assert.ok(!app.includes('scanTimer = window.setTimeout(() => controls.forEach'));
});

test("every page navigation gets a short transition without persistent loading state", () => {
  assert.ok(app.includes('target.classList.add("active", "page-arriving")'));
  assert.ok(app.includes('target.classList.remove("page-arriving")'));
  const styles = fs.readFileSync(path.join(root, 'ui', 'styles.css'), 'utf8');
  assert.ok(styles.includes('.page.active.page-arriving { animation: page-arrive'));
  assert.ok(styles.includes('@keyframes refresh-turn'));
  assert.ok(styles.includes('@keyframes scan-pop'));
});

test("pause and resume use Alice voice-command transport without waiting for a spoken reply", () => {
  const glagol = fs.readFileSync(path.join(root, 'alice_control', 'glagol.py'), 'utf8');
  assert.match(glagol, /async def send_text\([^)]*wait_for_response: bool = True/);
  assert.match(glagol, /if not wait_for_response:\s+return "Команда отправлена Алисе\."/);
  assert.match(glagol, /phrase = "Продолжи музыку" if action == "play" else "Поставь музыку на паузу"/);
  assert.match(glagol, /await self\.send_text\(device, phrase, wait_for_response=False\)/);
});

test("3D station models resume gentle idle rotation and sway", () => {
  assert.match(app, /const idleTurn = motionReduced \? 0 : elapsed \* 0\.12/);
  assert.match(app, /const idleSway = motionReduced \? 0 : Math\.sin\(elapsed \* 0\.32\) \* 0\.018/);
});

test("1.6.5 stage lighting avoids a second animated canvas loop", () => {
  const ambientCss = fs.readFileSync(path.join(root, "ui", "ambient.css"), "utf8");
  assert.match(html, /id="stageFxCanvas" class="stage-fx-canvas"/);
  assert.match(app, /function initStageFx\(\)/);
  assert.ok(app.includes("function initStageFx() { /* Replaced by a lightweight CSS stage glow"));
  assert.ok(app.includes("function initStageFx() { /* Replaced by a lightweight CSS stage glow in 1.6.5. */ }"));
  assert.match(ambientCss, /stage-fx-canvas/);
  assert.match(app, /new IntersectionObserver\(/);
  const styles = fs.readFileSync(path.join(root, "ui", "styles.css"), "utf8");
  assert.match(styles, /speaker-stage/);
  assert.match(styles, /transition:background 2s cubic-bezier/);
});


test("Alice Control 1.6.9 moves liked tracks into a dedicated collection and removes album tabs", () => {
  assert.match(html, /id="likedTracksGrid"/);
  assert.match(html, /id="likedArtistsGrid"/);
  assert.doesNotMatch(html, /data-library-tab="albums"/);
  assert.match(html, /data-page="liked"/);
});

test("global mini player uses the existing station transport and shared volume state", () => {
  assert.match(html, /id="globalMiniPlayer"/);
  assert.match(html, /id="miniPlayPause"/);
  assert.match(html, /id="miniVolume"/);
  assert.match(app, /function updateMiniPlayerVisibility\(page\)/);
  assert.match(app, /performPlayback\("toggle"\)/);
  assert.match(app, /\[el\("volume"\), el\("musicVolume"\), el\("miniVolume"\), el\("expandedVolume"\), el\("lyricsVolume"\)\]/);
});

test("overview and music feedback controls share synchronized rating state", () => {
  assert.match(html, /id="overviewLikeButton"/);
  assert.match(html, /id="overviewDislikeButton"/);
  assert.match(app, /overviewLikeButton/);
  assert.match(app, /heart-burst/);
});

test("Overview and Music share the same visible five-step volume fader", () => {
  assert.match(html, /id="volume" class="range volume-range"/);
  assert.match(html, /class="volume-slider-wrap"/);
  assert.match(html, /id="musicVolume" class="range volume-range"/);
  assert.match(app, /const step = pcPlaybackMode \? 1 : 5/);
  assert.match(app, /slider\.step = "5"/);
  assert.match(app, /function syncEqualizerBars\(\)/);
});

test("saved library cards call the backend and require playback confirmation", () => {
  assert.match(app, /backend\.playLibraryItem\(selected,"track"/);
  assert.match(app, /function renderLibraryPlaybackResult\(raw\)/);
  assert.match(app, /libraryPlaybackFinished\.connect\(renderLibraryPlaybackResult\)/);
  const backend = fs.readFileSync(path.join(root, "main.py"), "utf8");
  assert.match(backend, /def _send_and_verify_library_playback/);
  assert.match(backend, /_library_target_matches/);
  assert.match(backend, /Ничего случайного не считаем успешным запуском/);
});

test("Alice Control 1.6.9 Music page keeps the live player and the liked page provides collection search", () => {
  assert.match(html, /id="page-music"/);
  assert.match(html, /id="likedSearch"/);
  assert.match(app, /function renderLikedPage\(\)/);
  assert.match(app, /toLocaleLowerCase\(\)\.includes\(query\)/);
  assert.match(app, /likedArtistCount/);
  const styles = fs.readFileSync(path.join(root, "ui", "styles.css"), "utf8");
  assert.match(styles, /\.music-page-heading/);
  assert.match(styles, /\.library-search/);
  assert.match(styles, /\.library-card-play/);
});

test("Music library refresh does not leave an endless loading animation", () => {
  assert.match(app, /A refresh animation is a short click acknowledgement, never a request spinner/);
  assert.doesNotMatch(app, /musicLibraryRefresh.*classList\.add\("is-loading"\)/);
  assert.match(app, /backend\.loadMusicLibrary\((?:true|false)\)/);
});

test("1.3 keeps saved-library results scoped to the current Yandex account", () => {
  const backend = fs.readFileSync(path.join(root, "main.py"), "utf8");
  assert.match(backend, /self\._library_busy = False/);
  assert.match(backend, /if token != self\.x_token/);
  assert.match(backend, /self\._library_busy = True/);
});


test("album artwork uses the exact Yandex album record and shared verified cache", () => {
  assert.match(app, /function requestLibraryCover\(image, item\)/);
  assert.match(app, /item\.kind === "album"/);
  assert.match(app, /backend\.loadAlbumCover\(requestId, String\(item\.id\)\)/);
  assert.match(app, /backend\.loadCover\(requestId, libraryItemCover\(item\)\)/);
  assert.match(app, /libraryCoverRequests\.get\(result\.id\)/);
  assert.match(app, /libraryRequest\.item\.kind === "album"/);
  assert.doesNotMatch(app, /const title = item\.kind === "album" \? ""/);
  const backendSource = fs.readFileSync(path.join(root, "main.py"), "utf8");
  assert.match(backendSource, /def loadAlbumCover\(/);
  assert.match(musicLibrary, /def load_album_cover_url\(/);
});

test("validated Station artwork is remembered by normalized track identity", () => {
  assert.match(app, /backend\.resolveCover\([\s\S]*?url\s*\)/);
  assert.match(app, /backend\.cancelCover\(activeCoverId\)/);
});


test("mini-player receives the same verified cover and ignores stale image events", () => {
  const show = app.match(/function showCover\(dataUrl, options = \{\}\) \{[\s\S]*?\n\}/)?.[0] || "";
  assert.match(show, /const miniCover = el\("miniPlayerCover"\)/);
  assert.match(show, /miniCover\.src = dataUrl/);
  assert.match(show, /renderId !== coverRenderSequence \|\| trackKey !== trackSignature\(currentState\)/);
  assert.match(show, /miniCover\.removeAttribute\("src"\)/);
});


test('dynamic ambient lighting shares a cached cover palette across the app', () => {
  const ambient = fs.readFileSync(path.join(root, 'ui', 'ambient.js'), 'utf8');
  const styles = fs.readFileSync(path.join(root, 'ui', 'ambient.css'), 'utf8');
  assert.match(html, /href="ambient\.css"/);
  assert.match(html, /src="ambient\.js"/);
  assert.match(ambient, /function extract\(image\)/);
  assert.match(ambient, /cache\.set\(key,colors\)/);
  assert.match(ambient, /#cover,#musicCover,#miniPlayerCover/);
  assert.match(ambient, /apply\(neutral,""\)/);
  assert.match(styles, /--ambient-a/);
  assert.match(styles, /\.speaker-stage\.is-playing \.stage-glow/);
  assert.match(styles, /prefers-reduced-motion/);
});


test("ambient palette drives smooth background and real WebGL material light", () => {
  const ambient = fs.readFileSync(path.join(root, "ui", "ambient.js"), "utf8");
  const styles = fs.readFileSync(path.join(root, "ui", "ambient.css"), "utf8");
  assert.match(styles, /@property --ambient-a/);
  assert.match(app, /uniform vec3 uAmbientTint/);
  assert.match(app, /uniform float uAmbientStrength/);
  assert.ok(app.includes("gl.uniform3fv(locations.ambientTint,renderer.ambientTint)"));
  assert.ok(app.includes("color+=uAmbientTint*base*ambientBounce"));
  assert.ok(ambient.includes("cache.set(key,colors)"));
});


test("Alice Control 1.6.9 restores vivid artwork ambience and keeps the mini-player docked", () => {
  const ambientCss = fs.readFileSync(path.join(root, "ui", "ambient.css"), "utf8");
  const ambientJs = fs.readFileSync(path.join(root, "ui", "ambient.js"), "utf8");
  const styles = fs.readFileSync(path.join(root, "ui", "styles.css"), "utf8");
  const updater = fs.readFileSync(path.join(root, "alice_control", "updater.py"), "utf8");
  const installer = fs.readFileSync(path.join(root, "installer", "Setup.cs"), "utf8");
  assert.doesNotThrow(() => new Function(ambientJs));
  assert.ok(styles.includes("aspect-ratio:1/1"));
  assert.ok(styles.includes("object-fit:contain"));
  assert.ok(ambientCss.includes("position:fixed!important"));
  assert.ok(ambientCss.includes(".music-cover{"));
  assert.ok(ambientCss.includes(".mini-player-cover.is-loaded"));
  assert.ok(ambientCss.includes("color-mix(in srgb,var(--ambient-a) 40%,transparent)"));
  assert.ok(ambientCss.includes(".speaker-stage.is-playing::before"));
  assert.ok(!ambientCss.includes("body::before{content:none"));
  assert.ok(/APP_VERSION = "\d+\.\d+\.\d+"/.test(updater));
  assert.match(installer, /ALICE CONTROL\s+·\s+\d+\.\d+\.\d+/);
  assert.ok(app.includes("function initStageFx() { /* Replaced by a lightweight CSS stage glow"));
  assert.ok(app.includes("1000 / 24"));
  assert.ok(app.includes('pixelRatioLimit = appPreferences.graphics === "economy" ? 0.65'));
  assert.ok(app.includes("ambientRendererReadAt>500"));
  assert.ok(app.includes("vec3 keyLight="));
  assert.ok(app.includes("float broadSpec="));
});
test("2.0.4 resolves catalog identity and verifies feedback on the server and reconciles failed mutations", () => {
  assert.match(app, /function applyFeedbackToLibrary\(library, operation\)/);
  assert.match(app, /feedbackQueue\.push\(operation\)/);
  assert.match(app, /function dispatchNextTrackFeedback\(\)/);
  assert.match(app, /backend\.setTrackFeedback\(operation\.trackId, operation\.title, operation\.artist, operation\.album, operation\.kind, operation\.enabled\)/);
  assert.match(app, /backend\.loadMusicLibrary\(true\)/);
  assert.doesNotMatch(app, /button\.disabled = !authConnected \|\| !hasTrack \|\| feedbackBusy/);
});
test("2.0.4 liked track cards expose independent like and dislike actions", () => {
  assert.match(app, /function createLibraryFeedbackButton\(item, kind\)/);
  assert.match(app, /enqueueTrackFeedback\(item, kind, null, button\)/);
  assert.match(app, /library-card-actions/);
  assert.match(styles, /\.library-card-feedback/);
});
test("2.0.4 mini-player artwork opens a synchronized fullscreen player", () => {
  assert.match(html, /id="miniPlayerCoverButton"/);
  assert.match(html, /id="expandedPlayer"/);
  assert.match(html, /id="expandedSeek"/);
  assert.match(html, /id="expandedVolume"/);
  assert.match(app, /function openExpandedPlayer\(\)/);
  assert.match(app, /function closeExpandedPlayer\(\)/);
  assert.match(app, /el\("expandedCover"\)/);
  assert.match(styles, /\.expanded-player-panel/);
});


test("1.6.5 smoothly interpolates artwork colors and allows hiding/restoring the 3D stage", () => {
  const ambientCss = fs.readFileSync(path.join(root, "ui", "ambient.css"), "utf8");
  const styles = fs.readFileSync(path.join(root, "ui", "styles.css"), "utf8");
  const html = fs.readFileSync(path.join(root, "ui", "index.html"), "utf8");
  const app = fs.readFileSync(path.join(root, "ui", "app.js"), "utf8");
  assert.match(ambientCss, /--ambient-a 1150ms/);
  assert.match(ambientCss, /\.mini-player-button/);
  assert.match(html, /id="stageVisibilityToggle"/);
  assert.match(app, /show3DStage: true/);
  assert.match(app, /appPreferences\.show3DStage = appPreferences\.show3DStage === false/);
  assert.match(styles, /\.overview-grid\.stage-hidden/);
  assert.match(styles, /\.overview-grid\.stage-hidden \.player-surface/);
});

test("1.6.9 uses consistent SVG rating icons and a floating multi-heart like animation", () => {
  const styles = fs.readFileSync(path.join(root, "ui", "styles.css"), "utf8");
  assert.match(html, /id="overviewLikeButton"[^>]*>\s*<svg[^>]*viewBox="0 0 24 24"/s);
  assert.match(html, /id="overviewDislikeButton"[^>]*>\s*<svg[^>]*viewBox="0 0 24 24"/s);
  assert.match(html, /id="trackLikeButton"[^>]*>\s*<svg/s);
  assert.match(html, /id="trackDislikeButton"[^>]*>\s*<svg/s);
  assert.match(app, /function playHeartBurst\(button\)/);
  assert.match(app, /className = "heart-particle"/);
  assert.match(app, /playHeartBurst\(sourceButton \|\| el\("trackLikeButton"\)\)/);
  assert.match(styles, /@keyframes heart-particle-flight/);
  assert.match(styles, /prefers-reduced-motion:reduce/);
});

test("1.6.9 has dedicated liked tracks, artist details and sequential play-all", () => {
  assert.ok(html.indexOf('data-page="music"') < html.indexOf('data-page="stations"'));
  assert.ok(html.indexOf('data-page="liked"') < html.indexOf('data-page="settings"'));
  assert.match(html, /id="likedPlayAll"/);
  assert.match(html, /id="likedArtistsGrid"/);
  assert.match(html, /id="artistProfileOverlay"/);
  assert.match(app, /function startLikedQueue\(tracks\)/);
  assert.match(app, /liked: \["Моё", "МОЯ МУЗЫКА"\]/);
  assert.match(app, /button\.addEventListener\("click", \(\) => go\("liked"\)\)/);
  assert.match(app, /if \(page === "liked" && backend && authConnected && !musicLibrary\)/);
  assert.match(app, /function openArtistProfile\(artist/);
  assert.match(app, /function playNextLikedQueueTrack\(\)/);
  assert.doesNotMatch(html, /data-library-tab="albums"/);
});

test("1.6.9 provides three persistent themes and applies the selected theme to the document", () => {
  for (const theme of ["main", "dark", "light"]) {
    assert.ok(html.includes('data-theme-choice="' + theme + '"'));
    assert.ok(styles.includes('html[data-theme="' + theme + '"]'));
  }
  assert.ok(app.includes("function applyTheme()"));
  assert.ok(app.includes("document.documentElement.dataset.theme = theme"));
  assert.ok(app.includes("appPreferences.theme = button.dataset.themeChoice"));
  assert.ok(app.includes("applyTheme();"));
  assert.ok(html.includes("Тема оформления"));
  assert.ok(html.includes('id="historySearch"'));
  assert.ok(html.includes('id="historySortTrigger"'));
  assert.ok(html.includes('id="historyArtistGrid"'));
  assert.ok(!html.includes('id="historyExport"'));
  assert.ok(app.includes("function renderFilteredListeningHistory()"));
  assert.ok(app.includes("const HISTORY_COVER_CONCURRENCY=4"));
  assert.ok(app.includes("function pumpHistoryCoverQueue()"));
  assert.ok(app.includes("function queueHistoryCover(image,item)"));
  assert.ok(app.includes("const historyCoverObserver=typeof IntersectionObserver"));
  assert.ok(app.includes("const HISTORY_COVER_CACHE_LIMIT=300"));
  assert.ok(app.includes("historyCoverCache.set(job.key,result.data)"));
  assert.ok(app.includes("historyCoverActive<HISTORY_COVER_CONCURRENCY"));
  assert.ok(app.includes("formatHistoryDuration"));
  assert.ok(/APP_VERSION = "\d+\.\d+\.\d+"/.test(updater));
});

test("1.6.9 gives the liked collection a red heart and a compact animated arrow shortcut", () => {
  assert.ok(html.includes('class="liked-title-heart"'));
  assert.ok(html.includes('class="shortcut-open"'));
  assert.ok(html.includes('data-open-liked'));
  assert.ok(styles.includes(".liked-title-heart{width:25px"));
  assert.ok(styles.includes(".music-library-shortcut .shortcut-open:hover"));
  assert.ok(styles.includes(".feedback-button.like-feedback{color:#ff496f}"));
});

test("Alice page uses the redesigned conversation workspace and animated response reveal", () => {
  assert.match(html, /id="aliceConversation"/);
  assert.match(html, /class="alice-composer"/);
  assert.match(html, /class="surface alice-tools-surface"/);
  assert.match(app, /function addAliceBubble\(/);
  assert.match(app, /function revealAliceAnswer\(/);
  assert.match(app, /revealAliceAnswer\(answerNode, text\)/);
  assert.match(styles, /@keyframes alice-message-in/);
  assert.match(styles, /\.alice-typing-dots/);
});


test("Alice Control 2.0.2 integrates synchronized headphone playback across overview and music with local transport", () => {
  const styles = fs.readFileSync(path.join(root, "ui", "styles.css"), "utf8");
  assert.match(html, /class="output-disclosure music-output-card"/);
  assert.match(html, /class="desktop-output-card"/);
  assert.match(html, /class="desktop-audio-output"/);
  assert.match(app, /document\.querySelectorAll\('\.desktop-output-toggle'\)/);
  assert.match(app, /backend\.pcPlayback\(action === "toggle" \? "toggle" : action\)/);
  assert.match(app, /seekable: Number\(result\.duration\) > 0/);
  assert.match(app, /backend\.seek\(selected, Math\.round\(position\)\)/);
  assert.match(styles, /@keyframes output-glass-sheen/);
  assert.match(styles, /\.desktop-output-card:has\(\.desktop-output-toggle\.is-active\)/);
  const backend = fs.readFileSync(path.join(root, 'main.py'), 'utf8');
  assert.match(backend, /_on_pc_media_status/);
  assert.match(backend, /_try_start_pc_stream/);
  assert.match(backend, /_pc_retry_stream_worker/);
  assert.match(backend, /advance_playback_position/);
});


test("2.0.2 adds direct Alice commands for My Music and My Wave", () => {
  assert.match(html, /id="likedPlayAll"/);
  assert.match(app, /sendStationMusicCommand\("Включи мою музыку"\)/);
  assert.match(app, /sendStationMusicCommand\("Включи мою волну"\)/);
  assert.match(html, /data-my-wave/);
  assert.match(styles, /\.my-wave-button/);
});

test("2.0.2 library startup uses cached snapshots and explicit refresh bypasses cache", () => {
  assert.match(app, /backend\.loadMusicLibrary\(false\)/);
  assert.match(app, /backend\.loadMusicLibrary\(true\)/);
  assert.match(app, /musicLibrary\.cached/);
  const backend = fs.readFileSync(path.join(root, "main.py"), "utf8");
  assert.match(backend, /load_library\(token, force_refresh=force_refresh\)/);
});


test("2.0.2 renders liked tracks in small pages and defers offscreen artwork", () => {
  assert.match(app, /const pageSize=72/);
  assert.match(app, /libraryCoverObserver\.observe\(img\)/);
  assert.match(app, /new IntersectionObserver/);
  assert.match(app, /library-load-more/);
});


test("2.0.6 exposes full-screen and inline karaoke modes with lyrics from the backend", () => {
  for (const id of ["lyricsOverlay", "lyricsClose", "lyricsTitle", "lyricsArtist", "lyricsCover", "lyricsBackdropArt", "lyricsLines", "lyricsStatus", "lyricsSyncBadge", "lyricsSeek", "lyricsToggle", "musicLyricsButton", "expandedLyricsButton", "stageLyricsButton", "stageLyricsPanel", "stageLyricsLines", "stageLyricsExpand", "musicKaraokeLayout", "musicLyricsInline", "musicLyricsLines", "musicLyricsExpand"]) {
    assert.match(html, new RegExp(`id="${id}"`));
  }
  assert.match(app, /backend\.loadLyrics\(/);
  assert.match(app, /backend\.lyricsResult\.connect\(renderLyricsResult\)/);
  assert.match(app, /function openLyricsOverlay\(\)/);
  assert.match(app, /function ensureLyrics\(force = false\)/);
  assert.match(app, /function renderLyricsAtPosition\(position, forceCenter = false\)/);
  assert.match(app, /button\.textContent = String\(line\.text \|\| ""\)/);
  assert.match(app, /sendSeek\(Number\(line\.time\) \|\| 0\)/);
  assert.match(app, /renderLyricsAtPosition\(estimatedPlaybackPosition\(\)\)/);
  assert.match(app, /\["lyricsSeek", "lyricsProgressFill", "lyricsPosition", "lyricsDuration"\]/);
  assert.match(styles, /\.karaoke-overlay\[hidden\]/);
  assert.match(styles, /\.karaoke-line\.is-active/);
  assert.match(styles, /prefers-reduced-motion:reduce/);
});

test("2.0.6 lyrics requests are guarded against stale track responses", () => {
  assert.match(app, /if \(result\.requestId !== lyricsRequestId \|\| lyricsTrackKey !== trackSignature\(currentState\)\) return/);
  assert.match(app, /lyricsRequestedTrackKey === key/);
  assert.match(app, /lyricsActiveLine = active/);
  assert.match(app, /function centerLyricsLine\(containerId, node\)/);
  assert.match(app, /return base \+ elapsed/);
  assert.match(app, /lyricsInlineLineNodes\.stage = renderLyricsList/);
  assert.match(app, /lyricsInlineLineNodes\.music = renderLyricsList/);
  const backend = fs.readFileSync(path.join(root, "main.py"), "utf8");
  assert.match(backend, /lyricsResult = Signal\(str\)/);
  assert.match(backend, /def loadLyrics\(self, request_id, track_id, title, artist, album, duration\)/);
  const provider = fs.readFileSync(path.join(root, "alice_control", "lyrics.py"), "utf8");
  assert.match(provider, /https:\/\/lrclib\.net\/api/);
  assert.match(provider, /def parse_lrc\(/);
  assert.match(provider, /syncedLyrics/);
  assert.match(provider, /def fetch_yandex_lyrics\(/);
  assert.match(provider, /client\.tracks_lyrics\(resolved_id, format_="LRC"\)/);
});


test("2.0.6 inline karaoke toggles in the 3D stage and Music page", () => {
  assert.match(app, /function toggleInlineLyrics\(context\)/);
  assert.match(app, /el\("stageLyricsButton"\).*toggleInlineLyrics\("stage"\)/);
  assert.match(app, /el\("musicLyricsButton"\).*toggleInlineLyrics\("music"\)/);
  assert.match(styles, /\.speaker-stage\.is-lyrics-open \.stage-lyrics-panel/);
  assert.match(styles, /\.music-karaoke-layout\.is-lyrics-open/);
  assert.match(app, /if \(lyricsData\?\.synced\) renderLyricsAtPosition\(estimatedPlaybackPosition\(\)\)/);
});

test("2.0.6 clears inline karaoke state when playback is cleared", () => {
  assert.match(app, /el\("speakerStage"\)\?\.classList\.remove\("is-lyrics-open"\)/);
  assert.match(app, /el\("musicKaraokeLayout"\)\?\.classList\.remove\("is-lyrics-open"\)/);
});

test("2.0.7 keeps Overview karaoke access visible and constrains the music layout", () => {
  assert.match(html, /id="stageLyricsButton"/);
  assert.match(html, /device-heading-actions[\s\S]*?id="stageLyricsButton"/);
  assert.match(html, /id="lyricsVolume"/);
  assert.match(styles, /\.music-karaoke-layout\.is-lyrics-open \.music-hero\{grid-template-columns:minmax\(96px/);
  assert.match(styles, /\.music-karaoke-layout\.is-lyrics-open \.music-details h3/);
});
test("2.0.7 synchronizes fullscreen karaoke volume with every other volume control", () => {
  assert.match(app, /el\("lyricsVolume"\)\?\.addEventListener\("input", previewAnyVolume\)/);
  assert.match(app, /lyricsSlider = el\("lyricsVolume"\)/);
  assert.match(app, /el\("lyricsVolumeValue"\)/);
  assert.match(app, /el\("lyricsVolume"\)\]/);
});

test('2.0.8 keeps Overview lyrics available with hidden 3D and disables unavailable lyrics', () => {
  assert.match(html, /id="overviewLyricsCompactButton"/);
  assert.match(html, /id="overviewLyricsCompactButton"[^>]*disabled/);
  assert.match(app, /function updateLyricsAvailability\(\)/);
  assert.match(app, /knownNoLyrics/);
  assert.match(app, /overviewLyricsCompactButton/);
  assert.match(styles, /\.overview-grid\.stage-hidden \.overview-lyrics-compact/);
  assert.match(styles, /\.lyrics-launch-button:disabled/);
});
test('2.0.8 centers music transport and places My Wave and lyrics in a balanced second row', () => {
  assert.match(styles, /\.music-controls\{display:grid;grid-template-columns:1fr auto 1fr/);
  assert.match(styles, /\.music-controls>\[data-playback="previous"\]\{grid-area:prev/);
  assert.match(styles, /\.music-controls>#musicLyricsButton\{grid-area:lyrics/);
});


test("2.0.9 does not treat an unloaded lyrics result as a confirmed miss", () => {
  assert.match(app, /let lyricsUnavailableTrackKey = ""/);
  assert.match(app, /if \(lyricsUnavailableTrackKey === trackSignature\(currentState\)\)/);
  assert.match(app, /lyricsUnavailableTrackKey = lyricsTrackKey/);
  assert.match(app, /lyricsUnavailableTrackKey = ""/);
  assert.doesNotMatch(app, /if \(!lyricsData\?\.lines\?\.length && lyricsTrackKey === trackSignature\(currentState\)\)/);
});


test("2.0.10 keeps Overview karaoke inside its responsive panel and re-centers the active line when opened", () => {
  assert.match(app, /function renderLyricsAtPosition\(position, forceCenter = false\)/);
  assert.match(app, /if \(!activeChanged && !forceCenter\) return/);
  assert.match(app, /renderLyricsAtPosition\(estimatedPlaybackPosition\(\), true\)/);
  assert.match(styles, /\.speaker-stage\.is-lyrics-open \.stage-caption\{opacity:0;visibility:hidden\}/);
  assert.match(styles, /\.stage-lyrics-panel\{position:absolute;z-index:5;inset:10px 12px;/);
  assert.match(styles, /padding:clamp\(24px,7vh,68px\) 4px/);
  assert.match(styles, /#page-overview \.speaker-stage\.is-lyrics-open\{display:flex!important;height:clamp\(300px,42vh,440px\)/);
});


test("2.0.12 renders listening statistics from local history and reflects playback in the ambient visualizer", () => {
  assert.match(html, /id="statsTotal"/);
  assert.match(html, /id="statsTopArtists"/);
  assert.match(html, /id="statsTopTracks"/);
  assert.match(app, /function renderListeningStats\(items\)/);
  assert.match(app, /renderListeningStats\(items\)/);
  assert.match(app, /page-history\.active/);
  assert.match(app, /backend\.getListeningHistory\(\(raw\)=>renderListeningHistory\(raw\)\)/);
  assert.match(app, /function updateAmbientVisualizer\(playing\)/);
  assert.match(app, /updateAmbientVisualizer\(playing\)/);
  assert.match(styles, /\.ambient-visualizer\[data-state="playing"\]/);
  assert.match(styles, /\.listening-insights/);
});


test('desktop layout adapts to viewport width and height without forcing a horizontal minimum', () => {
  assert.ok(styles.includes('html,body{min-width:0;width:100%;max-width:100%;}'));
  assert.ok(styles.includes('@media (max-height:850px) and (min-width:761px)'));
  assert.ok(styles.includes('@media (max-height:720px) and (min-width:761px)'));
  assert.ok(styles.includes('@media (max-width:980px)'));
  assert.ok(styles.includes('@media (max-width:760px)'));
  assert.ok(styles.includes('.music-controls{grid-template-columns:1fr auto 1fr'));
});


test("3.0.15 keeps all seven Music controls in one horizontal row", () => {
  const styles = fs.readFileSync(path.join(root, "ui", "styles.css"), "utf8");
  assert.match(styles, /grid-template-columns:minmax\(0,1\.35fr\) 40px 44px 54px 44px 40px minmax\(0,1\.35fr\)/);
  assert.ok(styles.includes("#page-music .player-transport-unified>#trackDislikeButton{grid-area:auto;grid-column:2"));
  assert.ok(styles.includes("#page-music .player-transport-unified>#musicLyricsButton{grid-area:auto;grid-column:7"));
  assert.match(html, /data-my-wave/);
  assert.match(html, /id="trackDislikeButton"/);
  assert.match(html, /data-playback="previous"/);
  assert.match(html, /data-music-toggle/);
  assert.match(html, /data-playback="next"/);
  assert.match(html, /id="trackLikeButton"/);
  assert.match(html, /id="musicLyricsButton"/);
});
test("3.0.30 uses backend-owned track capture and visibly responsive refresh controls", () => {
  const backend = fs.readFileSync(path.join(root, "main.py"), "utf8");
  assert.match(backend, /self\.listening_history\.record_station_state\(device_key, station, state\)/);
  assert.match(backend, /def _state_worker\(self, key, device\):[\s\S]*?self\._record_playing_state\(key, device, state\)/);
  assert.doesNotMatch(app, /recordListeningHistory/);
  assert.ok(app.includes('animateRefresh(el("updateCheckButton"))'));
  assert.ok(app.includes("Обновляем состояние станции…"));
  assert.ok(styles.includes("#updateCheckButton:active:not(:disabled)"));
  assert.ok(styles.includes("transform: scale(.91)"));
  assert.ok(html.includes('class="button quiet refresh-animated" id="updateCheckButton"'));
  assert.ok(html.includes('class="icon-button refresh-animated" id="refreshButton"'));
});

test("3.0.15 releases the idle WebGL render loop when motion is disabled", () => {
  assert.match(app, /const reducedMotion = appPreferences\.animations !== true/);
  assert.match(app, /Static preview: draw once and release the GPU/);
  assert.match(app, /appPreferences\.graphics === "economy" \? 1000 \/ 12 : appPreferences\.graphics === "high" \? 1000 \/ 24 : 1000 \/ 18/);
  assert.match(app, /refresh\(\); \}, 4000\)/);
  assert.ok(app.includes("else if (clockDisplay)"));
  assert.ok(app.includes("window.setTimeout(() => queueRenderFrame(), 1000)"));
  assert.match(html, /ALICE CONTROL 5\.1\.0/);
  assert.ok(/APP_VERSION = "\d+\.\d+\.\d+"/.test(updater));
});


test("artist profiles use a dedicated modal and a collaboration picker", () => {
  for (const id of ["artistPickerOverlay", "artistPickerOptions", "artistProfileOverlay", "artistProfileCover", "artistProfileName", "artistProfileGenres", "artistProfileBio", "artistProfileTopTracks", "artistProfileAlbums", "artistProfileAlsoAlbums", "artistProfileSavedTracks"]) {
    assert.ok(html.includes('id="' + id + '"'));
  }
  assert.match(app, /function openArtistProfile\(artist/);
  assert.match(app, /function renderArtistProfile\(artist\)/);
  assert.match(app, /function openArtistPicker\(artists, trigger = null\)/);
  assert.match(app, /function renderArtistProfileResult\(raw\)/);
  assert.match(app, /backend\.artistProfileReady\.connect\(renderArtistProfileResult\)/);
  assert.match(app, /makeArtistLinks\(subtitle, item\.artist \|\| "Исполнитель не указан", item\)/);
  assert.match(app, /artistNameParts\(value\)/);
  assert.match(app, /artistTracksForProfile\(artist\)/);
  assert.match(app, /backend\.playLibraryItem\(selected,\s*"album"/);
  assert.doesNotMatch(app, /selectedLikedArtist|openLikedArtist|renderLikedArtistDetail|requestArtistArtwork/);
  assert.doesNotMatch(html, /likedArtistDetail|likedArtistAlbums|likedArtistCatalogAlbums/);
  assert.match(styles, /\.artist-profile-overlay/);
  assert.match(styles, /\.artist-picker-option/);
  assert.match(styles, /\.artist-credit-trigger/);
});
test("3.0.19 performs a one-click verified update and automatically restarts", () => {
  assert.match(html, /id="updateProgress"/);
  assert.match(html, /id="updateProgressFill"/);
  assert.match(app, /backend\.downloadUpdate\(availableUpdate\.downloadUrl, availableUpdate\.digest, availableUpdate\.assetName\)/);
  assert.match(app, /backend\.installUpdate\(downloadedInstaller\)/);
  assert.match(app, /Проверка пройдена\. Alice Control перезапустится автоматически\./);
  assert.match(styles, /@keyframes update-banner-in/);
  assert.match(styles, /translateY\(-18px\)/);
  assert.match(installer, /HasArgument\("--silent-update"\)/);
  assert.match(installer, /BeginInvoke\(\(MethodInvoker\)delegate \{ StartInstall\(this, EventArgs\.Empty\); \}\)/);
  assert.match(installer, /update-staging-/);
  assert.match(installer, /update-backup-/);
  assert.match(installer, /Directory\.Move\(backupDirectory, installDirectory\)/);
});


test("installer redirects drive-root installs and migrates Windows autostart", () => {
  const setup = fs.readFileSync(path.join(root, "installer", "Setup.cs"), "utf8");
  assert.match(setup, /bool redirectedFromDriveRoot = IsDriveRoot\(installDirectory\)/);
  assert.match(setup, /SpecialFolder\.LocalApplicationData\), "Programs", "Alice Control"/);
  assert.match(setup, /private static bool IsDriveRoot\(string path\)/);
  assert.match(setup, /OpenSubKey\([\s\S]*?CurrentVersion\\Run", true\)/);
  assert.match(setup, /runKey\.SetValue\("AliceControl"/);
  assert.match(setup, /Для безопасности выбрана папка пользователя/);
});

test("3.0.23 redesigns the liked library into searchable tabs with sorting", () => {
  assert.match(html, /ALICE CONTROL 5\.1\.0/);
  assert.match(html, /data-liked-view="tracks"/);
  assert.match(html, /data-liked-view="artists"/);
  assert.match(html, /data-liked-view="disliked"/);
  assert.match(html, /id="likedSort"/);
  assert.match(app, /function setLikedView\(mode\)/);
  assert.match(app, /likedSortMode==="title"/);
  assert.match(app, /likedSortMode==="artist"/);
  assert.match(app, /likedTabTrackCount/);
  assert.match(styles, /\.liked-library-tabs/);
  assert.match(styles, /\.liked-library-controls/);
});


test('liked library uses custom branded sort menu instead of native Windows select', () => {
  assert.match(html, /id="likedSortTrigger"[^>]+aria-haspopup="listbox"/);
  assert.match(html, /id="likedSortMenu"[^>]+role="listbox"/);
  assert.match(html, /data-sort-value="recent"/);
  assert.match(app, /function setLikedSort\(value\)/);
  assert.match(app, /closeLikedSortMenu\(\)/);
  assert.match(styles, /\.liked-sort-menu\[hidden\]\{display:none\}/);
  assert.match(styles, /\.liked-sort-option\.is-selected/);
});

test('liked navigation and category tabs use dedicated heart, artist, and dislike icon treatments', () => {
  assert.match(html, /id="i-artist"/);
  assert.match(html, /id="i-thumb-down"/);
  assert.match(html, /data-liked-view="artists"[^>]*><svg><use href="#i-artist"\/>/);
  assert.match(html, /data-liked-view="disliked"[^>]*><svg><use href="#i-thumb-down"\/>/);
  assert.match(styles, /\.nav-item\[data-page="liked"\] svg\{color:#ff5578/);
});

test("3.0.50 rebuilds listening history into tracks, artists, and insights workspaces", () => {
  for (const id of ["historyTracksView", "historyArtistsView", "historyInsightsPanel", "historyActivityChart", "historyPeriodSwitch", "historyArtistCount", "historyActivityTotal"]) assert.ok(html.includes('id="' + id + '"'));
  assert.match(html, /data-history-view="insights"/);
  assert.match(html, /data-history-period="week"/);
  assert.match(app, /function historyPeriodMatches\(item\)/);
  assert.match(app, /function filteredHistoryItems\(\)/);
  assert.match(app, /function renderHistoryActivity\(\)/);
  assert.match(app, /listeningHistoryView=\["tracks","artists","insights"\]/);
  assert.match(styles, /\.history-redesign/);
  assert.match(styles, /\.history-metric-card/);
  assert.match(styles, /\.history-activity-chart/);
  assert.match(updater, /APP_VERSION = "\d+\.\d+\.\d+"/);
});

test("listening history has dedicated artist profiles and a branded sort picker", () => {
  for (const id of ["historyViewTabs", "historyArtistGrid", "historyArtistDetail", "historyArtistHero", "historyArtistTracks", "historySortTrigger", "historySortMenu"]) {
    assert.match(html, new RegExp(`id="${id}"`));
  }
  assert.match(app, /function openHistoryArtist\(name\)/);
  assert.match(app, /function renderHistoryArtistGrid\(\)/);
  assert.match(app, /function renderHistoryCoverResult\(request,result\)/);
  assert.match(app, /libraryRequest\.source === "history"/);
  assert.match(app, /makeArtistLinks\(artist,item\.artist,item\)/);
  assert.doesNotMatch(html, /id="historyExport"/);
  assert.doesNotMatch(html, /id="historySort"[^>]*<select/);
  assert.doesNotMatch(app, /el\("historyExport"\)/);
});


test("Smart Home is a single primary destination and uses consistent vector device icons", () => {
  assert.equal([...html.matchAll(/data-page="smart-home"/g)].length, 1);
  assert.match(html, /id="i-smart-home"/);
  assert.match(html, /id="i-lamp"/);
  assert.match(html, /id="i-plug"/);
  assert.match(html, /id="i-thermometer"/);
  assert.ok(app.includes('smart-device-glyph"><svg aria-hidden="true"><use href="#${glyph}"/></svg>'));
  assert.match(styles, /Alice Control 3\.0\.35/);
  assert.match(styles, /\.nav-item\.active:before/);
  assert.match(styles, /prefers-reduced-motion:\s*reduce/);
});


test("Smart Home page stays hidden outside its own navigation destination", () => {
  assert.match(styles, /\.page\.smart-home-page\s*\{\s*display:\s*none;\s*\}/);
  assert.match(styles, /\.page\.smart-home-page\.active\s*\{\s*display:\s*grid;\s*\}/);
});


test("artist profiles expose the full catalog, genres, biography and playable top tracks", () => {
  for (const id of ["artistProfileGenres", "artistProfileBio", "artistProfileAlbums", "artistProfileTopTracks", "artistProfileAlsoAlbums"]) {
    assert.ok(html.includes('id="' + id + '"'));
  }
  assert.match(app, /profileAlbums/);
  assert.match(app, /profileTopTracks/);
  assert.match(app, /profileAlbums/);
  assert.match(app, /backend\.playLibraryItem\(selected,\s*"album"/);
  assert.match(app, /openHistoryArtist\(artist\.name\)/);
  assert.match(styles, /\.artist-profile-bio/);
  assert.match(styles, /\.artist-profile-genre/);
});


test("3.0.42 improves artist profile catalog fallbacks and portrait layout", () => {
  assert.match(musicLibrary, /artists_discography_albums/);
  assert.match(musicLibrary, /artists_track_ids/);
  assert.match(musicLibrary, /_artist_profile_track_items\(ids, client\)/);
  assert.match(app, /Яндекс Музыка не вернула каталог/);
  assert.match(styles, /\.artist-profile-cover\{width:clamp\(230px/);
  assert.match(styles, /\.artist-profile-dialog\{width:min\(1320px/);
});
test("3.0.42 ships the cinematic artist profile experience and working section tabs", () => {
  assert.match(html, /id="artistProfileAtmosphere"/);
  assert.match(html, /data-artist-tab="overview"/);
  assert.match(html, /data-artist-tab="collection"/);
  assert.match(html, /id="artistProfileSpotlightBody"/);
  assert.match(app, /function setArtistProfileTab\(tab = "overview"\)/);
  assert.match(app, /function renderArtistProfileSpotlight\(albums, artist\)/);
  assert.match(app, /artistProfileAtmosphereImage/);
  assert.match(styles, /artist-profile-hero-main/);
  assert.match(styles, /artist-profile-spotlight/);
  assert.match(styles, /artist-profile-tabs button\.is-active:after/);
});


test('Smart Home dashboard groups real devices by room and keeps live controls wired', () => {
  assert.match(html, /id="smartHomeDashboard"/);
  assert.match(html, /id="smartHomeResultCount"/);
  assert.match(html, /id="smartHomeRoomFilters"/);
  assert.match(app, /function smartHomeGetDeviceGroups\(\)[\s\S]*?const groups = new Map\(\)/);
  assert.match(app, /data-room-group=/);
  assert.match(app, /backend\.controlSmartHomeDevice\(/);
  assert.match(app, /backend\.runSmartHomeScenario\(/);
  assert.match(styles, /\.smart-home-room-device-grid/);
  assert.match(styles, /\.smart-home-hero-visual/);
  assert.match(styles, /@media\(max-width:760px\)/);
});


test("3.0.44 lays out Smart Home rooms at full width with balanced responsive device cards", () => {
  assert.match(app, /function smartHomeGetDeviceGroups\(\)[\s\S]*?toLocaleLowerCase\("ru-RU"\)/);
  assert.match(app, /roomGroups\.map\(\(\[id, group\]\) => \(\{ id, name: group\.name \}\)\)/);
  assert.match(styles, /grid-template-columns:repeat\(auto-fit,minmax\(min\(100%,238px\),1fr\)\)/);
  assert.match(styles, /\.smart-home-device-grid\{display:grid!important;grid-template-columns:minmax\(0,1fr\)!important/);
  assert.match(styles, /\.smart-device-card\{display:flex;flex-direction:column;min-width:0;min-height:232px/);
  assert.match(styles, /\.smart-device-controls\{display:grid;gap:10px;margin-top:auto/);
});

test("3.0.44 Smart Home actions update controls in place and never refresh the whole device page", () => {
  const backend = fs.readFileSync(path.join(root, "main.py"), "utf8");
  const worker = backend.match(/def _smart_home_control_worker\(self, device_id, capability_type, state\):[\s\S]*?\n    @Slot\(str\)/)?.[0] || "";
  assert.ok(worker);
  assert.doesNotMatch(worker, /self\.refreshSmartHome\(\)/);
  assert.match(app, /function smartHomeActionResult\(raw\)[\s\S]*?smartHomePatchSnapshot\(pending\)/);
  assert.match(app, /button\.classList\.add\("is-pending"\)/);
  assert.match(app, /input\.dataset\.confirmedValue/);
  assert.doesNotMatch(app.match(/function smartHomeActionResult\(raw\) \{[\s\S]*?\n\}/)?.[0] || "", /refreshSmartHome/);
});

test("3.0.50 provides a configurable Winter Wonderland with persistent presets and safe effects", () => {
  assert.match(html, /id="winterModeToggle"/);
  assert.match(html, /data-winter-theme="frost"/);
  assert.match(html, /data-winter-theme="cozy"/);
  assert.match(html, /data-winter-theme="aurora"/);
  assert.match(html, /data-winter-theme="silver"/);
  assert.match(html, /data-winter-snow="heavy"/);
  assert.match(html, /id="winterLightsToggle"/);
  assert.match(app, /winterMode: false/);
  assert.match(app, /winterTheme: "frost"/);
  assert.match(app, /winterSnowIntensity: "medium"/);
  assert.match(app, /winterLights: true/);
  assert.match(app, /appPreferences\.winterMode = appPreferences\.winterMode !== true/);
  assert.match(app, /dataset\.winterTheme = appPreferences\.winterTheme/);
  assert.match(app, /dataset\.winterSnow = appPreferences\.winterSnowIntensity/);
  assert.match(app, /data-winter-theme/);
  assert.match(app, /data-winter-snow/);
  assert.match(styles, /winter-lights-twinkle/);
  assert.match(styles, /winter-atmosphere-drift/);
  assert.match(styles, /pointer-events:none/);
  assert.match(styles, /prefers-reduced-motion:reduce/);
  assert.match(app, /winter-garland/);
  assert.match(app, /winter-tree/);
  assert.match(app, /winter-flake/);
  assert.match(app, /winterLights\) \{/);
  assert.match(app, /garland\?\.remove\(\)/);
  assert.match(app, /tree\?\.remove\(\)/);
  assert.match(styles, /winter-flake-dance/);
  assert.match(styles, /winter-flake-gust/);
  assert.match(styles, /data-winter-theme="cozy"/);
  assert.match(styles, /winter-sidebar-a/);
  assert.match(styles, /winter-surface-a/);
  assert.match(styles, /\.winter-settings-panel\{/);
  assert.match(styles, /\.winter-settings-heading\{/);
  assert.match(styles, /\.winter-theme-options\{/);
  assert.match(styles, /\.winter-theme-option\.selected/);
  assert.match(styles, /\.winter-segmented button\.selected/);
  assert.match(styles, /\.winter-lights-control\{/);
});


test("3.0.53 removes the redundant sidebar section search", () => {
  assert.doesNotMatch(html, /id="navSearch"|class="nav-search"/);
  assert.doesNotMatch(app, /navSearch|searchableNav/);
});

test("3.0.53 gives the liked library an editorial hero and live collection counters", () => {
  for (const id of ["likedQuickTrackCount", "likedQuickArtistCount", "likedQuickDislikedCount"]) assert.ok(html.includes('id="' + id + '"'));
  assert.match(html, /class="liked-hero-art"/);
  assert.match(styles, /\.liked-vinyl/);
  assert.match(styles, /\.liked-quick-stats/);
  assert.match(app, /likedQuickArtistCount/);
});

test("artist portraits never fall back to liked track or album covers", () => {
  assert.match(musicLibrary, /photos = _artist_photo_uris\(detail\)/);
  assert.match(musicLibrary, /by_id\[artist_id\]\["photos"\] = photos/);
  assert.doesNotMatch(app, /if\(!artist\.cover&&track\.cover\)artist\.cover=track\.cover/);
  assert.match(app, /if \(item\?\.kind === "artist" && !item\.cover\) \{\s*const cached = artistProfileCache\.get\(artistIdentity\(item\)\)/);
});


test("3.0.54 karaoke transport controls stay in a dedicated footer dock below lyrics", () => {
  assert.match(styles, /grid-template-areas:"timeline controls note" "volume volume volume"/);
  assert.match(styles, /\.karaoke-footer\{position:relative;z-index:3/);
  assert.match(styles, /\.karaoke-stage\{min-height:0;contain:layout paint\}/);
  assert.match(styles, /padding:clamp\(72px,12vh,150px\) 0/);
});
test("3.0.54 history artist cards reuse the liked-library portrait card layout and show play counts", () => {
  assert.match(app, /card\.className="artist-card history-artist-card"/);
  assert.match(app, /count\.textContent=artist\.count\+" "\+\(artist\.count===1\?"прослушивание"/);
  assert.match(styles, /\.history-artist-card\.artist-card/);
  assert.match(styles, /aspect-ratio:1\/1/);
});
test("3.0.54 avoids rebuilding stable artist links and playback controls on every state poll", () => {
  assert.match(app, /const artistLinkRenderCache = new WeakMap\(\)/);
  assert.match(app, /if \(artistLinkRenderCache\.get\(element\) === renderKey\) return/);
  assert.match(app, /if \(renderKey === lastPlayButtonRenderKey\) return/);
  assert.match(app, /if \(lastCoverPlaying !== playing\)/);
  assert.match(app, /if \(animationKey === lastModelAnimationKey && renderer\) return/);
});

test('My library exposes Yandex playlists and per-track add-to-playlist actions', () => {
  assert.match(html, /data-liked-view="playlists"/);
  assert.match(html, /id="likedPlaylistsGrid"/);
  assert.match(html, /id="playlistPicker"/);
  assert.match(app, /function openPlaylistPicker\(track\)/);
  assert.match(app, /backend\.addTrackToPlaylist\(/);
  assert.match(app, /backend\.playlistActionFinished\.connect\(renderPlaylistActionResult\)/);
  assert.match(musicLibrary, /def add_track_to_playlist\(/);
  assert.match(musicLibrary, /users_playlists_insert_track/);
  assert.match(styles, /\.playlist-picker-dialog/);
});

test('playlist cards open their contents and load tracks through the backend', () => {
  assert.match(html, /id="likedPlaylistDetail"/);
  assert.match(app, /function renderPlaylistTracksResult\(raw\)/);
  assert.match(app, /backend\.loadPlaylistTracks\(/);
  assert.match(app, /backend\.playlistTracksReady\.connect\(renderPlaylistTracksResult\)/);
});



test('album detail tracks inherit the parent album ID for playback and playlist actions', () => {
  assert.match(app, /function renderLikedTrackList\(container,tracks,emptyLabel="Здесь пока нет любимых треков\.",albumId=""\)/);
  assert.match(app, /albumId:String\(source\.albumId\|\|albumId\|\|""\)/);
  assert.match(app, /В этом альбоме пока нет доступных треков\.",String\(album\.id\|\|activeAlbumContext\?\.id\|\|""\)\)/);
});
test('playlist picker is layered above album details', () => {
  assert.match(app, /overlay\.style\.zIndex="2400"/);
  assert.match(styles, /\.playlist-picker-overlay\{z-index:2400\}/);
});
test('overview and music seekbars share cover accent and safe thumb gutters', () => {
  assert.match(styles, /#page-overview \.progress-block \.progress-track/);
  assert.match(styles, /#page-music \.music-timeline \.progress-track/);
  assert.match(styles, /var\(--cover-accent/);
});
test('notifications queue, exit downward and account for the floating mini-player', () => {
  assert.match(app, /function showNextToast\(\)/);
  assert.match(app, /toastQueue\.push\(text\)/);
  assert.match(styles, /body\.mini-player-open \.toast\{bottom:112px\}/);
  assert.match(styles, /\.toast\.show\.is-leaving/);
});
test('playlist picker is moved to the document body so it escapes album stacking contexts', () => {
  assert.match(app, /if\(overlay\.parentElement!==document\.body\)document\.body\.append\(overlay\)/);
  assert.match(app, /overlay\.style\.zIndex="2400"/);
  assert.match(styles, /\.playlist-picker-overlay\{z-index:2400\}/);
});
test('music seekbar is frameless and visually matches overview', () => {
  assert.match(styles, /#page-music \.player-timeline \.progress-track\{[\s\S]*?background:transparent;[\s\S]*?box-shadow:none/);
  assert.match(styles, /#page-music \.player-timeline \.progress-track::before/);
  assert.match(styles, /#page-music \.player-timeline \.progress-fill/);
});
test('toast hides after three seconds and is not pinned by a persistent entrance animation', () => {
  assert.match(app, /}, 3000\);/);
  assert.match(app, /if \(node\.parentElement !== document\.body\) document\.body\.append\(node\)/);
  assert.doesNotMatch(styles, /\.toast\{animation:ac-toast-in/);
  assert.match(styles, /\.toast\.show\.is-leaving/);
});
test('mini-player uses like and dislike controls instead of the add-to-playlist shortcut', () => {
  for (const id of ['overviewAddPlaylistButton', 'musicAddPlaylistButton', 'expandedAddPlaylist']) {
    assert.match(html, new RegExp('id="' + id + '"'));
  }
  assert.match(html, /id="miniPlayerDislike"/);
  assert.match(html, /id="miniPlayerLike"/);
  assert.doesNotMatch(html, /id="miniPlayerAddPlaylist"/);
  assert.match(app, /miniPlayerDislike[\s\S]*sendTrackFeedback\("dislike"/);
  assert.match(app, /miniPlayerLike[\s\S]*sendTrackFeedback\("like"/);
  assert.match(app, /function openCurrentTrackPlaylistPicker\(\)/);
  assert.match(app, /backend\.addCurrentTrackToPlaylist\(/);
});


test('music transport keeps all eight actions aligned in one desktop row', () => {
  assert.match(styles, /grid-template-areas:"wave dislike previous play next like lyrics playlist"/);
  assert.match(styles, /#page-music \.player-transport-unified>#musicAddPlaylistButton\{grid-area:playlist/);
  assert.match(styles, /grid-template-areas:"previous play next dislike like" "wave wave lyrics playlist playlist"/);
});

test('playlist picker rows use a fixed centered add-action column', () => {
  assert.match(styles, /\.playlist-picker-item\{display:grid;grid-template-columns:48px minmax\(0,1fr\) 36px;align-items:center/);
  assert.match(styles, /\.playlist-picker-add\{display:flex;align-items:center;justify-content:center;justify-self:center;align-self:center/);
  assert.match(styles, /\.playlist-picker-add\{[^}]*box-sizing:border-box;[^}]*padding:0;[^}]*line-height:1/);
});


test('5.1 returns audio to the already-paused Station session without restarting the track', () => {
  const backendSource = fs.readFileSync(path.join(root, 'main.py'), 'utf8');
  const start = backendSource.indexOf('def _pc_return_worker(self, device_key, position, playing):');
  const end = backendSource.indexOf('def _apply_pc_return', start);
  assert.ok(start >= 0 && end > start);
  const worker = backendSource.slice(start, end);
  assert.ok(worker.includes('self.glagol.control(device, "seek", target_position)'));
  assert.ok(worker.includes('self.glagol.control(device, "play")'));
  assert.ok(!worker.includes('prepare_library_playback'));
  assert.ok(!worker.includes('_send_and_verify_library_playback'));
  assert.ok(!worker.includes('send_text'));
});

test('primary station action provides an explicit saving and confirmed state', () => {
  assert.ok(app.includes('primary.classList.add("is-saving")'));
  assert.ok(app.includes('Основная станция сохранена и будет выбрана при следующем запуске'));
  assert.ok(styles.includes('.station-primary[aria-pressed="true"]'));
});

test('artist and history artwork derive their glow from the loaded portrait', () => {
  assert.ok(app.includes('function applyArtworkAccent(image)'));
  assert.ok(app.includes('getImageData(0,0,12,12)'));
  assert.ok(app.includes('--artist-accent'));
  assert.ok(styles.includes('.artist-card-cover.has-artwork-accent'));
});



test('playlist cards open a dedicated modal with their own track list and escape/back controls', () => {
  assert.match(app, /function ensurePlaylistDetailDialog\(\)/);
  assert.match(app, /function openPlaylistDetail\(item\)/);
  assert.match(app, /likedPlaylistDetailOverlay/);
  assert.match(app, /likedPlaylistModalTracks/);
  assert.match(app, /event\.key==="Escape"[\s\S]*closePlaylistDetail/);
  assert.match(app, /card\.addEventListener\("click",\(\)=>openPlaylistDetail\(item\)\)/);
  assert.doesNotMatch(app, /activePlaylistDetail=true;grid\.hidden=true/);
});
test('artist profile supports official photo carousel and artwork-driven color palette', () => {
  assert.match(app, /function renderArtistPhotoControls\(cover, photos, artist\)/);
  assert.match(app, /artist\.photos\) \? artist\.photos\.filter/);
  assert.match(app, /hero\.style\.setProperty\("--artist-accent"/);
  assert.match(styles, /\.artist-photo-controls/);
  assert.match(styles, /var\(--artist-accent/);
});
test('artist profile portraits use the backend artwork pipeline and refresh after profile hydration', () => {
  const profileRenderer = app.match(/function renderArtistProfile\(artist\) \{[\s\S]*?\n\}/)?.[0] || '';
  const coverRenderer = app.match(/function renderCoverReady\(raw\) \{[\s\S]*?\n\}/)?.[0] || '';
  assert.match(app, /function requestArtistPortrait\(image, photoUrl, artist\)/);
  assert.match(profileRenderer, /requestArtistPortrait\(portrait, selectedPhoto, artist\)/);
  assert.match(app, /const selectPhoto = nextIndex =>/);
  assert.match(app, /selectPhoto\(index \+ \(direction === "next" \? 1 : -1\)\)/);
  assert.match(app, /artist-photo-thumbnails/);
  assert.match(coverRenderer, /dataset\.artistPhotoUrl !== libraryRequest\.item\.cover/);
  assert.match(coverRenderer, /libraryRequest\.item\.kind === "artist"/);
  assert.doesNotMatch(profileRenderer, /image\.src = photosForProfile\[0\]/);
});
test('playlist modal is mounted at document root and shares album modal stacking', () => {
  const playlistModalIndex = html.indexOf('id="likedPlaylistDetailOverlay"');
  const albumModalIndex = html.indexOf('id="likedAlbumDetailOverlay"');
  assert.ok(playlistModalIndex > albumModalIndex, 'playlist modal should live beside the album modal at document root');
  assert.match(html, /class="album-detail-overlay playlist-detail-overlay"[^>]*id="likedPlaylistDetailOverlay"/);
  assert.match(app, /overlay\.parentElement!==document\.body\)document\.body\.append\(overlay\)/);
});
test('playlist artwork uses contain in both library cards and the full-size modal', () => {
  assert.match(styles, /\.playlist-library-cover img\{[^}]*object-fit:contain!important/);
  assert.match(styles, /\.playlist-detail-cover img\{[^}]*object-fit:contain!important/);
});
test('playlist track results render inside the dedicated playlist modal', () => {
  assert.match(app, /const grid=el\("likedPlaylistModalTracks"\)/);
  assert.match(app, /renderLikedTrackList\(grid,result\.tracks\|\|\[\],"В этом плейлисте пока нет треков\."/);
});


test("5.4.0 artist cards hydrate cached portraits and profile exposes the complete release track index", () => {
  assert.match(app, /const cached = artistProfileCache\.get\(artistIdentity\(item\)\)/);
  assert.match(app, /artist-photo-thumbnails/);
  assert.match(app, /profileAllTracks: Array\.isArray\(result\.allTracks\)/);
  assert.match(app, /renderLikedTrackList\(el\("artistProfileTopTracks"\), topTracks/);
  assert.match(app, /renderLikedTrackList\(el\("artistProfileAllTracks"\), allTracks/);
  assert.match(musicLibrary, /all_tracks: list\[dict\[str, Any\]\] = \[\]/);
  assert.match(musicLibrary, /"allTracks": all_tracks/);
});

test("5.4.0 artist gallery keeps retryable image nodes and collaborative releases expose their tracks", () => {
  assert.match(app, /if\(item\.kind==="artist"\)\{box\.classList\.add\("no-cover"\);img\.classList\.add\("is-unavailable"\)/);
  assert.match(app, /profileAlsoTracks: Array\.isArray\(result\.alsoTracks\)/);
  assert.match(app, /renderLikedTrackList\(el\("artistProfileAlsoTracks"\), alsoTracks/);
  assert.ok(html.includes('id="artistProfileAlsoTracks"'));
  assert.match(musicLibrary, /also_tracks: list\[dict\[str, Any\]\] = \[\]/);
  assert.match(musicLibrary, /"alsoTracks": also_tracks/);
});

test("5.4.0 keeps popular tracks distinct from the full artist discography", () => {
  assert.match(app, /renderLikedTrackList\(el\("artistProfileTopTracks"\), topTracks/);
  assert.match(app, /renderLikedTrackList\(el\("artistProfileAllTracks"\), allTracks/);
  assert.match(app, /artistProfileAllTracksWrap/);
  assert.ok(html.includes('id="artistProfileAllTracks"'));
});


test("5.4.1 artist cards stamp the expected portrait URL before async response validation", () => {
  assert.match(app, /if \(item\.kind === "artist"\) image\.dataset\.artistPhotoUrl = coverUri/);
  assert.match(app, /requestArtistPortrait\(image, profile\.cover, profile\)/);
  assert.match(app, /libraryRequest\.image\.dataset\.artistPhotoUrl !== libraryRequest\.item\.cover/);
});

test("5.5.0 artist profile uses paginated full catalog and canonical fresh release", () => {
  assert.match(musicLibrary, /def _artist_pager_total/);
  assert.match(musicLibrary, /for page in range\(250\)/);
  assert.match(musicLibrary, /"freshRelease": fresh_release/);
  assert.match(musicLibrary, /Reconcile the artist track pages with the independent track-ID index/);
  assert.match(musicLibrary, /"catalogComplete": bool\(\(tracks_endpoint_ok \|\| track_ids_endpoint_ok\)/);
  assert.match(app, /profileFreshRelease: result\.freshRelease/);
  assert.match(app, /artist\.profileFreshRelease \? \[artist\.profileFreshRelease\] : albums/);
  assert.match(app, /artistProfileStatus[\s\S]*Каталог загружен частично/);
});


test("5.8.0 artist gallery uses Yandex all_covers and only the main portrait drives atmosphere", () => {
  assert.match(musicLibrary, /"all_covers", "allCovers"/);
  assert.match(musicLibrary, /"background_image_url", "backgroundImageUrl"/);
  assert.match(app, /image\.classList\.add\("artist-profile-portrait"\)/);
  assert.match(app, /libraryRequest\.image\.classList\.contains\("artist-profile-portrait"\)/);
  const swipe = app.match(/cover\.addEventListener\("pointerup", event => \{[\s\S]*?\n    \}\);/)?.[0] || "";
  assert.match(swipe, /Math\.abs\(dx\) < 48/);
  assert.match(swipe, /cover\._artistPhotoSwipe\?\.\(dx < 0 \? 1 : -1\)/);
  assert.match(app, /cover\._artistPhotoSwipe = delta =>/);
  assert.match(styles, /artist-profile-atmosphere img\.is-transitioning/);
});
