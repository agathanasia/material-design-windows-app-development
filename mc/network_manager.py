"""Сетевые адаптеры, VPN и системный прокси Windows."""

from __future__ import annotations

import ctypes
import json
import logging
import os
import re
from ctypes import c_uint32
from dataclasses import dataclass, field

from .winutil import IS_WINDOWS, CommandError, powershell, run

if IS_WINDOWS:
    import winreg

log = logging.getLogger("network")

INET_KEY = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
VPN_PATTERN = re.compile(
    r"wireguard|wintun|amnezia|openvpn|tap-windows|tap adapter|tun\b|tailscale|zerotier|"
    r"warp|nordlynx|protonvpn|outline|sing-?box|anyconnect|fortinet|softether|vpn", re.I)
VPN_PROCESSES = {
    "wireguard": "WireGuard", "amneziavpn": "Amnezia VPN", "amneziawg": "AmneziaWG",
    "openvpn": "OpenVPN", "openvpn-gui": "OpenVPN GUI", "tailscaled": "Tailscale",
    "warp-svc": "Cloudflare WARP", "nordvpn": "NordVPN", "protonvpn": "Proton VPN",
    "outline": "Outline", "sing-box": "sing-box", "xray": "Xray", "v2rayn": "v2rayN",
    "nekoray": "NekoRay", "hiddify": "Hiddify", "clash": "Clash", "vpnui": "Cisco AnyConnect",
}
PROXY_ENV = ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY")

# Один запуск PowerShell на всё обновление — заметно быстрее, чем несколько.
SNAPSHOT_SCRIPT = r"""
$ips=@{}
Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | ForEach-Object {
  $k=[string]$_.InterfaceIndex
  if(-not $ips.ContainsKey($k)){$ips[$k]=@()}
  $ips[$k]+=$_.IPAddress
}
$adapters=@(Get-NetAdapter -ErrorAction SilentlyContinue | ForEach-Object {
  [pscustomobject]@{
    guid=[string]$_.InterfaceGuid; name=$_.Name; description=$_.InterfaceDescription
    status=[string]$_.Status; virtual=[bool]$_.Virtual; hardware=[bool]$_.HardwareInterface
    media=[string]$_.PhysicalMediaType; speed=[string]$_.LinkSpeed
    ips=@($ips[[string]$_.ifIndex] | Where-Object {$_})
  }
})
$vpn=@()
foreach($all in $false,$true){
  try{
    $found = if($all){Get-VpnConnection -AllUserConnection}else{Get-VpnConnection}
    foreach($v in $found){
      $vpn+=[pscustomobject]@{name=$v.Name; server=$v.ServerAddress; status=[string]$v.ConnectionStatus; allUsers=$all}
    }
  }catch{}
}
$procs=@(Get-Process -ErrorAction SilentlyContinue | ForEach-Object {$_.ProcessName} | Sort-Object -Unique)
[pscustomobject]@{adapters=$adapters; vpn=$vpn; processes=$procs} | ConvertTo-Json -Depth 4 -Compress
"""


@dataclass
class Adapter:
    guid: str
    name: str
    description: str
    status: str
    virtual: bool
    hardware: bool
    media: str
    speed: str
    ips: list[str]

    @property
    def enabled(self) -> bool:
        return self.status not in ("Disabled", "Not Present")

    @property
    def physical(self) -> bool:
        return self.hardware and not self.virtual

    @property
    def is_vpn(self) -> bool:
        return not self.physical and bool(VPN_PATTERN.search(f"{self.name} {self.description}"))

    @property
    def kind(self) -> str:
        if self.is_vpn:
            return "VPN / TUN"
        if not self.physical:
            return "Виртуальный"
        text = f"{self.media} {self.name} {self.description}".lower()
        if re.search(r"802\.11|wireless|wi-?fi|wlan", text):
            return "Wi-Fi"
        if "bluetooth" in text:
            return "Bluetooth"
        return "Ethernet"

    @property
    def status_text(self) -> str:
        return {"Up": "Подключён", "Disabled": "Отключён", "Disconnected": "Нет связи",
                "Not Present": "Недоступен"}.get(self.status, self.status)


@dataclass
class VpnProfile:
    name: str
    server: str
    status: str
    all_users: bool

    @property
    def connected(self) -> bool:
        return self.status == "Connected"


@dataclass
class Proxy:
    enabled: bool = False
    server: str = ""
    override: str = ""
    pac: str = ""


