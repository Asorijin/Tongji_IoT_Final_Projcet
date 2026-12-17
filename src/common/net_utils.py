"""Network utilities for LAN IP discovery, port checks, and browser launching."""

import socket
import threading
import time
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


def open_browser_later(url: str, delay: float = 1.2) -> None:
    """Open URL in the system default browser after a brief delay."""
    def _worker():
        time.sleep(delay)
        try:
            webbrowser.open(url)
        except Exception:
            pass

    threading.Thread(target=_worker, daemon=True).start()
