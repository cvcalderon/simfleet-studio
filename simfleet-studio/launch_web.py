from __future__ import annotations

import ctypes
import json
import os
import socket
import sys
import threading
import time
import traceback
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path


HOST = os.environ.get("SIMFLEET_STUDIO_HOST", "127.0.0.1")
PORT = int(os.environ.get("SIMFLEET_STUDIO_PORT", "8765"))


def open_browser() -> None:
    webbrowser.open(f"http://{HOST}:{PORT}")


def existing_instance_is_running() -> bool:
    try:
        with urllib.request.urlopen(
            f"http://{HOST}:{PORT}/api/health",
            timeout=0.8,
        ) as response:
            payload = json.load(response)
    except (OSError, ValueError, urllib.error.URLError):
        return False
    return isinstance(payload, dict) and (
        payload.get("status") == "ok"
        and payload.get("application") == "simfleet-studio"
    )


def port_is_in_use() -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.5)
        return probe.connect_ex((HOST, PORT)) == 0


def startup_log_path() -> Path:
    data_override = os.environ.get("SIMFLEET_WEB_DATA")
    if data_override:
        directory = Path(data_override)
    else:
        directory = (
            Path(os.environ.get("LOCALAPPDATA", Path.home()))
            / "SimFleet Studio"
            / "data"
        )
    directory.mkdir(parents=True, exist_ok=True)
    return directory / "startup-error.log"


def report_startup_error(error: BaseException) -> None:
    log_path = startup_log_path()
    log_path.write_text(traceback.format_exc(), encoding="utf-8")
    message = (
        "Multi-Agent Simulator could not start.\n\n"
        f"{error}\n\n"
        f"Details were written to:\n{log_path}"
    )
    try:
        ctypes.windll.user32.MessageBoxW(0, message, "Multi-Agent Simulator", 0x10)
    except (AttributeError, OSError):
        pass


def main() -> None:
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")

    if existing_instance_is_running():
        if os.environ.get("SIMFLEET_STUDIO_NO_BROWSER") != "1":
            open_browser()
        return
    if port_is_in_use():
        raise RuntimeError(
            f"Port {PORT} is already being used by another application."
        )

    import certifi
    import uvicorn

    from simfleet_web.desktop import desktop_sessions
    from simfleet_web.api import app

    certificate_bundle = certifi.where()
    os.environ.setdefault("SSL_CERT_FILE", certificate_bundle)
    os.environ.setdefault("REQUESTS_CA_BUNDLE", certificate_bundle)
    desktop_sessions.enable()

    config = uvicorn.Config(app, host=HOST, port=PORT, reload=False)
    server = uvicorn.Server(config)

    def watch_browser_sessions() -> None:
        while not server.should_exit:
            time.sleep(0.5)
            if desktop_sessions.should_shutdown():
                server.should_exit = True
                return

    threading.Thread(target=watch_browser_sessions, daemon=True).start()
    if os.environ.get("SIMFLEET_STUDIO_NO_BROWSER") != "1":
        threading.Timer(1.2, open_browser).start()
    server.run()


if __name__ == "__main__":
    try:
        main()
    except BaseException as exc:
        report_startup_error(exc)
        if not getattr(sys, "frozen", False):
            raise
