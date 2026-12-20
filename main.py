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

from PySide6.QtCore import QObject, QProcess, QUrl, Signal, Slot
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMainWindow, QMenu, QStyle, QSystemTrayIcon
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineWidgets import QWebEngineView

from alice_control.devices import guess_station_model
from alice_control.glagol import GlagolClient
from alice_control.music_library import MusicAuthError, MusicLibraryError, load_library, prepare_library_playback, set_track_feedback
from alice_control.storage import COVER_DIR, load_preferences, load_profiles, save_preferences, save_profiles
from alice_control.state import is_allowed_cover_host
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
    musicActionFinished = Signal(str)
    libraryPlaybackFinished = Signal(str)

    def __init__(self):
        super().__init__()
        self.devices: dict[str, dict] = {}
        self.profiles = load_profiles()
        self.preferences = load_preferences()
        self.x_token = self._load_token()
        self.glagol = GlagolClient(lambda: self.x_token)
        self._scan_busy = False
        self._auth_busy = False
        self._auth_validation_generation = 0
        self._library_busy = False
        self._command_locks: dict[str, threading.Lock] = {}
        self._state_busy: set[str] = set()
        self._volume_locks: dict[str, threading.Lock] = {}
        self._volume_pending: dict[str, int] = {}
        self._cover_inflight: set[str] = set()
        self._cover_cancelled: set[str] = set()
        self._cover_identity_cache = self._load_cover_identity_cache()
        self._cover_request_identity: dict[str, str] = {}
        self._update_busy = False
        self._download_busy = False
        self._latest_update: dict | None = None
        self._downloaded_update: str | None = None
        self._lock = threading.RLock()

    @Slot(result=str)
    def appVersion(self):
        return APP_VERSION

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

    @Slot()
    def loadMusicLibrary(self):
        with self._lock:
            if self._library_busy:
                return
            token = self.x_token
            if not token:
                self.musicLibraryUpdated.emit(json.dumps({"ok": False, "error": "Подключи аккаунт Яндекса в настройках."}, ensure_ascii=False))
                return
            self._library_busy = True
        threading.Thread(target=self._music_library_worker, args=(token,), daemon=True).start()

    def _music_library_worker(self, token: str):
        try:
            result = load_library(token)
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
        self.musicLibraryUpdated.emit(json.dumps(result, ensure_ascii=False))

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

    @Slot(str, str, str, str, bool)
    def setTrackFeedback(self, track_id, title, artist, feedback, enabled):
        if not self.x_token:
            self.musicActionFinished.emit(json.dumps({"ok": False, "error": "Подключи аккаунт Яндекса."}, ensure_ascii=False))
            return
        threading.Thread(
            target=self._track_feedback_worker,
            args=(str(track_id or ""), str(title or ""), str(artist or ""), str(feedback or ""), bool(enabled)),
            daemon=True,
        ).start()

    def _track_feedback_worker(self, track_id, title, artist, feedback, enabled):
        try:
            result = set_track_feedback(self.x_token, track_id, title, artist, feedback, enabled)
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
            self.stateUpdated.emit(json.dumps(state, ensure_ascii=False))
        except Exception as error:
            logger.info("Не удалось прочитать состояние станции %s: %s", device.get("ip"), type(error).__name__)
            self.deviceError.emit(key, "Состояние станции пока не получено. Проверь сеть и авторизацию.")
        finally:
            with self._lock:
                self._state_busy.discard(key)

    @Slot(str, int)
    def setVolume(self, device_key, volume):
        requested = max(0, min(100, int(round(int(volume) / 5) * 5)))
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
        try:
            while True:
                state = asyncio.run(self.glagol.set_volume(device, requested))
                actual = state.get("volume") if state else None
                confirmed = actual is not None and abs(actual - requested) <= 1
                if state:
                    self.stateUpdated.emit(json.dumps(state, ensure_ascii=False))
                self.volumeResult.emit(json.dumps({
                    "device_key": key, "requested": requested, "actual": actual,
                    "confirmed": confirmed,
                }, ensure_ascii=False))
                with self._lock:
                    next_requested = self._volume_pending.pop(key, None)
                    if next_requested is None:
                        lock.release()
                        return
                requested = next_requested
        except Exception as error:
            logger.info("Не удалось изменить громкость станции %s: %s", device.get("ip"), type(error).__name__)
            with self._lock:
                self._volume_pending.pop(key, None)
            self.volumeResult.emit(json.dumps({
                "device_key": key, "requested": requested, "actual": None, "confirmed": False,
            }, ensure_ascii=False))
            self.deviceError.emit(key, "Не удалось изменить громкость. Проверь сеть и повтори попытку.")
        finally:
            if lock.locked():
                lock.release()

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

    @Slot(str, result=str)
    def getModel(self, slug):
        if not re.fullmatch(r"[a-z0-9-]+", slug):
            return ""
        try:
            return base64.b64encode((GLB_DIR / (slug + ".glb")).read_bytes()).decode("ascii")
        except OSError:
            return ""

    def _load_cover_identity_cache(self):
        path = COVER_DIR / "track-index.json"
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(value, dict):
                return {
                    str(key): str(url) for key, url in value.items()
                    if isinstance(key, str) and isinstance(url, str) and url.startswith("https://")
                }
        except (OSError, ValueError, TypeError):
            pass
        return {}

    def _cover_identity_key(self, title, artist, album, duration, version):
        identity = "|".join(" ".join(str(value or "").casefold().split()) for value in (
            title, artist, album, version, int(float(duration or 0) // 5) * 5 if str(duration or "").replace(".", "", 1).isdigit() else ""
        ))
        return hashlib.sha256(identity.encode("utf-8")).hexdigest()

    def _remember_cover_identity(self, key, url):
        if not key or not url:
            return
        with self._lock:
            self._cover_identity_cache[key] = url
            if len(self._cover_identity_cache) > 2500:
                self._cover_identity_cache = dict(list(self._cover_identity_cache.items())[-2000:])
            try:
                COVER_DIR.mkdir(parents=True, exist_ok=True)
                target = COVER_DIR / "track-index.json"
                temporary = target.with_name(target.name + "." + uuid.uuid4().hex + ".tmp")
                temporary.write_text(json.dumps(self._cover_identity_cache, ensure_ascii=False), encoding="utf-8")
                temporary.replace(target)
            except OSError:
                logger.debug("Не удалось сохранить индекс обложек", exc_info=True)


    def _forget_cover_identity(self, request_id):
        with self._lock:
            key = self._cover_request_identity.pop(request_id, "")
            if not key:
                return
            self._cover_identity_cache.pop(key, None)
            try:
                target = COVER_DIR / "track-index.json"
                temporary = target.with_name(target.name + "." + uuid.uuid4().hex + ".tmp")
                temporary.write_text(json.dumps(self._cover_identity_cache, ensure_ascii=False), encoding="utf-8")
                temporary.replace(target)
            except OSError:
                logger.debug("Не удалось обновить индекс обложек", exc_info=True)

    @Slot(str, str, str, str, str, str)
    def rememberCoverForTrack(self, title: str, artist: str, album: str, duration: str, version: str, url: str):
        parsed = urlparse(str(url or ""))
        if parsed.scheme != "https" or not is_allowed_cover_host(parsed.hostname or ""):
            return
        key = self._cover_identity_key(title, artist, album, duration, version)
        self._remember_cover_identity(key, url)

    @Slot(str)
    def cancelCover(self, request_id: str):
        if not request_id:
            return
        with self._lock:
            self._cover_cancelled.add(request_id)

    @Slot(str, str, str, str, str, str)
    def resolveCover(self, request_id: str, title: str, artist: str, album: str, duration: str = "", version: str = ""):
        """Resolve artwork using persistent track identity and the shared image cache."""
        with self._lock:
            if request_id in self._cover_inflight:
                return
            self._cover_cancelled.discard(request_id)
            self._cover_inflight.add(request_id)
        threading.Thread(
            target=self._resolve_cover_worker,
            args=(request_id, str(title or ""), str(artist or ""), str(album or ""), str(duration or ""), str(version or "")),
            daemon=True,
        ).start()

    def _resolve_cover_worker(self, request_id: str, title: str, artist: str, album: str, duration: str, version: str):
        transferred_to_download = False
        identity_key = self._cover_identity_key(title, artist, album, duration, version)
        try:
            with self._lock:
                if request_id in self._cover_cancelled:
                    return
                cached_url = self._cover_identity_cache.get(identity_key)
            if cached_url:
                logger.info("Обложка трека найдена в локальном индексе")
                url = cached_url
            else:
                logger.info("Ищем обложку: %s / %s", title[:100], artist[:100])
                self.coverDiagnostic.emit(json.dumps({"id": request_id, "stage": "searching", "message": "Ищем обложку в каталогах…"}, ensure_ascii=False))
                url = asyncio.run(self.glagol.resolve_track_cover(title, artist, album, duration or None, version))
            with self._lock:
                if request_id in self._cover_cancelled:
                    return
            if url:
                with self._lock:
                    self._cover_inflight.discard(request_id)
                self._remember_cover_identity(identity_key, url)
                with self._lock:
                    self._cover_request_identity[request_id] = identity_key
                logger.info("Каталог вернул обложку: %s", urlparse(url).hostname or "unknown host")
                self.coverDiagnostic.emit(json.dumps({"id": request_id, "stage": "found", "message": "Обложка найдена, загружаем изображение…"}, ensure_ascii=False))
                self.loadCover(request_id, url)
                transferred_to_download = True
                return
            logger.warning("В каталогах не найдена обложка: %s / %s", title[:100], artist[:100])
            self.coverDiagnostic.emit(json.dumps({"id": request_id, "stage": "not_found", "message": "Каталоги не вернули обложку для этого трека."}, ensure_ascii=False))
            self.coverReady.emit(json.dumps({"id": request_id, "data": ""}, ensure_ascii=False))
        except Exception as error:
            logger.exception("Поиск обложки завершился ошибкой")
            self.coverDiagnostic.emit(json.dumps({"id": request_id, "stage": "search_error", "message": f"Ошибка поиска: {type(error).__name__}"}, ensure_ascii=False))
            self.coverReady.emit(json.dumps({"id": request_id, "data": ""}, ensure_ascii=False))
        finally:
            if not transferred_to_download:
                with self._lock:
                    self._cover_inflight.discard(request_id)
                    self._cover_cancelled.discard(request_id)

    @Slot(str, str)
    def loadCover(self, request_id, url):
        with self._lock:
            if request_id in self._cover_cancelled:
                self._cover_inflight.discard(request_id)
                self._cover_cancelled.discard(request_id)
                return
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        if parsed.scheme != "https" or not is_allowed_cover_host(host):
            self.coverReady.emit(json.dumps({"id": request_id, "data": ""}))
            return
        cache_file = COVER_DIR / (hashlib.sha256(url.encode("utf-8")).hexdigest() + ".b64")
        with self._lock:
            if request_id in self._cover_inflight:
                return
            self._cover_inflight.add(request_id)
        threading.Thread(target=self._cover_worker, args=(request_id, url, cache_file), daemon=True).start()

    def _cover_worker(self, request_id, url, cache_file):
        try:
            data_url = ""
            if cache_file.exists():
                try:
                    cached_value = cache_file.read_text(encoding="ascii")
                    header, encoded = cached_value.split(",", 1)
                    if header != "data:image/jpeg;base64":
                        raise ValueError("invalid cover cache header")
                    decoded = base64.b64decode(encoded, validate=True)
                    with Image.open(BytesIO(decoded)) as cached_image:
                        cached_image.verify()
                    data_url = cached_value
                except (OSError, ValueError, UnicodeError):
                    logger.info("Повреждённый кэш обложки удалён")
                    cache_file.unlink(missing_ok=True)
            if not data_url:
                async def fetch():
                    timeout = aiohttp.ClientTimeout(total=8)
                    headers = {
                        "User-Agent": "AliceControl/1.3.0",
                        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
                        "Referer": "https://music.yandex.ru/",
                    }
                    async with aiohttp.ClientSession(timeout=timeout, headers=headers) as session:
                        async with session.get(url, allow_redirects=True) as response:
                            response.raise_for_status()
                            final_host = (response.url.host or "").lower()
                            if not is_allowed_cover_host(final_host):
                                raise ValueError("unexpected image host")
                            mime = response.headers.get("Content-Type", "").split(";", 1)[0].lower()
                            # Some image CDNs mislabel valid artwork as octet-stream or
                            # text/plain. Do not trust MIME alone: the decoded image format,
                            # dimensions and pixel data below are the real validation.
                            parts = []
                            size = 0
                            async for part in response.content.iter_chunked(64 * 1024):
                                size += len(part)
                                if size > 8 * 1024 * 1024:
                                    raise ValueError("image too large")
                                parts.append(part)
                            body = b"".join(parts)
                            with Image.open(BytesIO(body)) as image:
                                if image.format not in {"JPEG", "PNG", "WEBP", "GIF", "BMP", "AVIF"}:
                                    raise ValueError("unsupported image format")
                                if image.width <= 0 or image.height <= 0 or image.width * image.height > 24_000_000:
                                    raise ValueError("image dimensions are too large")
                                image.seek(0)
                                image.load()
                                image.thumbnail((600, 600), Image.Resampling.LANCZOS)
                                optimized = BytesIO()
                                image.convert("RGB").save(optimized, format="JPEG", quality=87, optimize=True)
                            logger.info("Обложка декодирована: mime=%s format=%s bytes=%s",
                                        mime or "unknown", image.format if "image" in locals() else "unknown", len(body))
                            return "data:image/jpeg;base64," + base64.b64encode(optimized.getvalue()).decode("ascii")
                data_url = asyncio.run(fetch())
                try:
                    COVER_DIR.mkdir(parents=True, exist_ok=True)
                    temporary_file = cache_file.with_name(cache_file.stem + "." + uuid.uuid4().hex + ".tmp")
                    try:
                        temporary_file.write_text(data_url, encoding="ascii")
                        temporary_file.replace(cache_file)
                    finally:
                        temporary_file.unlink(missing_ok=True)
                    _prune_cover_cache()
                except OSError:
                    # A cache write must never make a successfully decoded image disappear.
                    logger.warning("Не удалось сохранить обложку в локальный кэш", exc_info=True)
            logger.info("Обложка загружена и декодирована: %s", urlparse(url).hostname or "unknown host")
            with self._lock:
                cancelled = request_id in self._cover_cancelled
            if not cancelled:
                self.coverDiagnostic.emit(json.dumps({"id": request_id, "stage": "downloaded", "message": "Изображение скачано и декодировано. Передаём в интерфейс…"}, ensure_ascii=False))
                self.coverReady.emit(json.dumps({"id": request_id, "data": data_url}, ensure_ascii=False))
        except Exception as error:
            self._forget_cover_identity(request_id)
            logger.exception("Не удалось загрузить изображение обложки")
            with self._lock:
                cancelled = request_id in self._cover_cancelled
            if not cancelled:
                self.coverDiagnostic.emit(json.dumps({"id": request_id, "stage": "download_error", "message": f"Ошибка загрузки: {type(error).__name__}"}, ensure_ascii=False))
                self.coverReady.emit(json.dumps({"id": request_id, "data": ""}, ensure_ascii=False))
        finally:
            with self._lock:
                self._cover_inflight.discard(request_id)
                self._cover_cancelled.discard(request_id)
                self._cover_request_identity.pop(request_id, None)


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
