"""Управление мониторами через user32.dll (без сторонних библиотек).

EnumDisplayDevicesW / EnumDisplaySettingsExW — список мониторов и режимов,
ChangeDisplaySettingsExW — смена режима, отключение и назначение основного,
SetDisplayConfig — повторное подключение отключённого монитора («Расширить»),
QueryDisplayConfig — «человеческие» имена мониторов из EDID.
"""

from __future__ import annotations

import ctypes
import logging
import time
from ctypes import c_int16, c_int32, c_uint16, c_uint32, c_wchar
from dataclasses import dataclass, field

from .winutil import IS_WINDOWS

log = logging.getLogger("display")


class DisplayError(RuntimeError):
    pass


# ---------------------------------------------------------------- структуры WinAPI
class POINTL(ctypes.Structure):
    _fields_ = [("x", c_int32), ("y", c_int32)]


class DEVMODEW(ctypes.Structure):
    _fields_ = [
        ("dmDeviceName", c_wchar * 32), ("dmSpecVersion", c_uint16),
        ("dmDriverVersion", c_uint16), ("dmSize", c_uint16),
        ("dmDriverExtra", c_uint16), ("dmFields", c_uint32),
        ("dmPosition", POINTL), ("dmDisplayOrientation", c_uint32),
        ("dmDisplayFixedOutput", c_uint32), ("dmColor", c_int16),
        ("dmDuplex", c_int16), ("dmYResolution", c_int16),
        ("dmTTOption", c_int16), ("dmCollate", c_int16),
        ("dmFormName", c_wchar * 32), ("dmLogPixels", c_uint16),
        ("dmBitsPerPel", c_uint32), ("dmPelsWidth", c_uint32),
        ("dmPelsHeight", c_uint32), ("dmDisplayFlags", c_uint32),
        ("dmDisplayFrequency", c_uint32), ("dmICMMethod", c_uint32),
        ("dmICMIntent", c_uint32), ("dmMediaType", c_uint32),
        ("dmDitherType", c_uint32), ("dmReserved1", c_uint32),
        ("dmReserved2", c_uint32), ("dmPanningWidth", c_uint32),
        ("dmPanningHeight", c_uint32),
    ]


class DISPLAY_DEVICEW(ctypes.Structure):
    _fields_ = [
        ("cb", c_uint32), ("DeviceName", c_wchar * 32),
        ("DeviceString", c_wchar * 128), ("StateFlags", c_uint32),
        ("DeviceID", c_wchar * 128), ("DeviceKey", c_wchar * 128),
    ]


class LUID(ctypes.Structure):
    _fields_ = [("LowPart", c_uint32), ("HighPart", c_int32)]


class PATH_SOURCE(ctypes.Structure):
    _fields_ = [("adapterId", LUID), ("id", c_uint32),
                ("modeInfoIdx", c_uint32), ("statusFlags", c_uint32)]


class PATH_TARGET(ctypes.Structure):
    _fields_ = [
        ("adapterId", LUID), ("id", c_uint32), ("modeInfoIdx", c_uint32),
        ("outputTechnology", c_uint32), ("rotation", c_uint32), ("scaling", c_uint32),
        ("refreshNum", c_uint32), ("refreshDen", c_uint32),
        ("scanLineOrdering", c_uint32), ("targetAvailable", c_int32),
        ("statusFlags", c_uint32),
    ]


class PATH_INFO(ctypes.Structure):
    _fields_ = [("source", PATH_SOURCE), ("target", PATH_TARGET), ("flags", c_uint32)]


class TARGET_NAME(ctypes.Structure):
    _fields_ = [
        ("type", c_uint32), ("size", c_uint32), ("adapterId", LUID), ("id", c_uint32),
        ("flags", c_uint32), ("outputTechnology", c_uint32),
        ("edidManufactureId", c_uint16), ("edidProductCodeId", c_uint16),
        ("connectorInstance", c_uint32),
        ("friendlyName", c_wchar * 64), ("devicePath", c_wchar * 128),
    ]