@dataclass
class NetworkSnapshot:
    adapters: list[Adapter] = field(default_factory=list)
    vpn: list[VpnProfile] = field(default_factory=list)
    processes: list[str] = field(default_factory=list)  # найденные VPN-программы
    proxy: Proxy = field(default_factory=Proxy)
    winhttp: str = ""
    env: dict[str, str] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)

    @property
    def active_vpn(self) -> list[str]:
        names = [v.name for v in self.vpn if v.connected]
        names += [a.name for a in self.adapters if a.is_vpn and a.status == "Up"]
        return list(dict.fromkeys(names))


def _as_list(value) -> list:
    """PowerShell 5.1 иногда сворачивает массив из одного элемента в объект."""
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def parse_snapshot(raw: str) -> NetworkSnapshot:
    data = json.loads(raw)
    snap = NetworkSnapshot()
    for item in _as_list(data.get("adapters")):
        snap.adapters.append(Adapter(
            guid=item.get("guid") or "", name=item.get("name") or "",
            description=item.get("description") or "", status=item.get("status") or "",
            virtual=bool(item.get("virtual")), hardware=bool(item.get("hardware")),
            media=item.get("media") or "", speed=item.get("speed") or "",
            ips=[str(ip) for ip in _as_list(item.get("ips")) if ip],
        ))
    snap.adapters.sort(key=lambda a: (not a.physical, a.name.lower()))
    for item in _as_list(data.get("vpn")):
        snap.vpn.append(VpnProfile(item.get("name") or "", item.get("server") or "",
                                   item.get("status") or "", bool(item.get("allUsers"))))
    running = {str(p).lower() for p in _as_list(data.get("processes"))}
    snap.processes = sorted({label for proc, label in VPN_PROCESSES.items() if proc in running})
    return snap


def mask_credentials(value: str) -> str:
    """Скрывает пароль в строках вида http://user:pass@host."""
    return re.sub(r"(//|^|=)([^/@:;=\s]+):[^/@;\s]+@", r"\1\2:***@", value)


# ---------------------------------------------------------------- реестр текущего пользователя
def _interactive_user_sid() -> str | None:
    """SID пользователя, сидящего за компьютером.

    Если UAC подтверждён паролем ДРУГОГО администратора, HKEY_CURRENT_USER указывает
    на его профиль, а прокси нужно менять у вошедшего пользователя.
    """
    try:
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        wtsapi = ctypes.WinDLL("wtsapi32", use_last_error=True)
        advapi = ctypes.WinDLL("advapi32", use_last_error=True)

        session = c_uint32()
        kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(session))

        def query(info_class: int) -> str:
            buf, size = ctypes.c_void_p(), c_uint32()
            if not wtsapi.WTSQuerySessionInformationW(None, session, info_class,
                                                      ctypes.byref(buf), ctypes.byref(size)):
                return ""
            try:
                return ctypes.wstring_at(buf)
            finally:
                wtsapi.WTSFreeMemory(buf)

        user, domain = query(5), query(7)  # WTSUserName, WTSDomainName
        if not user:
            return None
        sid = ctypes.create_string_buffer(256)
        sid_size, dom_size, use = c_uint32(256), c_uint32(256), c_uint32()
        dom = ctypes.create_unicode_buffer(256)
        account = f"{domain}\\{user}" if domain else user
        if not advapi.LookupAccountNameW(None, account, sid, ctypes.byref(sid_size),
                                         dom, ctypes.byref(dom_size), ctypes.byref(use)):
            return None
        text = ctypes.c_void_p()
        if not advapi.ConvertSidToStringSidW(sid, ctypes.byref(text)):
            return None
        try:
            return ctypes.wstring_at(text)
        finally:
            kernel32.LocalFree(text)
    except OSError:
        log.warning("Не удалось определить SID пользователя", exc_info=True)
        return None


