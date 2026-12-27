from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import logging
import os
import re
import socket
import subprocess
import sys
import threading
import time
import winreg
from io import BytesIO
from pathlib import Path
from urllib.parse import urlparse

import aiohttp
import keyring
from keyring.errors import PasswordDeleteError
import qrcode
from PIL import Image
from zeroconf import ServiceBrowser, ServiceListener, Zeroconf

from PySide6.QtCore import QObject, QProcess, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QIcon
from PySide6.QtMultimedia import QAudioOutput, QMediaDevices, QMediaPlayer
from PySide6.QtWidgets import QApplication, QMainWindow, QMenu, QStyle, QSystemTrayIcon
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineWidgets import QWebEngineView

from alice_control.artwork import ArtworkEngine
from alice_control.devices import guess_station_model
from alice_control.glagol import GlagolClient
from alice_control.music_library import MusicAuthError, MusicLibraryError, add_current_track_to_playlist, add_track_to_playlist, get_artist_profile, load_album_cover_url, load_album_tracks, load_library, load_playlist_tracks, prepare_library_playback, set_track_feedback
from alice_control.lyrics import LyricsError, fetch_lyrics, fetch_yandex_lyrics
from alice_control.desktop_audio import advance_playback_position, clamp_seek_position, resolve_track_stream
from alice_control.storage import CACHE_DIR, COVER_DIR, app_data_dir, clear_cache, directory_size, load_preferences, load_profiles, save_preferences, save_profiles
from alice_control.listening_history import ListeningHistoryStore
from alice_control.state import is_allowed_cover_host
from alice_control import smart_home
from alice_control.updater import APP_VERSION, UpdateError, check_for_update, download_verified_update

ROOT = Path(__file__).resolve().parent
SERVICE_TYPE = "_yandexio._tcp.local."
KEYRING_SERVICE = "AliceControl"
KEYRING_USER = "yandex_x_token"
CATALOG_FILE = ROOT / "models" / "catalog.json"
GLB_DIR = ROOT / "models" / "glb"
COVER_CACHE_MAX_BYTES = 128 * 1024 * 1024

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("alice_control")
try:
    from logging.handlers import RotatingFileHandler

    _log_dir = app_data_dir() / "logs"
    _log_dir.mkdir(parents=True, exist_ok=True)
    _file_handler = RotatingFileHandler(
        _log_dir / "alice-control.log",
        maxBytes=2 * 1024 * 1024,
        backupCount=2,
        encoding="utf-8",
    )
    _file_handler.setLevel(logging.INFO)
    _file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logging.getLogger().addHandler(_file_handler)
except OSError:
    logger.warning("Не удалось включить локальный файл журнала диагностики.")


def _prune_cover_cache() -> None:
    try:
        files = sorted(COVER_DIR.glob("*.b64"), key=lambda path: path.stat().st_mtime)
        total = sum(path.stat().st_size for path in files)
        for path in files:
            if total <= COVER_CACHE_MAX_BYTES:
                break
            size = path.stat().st_size
            path.unlink(missing_ok=True)
            total -= size
    except OSError:
        logger.debug("Не удалось очистить кэш обложек", exc_info=True)