ENUM_CURRENT_SETTINGS = 0xFFFFFFFF
ATTACHED_TO_DESKTOP = 0x1
PRIMARY_DEVICE = 0x4
MIRRORING_DRIVER = 0x8
MONITOR_ACTIVE = 0x1

DM_POSITION = 0x20
DM_DISPLAYORIENTATION = 0x80
DM_BITSPERPEL = 0x40000
DM_PELSWIDTH = 0x80000
DM_PELSHEIGHT = 0x100000
DM_DISPLAYFREQUENCY = 0x400000

CDS_UPDATEREGISTRY = 0x1
CDS_TEST = 0x2
CDS_SET_PRIMARY = 0x10
CDS_NORESET = 0x10000000

SDC_TOPOLOGY_EXTEND = 0x4
SDC_APPLY = 0x80

CHANGE_ERRORS = {
    1: "требуется перезагрузка",
    -1: "драйвер не смог применить режим",
    -2: "режим не поддерживается монитором или кабелем",
    -3: "Windows не смогла записать настройки в реестр",
    -4: "неверные флаги",
    -5: "неверные параметры",
    -6: "конфигурация DualView не позволяет это изменение",
}


# ---------------------------------------------------------------- модели
@dataclass(frozen=True, order=True)
class Mode:
    width: int
    height: int
    hz: int

    def __str__(self) -> str:
        return f"{self.width}×{self.height} @ {self.hz} Гц"


@dataclass
class Monitor:
    device_name: str            # \\.\DISPLAY1 (может меняться)
    monitor_id: str             # интерфейсный путь (стабилен)
    name: str
    adapter: str
    attached: bool
    primary: bool
    current: Mode | None = None
    modes: list[Mode] = field(default_factory=list)

    @property
    def short_device(self) -> str:
        return self.device_name.replace("\\\\.\\", "")


@dataclass
class PlanItem:
    monitor_id: str
    label: str
    wanted: Mode
    chosen: Mode | None   # None — список режимов станет известен после подключения


@dataclass
class Plan:
    key: str
    items: list[PlanItem] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def needs_fallback(self) -> bool:
        return any(i.chosen is not None and not matches(i.chosen, i.wanted) for i in self.items)


def matches(mode: Mode, wanted: Mode) -> bool:
    """99/100 Гц и 59/60 Гц — один и тот же режим с дробной частотой."""
    return (mode.width, mode.height) == (wanted.width, wanted.height) and abs(mode.hz - wanted.hz) <= 1


def pick_mode(modes: list[Mode], wanted: Mode) -> Mode | None:
    """Точный режим, иначе ближайший: то же разрешение → меньшее разрешение → любое."""
    if not modes:
        return None
    same = [m for m in modes if (m.width, m.height) == (wanted.width, wanted.height)]
    if same:
        # при равной разнице предпочитаем частоту не ниже запрошенной
        return min(same, key=lambda m: (abs(m.hz - wanted.hz), -m.hz))
    smaller = [m for m in modes if m.width <= wanted.width and m.height <= wanted.height]
    pool = smaller or modes
    area = wanted.width * wanted.height
    return min(pool, key=lambda m: (abs(m.width * m.height - area), abs(m.hz - wanted.hz)))


