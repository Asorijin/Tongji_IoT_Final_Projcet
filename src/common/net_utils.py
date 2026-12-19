"""Network utilities for LAN IP discovery, port checks, and browser launching."""

import socket
import os
from pathlib import Path
import webbrowser
from typing import List


def get_lan_ips() -> List[str]:
    """Return non-loopback IPv4 addresses on this host for LAN multi-device deployment."""
    ips = set()
    try:
        # Primary outbound interface IP
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            if ip and not ip.startswith("127."):
                ips.add(ip)
    except Exception:
        pass

    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            ip = info[4][0]
            if ip and not ip.startswith("127.") and not ip.startswith("169.254."):
                ips.add(ip)
    except Exception:
        pass

    return sorted(ips)


def is_port_open(host: str, port: int, timeout: float = 0.6) -> bool:
    """Check whether a TCP port is accepting connections."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except Exception:
        return False


def _windows_browser():
    """Resolve the user's chosen HTTP browser without changing the association."""
    import winreg

    key = r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\http\UserChoice"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as choice:
            prog_id = winreg.QueryValueEx(choice, "ProgId")[0].lower()
    except OSError:
        return None
    # Leave non-standard handlers (including profiles) to Windows Shell.
    exe = {"msedgehtm": "msedge.exe", "chromehtml": "chrome.exe"}.get(prog_id)
    if exe:
        for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                apps = r"Software\Microsoft\Windows\CurrentVersion\App Paths"
                with winreg.OpenKey(root, apps + "\\" + exe) as app:
                    path = Path(winreg.QueryValueEx(app, "")[0].strip('"'))
                if path.is_absolute() and path.name.lower() == exe and path.is_file():
                    return path
            except OSError:
                continue
    return None


def open_dashboard(url: str) -> None:
    """Ask Windows to open the ready dashboard. Keep failures visible in the console."""
    try:
        if os.name == "nt":
            browser = _windows_browser()
            if browser:
                try:
                    os.startfile(str(browser), arguments="--new-tab " + url, cwd=str(browser.parent))
                    print(f"[{browser.name}] 已请求打开 {url}", flush=True)
                    return
                except OSError as exc:
                    print(f"启动 {browser.name} 失败，尝试系统默认方式：{exc}", flush=True)
            os.startfile(url)
        elif not webbrowser.open_new_tab(url):
            raise RuntimeError("没有可用的默认浏览器")
        print(f"已请求默认浏览器打开 {url}", flush=True)
    except Exception as exc:
        print(f"自动打开失败（{exc}），请手动访问 {url}", flush=True)