class NetworkManager:
    def __init__(self):
        self._hive = None

    def _user_key(self, sub: str) -> tuple:
        if self._hive is None:
            self._hive = (winreg.HKEY_CURRENT_USER, "")
            sid = _interactive_user_sid()
            if sid:
                try:
                    winreg.CloseKey(winreg.OpenKey(winreg.HKEY_USERS, sid))
                    self._hive = (winreg.HKEY_USERS, sid + "\\")
                except OSError:
                    pass
        root, prefix = self._hive
        return root, prefix + sub

    # ---- чтение -------------------------------------------------
    def snapshot(self) -> NetworkSnapshot:
        errors = []
        try:
            snap = parse_snapshot(powershell(SNAPSHOT_SCRIPT))
        except (CommandError, ValueError) as exc:
            log.error("Не удалось получить список адаптеров: %s", exc)
            snap = NetworkSnapshot()
            errors.append(f"Список адаптеров недоступен: {exc}")
        try:
            snap.proxy = self.read_proxy()
        except OSError as exc:
            errors.append(f"Прокси недоступен: {exc}")
        snap.winhttp = self.read_winhttp()
        snap.env = self.read_env_proxy()
        snap.errors = errors
        return snap

    def read_proxy(self) -> Proxy:
        root, path = self._user_key(INET_KEY)

        def value(key, name, default):
            try:
                return winreg.QueryValueEx(key, name)[0]
            except FileNotFoundError:
                return default

        with winreg.OpenKey(root, path) as key:
            return Proxy(
                enabled=bool(value(key, "ProxyEnable", 0)),
                server=str(value(key, "ProxyServer", "")),
                override=str(value(key, "ProxyOverride", "")),
                pac=str(value(key, "AutoConfigURL", "")),
            )

    def read_winhttp(self) -> str:
        if not IS_WINDOWS:
            return ""
        try:
            _, out, err = run(["netsh", "winhttp", "show", "proxy"], encoding="oem")
            lines = [line.strip() for line in (out or err).splitlines() if line.strip()]
            return mask_credentials("\n".join(lines))
        except CommandError as exc:
            return str(exc)

    def read_env_proxy(self) -> dict[str, str]:
        found: dict[str, str] = {}
        if not IS_WINDOWS:
            return found
        sources = [
            ("пользователь", *self._user_key("Environment")),
            ("система", winreg.HKEY_LOCAL_MACHINE,
             r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
        ]
        for scope, root, path in sources:
            try:
                with winreg.OpenKey(root, path) as key:
                    for name in PROXY_ENV:
                        try:
                            raw = str(winreg.QueryValueEx(key, name)[0])
                            found[f"{name} ({scope})"] = mask_credentials(raw)
                        except FileNotFoundError:
                            pass
            except OSError:
                pass
        return found

    # ---- адаптеры -----------------------------------------------
    def set_adapters(self, guids: list[str], enabled: bool) -> None:
        if not guids:
            return
        verb = "Enable" if enabled else "Disable"
        script = (
            "$ids=$env:MC_IDS -split ';';"
            "$a=@(Get-NetAdapter | Where-Object {$ids -contains [string]$_.InterfaceGuid});"
            "if($a.Count -eq 0){throw 'Adapter not found'};"
            f"$a | {verb}-NetAdapter -Confirm:$false"
        )
        powershell(script, env={"MC_IDS": ";".join(guids)}, timeout=60)
        log.info("%s адаптеров: %d", "Включено" if enabled else "Отключено", len(guids))

    # ---- VPN ----------------------------------------------------
    def vpn_connect(self, profile: VpnProfile) -> None:
        code, out, err = run(["rasdial", profile.name], timeout=60, encoding="oem")
        if code != 0:
            # нет сохранённого пароля — открываем системное окно подключения
            log.warning("rasdial (%s): код %s %s", profile.name, code, err or out)
            code2, _, _ = run(["rasphone", "-d", profile.name], timeout=180)
            if code2 != 0:
                raise CommandError(f"Подключение «{profile.name}» не выполнено (код {code}). "
                                   "Откройте Параметры → Сеть и Интернет → VPN.")
        log.info("VPN подключение запрошено: %s", profile.name)

    def vpn_disconnect(self, profile: VpnProfile) -> None:
        code, out, err = run(["rasdial", profile.name, "/disconnect"], encoding="oem")
        if code != 0:
            raise CommandError(err or out or f"rasdial вернул код {code}")
        log.info("VPN отключён: %s", profile.name)

    # ---- прокси -------------------------------------------------
    def _notify_proxy_changed(self) -> None:
        try:
            wininet = ctypes.WinDLL("wininet")
            wininet.InternetSetOptionW(None, 39, None, 0)  # SETTINGS_CHANGED
            wininet.InternetSetOptionW(None, 37, None, 0)  # REFRESH
        except OSError as exc:
            log.warning("Не удалось уведомить WinINet: %s", exc)

    def write_proxy(self, proxy: Proxy) -> None:
        if proxy.enabled and not proxy.server.strip():
            raise CommandError("Укажите адрес прокси, например 127.0.0.1:8080")
        root, path = self._user_key(INET_KEY)
        with winreg.OpenKey(root, path, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, int(proxy.enabled))
            for name, value in (("ProxyServer", proxy.server.strip()),
                                ("ProxyOverride", proxy.override.strip()),
                                ("AutoConfigURL", proxy.pac.strip())):
                if value:
                    winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
                else:
                    try:
                        winreg.DeleteValue(key, name)
                    except FileNotFoundError:
                        pass
        self._notify_proxy_changed()
        log.info("Прокси: %s %s", "включён" if proxy.enabled else "выключен",
                 mask_credentials(proxy.server))

    def reset_proxy(self) -> None:
        self.write_proxy(Proxy())
        log.info("Системный прокси сброшен")