# ---------------------------------------------------------------- менеджер
class DisplayManager:
    def __init__(self):
        if IS_WINDOWS:
            self.user32 = ctypes.WinDLL("user32", use_last_error=True)
        else:
            self.user32 = None

    def _require_windows(self) -> None:
        if self.user32 is None:
            raise DisplayError("Управление дисплеями доступно только в Windows")

    # ---- чтение -------------------------------------------------
    def _devices(self, parent: str | None, flags: int = 0):
        index = 0
        while True:
            dev = DISPLAY_DEVICEW()
            dev.cb = ctypes.sizeof(dev)
            if not self.user32.EnumDisplayDevicesW(parent, index, ctypes.byref(dev), flags):
                return
            yield dev
            index += 1

    def _settings(self, device: str, index: int = ENUM_CURRENT_SETTINGS) -> DEVMODEW | None:
        dm = DEVMODEW()
        dm.dmSize = ctypes.sizeof(dm)
        ok = self.user32.EnumDisplaySettingsExW(device, c_uint32(index), ctypes.byref(dm), 0)
        return dm if ok else None

    def _modes(self, device: str) -> list[Mode]:
        found: set[Mode] = set()
        index = 0
        while True:
            dm = self._settings(device, index)
            if dm is None:
                break
            if dm.dmBitsPerPel >= 32:
                found.add(Mode(dm.dmPelsWidth, dm.dmPelsHeight, dm.dmDisplayFrequency))
            index += 1
        return sorted(found, reverse=True)

    def _friendly_names(self) -> dict[str, str]:
        """devicePath (lower) -> имя из EDID."""
        names: dict[str, str] = {}
        try:
            n_paths, n_modes = c_uint32(), c_uint32()
            qdc_all = 1
            if self.user32.GetDisplayConfigBufferSizes(qdc_all, ctypes.byref(n_paths), ctypes.byref(n_modes)):
                return names
            paths = (PATH_INFO * n_paths.value)()
            modes = (ctypes.c_uint8 * (64 * n_modes.value))()  # DISPLAYCONFIG_MODE_INFO = 64 байта
            if self.user32.QueryDisplayConfig(qdc_all, ctypes.byref(n_paths), paths,
                                              ctypes.byref(n_modes), modes, None):
                return names
            for path in paths[: n_paths.value]:
                info = TARGET_NAME()
                info.type = 2  # DISPLAYCONFIG_DEVICE_INFO_GET_TARGET_NAME
                info.size = ctypes.sizeof(info)
                info.adapterId = path.target.adapterId
                info.id = path.target.id
                if self.user32.DisplayConfigGetDeviceInfo(ctypes.byref(info)) == 0 and info.friendlyName:
                    names[info.devicePath.lower()] = info.friendlyName
        except (OSError, AttributeError) as exc:
            log.warning("Не удалось получить имена мониторов: %s", exc)
        return names

    def list_monitors(self) -> list[Monitor]:
        self._require_windows()
        friendly = self._friendly_names()
        result: list[Monitor] = []
        for adapter in self._devices(None):
            if adapter.StateFlags & MIRRORING_DRIVER:
                continue
            attached = bool(adapter.StateFlags & ATTACHED_TO_DESKTOP)
            children = list(self._devices(adapter.DeviceName, 1))  # 1 = вернуть путь интерфейса
            if not children and not attached:
                continue  # пустой видеовыход без монитора
            child = next((c for c in children if c.StateFlags & MONITOR_ACTIVE),
                         children[0] if children else None)
            monitor_id = child.DeviceID if child else adapter.DeviceName
            name = friendly.get(monitor_id.lower()) or (child.DeviceString if child else "Монитор")
            current = None
            if attached:
                dm = self._settings(adapter.DeviceName)
                if dm:
                    current = Mode(dm.dmPelsWidth, dm.dmPelsHeight, dm.dmDisplayFrequency)
            result.append(Monitor(
                device_name=adapter.DeviceName,
                monitor_id=monitor_id,
                name=name,
                adapter=adapter.DeviceString,
                attached=attached,
                primary=bool(adapter.StateFlags & PRIMARY_DEVICE),
                current=current,
                modes=self._modes(adapter.DeviceName),
            ))
        # один монитор может всплыть на двух выходах — оставляем подключённый
        unique: dict[str, Monitor] = {}
        for monitor in sorted(result, key=lambda m: not m.attached):
            unique.setdefault(monitor.monitor_id, monitor)
        return sorted(unique.values(), key=lambda m: m.device_name)

    # ---- логика -------------------------------------------------
    @staticmethod
    def label(monitor: Monitor, config) -> str:
        custom = config["monitors"]["names"].get(monitor.monitor_id)
        return f"{custom or monitor.name} ({monitor.short_device})"

    @staticmethod
    def choose_targets(monitors: list[Monitor], config) -> tuple[Monitor | None, Monitor | None]:
        """Сохранённые ID; если их нет или монитор пропал — разумный выбор по умолчанию."""
        by_id = {m.monitor_id: m for m in monitors}
        saved = config["monitors"]
        primary = by_id.get(saved["primary_id"])
        if primary is None:
            primary = next((m for m in monitors if m.primary), monitors[0] if monitors else None)
        secondary = by_id.get(saved["secondary_id"])
        if secondary is None or secondary is primary:
            others = [m for m in monitors if m is not primary]
            others.sort(key=lambda m: not m.attached)
            secondary = others[0] if others else None
        return primary, secondary

    @staticmethod
    def profile(config, key: str) -> Mode:
        p = config["profiles"][key]
        return Mode(int(p["width"]), int(p["height"]), int(p["hz"]))

    def detect_state(self, monitors: list[Monitor], config) -> str:
        """'A', 'B' или 'custom'."""
        primary, secondary = self.choose_targets(monitors, config)
        active = [m for m in monitors if m.attached]
        for key, targets in (("A", [primary, secondary]), ("B", [primary])):
            if None in targets or len(active) != len(targets):
                continue
            wanted = self.profile(config, key)
            if primary.primary and all(t.current and matches(t.current, wanted) for t in targets):
                return key
        return "custom"

    def plan(self, key: str, monitors: list[Monitor], config) -> Plan:
        """Проверяет поддержку режимов ДО переключения."""
        plan = Plan(key)
        primary, secondary = self.choose_targets(monitors, config)
        if primary is None:
            plan.errors.append("Мониторы не обнаружены.")
            return plan
        targets = [primary]
        if key == "A":
            if secondary is None:
                plan.errors.append("Второй монитор не найден. Проверьте кабель и питание.")
                return plan
            targets.append(secondary)
        saved = config["monitors"]
        for role, monitor in zip(("primary_id", "secondary_id"), targets):
            if saved[role] and saved[role] != monitor.monitor_id:
                plan.warnings.append(
                    f"Сохранённый монитор не найден, будет использован {self.label(monitor, config)}.")
        wanted = self.profile(config, key)
        for monitor in targets:
            label = self.label(monitor, config)
            chosen = pick_mode(monitor.modes, wanted)
            plan.items.append(PlanItem(monitor.monitor_id, label, wanted, chosen))
            if chosen is None:
                plan.warnings.append(f"{label}: список режимов появится после подключения.")
            elif not matches(chosen, wanted):
                plan.warnings.append(f"{label}: режим {wanted} недоступен. Ближайший — {chosen}.")
        return plan

    # ---- запись -------------------------------------------------
    def _change(self, device: str, dm: DEVMODEW, flags: int) -> None:
        code = self.user32.ChangeDisplaySettingsExW(device, ctypes.byref(dm), None, c_uint32(flags), None)
        if code != 0:
            reason = CHANGE_ERRORS.get(code, f"код {code}")
            raise DisplayError(f"{device}: {reason}")

    def _commit(self) -> None:
        code = self.user32.ChangeDisplaySettingsExW(None, None, None, 0, None)
        if code != 0:
            raise DisplayError(f"Windows отклонила изменения: {CHANGE_ERRORS.get(code, code)}")

    @staticmethod
    def _devmode(mode: Mode | None, x: int = 0, y: int = 0, orientation: int | None = None) -> DEVMODEW:
        """mode=None — DEVMODE нулевого размера, то есть отключение монитора."""
        dm = DEVMODEW()
        dm.dmSize = ctypes.sizeof(dm)
        dm.dmFields = DM_POSITION | DM_PELSWIDTH | DM_PELSHEIGHT
        dm.dmPosition.x, dm.dmPosition.y = x, y
        if mode:
            dm.dmPelsWidth, dm.dmPelsHeight = mode.width, mode.height
            dm.dmDisplayFrequency = mode.hz
            dm.dmBitsPerPel = 32
            dm.dmFields |= DM_DISPLAYFREQUENCY | DM_BITSPERPEL
        if orientation is not None:
            dm.dmDisplayOrientation = orientation
            dm.dmFields |= DM_DISPLAYORIENTATION
        return dm

    def snapshot(self) -> list[dict]:
        state = []
        for monitor in self.list_monitors():
            entry = {"device": monitor.device_name, "attached": monitor.attached,
                     "primary": monitor.primary}
            dm = self._settings(monitor.device_name) if monitor.attached else None
            if dm:
                entry.update(mode=Mode(dm.dmPelsWidth, dm.dmPelsHeight, dm.dmDisplayFrequency),
                             x=dm.dmPosition.x, y=dm.dmPosition.y,
                             orientation=dm.dmDisplayOrientation)
            state.append(entry)
        return state

    def restore(self, snapshot: list[dict]) -> None:
        log.info("Откат к предыдущей конфигурации экранов")
        flags = CDS_UPDATEREGISTRY | CDS_NORESET
        try:
            if any(e["attached"] for e in snapshot):
                self._extend_if_needed([e["device"] for e in snapshot if e["attached"]])
            for entry in sorted(snapshot, key=lambda e: (not e["primary"], not e["attached"])):
                if entry["attached"] and "mode" in entry:
                    dm = self._devmode(entry["mode"], entry["x"], entry["y"], entry["orientation"])
                    extra = CDS_SET_PRIMARY if entry["primary"] else 0
                    self._change(entry["device"], dm, flags | extra)
                else:
                    self._change(entry["device"], self._devmode(None), flags)
            self._commit()
        except DisplayError:
            log.exception("Откат не удался, включаю расширенный режим")
            self.user32.SetDisplayConfig(0, None, 0, None, SDC_APPLY | SDC_TOPOLOGY_EXTEND)
            raise

    def _extend_if_needed(self, devices: list[str]) -> None:
        attached = {m.device_name for m in self.list_monitors() if m.attached}
        if set(devices) <= attached:
            return
        code = self.user32.SetDisplayConfig(0, None, 0, None, SDC_APPLY | SDC_TOPOLOGY_EXTEND)
        if code != 0:
            log.warning("SetDisplayConfig(extend) вернул код %s", code)
        time.sleep(1.5)  # драйверу нужно время на подключение выхода

    def apply(self, plan: Plan, allow_fallback: bool = False) -> list[dict]:
        """Применяет план и возвращает снимок для отката. При ошибке откатывает сам."""
        self._require_windows()
        if plan.errors:
            raise DisplayError(" ".join(plan.errors))
        before = self.snapshot()
        try:
            monitors = {m.monitor_id: m for m in self.list_monitors()}
            if any(not monitors.get(i.monitor_id) or not monitors[i.monitor_id].attached
                   for i in plan.items):
                code = self.user32.SetDisplayConfig(0, None, 0, None, SDC_APPLY | SDC_TOPOLOGY_EXTEND)
                if code != 0:
                    log.warning("SetDisplayConfig(extend) вернул код %s", code)
                time.sleep(1.5)
                monitors = {m.monitor_id: m for m in self.list_monitors()}

            resolved: list[tuple[Monitor, Mode]] = []
            for item in plan.items:
                monitor = monitors.get(item.monitor_id)
                if monitor is None:
                    raise DisplayError(f"{item.label}: монитор пропал из системы")
                mode = pick_mode(monitor.modes, item.wanted)
                if mode is None:
                    raise DisplayError(f"{item.label}: Windows не сообщает доступные режимы")
                if not matches(mode, item.wanted) and not allow_fallback:
                    raise DisplayError(f"{item.label}: режим {item.wanted} не поддерживается")
                self._change(monitor.device_name, self._devmode(mode), CDS_TEST)
                resolved.append((monitor, mode))

            flags = CDS_UPDATEREGISTRY | CDS_NORESET
            x = 0
            for index, (monitor, mode) in enumerate(resolved):
                extra = CDS_SET_PRIMARY if index == 0 else 0
                self._change(monitor.device_name, self._devmode(mode, x, 0), flags | extra)
                x += mode.width
            keep = {m.device_name for m, _ in resolved}
            for monitor in monitors.values():
                if monitor.attached and monitor.device_name not in keep:
                    self._change(monitor.device_name, self._devmode(None), flags)
            self._commit()
            log.info("Применён режим %s: %s", plan.key,
                     "; ".join(f"{m.short_device} → {mode}" for m, mode in resolved))
            return before
        except DisplayError:
            try:
                self.restore(before)
            except DisplayError:
                log.exception("Не удалось откатить изменения")
            raise