class Backend(QObject):
    stationsFound = Signal(str)
    scanStatus = Signal(str)
    authStatus = Signal(str)
    qrReady = Signal(str)
    authDone = Signal(str)
    commandResult = Signal(str)
    controlError = Signal(str)
    deviceError = Signal(str, str)
    stateUpdated = Signal(str)
    historyUpdated = Signal(str)
    volumeResult = Signal(str)
    transportFinished = Signal(str)
    coverReady = Signal(str)
    coverDiagnostic = Signal(str)
    profileSaved = Signal(str)
    updateCheckStarted = Signal(bool)
    updateCheckFinished = Signal(str)
    updateDownloadProgress = Signal(int)
    updateDownloadFinished = Signal(str)
    requestClose = Signal()
    notificationRequested = Signal(str, str)
    musicLibraryUpdated = Signal(str)
    artistProfileReady = Signal(str)
    musicActionFinished = Signal(str)
    playlistActionFinished = Signal(str)
    playlistTracksReady = Signal(str)
    albumTracksReady = Signal(str)
    lyricsResult = Signal(str)
    libraryPlaybackFinished = Signal(str)
    pcStreamReady = Signal(str)
    pcPlaybackChanged = Signal(str)
    pcDevicesChanged = Signal(str)
    pcReturnReady = Signal(str)
    storageInfoReady = Signal(str)
    cacheClearFinished = Signal(str)
    modelReady = Signal(str)
    smartHomeStatus = Signal(str)
    smartHomeData = Signal(str)
    smartHomeActionFinished = Signal(str)

    def __init__(self):
        super().__init__()
        self.devices: dict[str, dict] = {}
        self.profiles = load_profiles()
        self.preferences = load_preferences()
        self.x_token = self._load_token()
        self.smart_home_credentials = self._load_smart_home_credentials()
        self.smart_home_token = self.smart_home_credentials.get("access_token")
        self.smart_home_data: dict = {"rooms": [], "groups": [], "devices": [], "scenarios": [], "households": []}
        self._smart_home_busy = False
        self._smart_home_action_busy = False
        self.glagol = GlagolClient(lambda: self.x_token)
        self._scan_busy = False
        self._auth_busy = False
        self._auth_validation_generation = 0
        self._library_busy = False
        self._library_refresh_pending = False
        self._feedback_lock = threading.Lock()
        self._lyrics_busy: set[str] = set()
        self._lyrics_lock = threading.Lock()
        self._command_locks: dict[str, threading.Lock] = {}
        self._state_busy: set[str] = set()
        self.listening_history = ListeningHistoryStore()
        self._volume_locks: dict[str, threading.Lock] = {}
        self._volume_pending: dict[str, int] = {}
        self.artwork = ArtworkEngine(COVER_DIR, self.glagol.resolve_track_cover)
        self._cover_inflight: set[str] = set()
        self._cover_cancelled: set[str] = set()
        self._update_busy = False
        self._download_busy = False
        self._storage_busy = False
        self._cache_clear_busy = False
        self._latest_update: dict | None = None
        self._downloaded_update: str | None = None
        self._lock = threading.RLock()
        self._pc_audio = QAudioOutput(self)
        try:
            initial_headphone_volume = max(0, min(100, int(self.preferences.get("headphone_volume", 50))))
        except (TypeError, ValueError):
            initial_headphone_volume = 50
        self._pc_audio.setVolume(initial_headphone_volume / 100.0)
        self._pc_player = QMediaPlayer(self)
        self._pc_player.setAudioOutput(self._pc_audio)
        self._pc_player.playbackStateChanged.connect(self._on_pc_playback_state)
        self._pc_player.errorOccurred.connect(self._on_pc_error)
        self._pc_player.positionChanged.connect(self._on_pc_position)
        self._pc_player.durationChanged.connect(self._on_pc_duration)
        self._pc_player.mediaStatusChanged.connect(self._on_pc_media_status)
        self._pc_player.seekableChanged.connect(self._on_pc_seekable_changed)
        self._pc_duration_ms = 0
        self._pc_station_key: str | None = None
        self._pc_mode = False
        self._pc_pending_position_ms: int | None = None
        self._pc_pending_playing = True
        self._pc_start_generation = 0
        self._pc_error_recovery_busy = False
        self._pc_retry_track_id = ""
        self._pc_retry_attempts = 0
        self._pc_replacing_stream = False
        self._pc_transport_busy = False
        self._pc_return_busy = False
        self.pcStreamReady.connect(self._apply_pc_stream)
        self.pcReturnReady.connect(self._apply_pc_return)

    @Slot(result=str)
    def appVersion(self):
        return APP_VERSION

    @Slot()
    def requestStorageInfo(self):
        with self._lock:
            if self._storage_busy:
                return
            self._storage_busy = True
        threading.Thread(target=self._storage_info_worker, daemon=True).start()

    def _storage_info_worker(self):
        try:
            install_root = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else ROOT
            app_size = directory_size(install_root)
            data_root = app_data_dir()
            cache_size = directory_size(CACHE_DIR)
            user_data_size = directory_size(data_root, exclude=(CACHE_DIR,))
            result = {
                "appBytes": app_size,
                "dataBytes": user_data_size,
                "cacheBytes": cache_size,
                "totalBytes": app_size + user_data_size + cache_size,
            }
        except Exception as error:
            logger.warning("Не удалось получить размер данных приложения: %s", type(error).__name__)
            result = {"error": "Не удалось получить размер данных приложения."}
        self.storageInfoReady.emit(json.dumps(result, ensure_ascii=False))
        with self._lock:
            self._storage_busy = False

    @Slot()
    def clearCacheAsync(self):
        with self._lock:
            if self._cache_clear_busy:
                return
            self._cache_clear_busy = True
        threading.Thread(target=self._clear_cache_worker, daemon=True).start()

    def _clear_cache_worker(self):
        try:
            clear_cache(CACHE_DIR)
            result = {"ok": True}
        except OSError:
            logger.warning("Не удалось очистить кэш приложения", exc_info=True)
            result = {"ok": False, "error": "Не удалось очистить кэш. Возможно, файлы сейчас используются."}
        self.cacheClearFinished.emit(json.dumps(result, ensure_ascii=False))
        with self._lock:
            self._cache_clear_busy = False

    @Slot(result=str)
    def getPreferences(self):
        return json.dumps(self.preferences, ensure_ascii=False)

    @Slot(str, result=str)
    def savePreferences(self, raw):
        try:
            value = json.loads(raw)
            self.preferences = save_preferences(value)
            return json.dumps({"ok": True, "preferences": self.preferences}, ensure_ascii=False)
        except Exception as error:
            logger.warning("Не удалось сохранить настройки приложения: %s", type(error).__name__)
            return json.dumps({"ok": False, "error": "Не удалось сохранить настройки."}, ensure_ascii=False)

    @staticmethod
    def _auto_start_command():
        arguments = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, str(ROOT / "main.py")]
        return subprocess.list2cmdline(arguments)

    @Slot(result=str)
    def getAutoStart(self):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_QUERY_VALUE) as key:
                value, _ = winreg.QueryValueEx(key, "AliceControl")
            enabled = str(value).strip().lower() == self._auto_start_command().strip().lower()
            return json.dumps({"enabled": enabled})
        except FileNotFoundError:
            return json.dumps({"enabled": False})
        except OSError as error:
            logger.info("Не удалось прочитать автозапуск: %s", type(error).__name__)
            return json.dumps({"enabled": False, "error": "Не удалось прочитать состояние автозапуска."}, ensure_ascii=False)

    @Slot(bool, result=str)
    def setAutoStart(self, enabled):
        subkey = r"Software\Microsoft\Windows\CurrentVersion\Run"
        try:
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, subkey, 0, winreg.KEY_SET_VALUE) as key:
                if enabled:
                    winreg.SetValueEx(key, "AliceControl", 0, winreg.REG_SZ, self._auto_start_command())
                else:
                    try:
                        winreg.DeleteValue(key, "AliceControl")
                    except FileNotFoundError:
                        pass
            return json.dumps({"enabled": bool(enabled)})
        except OSError as error:
            logger.info("Не удалось изменить автозапуск: %s", type(error).__name__)
            return json.dumps({"enabled": not bool(enabled), "error": "Не удалось изменить автозапуск Windows."}, ensure_ascii=False)

    @Slot(str, str)
    def notifyUser(self, title, message):
        if self.preferences.get("notifications") is True:
            self.notificationRequested.emit(str(title)[:80], str(message)[:240])

    @Slot(bool)
    def checkForUpdates(self, manual: bool = False):
        with self._lock:
            if self._update_busy:
                return
            self._update_busy = True
        self.updateCheckStarted.emit(bool(manual))
        threading.Thread(target=self._check_update_worker, args=(bool(manual),), daemon=True).start()

    def _check_update_worker(self, manual: bool):
        try:
            result = check_for_update()
            self._latest_update = result if result.get("available") else None
        except UpdateError as error:
            self._latest_update = None
            result = {"available": False, "error": str(error), "currentVersion": APP_VERSION}
        except Exception as error:
            logger.info("Проверка обновлений завершилась ошибкой: %s", type(error).__name__)
            self._latest_update = None
            result = {"available": False, "error": "Не удалось проверить обновления.", "currentVersion": APP_VERSION}
        result["manual"] = manual
        self.updateCheckFinished.emit(json.dumps(result, ensure_ascii=False))
        with self._lock:
            self._update_busy = False

    @Slot(str, str, str)
    def downloadUpdate(self, url: str, digest: str, asset_name: str):
        with self._lock:
            if self._download_busy:
                return
            release = self._latest_update or {}
            if (url, digest, asset_name) != (
                release.get("downloadUrl"), release.get("digest"), release.get("assetName")
            ):
                self.updateDownloadFinished.emit(json.dumps({"error": "Релиз изменился. Проверь обновления ещё раз."}, ensure_ascii=False))
                return
            self._download_busy = True
        threading.Thread(target=self._download_update_worker, args=(url, digest, asset_name), daemon=True).start()

    def _download_update_worker(self, url: str, digest: str, asset_name: str):
        try:
            path = download_verified_update(url, digest, asset_name, self.updateDownloadProgress.emit)
            self._downloaded_update = str(path)
            result = {"path": str(path), "version": (self._latest_update or {}).get("version", "")}
        except UpdateError as error:
            result = {"error": str(error)}
        except Exception as error:
            logger.info("Загрузка обновления завершилась ошибкой: %s", type(error).__name__)
            result = {"error": "Не удалось подготовить обновление."}
        self.updateDownloadFinished.emit(json.dumps(result, ensure_ascii=False))
        with self._lock:
            self._download_busy = False

    @Slot(str)
    def installUpdate(self, installer_path: str):
        expected = Path(self._downloaded_update).resolve() if self._downloaded_update else None
        selected_path = Path(installer_path).resolve()
        if not expected or selected_path != expected or not selected_path.is_file():
            self.updateDownloadFinished.emit(json.dumps({"error": "Проверенный установщик не найден. Скачай обновление ещё раз."}, ensure_ascii=False))
            return
        result = QProcess.startDetached(
            str(selected_path), [
                "--wait-pid", str(os.getpid()),
                "--install-dir", str(Path(sys.executable).resolve().parent),
                "--update",
                "--silent-update",
            ], str(selected_path.parent)
        )
        launched = result[0] if isinstance(result, tuple) else bool(result)
        if not launched:
            self.updateDownloadFinished.emit(json.dumps({"error": "Не удалось открыть установщик обновления."}, ensure_ascii=False))
            return
        self.requestClose.emit()

    @Slot()
    def openUninstaller(self):
        uninstaller = Path(sys.executable).resolve().parent / "Uninstall Alice Control.exe"
        if not getattr(sys, "frozen", False) or not uninstaller.is_file():
            self.controlError.emit("Мастер удаления не найден. Переустанови приложение, чтобы восстановить его.")
            return
        launched = QProcess.startDetached(str(uninstaller), [], str(uninstaller.parent))
        ok = launched[0] if isinstance(launched, tuple) else bool(launched)
        if ok:
            self.requestClose.emit()
        else:
            self.controlError.emit("Не удалось открыть мастер удаления.")

    @staticmethod
    def _load_smart_home_credentials():
        try:
            raw = keyring.get_password(KEYRING_SERVICE, "yandex_smart_home_oauth")
            if not raw:
                return {}
            try:
                value = json.loads(raw)
                if isinstance(value, dict) and isinstance(value.get("access_token"), str):
                    return value
            except (TypeError, ValueError):
                pass
            return {"access_token": raw}
        except Exception:
            logger.warning("Хранилище токена умного дома Windows недоступно")
            return {}

    def _save_smart_home_credentials(self, credentials):
        encoded = json.dumps(credentials, ensure_ascii=False, separators=(",", ":"))
        keyring.set_password(KEYRING_SERVICE, "yandex_smart_home_oauth", encoded)
        self.smart_home_credentials = dict(credentials)
        self.smart_home_token = credentials.get("access_token")

    def _smart_home_api_call(self, operation, *args):
        credentials = self.smart_home_credentials
        refresh_token = credentials.get("refresh_token")
        expires_at = float(credentials.get("expires_at") or 0)
        if refresh_token and expires_at and expires_at - time.time() <= 30 * 24 * 60 * 60:
            refreshed = smart_home.refresh_access_token(refresh_token)
            updated = {**credentials, **refreshed}
            updated["expires_at"] = time.time() + max(0, int(refreshed.get("expires_in") or 0))
            self._save_smart_home_credentials(updated)
        try:
            return operation(self.smart_home_token, *args)
        except smart_home.SmartHomeAuthError:
            if not self.smart_home_credentials.get("refresh_token"):
                raise
            refreshed = smart_home.refresh_access_token(self.smart_home_credentials["refresh_token"])
            updated = {**self.smart_home_credentials, **refreshed}
            updated["expires_at"] = time.time() + max(0, int(refreshed.get("expires_in") or 0))
            self._save_smart_home_credentials(updated)
            return operation(self.smart_home_token, *args)

    @Slot(result=str)
    def getSmartHomeState(self):
        return json.dumps({
            "configured": bool(smart_home.CLIENT_ID),
            "connected": bool(self.smart_home_token),
            "counts": {
                "devices": len(self.smart_home_data.get("devices", [])),
                "rooms": len(self.smart_home_data.get("rooms", [])),
                "scenarios": len(self.smart_home_data.get("scenarios", [])),
            },
        }, ensure_ascii=False)

    @Slot()
    def startSmartHomeLogin(self):
        if not smart_home.CLIENT_ID:
            self.smartHomeStatus.emit(json.dumps({
                "kind": "setup",
                "message": "Подключение умного дома пока настраивается. Скоро здесь появится вход через Яндекс.",
            }, ensure_ascii=False))
            return
        with self._lock:
            if self._smart_home_busy:
                self.smartHomeStatus.emit(json.dumps({"kind": "busy", "message": "Подключение уже выполняется…"}, ensure_ascii=False))
                return
            self._smart_home_busy = True
        self.smartHomeStatus.emit(json.dumps({"kind": "loading", "message": "Открываем безопасное подключение Яндекса…"}, ensure_ascii=False))
        threading.Thread(target=self._smart_home_login_worker, daemon=True).start()

    def _smart_home_login_worker(self):
        try:
            token_data = smart_home.authorize()
            credentials = dict(token_data)
            credentials["expires_at"] = time.time() + max(0, int(token_data.get("expires_in") or 0))
            self._save_smart_home_credentials(credentials)
            home = self._smart_home_api_call(smart_home.get_home)
            self.smart_home_data = home
            self.smartHomeData.emit(json.dumps(home, ensure_ascii=False))
            self.smartHomeStatus.emit(json.dumps({
                "kind": "connected",
                "message": "Умный дом подключён. Устройства и комнаты загружены.",
            }, ensure_ascii=False))
        except smart_home.SmartHomeError as error:
            self.smartHomeStatus.emit(json.dumps({"kind": "error", "message": str(error)}, ensure_ascii=False))
        except Exception as error:
            logger.info("Smart Home authorization failed: %s", type(error).__name__)
            self.smartHomeStatus.emit(json.dumps({
                "kind": "error",
                "message": "Не удалось подключить умный дом. Попробуй ещё раз.",
            }, ensure_ascii=False))
        finally:
            with self._lock:
                self._smart_home_busy = False

    @Slot()
    def refreshSmartHome(self):
        if not self.smart_home_token:
            self.smartHomeStatus.emit(json.dumps({"kind": "disconnected", "message": "Подключи умный дом, чтобы загрузить устройства."}, ensure_ascii=False))
            return
        with self._lock:
            if self._smart_home_busy:
                return
            self._smart_home_busy = True
        threading.Thread(target=self._smart_home_refresh_worker, daemon=True).start()

    def _smart_home_refresh_worker(self):
        try:
            home = self._smart_home_api_call(smart_home.get_home)
            self.smart_home_data = home
            self.smartHomeData.emit(json.dumps(home, ensure_ascii=False))
            self.smartHomeStatus.emit(json.dumps({"kind": "connected", "message": "Умный дом обновлён."}, ensure_ascii=False))
        except smart_home.SmartHomeError as error:
            self.smartHomeStatus.emit(json.dumps({"kind": "error", "message": str(error)}, ensure_ascii=False))
        finally:
            with self._lock:
                self._smart_home_busy = False

    @Slot(str, str, str)
    def controlSmartHomeDevice(self, device_id, capability_type, raw_state):
        if not self.smart_home_token:
            self.smartHomeActionFinished.emit(json.dumps({"ok": False, "error": "Сначала подключи умный дом."}, ensure_ascii=False))
            return
        try:
            state = json.loads(raw_state)
            if not isinstance(state, dict):
                raise ValueError("state")
        except (ValueError, TypeError):
            self.smartHomeActionFinished.emit(json.dumps({"ok": False, "error": "Некорректная команда устройства."}, ensure_ascii=False))
            return
        with self._lock:
            if self._smart_home_action_busy:
                self.smartHomeActionFinished.emit(json.dumps({"ok": False, "error": "Подожди завершения предыдущей команды."}, ensure_ascii=False))
                return
            self._smart_home_action_busy = True
        threading.Thread(
            target=self._smart_home_control_worker,
            args=(str(device_id), str(capability_type), state),
            daemon=True,
        ).start()

    def _smart_home_control_worker(self, device_id, capability_type, state):
        try:
            result = self._smart_home_api_call(
                smart_home.control_device, device_id, capability_type, state, self.smart_home_data
            )
            self.smartHomeActionFinished.emit(json.dumps({"ok": True, "result": result}, ensure_ascii=False))
        except smart_home.SmartHomeError as error:
            self.smartHomeActionFinished.emit(json.dumps({"ok": False, "error": str(error)}, ensure_ascii=False))
        finally:
            with self._lock:
                self._smart_home_action_busy = False

    @Slot(str)
    def runSmartHomeScenario(self, scenario_id):
        if not self.smart_home_token:
            self.smartHomeActionFinished.emit(json.dumps({"ok": False, "error": "Сначала подключи умный дом."}, ensure_ascii=False))
            return
        with self._lock:
            if self._smart_home_action_busy:
                self.smartHomeActionFinished.emit(json.dumps({"ok": False, "error": "Подожди завершения предыдущей команды."}, ensure_ascii=False))
                return
            self._smart_home_action_busy = True
        threading.Thread(target=self._smart_home_scenario_worker, args=(str(scenario_id),), daemon=True).start()

    def _smart_home_scenario_worker(self, scenario_id):
        try:
            result = self._smart_home_api_call(smart_home.run_scenario, scenario_id, self.smart_home_data)
            self.smartHomeActionFinished.emit(json.dumps({"ok": True, "result": result}, ensure_ascii=False))
        except smart_home.SmartHomeError as error:
            self.smartHomeActionFinished.emit(json.dumps({"ok": False, "error": str(error)}, ensure_ascii=False))
        finally:
            with self._lock:
                self._smart_home_action_busy = False

    @Slot()
    def disconnectSmartHome(self):
        try:
            keyring.delete_password(KEYRING_SERVICE, "yandex_smart_home_oauth")
        except PasswordDeleteError:
            pass
        except Exception as error:
            logger.warning("Не удалось удалить токен умного дома: %s", type(error).__name__)
            self.smartHomeStatus.emit(json.dumps({"kind": "error", "message": "Не удалось отключить умный дом. Токен остался в хранилище Windows."}, ensure_ascii=False))
            return
        self.smart_home_token = None
        self.smart_home_credentials = {}
        self.smart_home_data = {"rooms": [], "groups": [], "devices": [], "scenarios": [], "households": []}
        self.smartHomeData.emit(json.dumps(self.smart_home_data, ensure_ascii=False))
        self.smartHomeStatus.emit(json.dumps({"kind": "disconnected", "message": "Умный дом отключён."}, ensure_ascii=False))

    @staticmethod
    def _load_token():
        try:
            return keyring.get_password(KEYRING_SERVICE, KEYRING_USER)
        except Exception:
            logger.warning("Хранилище учётных данных Windows недоступно")
            return None

    def _save_token(self, token: str):
        keyring.set_password(KEYRING_SERVICE, KEYRING_USER, token)
        with self._lock:
            self._auth_validation_generation += 1
            self.x_token = token
        with self.glagol._cache_lock:
            self.glagol._token_cache.clear()

    @Slot()
    def scan(self):
        with self._lock:
            if self._scan_busy:
                self.scanStatus.emit("Поиск уже выполняется…")
                return
            self._scan_busy = True
        self.scanStatus.emit("Ищем станции в локальной сети…")
        threading.Thread(target=self._scan_worker, daemon=True).start()

    def _scan_worker(self):
        zeroconf = None
        browser = None
        found: dict[str, dict] = {}
        found_lock = threading.Lock()
        try:
            backend = self

            class Listener(ServiceListener):
                def add_service(self, zc, service_type, name):
                    self._read(zc, service_type, name)

                def update_service(self, zc, service_type, name):
                    self._read(zc, service_type, name)

                def remove_service(self, zc, service_type, name):
                    return

                def _read(self, zc, service_type, name):
                    try:
                        info = zc.get_service_info(service_type, name, timeout=1500)
                        if not info:
                            return
                        ip = next((address for address in info.parsed_addresses() if "." in address), None)
                        if not ip:
                            return
                        properties = {}
                        for key, value in info.properties.items():
                            key_text = key.decode("utf-8", "ignore") if isinstance(key, bytes) else str(key)
                            value_text = value.decode("utf-8", "ignore") if isinstance(value, bytes) else str(value)
                            properties[key_text] = value_text
                        device_id = properties.get("deviceId", "")
                        key = device_id or ip
                        profile = backend.profiles.get(key, {})
                        item = {
                            "service_name": name,
                            "ip": ip,
                            "port": info.port,
                            "device_id": device_id,
                            "platform": properties.get("platform", ""),
                            "online": backend._port_open(ip, info.port),
                            "model": profile.get("model") or backend._guess_model(properties.get("platform", "")),
                            "color": profile.get("color", ""),
                        }
                        with found_lock:
                            found[key] = item
                    except Exception:
                        logger.debug("Не удалось прочитать запись mDNS", exc_info=True)

            zeroconf = Zeroconf()
            browser = ServiceBrowser(zeroconf, SERVICE_TYPE, Listener())
            time.sleep(4.0)
            with found_lock:
                current = dict(found)
            with self._lock:
                previous = dict(self.devices)
            for key, old_device in previous.items():
                if key not in current:
                    offline = dict(old_device)
                    offline["online"] = False
                    current[key] = offline
            with self._lock:
                self.devices = current
            self.stationsFound.emit(json.dumps(list(current.values()), ensure_ascii=False))
            online_count = sum(1 for device in current.values() if device.get("online"))
            self.scanStatus.emit(f"Поиск завершён · в сети: {online_count}")
        except Exception as error:
            logger.warning("Ошибка поиска станций: %s", type(error).__name__)
            self.controlError.emit("Не удалось просканировать сеть. Проверь подключение к Wi-Fi и повтори поиск.")
            self.scanStatus.emit("Ошибка поиска")
        finally:
            if browser:
                try:
                    browser.cancel()
                except Exception:
                    pass
            if zeroconf:
                try:
                    zeroconf.close()
                except Exception:
                    pass
            with self._lock:
                self._scan_busy = False

    @staticmethod
    def _port_open(ip: str, port: int) -> bool:
        try:
            with socket.create_connection((ip, port), timeout=0.5):
                return True
        except OSError:
            return False

    @staticmethod
    def _guess_model(platform: str) -> str:
        return guess_station_model(platform)

    @Slot()
    def startQrLogin(self):
        with self._lock:
            if self._auth_busy:
                self.authStatus.emit("Авторизация уже запущена…")
                return
            self._auth_busy = True
        threading.Thread(target=self._qr_login_worker, daemon=True).start()

    def _qr_login_worker(self):
        try:
            asyncio.run(self._qr_login())
        except Exception as error:
            logger.info("Ошибка авторизации Яндекса: %s", type(error).__name__)
            self.authStatus.emit("Не удалось выполнить вход. Попробуй запустить QR-код ещё раз.")
        finally:
            with self._lock:
                self._auth_busy = False

    async def _qr_login(self):
        timeout = aiohttp.ClientTimeout(total=20)
        jar = aiohttp.CookieJar()
        async with aiohttp.ClientSession(cookie_jar=jar, timeout=timeout) as session:
            self.authStatus.emit("Создаём QR-код Яндекса…")
            async with session.get("https://passport.yandex.ru/pwl-yandex") as response:
                response.raise_for_status()
                page = await response.text()
            match = re.search(r'__CSRF__ = "([^"]+)', page)
            if not match:
                raise RuntimeError("Не найден CSRF-токен")
            headers = {"X-CSRF-Token": match.group(1)}
            async with session.post(
                "https://passport.yandex.ru/pwl-yandex/api/passport/auth/password/submit",
                json={"retpath": "https://passport.yandex.ru/"}, headers=headers,
            ) as response:
                response.raise_for_status()
                auth_data = await response.json()
            async with session.post(
                "https://passport.yandex.ru/pwl-yandex/api/passport/auth/magic/code",
                data={"location_id": "0", "magic_track_id": auth_data["track_id"], "track_id": ""},
                headers=headers,
            ) as response:
                response.raise_for_status()
                qr_data = await response.json()
            qr = qrcode.make(qr_data["link"])
            buffer = BytesIO()
            qr.save(buffer, format="PNG")
            qr_data_url = "data:image/png;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")
            self.qrReady.emit(qr_data_url)
            self.authStatus.emit("Отсканируй QR-код приложением Яндекса и подтверди вход.")
            deadline = time.monotonic() + 180
            x_token = None
            while time.monotonic() < deadline:
                await asyncio.sleep(2)
                async with session.post(
                    "https://passport.yandex.ru/pwl-yandex/api/passport/auth/magic/code/status",
                    json=auth_data, headers=headers,
                ) as response:
                    response.raise_for_status()
                    status = await response.json()
                if status.get("state") == "otp_auth_finished":
                    track_id = status.get("trackId") or status.get("track_id")
                    if not track_id:
                        raise RuntimeError("Яндекс не вернул идентификатор подтверждённой сессии")
                    async with session.post(
                        "https://passport.yandex.ru/pwl-yandex/api/passport/sessions/get_session",
                        data={"track_id": track_id}, headers=headers,
                    ) as response:
                        # Passport completes this step by setting session cookies.
                        # Its response body is not a stable JSON contract and may be empty.
                        response.raise_for_status()
                        await response.read()
                    cookies = "; ".join(
                        f"{cookie.key}={cookie.value}" for cookie in jar
                        if cookie.value and str(cookie["domain"]).lstrip(".").endswith("yandex.ru")
                    )
                    if not cookies:
                        raise RuntimeError("После подтверждения QR-кода не получены cookies сессии")
                    async with session.post(
                        "https://mobileproxy.passport.yandex.net/1/bundle/oauth/token_by_sessionid",
                        data={
                            "client_id": "c0ebe342af7d48fbbbfcf2d2eedb8f9e",
                            "client_secret": "ad0a908f0aa341a182a37ecd75bc319e",
                        },
                        headers={"Ya-Client-Host": "passport.yandex.ru", "Ya-Client-Cookie": cookies},
                    ) as response:
                        response.raise_for_status()
                        token_data = await response.json(content_type=None)
                    x_token = token_data.get("access_token") if isinstance(token_data, dict) else None
                    if not x_token:
                        detail = token_data.get("error_description") or token_data.get("error") if isinstance(token_data, dict) else ""
                        raise RuntimeError(f"OAuth-токен не получен: {detail or 'пустой ответ'}")
                    from alice_control.music_library import validate_x_token
                    await asyncio.to_thread(validate_x_token, str(x_token))
                    break
            if not x_token:
                raise TimeoutError("QR-код истёк")
            self._save_token(x_token)
            self.authDone.emit("Аккаунт Яндекса подключён. Токен проверен и сохранён в защищённом хранилище Windows.")
            self.authStatus.emit("Аккаунт Яндекса подключён.")

    @Slot(str, str)
    def loadArtistProfile(self, request_id: str, artist_id: str, artist_name: str):
        token = self.x_token
        if not token:
            self.artistProfileReady.emit(json.dumps({"requestId": request_id, "ok": False, "error": "Подключи аккаунт Яндекса."}, ensure_ascii=False))
            return
        threading.Thread(target=self._artist_profile_worker, args=(token, str(request_id or ""), str(artist_id or ""), str(artist_name or "")), daemon=True).start()

    def _artist_profile_worker(self, token: str, request_id: str, artist_id: str, artist_name: str):
        try:
            result = get_artist_profile(token, artist_id, artist_name)
            with self._lock:
                if token != self.x_token:
                    result = {"ok": False, "error": "Аккаунт Яндекса изменился. Повтори попытку."}
        except MusicAuthError:
            result = {"ok": False, "error": "Сессия Яндекса истекла. Подключи аккаунт заново."}
        except MusicLibraryError as error:
            result = {"ok": False, "error": str(error)}
        except Exception as error:
            logger.info("Artist profile lookup failed: %s", type(error).__name__)
            result = {"ok": False, "error": "Не удалось загрузить профиль исполнителя."}
        result["requestId"] = request_id
        self.artistProfileReady.emit(json.dumps(result, ensure_ascii=False))

    @Slot()
    @Slot(bool)
    def loadMusicLibrary(self, force_refresh=False):
        with self._lock:
            if self._library_busy:
                if force_refresh:
                    self._library_refresh_pending = True
                return
            token = self.x_token
            if not token:
                self.musicLibraryUpdated.emit(json.dumps({"ok": False, "error": "Подключи аккаунт Яндекса в настройках."}, ensure_ascii=False))
                return
            self._library_busy = True
        threading.Thread(target=self._music_library_worker, args=(token, bool(force_refresh)), daemon=True).start()

    def _music_library_worker(self, token: str, force_refresh=False):
        try:
            result = load_library(token, force_refresh=force_refresh)
            # A cached snapshot is displayed immediately, then refreshed in the background.
            if result.get("cached") and not force_refresh:
                with self._lock:
                    session_matches = token == self.x_token
                if not session_matches:
                    result = {"ok": False, "error": "Аккаунт изменился во время синхронизации. Обнови библиотеку."}
                else:
                    self.musicLibraryUpdated.emit(json.dumps(result, ensure_ascii=False))
                    try:
                        result = load_library(token, force_refresh=True)
                    except MusicAuthError:
                        result = {**result, "refreshError": "Сессия Яндекса истекла. Подключи аккаунт заново."}
                    except MusicLibraryError:
                        result = {**result, "refreshError": "Не удалось обновить библиотеку. Показаны сохранённые данные."}
                    except Exception:
                        result = {**result, "refreshError": "Не удалось обновить библиотеку. Показаны сохранённые данные."}
            # Never display a result from a session that was replaced while loading.
            with self._lock:
                if token != self.x_token:
                    result = {"ok": False, "error": "Аккаунт изменился во время синхронизации. Обнови библиотеку."}
        except MusicAuthError as error:
            logger.info("Яндекс отклонил сессию библиотеки: %s", type(error).__name__)
            result = {"ok": False, "error": "Сессия Яндекса истекла. Подключи аккаунт заново."}
        except MusicLibraryError as error:
            result = {"ok": False, "error": str(error)}
        except Exception as error:
            logger.info("Не удалось загрузить музыкальную библиотеку: %s", type(error).__name__)
            result = {"ok": False, "error": "Не удалось загрузить музыкальную библиотеку."}
        finally:
            with self._lock:
                self._library_busy = False
                refresh_pending = self._library_refresh_pending
                self._library_refresh_pending = False
        self.musicLibraryUpdated.emit(json.dumps(result, ensure_ascii=False))
        if refresh_pending:
            self.loadMusicLibrary(True)

    def _record_playing_state(self, device_key, device, state):
        """Record a track transition from the station state, independently of the UI."""
        if not isinstance(state, dict):
            return
        station = str(
            device.get("name") or device.get("model") or device.get("service_name")
            or "Яндекс Станция"
        )
        try:
            record = self.listening_history.record_station_state(device_key, station, state)
            if record is not None:
                self.historyUpdated.emit(json.dumps({
                    "ok": True, "items": self.listening_history.list()
                }, ensure_ascii=False))
                logger.info(
                    "HISTORY_RECORDED station=%s title=%r artist=%r",
                    station, record["title"], record["artist"],
                )
        except Exception:
            logger.exception("Не удалось сохранить историю воспроизведения для станции %s", device_key)

    @Slot(result=str)
    def getListeningHistory(self):
        return json.dumps({"ok": True, "items": self.listening_history.list()}, ensure_ascii=False)

    @Slot(result=str)
    def clearListeningHistory(self):
        try:
            self.listening_history.clear()
            self.historyUpdated.emit(json.dumps({"ok": True, "items": []}, ensure_ascii=False))
            return json.dumps({"ok": True}, ensure_ascii=False)
        except OSError:
            logger.exception("Не удалось очистить историю прослушиваний")
            return json.dumps({"ok": False, "error": "Не удалось очистить историю."}, ensure_ascii=False)

    @Slot(str, str, str, str, str, str)
    def loadLyrics(self, request_id, track_id, title, artist, album, duration):
        request_id = str(request_id or "")[:120]
        track_id = str(track_id or "").strip()
        title, artist, album = str(title or "").strip(), str(artist or "").strip(), str(album or "").strip()
        if not request_id:
            return
        if not title or not artist:
            self.lyricsResult.emit(json.dumps({"requestId": request_id, "ok": False, "error": "Не удалось определить песню."}, ensure_ascii=False))
            return
        with self._lock:
            token = self.x_token
        with self._lyrics_lock:
            if request_id in self._lyrics_busy:
                return
            self._lyrics_busy.add(request_id)
        threading.Thread(
            target=self._lyrics_worker,
            args=(request_id, token or "", track_id, title, artist, album, str(duration or "")),
            daemon=True,
        ).start()

    def _lyrics_worker(self, request_id, token, track_id, title, artist, album, duration):
        try:
            result = fetch_yandex_lyrics(token, track_id, title, artist, album, duration)
            if not result or not result.get("ok"):
                result = fetch_lyrics(title, artist, album, duration)
        except LyricsError as error:
            result = {"ok": False, "error": str(error)}
        except Exception as error:
            logger.info("Lyrics lookup failed: %s", type(error).__name__)
            result = {"ok": False, "error": "Не удалось загрузить текст песни."}
        finally:
            with self._lyrics_lock:
                self._lyrics_busy.discard(request_id)
        result["requestId"] = request_id
        result["title"] = title
        result["artist"] = artist
        self.lyricsResult.emit(json.dumps(result, ensure_ascii=False))

    @Slot(str, str, str, str, str)
    def playLibraryItem(self, device_key, kind, item_id, title, artist):
        if not self.x_token:
            self.libraryPlaybackFinished.emit(json.dumps({"ok": False, "error": "Подключи аккаунт Яндекса."}, ensure_ascii=False))
            return
        device = self._device(device_key)
        if not device or not device.get("online", True):
            self.libraryPlaybackFinished.emit(json.dumps({"ok": False, "error": "Выбранная станция недоступна."}, ensure_ascii=False))
            return
        with self._lock:
            command_lock = self._command_locks.setdefault(device_key, threading.Lock())
        if not command_lock.acquire(blocking=False):
            self.libraryPlaybackFinished.emit(json.dumps({"ok": False, "error": "Для этой станции уже выполняется команда."}, ensure_ascii=False))
            return
        threading.Thread(
            target=self._library_playback_worker,
            args=(device_key, device, str(kind), str(item_id), str(title), str(artist), command_lock),
            daemon=True,
        ).start()

    def _library_playback_worker(self, device_key, device, kind, item_id, title, artist, command_lock):
        try:
            target = prepare_library_playback(self.x_token, kind, item_id, title, artist)
            result = asyncio.run(self._send_and_verify_library_playback(device, target))
            result["device_key"] = device_key
        except MusicLibraryError as error:
            result = {"ok": False, "error": str(error), "device_key": device_key}
        except Exception as error:
            logger.info("Не удалось запустить элемент библиотеки: %s", type(error).__name__)
            result = {"ok": False, "error": "Не удалось запустить выбранный элемент. Проверь связь со станцией.", "device_key": device_key}
        finally:
            command_lock.release()
        self.libraryPlaybackFinished.emit(json.dumps(result, ensure_ascii=False))

    async def _send_and_verify_library_playback(self, device, target):
        before = await self.glagol.read_state(device)
        before_key = self._playback_identity(before)
        await self.glagol.send_text(device, target["command"], wait_for_response=False)
        last_state = None
        for _ in range(6):
            await asyncio.sleep(1.0)
            last_state = await self.glagol.read_state(device)
            if self._library_target_matches(target, last_state):
                self.stateUpdated.emit(json.dumps(last_state, ensure_ascii=False))
                return {"ok": True, "title": target["title"], "kind": target["kind"]}
        after_key = self._playback_identity(last_state)
        if last_state and last_state.get("playing") is True and after_key and after_key != before_key:
            try:
                await self.glagol.send_text(device, "Поставь музыку на паузу", wait_for_response=False)
            except Exception:
                logger.info("Could not pause unexpected library selection")
        return {"ok": False, "error": "Станция не подтвердила запуск именно выбранного трека или альбома. Ничего случайного не считаем успешным запуском."}

    @staticmethod
    def _playback_identity(state):
        if not state:
            return ""
        metadata = [str(state.get(key) or "").strip().casefold() for key in ("title", "artist", "album")]
        return "|".join(metadata) if any(metadata) else str(state.get("track_id") or "").strip()

    @staticmethod
    def _library_target_matches(target, state):
        if not state:
            return False
        norm = lambda value: " ".join(str(value or "").strip().casefold().split())
        if target["kind"] == "track":
            station_track_id = str(state.get("track_id") or "").split(":", 1)[0].strip()
            if station_track_id and station_track_id == str(target.get("trackId") or "").strip():
                return True
            return norm(state.get("title")) == norm(target.get("title")) and (
                not target.get("artist") or norm(state.get("artist")) == norm(target.get("artist"))
            )
        album_name = norm(target.get("title"))
        current_album = norm(state.get("album"))
        if current_album and current_album == album_name and (not target.get("artist") or norm(state.get("artist")) == norm(target.get("artist"))):
            return True
        return norm(state.get("title")) in {norm(value) for value in target.get("trackTitles", []) if value} and (not target.get("artist") or norm(state.get("artist")) == norm(target.get("artist")))


    @Slot(str)
    def loadAlbumTracks(self, album_id):
        with self._lock:
            token = self.x_token
        if not token:
            self.albumTracksReady.emit(json.dumps({"ok": False, "error": "Подключи аккаунт Яндекса."}, ensure_ascii=False))
            return
        threading.Thread(target=self._load_album_tracks_worker, args=(token, str(album_id)), daemon=True).start()

    def _load_album_tracks_worker(self, token, album_id):
        try:
            result = load_album_tracks(token, album_id)
            with self._lock:
                if token != self.x_token:
                    raise MusicLibraryError("Аккаунт Яндекса изменился. Обнови библиотеку.")
        except MusicLibraryError as error:
            result = {"ok": False, "error": str(error)}
        except Exception as error:
            logger.info("Не удалось загрузить содержимое альбома: %s", type(error).__name__)
            result = {"ok": False, "error": "Не удалось загрузить треки альбома."}
        self.albumTracksReady.emit(json.dumps(result, ensure_ascii=False))

    @Slot(str, str)
    def loadPlaylistTracks(self, playlist_id, owner_id):
        with self._lock:
            token = self.x_token
        if not token:
            self.playlistTracksReady.emit(json.dumps({"ok": False, "error": "Подключи аккаунт Яндекса."}, ensure_ascii=False))
            return
        threading.Thread(target=self._load_playlist_tracks_worker,
                         args=(token, str(playlist_id), str(owner_id)), daemon=True).start()

    def _load_playlist_tracks_worker(self, token, playlist_id, owner_id):
        try:
            result = load_playlist_tracks(token, playlist_id, owner_id)
            with self._lock:
                if token != self.x_token:
                    raise MusicLibraryError("Аккаунт Яндекса изменился. Обнови библиотеку.")
        except MusicLibraryError as error:
            result = {"ok": False, "error": str(error)}
        except Exception as error:
            logger.info("Не удалось загрузить содержимое плейлиста: %s", type(error).__name__)
            result = {"ok": False, "error": "Не удалось загрузить содержимое плейлиста."}
        self.playlistTracksReady.emit(json.dumps(result, ensure_ascii=False))

    @Slot(str, str, str, str)
    def addTrackToPlaylist(self, playlist_id, owner_id, track_id, album_id):
        with self._lock:
            token = self.x_token
        if not token:
            self.playlistActionFinished.emit(json.dumps({"ok": False, "error": "Подключи аккаунт Яндекса."}, ensure_ascii=False))
            return
        threading.Thread(
            target=self._add_track_to_playlist_worker,
            args=(token, str(playlist_id), str(owner_id), str(track_id), str(album_id)),
            daemon=True,
        ).start()

    @Slot(str, str, str, str, str, str)
    def addCurrentTrackToPlaylist(self, playlist_id, owner_id, track_id, title, artist, album):
        with self._lock:
            token = self.x_token
        if not token:
            self.playlistActionFinished.emit(json.dumps({"ok": False, "error": "Подключи аккаунт Яндекса."}, ensure_ascii=False))
            return
        threading.Thread(target=self._add_current_track_to_playlist_worker,
            args=(token, str(playlist_id), str(owner_id), str(track_id or ""), str(title or ""), str(artist or ""), str(album or "")),
            daemon=True).start()

    def _add_current_track_to_playlist_worker(self, token, playlist_id, owner_id, track_id, title, artist, album):
        try:
            with self._feedback_lock:
                with self._lock:
                    if token != self.x_token:
                        raise MusicLibraryError("Аккаунт Яндекса изменился. Повтори действие.")
                result = add_current_track_to_playlist(token, playlist_id, owner_id, track_id, title, artist, album)
                with self._lock:
                    if token != self.x_token:
                        raise MusicLibraryError("Аккаунт Яндекса изменился во время запроса. Повтори действие.")
        except MusicLibraryError as error:
            result = {"ok": False, "error": str(error)}
        except Exception as error:
            logger.info("Не удалось сопоставить текущий трек с каталогом: %s", type(error).__name__)
            result = {"ok": False, "error": "Не удалось добавить текущий трек в плейлист Яндекс Музыки."}
        self.playlistActionFinished.emit(json.dumps(result, ensure_ascii=False))

    def _add_track_to_playlist_worker(self, token, playlist_id, owner_id, track_id, album_id):
        try:
            with self._feedback_lock:
                with self._lock:
                    if token != self.x_token:
                        raise MusicLibraryError("Аккаунт Яндекса изменился. Повтори действие.")
                result = add_track_to_playlist(token, playlist_id, owner_id, track_id, album_id)
                with self._lock:
                    if token != self.x_token:
                        raise MusicLibraryError("Аккаунт Яндекса изменился во время запроса. Повтори действие.")
        except MusicLibraryError as error:
            result = {"ok": False, "error": str(error)}
        except Exception as error:
            logger.info("Не удалось добавить трек в плейлист: %s", type(error).__name__)
            result = {"ok": False, "error": "Не удалось добавить трек в плейлист Яндекс Музыки."}
        self.playlistActionFinished.emit(json.dumps(result, ensure_ascii=False))

    @Slot(str, str, str, str, str, bool)
    def setTrackFeedback(self, track_id, title, artist, album, feedback, enabled):
        with self._lock:
            token = self.x_token
        if not token:
            self.musicActionFinished.emit(json.dumps({"ok": False, "error": "Подключи аккаунт Яндекса."}, ensure_ascii=False))
            return
        threading.Thread(
            target=self._track_feedback_worker,
            args=(token, str(track_id or ""), str(title or ""), str(artist or ""), str(album or ""), str(feedback or ""), bool(enabled)),
            daemon=True,
        ).start()

    def _track_feedback_worker(self, token, track_id, title, artist, album, feedback, enabled):
        try:
            # Serialize all mutations and verify each one against the same Yandex account.
            with self._feedback_lock:
                with self._lock:
                    session_matches = token == self.x_token
                if not session_matches:
                    raise MusicLibraryError("Аккаунт Яндекса изменился. Повтори действие.")
                result = set_track_feedback(token, track_id, title, artist, album, feedback, enabled)
                with self._lock:
                    if token != self.x_token:
                        raise MusicLibraryError("Аккаунт Яндекса изменился во время запроса. Обнови библиотеку.")
            result["title"] = title
            result["artist"] = artist
        except MusicLibraryError as error:
            result = {"ok": False, "error": str(error)}
        except Exception as error:
            logger.info("Не удалось изменить отметку трека: %s", type(error).__name__)
            result = {"ok": False, "error": "Не удалось изменить отметку в Яндекс Музыке."}
        self.musicActionFinished.emit(json.dumps(result, ensure_ascii=False))

    @Slot()
    def authState(self):
        with self._lock:
            token = self.x_token
            self._auth_validation_generation += 1
            generation = self._auth_validation_generation
        if not token:
            self.authStatus.emit("Аккаунт Яндекса не подключён.")
            return
        self.authStatus.emit("Проверяем сессию Яндекс ID…")
        threading.Thread(target=self._validate_saved_token_worker, args=(token, generation), daemon=True).start()

    def _validate_saved_token_worker(self, token: str, generation: int):
        try:
            from alice_control.music_library import validate_x_token
            validate_x_token(token)
            message = "Аккаунт Яндекса подключён."
        except MusicAuthError as error:
            logger.info("Сохранённая сессия Яндекс ID отклонена сервером: %s", type(error).__name__)
            message = "Сессия Яндекса истекла или недействительна. Подключи аккаунт заново."
        except Exception as error:
            logger.info("Не удалось проверить сохранённую сессию Яндекс ID: %s", type(error).__name__)
            # A network outage must not be presented as a logged-out account.
            message = "Аккаунт Яндекса подключён. Не удалось проверить сессию, проверь интернет."
        with self._lock:
            if generation != self._auth_validation_generation or token != self.x_token:
                return
        self.authStatus.emit(message)

    @Slot()
    def logout(self):
        try:
            keyring.delete_password(KEYRING_SERVICE, KEYRING_USER)
        except PasswordDeleteError:
            pass
        except Exception as error:
            logger.warning("Не удалось удалить токен из хранилища Windows: %s", type(error).__name__)
            self.authStatus.emit("Не удалось отключить аккаунт. Токен остался в защищённом хранилище Windows.")
            return
        with self._lock:
            self._auth_validation_generation += 1
            self.x_token = None
        with self.glagol._cache_lock:
            self.glagol._token_cache.clear()
        self.authStatus.emit("Аккаунт отключён.")
        self.authDone.emit("")

    def _device(self, device_key: str):
        with self._lock:
            return self.devices.get(device_key)

    @Slot(str, str)
    def sendText(self, device_key, text):
        text = text.strip()
        if not text:
            self.controlError.emit("Напиши команду для Алисы.")
            return
        if len(text) > 500:
            self.controlError.emit("Команда слишком длинная. Максимум — 500 символов.")
            return
        device = self._device(device_key)
        if not device:
            self.controlError.emit("Станция не найдена. Нажми «Найти станции».")
            return
        if not self.x_token:
            self.deviceError.emit(device_key, "Подключи аккаунт Яндекса в настройках.")
            return
        with self._lock:
            command_lock = self._command_locks.setdefault(device_key, threading.Lock())
        if not command_lock.acquire(blocking=False):
            self.deviceError.emit(device_key, "Для этой станции уже выполняется команда.")
            return
        threading.Thread(target=self._send_worker, args=(device_key, device, text, command_lock), daemon=True).start()

    def _send_worker(self, device_key, device, text, command_lock):
        try:
            result = asyncio.run(self.glagol.send_text(device, text))
            self.commandResult.emit(json.dumps({
                "device_key": device_key, "device": device.get("model", device["ip"]),
                "text": text, "result": result,
            }, ensure_ascii=False))
        except Exception as error:
            logger.info("Не удалось отправить команду на %s: %s", device.get("ip"), type(error).__name__)
            self.deviceError.emit(device_key, "Не удалось отправить команду. Проверь сеть и авторизацию.")
        finally:
            command_lock.release()

    @Slot(str)
    def refreshState(self, device_key):
        device = self._device(device_key)
        if not device:
            self.controlError.emit("Станция не найдена.")
            return
        if not self.x_token:
            self.deviceError.emit(device_key, "Подключи аккаунт Яндекса в настройках.")
            return
        with self._lock:
            if device_key in self._state_busy:
                return
            self._state_busy.add(device_key)
        threading.Thread(target=self._state_worker, args=(device_key, device), daemon=True).start()

    def _state_worker(self, key, device):
        try:
            # Artwork lookup is owned by the UI fallback pipeline. Keeping it out of
            # state polling prevents two catalog searches racing for the same track.
            state = asyncio.run(self.glagol.read_state(device))
            if state is None:
                raise RuntimeError("Нет состояния")
            self._record_playing_state(key, device, state)
            self.stateUpdated.emit(json.dumps(state, ensure_ascii=False))
        except Exception as error:
            logger.info("Не удалось прочитать состояние станции %s: %s", device.get("ip"), type(error).__name__)
            self.deviceError.emit(key, "Состояние станции пока не получено. Проверь сеть и авторизацию.")
        finally:
            with self._lock:
                self._state_busy.discard(key)

    @Slot(str, int)
    def setVolume(self, device_key, volume):
        requested = max(0, min(100, int(volume)))
        device = self._device(device_key)
        if not device:
            self.controlError.emit("Станция не найдена.")
            return
        if not self.x_token:
            self.deviceError.emit(device_key, "Подключи аккаунт Яндекса в настройках.")
            return
        with self._lock:
            lock = self._volume_locks.setdefault(device_key, threading.Lock())
            if not lock.acquire(blocking=False):
                # Coalesce rapid slider changes: the worker finishes the current
                # request, then applies only the latest requested value.
                self._volume_pending[device_key] = requested
                return
        threading.Thread(target=self._volume_worker, args=(device_key, device, requested, lock), daemon=True).start()

    def _volume_worker(self, key, device, requested, lock):
        final_state = None
        final_actual = None
        final_confirmed = False
        final_requested = requested
        failed = False
        try:
            while True:
                final_requested = requested
                final_state = asyncio.run(self.glagol.set_volume(device, requested))
                final_actual = final_state.get("volume") if final_state else None
                final_confirmed = final_actual is not None and abs(final_actual - requested) <= 1
                with self._lock:
                    next_requested = self._volume_pending.pop(key, None)
                    if next_requested is None:
                        break
                requested = next_requested
        except Exception as error:
            failed = True
            logger.info("Не удалось изменить громкость станции %s: %s", device.get("ip"), type(error).__name__)
            with self._lock:
                self._volume_pending.pop(key, None)
        finally:
            if lock.locked():
                lock.release()
        # Publish only the final coalesced value. The UI can keep the fader
        # responsive while dragging without snapping back to an older request.
        if final_state:
            self.stateUpdated.emit(json.dumps(final_state, ensure_ascii=False))
        self.volumeResult.emit(json.dumps({
            "device_key": key, "requested": final_requested,
            "actual": None if failed else final_actual,
            "confirmed": False if failed else final_confirmed,
        }, ensure_ascii=False))
        if failed:
            self.deviceError.emit(key, "Не удалось изменить громкость. Проверь сеть и повтори попытку.")

    @Slot(result=str)
    def getPrimaryStation(self):
        return str(self.preferences.get("primary_station_key") or "")

    @Slot(str, result=str)
    def setPrimaryStation(self, device_key):
        key = str(device_key or "").strip()
        if key and key not in self.devices:
            return json.dumps({"ok": False, "error": "Станция не найдена."}, ensure_ascii=False)
        self.preferences = {**self.preferences, "primary_station_key": key}
        try:
            self.preferences = save_preferences(self.preferences)
            return json.dumps({"ok": True, "device_key": key}, ensure_ascii=False)
        except Exception as error:
            logger.info("Не удалось сохранить основную станцию: %s", type(error).__name__)
            return json.dumps({"ok": False, "error": "Не удалось сохранить основную станцию."}, ensure_ascii=False)

    @Slot(result=str)
    def getAudioOutputs(self):
        devices = []
        for device in QMediaDevices.audioOutputs():
            devices.append({
                "id": base64.b64encode(bytes(device.id())).decode("ascii"),
                "name": device.description(),
                "default": device == QMediaDevices.defaultAudioOutput(),
            })
        return json.dumps(devices, ensure_ascii=False)

    @Slot(str, result=str)
    def setAudioOutput(self, device_id):
        try:
            wanted = base64.b64decode(str(device_id), validate=True) if device_id else b""
            devices = QMediaDevices.audioOutputs()
            selected_device = next((device for device in devices if bytes(device.id()) == wanted), None) if wanted else QMediaDevices.defaultAudioOutput()
            if selected_device is None:
                return json.dumps({"ok": False, "error": "Выбранное устройство вывода больше недоступно."}, ensure_ascii=False)
            self._pc_audio.setDevice(selected_device)
            return json.dumps({"ok": True, "name": selected_device.description()}, ensure_ascii=False)
        except Exception:
            return json.dumps({"ok": False, "error": "Не удалось переключить аудиоустройство."}, ensure_ascii=False)

    @Slot(str, str, str, str, int)
    def switchToHeadphones(self, device_key, track_id, title, artist, position):
        device = self._device(device_key)
        if not device or not device.get("online"):
            self.pcPlaybackChanged.emit(json.dumps({"error": "Станция недоступна."}, ensure_ascii=False))
            return
        if not self.x_token:
            self.pcPlaybackChanged.emit(json.dumps({"error": "Подключи аккаунт Яндекса в настройках."}, ensure_ascii=False))
            return
        if self._pc_mode or self._pc_transport_busy or self._pc_return_busy:
            self.pcPlaybackChanged.emit(json.dumps({"error": "Подожди завершения текущего переключения."}, ensure_ascii=False))
            return
        threading.Thread(target=self._pc_stream_worker, args=(device_key, str(track_id or ""), str(title or ""), str(artist or ""), max(0, int(position))), daemon=True).start()

    def _pc_stream_worker(self, device_key, track_id, title, artist, requested_position=0):
        device = self._device(device_key)
        was_playing, paused_for_transfer = True, False
        position = max(0, int(requested_position))
        position_captured_at = time.monotonic()
        station_volume = None
        try:
            if not device:
                raise MusicLibraryError("Станция, с которой началось воспроизведение, не найдена.")
            state = asyncio.run(self.glagol.read_state(device, timeout_seconds=1.0))
            if state:
                position_captured_at = time.monotonic()
                was_playing = state.get("playing") is True
                track_id = str(state.get("track_id") or state.get("trackId") or track_id)
                title = str(state.get("title") or title or "")
                artist = str(state.get("artist") or artist or "")
                position = max(0, int(float(state.get("position") or position)))
                try:
                    raw_volume = state.get("volume")
                    station_volume = max(0, min(100, int(round(float(raw_volume))))) if raw_volume is not None else None
                except (TypeError, ValueError, OverflowError):
                    station_volume = None
                if was_playing:
                    asyncio.run(self.glagol.control(device, "pause"))
                    paused_for_transfer = True
            else:
                asyncio.run(self.glagol.control(device, "pause"))
                paused_for_transfer = True
            result = resolve_track_stream(self.x_token, track_id, title, artist)
            position = advance_playback_position(position, position_captured_at, was_playing)
            try:
                headphone_volume = max(0, min(100, int(self.preferences["headphone_volume"])))
            except (KeyError, TypeError, ValueError):
                headphone_volume = station_volume if station_volume is not None else 50
            result.update({"device_key": device_key, "ok": True, "start_position": position,
                           "resume_playing": was_playing, "headphone_volume": headphone_volume})
        except Exception as error:
            logger.info("Desktop stream handoff failed (%s): %s", type(error).__name__, str(error)[:200])
            if paused_for_transfer and was_playing and device:
                try: asyncio.run(self.glagol.control(device, "play"))
                except Exception: logger.warning("Не удалось восстановить станцию после ошибки передачи звука.")
            message = str(error) if isinstance(error, MusicLibraryError) else "Не удалось запустить музыку на компьютере."
            result = {"ok": False, "error": message}
        self.pcStreamReady.emit(json.dumps(result, ensure_ascii=False))

    @Slot(str)
    def _apply_pc_stream(self, raw):
        try: result = json.loads(raw)
        except Exception: return
        if not result.get("ok"):
            self.pcPlaybackChanged.emit(json.dumps({"error": result.get("error", "Не удалось запустить воспроизведение.")}, ensure_ascii=False))
            return
        self._pc_start_generation += 1
        self._pc_replacing_stream = bool(result.get("preserve_mode") or self._pc_mode)
        next_track_id = str(result.get("trackId") or "")
        if next_track_id != self._pc_retry_track_id:
            self._pc_retry_track_id = next_track_id
            self._pc_retry_attempts = 0
        self._pc_error_recovery_busy = False
        self._pc_station_key = str(result.get("device_key") or self._pc_station_key or "")
        self._pc_track = {key: result.get(key, "") for key in ("title", "artist", "album", "trackId")}
        self._pc_duration_ms = 0
        self._pc_pending_position_ms = max(0, int(float(result.get("start_position") or 0) * 1000))
        self._pc_pending_playing = bool(result.get("resume_playing", True))
        self._pc_mode = True
        try:
            headphone_volume = max(0, min(100, int(result.get("headphone_volume", self.preferences.get("headphone_volume", 50)))))
        except (TypeError, ValueError):
            headphone_volume = 50
        self._pc_audio.setVolume(headphone_volume / 100.0)
        # Local headphone playback is still a listening event. The Station is
        # paused during handoff, so relying only on Station polling loses tracks.
        station_device = self._device(self._pc_station_key)
        if station_device and self._pc_pending_playing:
            self._record_playing_state(self._pc_station_key, station_device, {
                **self._pc_track, "playing": True, "duration": result.get("duration") or 0,
            })
        self._pc_player.setSource(QUrl(result["url"]))
        self.pcPlaybackChanged.emit(json.dumps({"mode": "starting", **self._pc_track}, ensure_ascii=False))
        self._try_start_pc_stream()

    def _on_pc_error(self, error, error_string):
        logger.info("Desktop audio playback error (%s): %s", error, str(error_string)[:240])
        if self._pc_mode and not self._pc_error_recovery_busy:
            track_id = str(getattr(self, "_pc_track", {}).get("trackId") or "")
            position = max(0, self._pc_player.position()) // 1000
            playing = bool(self._pc_pending_playing)
            self._pc_error_recovery_busy = True
            if track_id and self._pc_retry_attempts < 1:
                self._pc_retry_attempts += 1
                track = dict(getattr(self, "_pc_track", {}))
                threading.Thread(
                    target=self._pc_retry_stream_worker,
                    args=(self._pc_station_key, track, position, playing),
                    daemon=True,
                ).start()
                return
            self._pc_return_busy = True
            threading.Thread(
                target=self._pc_return_worker,
                args=(self._pc_station_key, position, playing),
                daemon=True,
            ).start()
            return
        self.pcPlaybackChanged.emit(json.dumps({"error": "Не удалось восстановить аудиопоток. Возвращаем воспроизведение на станцию."}, ensure_ascii=False))

    def _pc_retry_stream_worker(self, device_key, track, position, playing):
        try:
            result = resolve_track_stream(
                self.x_token,
                str(track.get("trackId") or ""),
                str(track.get("title") or ""),
                str(track.get("artist") or ""),
            )
            result.update({
                "ok": True,
                "device_key": device_key,
                "preserve_mode": True,
                "start_position": position,
                "resume_playing": bool(playing),
            })
            self.pcStreamReady.emit(json.dumps(result, ensure_ascii=False))
        except Exception as error:
            logger.warning("Desktop audio retry failed (%s): %s", type(error).__name__, str(error)[:200])
            self._pc_error_recovery_busy = False
            self._pc_return_busy = True
            self._pc_return_worker(device_key, position, playing)

    def _on_pc_position(self, position):
        if self._pc_mode: self._emit_pc_state()

    def _on_pc_duration(self, duration):
        self._pc_duration_ms = max(0, int(duration))
        self._try_start_pc_stream()
        if self._pc_mode and self._pc_pending_position_ms is None:
            self._emit_pc_state()

    @Slot(QMediaPlayer.MediaStatus)
    def _on_pc_media_status(self, status):
        if status in {QMediaPlayer.MediaStatus.LoadedMedia, QMediaPlayer.MediaStatus.BufferedMedia}:
            self._try_start_pc_stream()

    @Slot(bool)
    def _on_pc_seekable_changed(self, seekable):
        if seekable:
            self._try_start_pc_stream()

    def _try_start_pc_stream(self):
        if not self._pc_mode or self._pc_pending_position_ms is None:
            return
        if self._pc_player.mediaStatus() not in {
            QMediaPlayer.MediaStatus.LoadedMedia,
            QMediaPlayer.MediaStatus.BufferedMedia,
        }:
            return
        if not self._pc_player.isSeekable() or self._pc_duration_ms <= 0:
            return
        generation = self._pc_start_generation
        target = clamp_seek_position(self._pc_pending_position_ms, self._pc_duration_ms)
        self._pc_pending_position_ms = None
        self._pc_player.setPosition(target)
        # Let the backend apply the seek before playback begins. The generation
        # guard prevents an old timer from starting a stream replaced meanwhile.
        QTimer.singleShot(120, lambda: self._complete_pc_stream_start(generation))

    def _complete_pc_stream_start(self, generation):
        if generation != self._pc_start_generation or not self._pc_mode:
            return
        if self._pc_pending_playing:
            self._pc_player.play()
        else:
            self._emit_pc_state()

    def _emit_pc_state(self):
        track = getattr(self, "_pc_track", {})
        self.pcPlaybackChanged.emit(json.dumps({
            "mode": "pc", "playing": self._pc_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState,
            "position": max(0, self._pc_player.position()) // 1000, "duration": self._pc_duration_ms // 1000, **track,
        }, ensure_ascii=False))

    def _pc_skip_worker(self, action):
        device = self._device(self._pc_station_key)
        was_playing = self._pc_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        old_id = str(getattr(self, "_pc_track", {}).get("trackId") or "").split(":", 1)[0]
        try:
            if not device: raise MusicLibraryError("Станция, с которой началось воспроизведение, не найдена.")
            state = asyncio.run(self.glagol.control(device, action))
            if not state:
                state = asyncio.run(self.glagol.read_state(device, timeout_seconds=0.8))
            state_received_at = time.monotonic()
            for _ in range(4):
                new_id = str((state or {}).get("track_id") or (state or {}).get("trackId") or "").split(":", 1)[0]
                if state and new_id and new_id != old_id: break
                time.sleep(.18)
                state = asyncio.run(self.glagol.read_state(device, timeout_seconds=0.65))
                state_received_at = time.monotonic()
            if not state: raise MusicLibraryError("Не удалось получить новый трек от станции.")
            track_id = str(state.get("track_id") or state.get("trackId") or "")
            title, artist = str(state.get("title") or ""), str(state.get("artist") or "")
            if not track_id or not title: raise MusicLibraryError("Станция не передала данные нового трека.")
            position = max(0, int(float(state.get("position") or 0)))
            position_captured_at = state_received_at
            asyncio.run(self.glagol.control(device, "pause"))
            result = resolve_track_stream(self.x_token, track_id, title, artist)
            position = advance_playback_position(position, position_captured_at, state.get("playing") is True)
            result.update({"ok": True, "device_key": self._pc_station_key, "preserve_mode": True, "start_position": position, "resume_playing": was_playing})
            self.pcStreamReady.emit(json.dumps(result, ensure_ascii=False))
        except Exception as error:
            logger.info("PC track skip failed (%s): %s", type(error).__name__, str(error)[:200])
            self.pcPlaybackChanged.emit(json.dumps({"error": "Не удалось переключить трек. Проверь очередь на станции и попробуй ещё раз."}, ensure_ascii=False))
        finally: self._pc_transport_busy = False

    def _on_pc_playback_state(self, state):
        if state == QMediaPlayer.PlaybackState.PlayingState:
            self._pc_pending_playing = True
            self._pc_replacing_stream = False
            self._pc_mode = True
            self._emit_pc_state()
        elif state == QMediaPlayer.PlaybackState.PausedState and self._pc_mode:
            self._pc_pending_playing = False
            self._pc_replacing_stream = False
            self._emit_pc_state()
        elif state == QMediaPlayer.PlaybackState.StoppedState and self._pc_mode and not self._pc_replacing_stream:
            self._pc_mode = False
            self.pcPlaybackChanged.emit(json.dumps({"mode": "station"}, ensure_ascii=False))

    @Slot(str)
    def pcPlayback(self, action):
        if action == "toggle":
            action = "pause" if self._pc_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState else "play"
        if action in {"next", "previous"}:
            if self._pc_transport_busy or self._pc_return_busy: return
            self._pc_transport_busy = True
            threading.Thread(target=self._pc_skip_worker, args=(action,), daemon=True).start()
        elif action == "pause": self._pc_player.pause()
        elif action == "play": self._pc_player.play()
        else: self.pcPlaybackChanged.emit(json.dumps({"error": "Неизвестная команда локального плеера."}, ensure_ascii=False))

    @Slot(int)
    def setPcVolume(self, value):
        requested = max(0, min(100, int(value)))
        self._pc_audio.setVolume(requested / 100.0)
        self.preferences = {**self.preferences, "headphone_volume": requested}
        try:
            save_preferences(self.preferences)
        except Exception as error:
            logger.info("Не удалось сохранить громкость наушников: %s", type(error).__name__)

    @Slot(result=int)
    def pcVolume(self):
        return max(0, min(100, int(round(self._pc_audio.volume() * 100))))

    @Slot()
    def switchToStation(self):
        if not self._pc_mode or self._pc_return_busy: return
        self._pc_return_busy = True
        position = max(0, self._pc_player.position()) // 1000
        playing = self._pc_player.playbackState() == QMediaPlayer.PlaybackState.PlayingState
        threading.Thread(target=self._pc_return_worker, args=(self._pc_station_key, position, playing), daemon=True).start()

    def _pc_return_worker(self, device_key, position, playing):
        """Resume the already-paused Station track at the live local-player position.

        Do not issue a catalogue play command here: that makes Alice announce the
        track and starts it from zero. The Station has deliberately been paused,
        not stopped, when audio was handed to the PC, so seek + play is the
        seamless handoff path.
        """
        try:
            device = self._device(device_key)
            if not device:
                raise MusicLibraryError("Станция, на которую нужно вернуть звук, не найдена.")

            target_position = max(0, int(position))
            # The Station still owns the original playback session. Seek it in
            # place, then resume only if the local player was actually playing.
            asyncio.run(asyncio.wait_for(
                self.glagol.control(device, "seek", target_position), timeout=5.0
            ))
            if playing:
                asyncio.run(asyncio.wait_for(self.glagol.control(device, "play"), timeout=5.0))
            else:
                asyncio.run(asyncio.wait_for(self.glagol.control(device, "pause"), timeout=4.0))

            state = asyncio.run(self.glagol.read_state(device, timeout_seconds=1.0))
            if state:
                self._record_playing_state(device_key, device, state)
                self.stateUpdated.emit(json.dumps(state, ensure_ascii=False))
            self.pcReturnReady.emit(json.dumps({
                "ok": True, "device_key": device_key, "playing": bool(playing),
                "position": target_position,
            }, ensure_ascii=False))
        except Exception as error:
            logger.info("Station return failed (%s): %s", type(error).__name__, str(error)[:180])
            self.pcReturnReady.emit(json.dumps({
                "ok": False,
                "error": "Не удалось вернуть звук на станцию. Воспроизведение в наушниках продолжено.",
            }, ensure_ascii=False))

    @Slot(str)
    def _apply_pc_return(self, raw):
        try: result = json.loads(raw)
        except Exception:
            self._pc_return_busy = False
            return
        self._pc_return_busy = False
        if not result.get("ok"):
            self._pc_error_recovery_busy = False
            self.pcPlaybackChanged.emit(json.dumps({"error": result.get("error", "Не удалось вернуть звук на станцию.")}, ensure_ascii=False))
            return
        self._pc_mode = False
        self._pc_replacing_stream = False
        self._pc_pending_position_ms = None
        self._pc_start_generation += 1
        self._pc_player.stop()
        self.pcPlaybackChanged.emit(json.dumps({"mode": "station"}, ensure_ascii=False))

    @Slot(str, str)
    def playback(self, device_key, action):
        if action not in {"play", "pause", "next", "previous"}:
            self.controlError.emit("Неизвестная команда плеера.")
            return
        self._start_transport(device_key, action)

    @Slot(str, int)
    def seek(self, device_key, position):
        if position < 0 or position > 86400:
            self.controlError.emit("Позиция трека вне допустимого диапазона.")
            return
        if self._pc_mode:
            self._pc_player.setPosition(int(position) * 1000)
            self.transportFinished.emit(json.dumps({
                "device_key": self._pc_station_key or device_key, "action": "seek"
            }, ensure_ascii=False))
            return
        self._start_transport(device_key, "seek", position)

    def _start_transport(self, device_key, action, position=None):
        device = self._device(device_key)
        if not device:
            self.controlError.emit("Станция не найдена. Нажми «Найти станции».")
            return
        if not self.x_token:
            self.deviceError.emit(device_key, "Подключи аккаунт Яндекса в настройках.")
            return
        with self._lock:
            command_lock = self._command_locks.setdefault(device_key, threading.Lock())
        if not command_lock.acquire(blocking=False):
            self.deviceError.emit(device_key, "Для этой станции уже выполняется команда.")
            return
        threading.Thread(target=self._transport_worker, args=(device_key, device, action, position, command_lock), daemon=True).start()

    def _transport_worker(self, device_key, device, action, position, command_lock):
        try:
            state = asyncio.run(self.glagol.control(device, action, position))
            if state:
                self._record_playing_state(device_key, device, state)
                self.stateUpdated.emit(json.dumps(state, ensure_ascii=False))
            self.transportFinished.emit(json.dumps({
                "device_key": device_key, "action": action, "position": position,
                "state_received": state is not None,
            }, ensure_ascii=False))
        except Exception as error:
            logger.info("Не удалось выполнить команду плеера для %s: %s", device.get("ip"), type(error).__name__)
            self.transportFinished.emit(json.dumps({"device_key": device_key, "action": action, "error": True}, ensure_ascii=False))
            self.deviceError.emit(device_key, "Команда не подтверждена станцией. Проверь сеть и повтори попытку.")
        finally:
            command_lock.release()

    @Slot(str, str)
    def saveProfile(self, device_key, model_color):
        try:
            model, color = model_color.split("|", 1)
            device = self._device(device_key)
            if not device:
                return
            key = device.get("device_id") or device["ip"]
            self.profiles[key] = {"model": model, "color": color}
            save_profiles(self.profiles)
            with self._lock:
                device["model"], device["color"] = model, color
            self.profileSaved.emit(json.dumps({"device_key": device_key, "model": model, "color": color}, ensure_ascii=False))
        except Exception as error:
            logger.warning("Не удалось сохранить профиль: %s", type(error).__name__)
            self.controlError.emit("Не удалось сохранить оформление станции.")

    @Slot(result=str)
    def getCatalog(self):
        try:
            return CATALOG_FILE.read_text(encoding="utf-8")
        except OSError:
            return "[]"

    @Slot(str)
    def requestModel(self, slug):
        if not re.fullmatch(r"[a-z0-9-]+", slug):
            self.modelReady.emit(json.dumps({"slug": "", "data": ""}))
            return
        threading.Thread(target=self._model_worker, args=(slug,), daemon=True).start()

    def _model_worker(self, slug: str):
        try:
            path = GLB_DIR / (slug + ".glb")
            data = base64.b64encode(path.read_bytes()).decode("ascii")
        except OSError:
            logger.warning("Не удалось прочитать 3D-модель %s", slug)
            data = ""
        self.modelReady.emit(json.dumps({"slug": slug, "data": data}, ensure_ascii=False))

    @Slot(str)
    def cancelCover(self, request_id: str):
        if not request_id:
            return
        with self._lock:
            self._cover_cancelled.add(request_id)

    @Slot(str, str, str, str, str, str, str)
    def resolveCover(
        self, request_id: str, title: str, artist: str, album: str,
        duration: str = "", version: str = "", preferred_url: str = "",
    ):
        """Resolve a track through the unified artwork engine."""
        with self._lock:
            if request_id in self._cover_inflight:
                return
            self._cover_cancelled.discard(request_id)
            self._cover_inflight.add(request_id)
        threading.Thread(
            target=self._resolve_cover_worker,
            args=(request_id, str(title or ""), str(artist or ""), str(album or ""),
                  str(duration or ""), str(version or ""), str(preferred_url or "")),
            daemon=True,
        ).start()

    def _resolve_cover_worker(
        self, request_id: str, title: str, artist: str, album: str,
        duration: str, version: str, preferred_url: str,
    ):
        try:
            self.coverDiagnostic.emit(json.dumps({
                "id": request_id, "stage": "searching",
                "message": "Подбираем и проверяем обложку…",
            }, ensure_ascii=False))
            result = asyncio.run(self.artwork.resolve_track(
                title, artist, album, duration, version, preferred_url
            ))
            with self._lock:
                cancelled = request_id in self._cover_cancelled
            if cancelled:
                return
            if result.get("ok"):
                self.coverDiagnostic.emit(json.dumps({
                    "id": request_id, "stage": "verified",
                    "message": "Обложка проверена и готова к отображению.",
                }, ensure_ascii=False))
            else:
                self.coverDiagnostic.emit(json.dumps({
                    "id": request_id, "stage": "not_found",
                    "message": "Подходящую обложку пока не удалось получить.",
                    "error": result.get("error", ""),
                }, ensure_ascii=False))
            payload = {
                "id": request_id,
                "data": result.get("data", ""),
                "source_url": result.get("source_url", ""),
                "source": result.get("source", ""),
            }
            self.coverReady.emit(json.dumps(payload, ensure_ascii=False))
        except Exception as error:
            logger.exception("Artwork engine failed")
            with self._lock:
                cancelled = request_id in self._cover_cancelled
            if not cancelled:
                self.coverDiagnostic.emit(json.dumps({
                    "id": request_id, "stage": "error",
                    "message": f"Ошибка обработки обложки: {type(error).__name__}",
                }, ensure_ascii=False))
                self.coverReady.emit(json.dumps({"id": request_id, "data": ""}, ensure_ascii=False))
        finally:
            with self._lock:
                self._cover_inflight.discard(request_id)
                self._cover_cancelled.discard(request_id)

    @Slot(str, str)
    def loadAlbumCover(self, request_id: str, album_id: str):
        """Load validated artwork from the canonical Yandex album record."""
        with self._lock:
            if request_id in self._cover_inflight:
                return
            self._cover_cancelled.discard(request_id)
            self._cover_inflight.add(request_id)
            token = self.x_token
        threading.Thread(target=self._load_album_cover_worker,
                         args=(request_id, str(album_id or ""), token), daemon=True).start()

    def _load_album_cover_worker(self, request_id: str, album_id: str, token: str):
        try:
            if not token:
                raise MusicLibraryError("Подключи аккаунт Яндекса.")
            url = load_album_cover_url(token, album_id)
            data_url = asyncio.run(self.artwork.load_url(url))
            with self._lock:
                cancelled = request_id in self._cover_cancelled or token != self.x_token
            if not cancelled:
                self.coverDiagnostic.emit(json.dumps({"id": request_id, "stage": "verified",
                    "message": "Оригинальная обложка альбома загружена."}, ensure_ascii=False))
                self.coverReady.emit(json.dumps({"id": request_id, "data": data_url,
                    "source_url": url, "source": "album"}, ensure_ascii=False))
        except Exception as error:
            logger.info("Canonical album artwork load failed: %s", type(error).__name__)
            with self._lock:
                cancelled = request_id in self._cover_cancelled or token != self.x_token
            if not cancelled:
                self.coverDiagnostic.emit(json.dumps({"id": request_id, "stage": "download_error",
                    "message": "Не удалось загрузить обложку альбома."}, ensure_ascii=False))
                self.coverReady.emit(json.dumps({"id": request_id, "data": ""}, ensure_ascii=False))
        finally:
            with self._lock:
                self._cover_inflight.discard(request_id)
                self._cover_cancelled.discard(request_id)

    @Slot(str, str)
    def loadCover(self, request_id: str, url: str):
        """Load a library artwork URL through the same validator and cache."""
        with self._lock:
            if request_id in self._cover_inflight:
                return
            self._cover_cancelled.discard(request_id)
            self._cover_inflight.add(request_id)
        threading.Thread(
            target=self._load_cover_worker,
            args=(request_id, str(url or "")),
            daemon=True,
        ).start()

    def _load_cover_worker(self, request_id: str, url: str):
        try:
            data_url = asyncio.run(self.artwork.load_url(url))
            with self._lock:
                cancelled = request_id in self._cover_cancelled
            if not cancelled:
                self.coverDiagnostic.emit(json.dumps({
                    "id": request_id, "stage": "verified",
                    "message": "Обложка загружена и проверена.",
                }, ensure_ascii=False))
                self.coverReady.emit(json.dumps({
                    "id": request_id, "data": data_url, "source_url": url,
                }, ensure_ascii=False))
        except Exception as error:
            logger.info("Library artwork load failed: %s", type(error).__name__)
            with self._lock:
                cancelled = request_id in self._cover_cancelled
            if not cancelled:
                self.coverDiagnostic.emit(json.dumps({
                    "id": request_id, "stage": "download_error",
                    "message": f"Не удалось загрузить обложку: {type(error).__name__}",
                }, ensure_ascii=False))
                self.coverReady.emit(json.dumps({"id": request_id, "data": ""}, ensure_ascii=False))
        finally:
            with self._lock:
                self._cover_inflight.discard(request_id)
                self._cover_cancelled.discard(request_id)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Alice Control")
        self.resize(1480, 900)
        self.setMinimumSize(980, 620)
        icon = ROOT / "assets" / "alice-control.ico"
        if icon.exists():
            self.setWindowIcon(QIcon(str(icon)))
        else:
            self.setWindowIcon(QApplication.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon))
        self.backend = Backend()
        self.backend.requestClose.connect(self.close)
        self.trayIcon = QSystemTrayIcon(self.windowIcon(), self)
        self.trayIcon.setToolTip("Alice Control")
        trayMenu = QMenu(self)
        openAction = trayMenu.addAction("Открыть Alice Control")
        openAction.triggered.connect(self._restoreWindow)
        trayMenu.addSeparator()
        exitAction = trayMenu.addAction("Выйти")
        exitAction.triggered.connect(self.close)
        self.trayIcon.setContextMenu(trayMenu)
        self.trayIcon.activated.connect(lambda reason: self._restoreWindow() if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
        self.backend.notificationRequested.connect(self._showNotification)
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.trayIcon.show()
        self.view = QWebEngineView(self)
        self.channel = QWebChannel(self.view.page())
        self.channel.registerObject("backend", self.backend)
        self.view.page().setWebChannel(self.channel)
        self.setCentralWidget(self.view)
        self.view.load(QUrl.fromLocalFile(str(ROOT / "ui" / "index.html")))
        self.updateTimer = QTimer(self)
        self.updateTimer.setInterval(6 * 60 * 60 * 1000)
        self.updateTimer.timeout.connect(lambda: self.backend.checkForUpdates(False))
        QTimer.singleShot(8000, lambda: self.backend.checkForUpdates(False))
        self.updateTimer.start()

    def _restoreWindow(self):
        if self.isMinimized():
            self.showNormal()
        else:
            self.show()
        self.raise_()
        self.activateWindow()

    def _showNotification(self, title, message):
        if self.trayIcon.isVisible():
            self.trayIcon.showMessage(title, message, QSystemTrayIcon.MessageIcon.Information, 5000)


if __name__ == "__main__":
    app = QApplication([])
    app.setApplicationName("Alice Control")
    app.setOrganizationName("Alice Control")
    window = MainWindow()
    window.show()
    app.exec()
