import sys
import os
import subprocess
import threading
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass

import pystray
from pystray import MenuItem as item
from PIL import Image, ImageDraw

if getattr(sys, 'frozen', False):
    # Jika berjalan sebagai .exe hasil PyInstaller
    application_path = os.path.dirname(sys.executable)
else:
    # Jika berjalan sebagai script Python biasa
    application_path = os.path.dirname(os.path.abspath(__file__))

CONFIG_PATH = os.path.join(application_path, "config.txt")



# ---------------------------------------------------------------------------
# Ping helper — subprocess ping.exe (proven reliable on Windows, hidden window)
# ---------------------------------------------------------------------------

def ping_once(host: str, timeout_ms: int) -> bool:
    """
    Send one ICMP echo via Windows ping.exe.
    Window is hidden (CREATE_NO_WINDOW) — no visible console footprint.
    """
    try:
        result = subprocess.run(
            ["ping", "-n", "1", "-w", str(timeout_ms), host],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
            timeout=(timeout_ms / 1000) + 1,
            check=False,
        )
        return result.returncode == 0
    except Exception:
        return False





# ---------------------------------------------------------------------------
# Config helpers
# ---------------------------------------------------------------------------

def parse_config(path: str) -> dict:
    cfg: dict = {}
    if not os.path.exists(path):
        return cfg
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            cfg[k.strip().lower()] = v.strip()
    return cfg


def cfg_get_int(cfg: dict, key: str, default: int) -> int:
    try:
        return int(cfg.get(key.lower(), str(default)))
    except Exception:
        return default


def cfg_get_float(cfg: dict, key: str, default: float) -> float:
    try:
        return float(cfg.get(key.lower(), str(default)))
    except Exception:
        return default


def cfg_get_targets(cfg: dict, key: str, default: list) -> list:
    raw = cfg.get(key.lower(), "")
    if not raw.strip():
        return default
    parts = [p.strip() for p in raw.split(",")]
    return [p for p in parts if p]


# ---------------------------------------------------------------------------
# Icon drawing
# ---------------------------------------------------------------------------

def make_icon(color_rgb: tuple, size: int = 64) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    pad = max(3, size // 10)
    draw.ellipse(
        (pad, pad, size - pad, size - pad),
        fill=color_rgb,
        outline=(30, 30, 30, 255),
        width=max(2, size // 20),
    )
    return img


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class Settings:
    targets: list
    ping_interval_sec: float
    ping_timeout_ms: int
    loss_window_sec: int
    intermittent_loss_threshold: float
    icon_size: int
    config_reload_sec: float


class HostState:
    __slots__ = ("host", "events")

    def __init__(self, host: str):
        self.host = host
        self.events: deque = deque()

    def add_result(self, ts: float, ok: bool) -> None:
        self.events.append((ts, ok))

    def prune(self, now: float, window_sec: int) -> None:
        cutoff = now - window_sec
        while self.events and self.events[0][0] < cutoff:
            self.events.popleft()

    def loss_stats(self) -> tuple:
        total = len(self.events)
        if total == 0:
            return (0, 0, 0.0)
        fails = sum(1 for _, ok in self.events if not ok)
        return (fails, total, fails / total)


# ---------------------------------------------------------------------------
# Main application
# ---------------------------------------------------------------------------

class PingTrayMonitor:
    def __init__(self):
        self.stop_event = threading.Event()

        self.settings = self.load_settings()
        self.host_states: dict = {h: HostState(h) for h in self.settings.targets}
        self._config_mtime: float = (
            os.path.getmtime(CONFIG_PATH) if os.path.exists(CONFIG_PATH) else 0.0
        )

        # Track last displayed state to avoid redundant tray redraws
        self._last_status: str = ""
        self._last_tooltip: str = ""

        self.build_icons()

        self.icon = pystray.Icon(
            "PingMonitor",
            self.icon_gray,
            "Ping Monitor (starting...)",
            menu=pystray.Menu(
                item("Reload config", self.on_reload),
                item("Exit", self.on_exit),
            ),
        )

    # -----------------------------------------------------------------------
    def build_icons(self) -> None:
        s = self.settings.icon_size
        self.icon_gray   = make_icon((140, 140, 140, 255), s)
        self.icon_green  = make_icon((0, 200, 0, 255), s)
        self.icon_orange = make_icon((255, 165, 0, 255), s)
        self.icon_red    = make_icon((220, 0, 0, 255), s)

    # -----------------------------------------------------------------------
    def load_settings(self) -> Settings:
        cfg = parse_config(CONFIG_PATH)

        targets                   = cfg_get_targets(cfg, "targets", default=["8.8.8.8"])
        ping_interval_sec         = cfg_get_float(cfg, "ping_interval_sec", 1.0)
        ping_timeout_ms           = cfg_get_int(cfg, "ping_timeout_ms", 1000)
        loss_window_sec           = cfg_get_int(cfg, "loss_window_sec", 60)
        intermittent_loss_threshold = cfg_get_float(cfg, "intermittent_loss_threshold", 0.10)
        icon_size                 = cfg_get_int(cfg, "icon_size", 64)
        config_reload_sec         = cfg_get_float(cfg, "config_reload_sec", 3.0)

        # guardrails
        if ping_interval_sec <= 0:
            ping_interval_sec = 1.0
        if loss_window_sec < 10:
            loss_window_sec = 10
        intermittent_loss_threshold = max(0.0, min(1.0, intermittent_loss_threshold))
        if icon_size < 16:
            icon_size = 16
        if config_reload_sec <= 0:
            config_reload_sec = 3.0

        return Settings(
            targets=targets,
            ping_interval_sec=ping_interval_sec,
            ping_timeout_ms=ping_timeout_ms,
            loss_window_sec=loss_window_sec,
            intermittent_loss_threshold=intermittent_loss_threshold,
            icon_size=icon_size,
            config_reload_sec=config_reload_sec,
        )

    # -----------------------------------------------------------------------
    def apply_settings(self, new_settings: Settings) -> None:
        old_targets = set(self.settings.targets)
        new_targets = set(new_settings.targets)
        for h in (old_targets - new_targets):
            self.host_states.pop(h, None)
        for h in (new_targets - old_targets):
            self.host_states[h] = HostState(h)
        size_changed = new_settings.icon_size != self.settings.icon_size
        self.settings = new_settings
        if size_changed:
            self.build_icons()

    # -----------------------------------------------------------------------
    def reload_config(self, force: bool = False) -> None:
        try:
            mtime = os.path.getmtime(CONFIG_PATH) if os.path.exists(CONFIG_PATH) else 0.0
            if not force and mtime <= self._config_mtime:
                return
            self._config_mtime = mtime
            self.apply_settings(self.load_settings())
        except Exception:
            pass

    # -----------------------------------------------------------------------
    def on_exit(self, icon, _item) -> None:
        self.stop_event.set()
        icon.stop()

    def on_reload(self, icon, _item) -> None:
        self.reload_config(force=True)

    # -----------------------------------------------------------------------
    def _ping_all_parallel(self, now: float) -> None:
        """Ping all hosts concurrently — total wait = slowest host, not sum."""
        hosts = list(self.host_states.keys())
        timeout_ms = self.settings.ping_timeout_ms

        def do_ping(host: str):
            return host, ping_once(host, timeout_ms)

        max_workers = max(1, len(hosts))
        with ThreadPoolExecutor(max_workers=max_workers) as pool:
            futures = {pool.submit(do_ping, h): h for h in hosts}
            for fut in as_completed(futures):
                try:
                    host, ok = fut.result()
                    self.host_states[host].add_result(now, ok)
                except Exception:
                    pass

    # -----------------------------------------------------------------------
    def evaluate_overall(self, now: float) -> tuple:
        any_rto = False
        any_inter = False
        parts = []

        for host, st in self.host_states.items():
            st.prune(now, self.settings.loss_window_sec)
            fails, total, loss_rate = st.loss_stats()

            if total > 0 and loss_rate >= 1.0:
                any_rto = True
                tag = "RTO"
            elif total > 0 and loss_rate > self.settings.intermittent_loss_threshold:
                any_inter = True
                tag = "INT"
            else:
                tag = "OK"

            parts.append(f"{host}:{tag} loss={loss_rate*100:.0f}% ({fails}/{total})")

        if any_rto:
            overall = "RTO"
        elif any_inter:
            overall = "INTERMITTENT"
        else:
            overall = "UP"

        tooltip = f"Ping Monitor: {overall}\n" + "\n".join(parts)
        return overall, tooltip

    # -----------------------------------------------------------------------
    def set_icon(self, status: str, tooltip: str) -> None:
        """Only update tray if something actually changed (skip redundant redraws)."""
        if status == self._last_status and tooltip == self._last_tooltip:
            return
        self._last_status = status
        self._last_tooltip = tooltip

        if status == "UP":
            self.icon.icon = self.icon_green
        elif status == "INTERMITTENT":
            self.icon.icon = self.icon_orange
        elif status == "RTO":
            self.icon.icon = self.icon_red
        else:
            self.icon.icon = self.icon_gray
        self.icon.title = tooltip

    # -----------------------------------------------------------------------
    def ping_loop(self) -> None:
        next_config_check = 0.0

        while not self.stop_event.is_set():
            loop_start = time.monotonic()   # monotonic for accurate sleep calc
            now = time.time()

            if now >= next_config_check:
                self.reload_config(force=False)
                next_config_check = now + self.settings.config_reload_sec

            self._ping_all_parallel(now)

            overall, tooltip = self.evaluate_overall(now)
            self.set_icon(overall, tooltip)

            # Sleep only for the REMAINING time in the interval
            # so the actual cadence matches ping_interval_sec regardless of ping latency
            elapsed = time.monotonic() - loop_start
            sleep_time = max(0.0, self.settings.ping_interval_sec - elapsed)
            if sleep_time > 0:
                self.stop_event.wait(sleep_time)   # interruptible sleep

    # -----------------------------------------------------------------------
    def run(self) -> None:
        t = threading.Thread(target=self.ping_loop, daemon=True)
        t.start()
        self.icon.run()


# ---------------------------------------------------------------------------

if __name__ == "__main__":
    PingTrayMonitor().run()