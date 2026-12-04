#!/usr/bin/env python3
import json
import os
import signal
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

try:
  from openpilot.sunnypilot.falconpilot.config import get_curve_profile
except Exception:
  from config import get_curve_profile  # type: ignore

HOST = os.getenv("FALCONPILOT_API_HOST", "0.0.0.0")
PORT = int(os.getenv("FALCONPILOT_API_PORT", "8765"))
CONFIG_PATH = Path(os.getenv("FALCONPILOT_CONFIG_PATH", "/data/falconpilot_config.json"))
UI_HTML_PATH = Path(__file__).with_name("index.html")


def _get_params():
  try:
    from openpilot.common.params import Params
    return Params()
  except Exception:
    return None


def _is_onroad() -> bool:
  params = _get_params()
  if params is None:
    return False
  try:
    return bool(params.get_bool("IsOnroad"))
  except Exception:
    return False


def _get_git_branch() -> str:
  params = _get_params()
  if params is not None:
    try:
      b = params.get("GitBranch")
      if b:
        return b.decode("utf-8", errors="ignore") if isinstance(b, bytes) else str(b)
    except Exception:
      pass
  return "unknown"


def _load_config() -> dict[str, Any]:
  if CONFIG_PATH.exists():
    try:
      return json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
      pass
  return {}


def _save_config(data: dict[str, Any]) -> None:
  CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
  tmp_path = CONFIG_PATH.with_suffix(".tmp")
  tmp_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
  tmp_path.replace(CONFIG_PATH)


class ReusableThreadingHTTPServer(ThreadingHTTPServer):
  allow_reuse_address = True
  daemon_threads = True


class FalconPilotHandler(BaseHTTPRequestHandler):
  def log_message(self, format: str, *args: Any) -> None:
    # Keep logs quiet during normal operation to avoid unnecessary I/O on Comma 4
    return

  def _send_cors_headers(self) -> None:
    self.send_header("Access-Control-Allow-Origin", "*")
    self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
    self.send_header("Access-Control-Allow-Headers", "Content-Type")

  def _send_json(self, code: int, payload: dict[str, Any]) -> None:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    self.send_response(code)
    self._send_cors_headers()
    self.send_header("Content-Type", "application/json; charset=utf-8")
    self.send_header("Content-Length", str(len(body)))
    self.end_headers()
    self.wfile.write(body)

  def _send_html(self, code: int, html_bytes: bytes) -> None:
    self.send_response(code)
    self._send_cors_headers()
    self.send_header("Content-Type", "text/html; charset=utf-8")
    self.send_header("Content-Length", str(len(html_bytes)))
    self.end_headers()
    self.wfile.write(html_bytes)

  def _read_json_body(self) -> dict[str, Any]:
    length = int(self.headers.get("Content-Length", "0"))
    if length <= 0:
      return {}
    raw = self.rfile.read(min(length, 1024 * 1024))
    return json.loads(raw.decode("utf-8"))

  def do_OPTIONS(self) -> None:
    self.send_response(204)
    self._send_cors_headers()
    self.end_headers()

  def do_GET(self) -> None:
    path = self.path.split("?", 1)[0]

    if path in ("/", "/index.html"):
      if UI_HTML_PATH.exists():
        self._send_html(200, UI_HTML_PATH.read_bytes())
      else:
        self._send_json(200, {"status": "ok", "service": "falconpilot_api", "ui": "not_found"})
      return

    if path == "/health":
      self._send_json(200, {"status": "ok", "service": "falconpilot_api", "port": PORT})
      return

    if path == "/api/status":
      self._send_json(200, {
        "status": "ok",
        "service": "falconpilot_api",
        "port": PORT,
        "onroad": _is_onroad(),
        "branch": _get_git_branch(),
        "config_exists": CONFIG_PATH.exists(),
        "curve_profile": get_curve_profile(CONFIG_PATH).to_dict(),
      })
      return

    if path == "/api/config":
      self._send_json(200, {
        "status": "ok",
        "config": _load_config(),
        "curve_profile": get_curve_profile(CONFIG_PATH).to_dict(),
      })
      return

    self._send_json(404, {"status": "error", "error": "not_found"})

  def do_POST(self) -> None:
    path = self.path.split("?", 1)[0]

    if _is_onroad():
      self._send_json(409, {"status": "error", "error": "vehicle_is_onroad"})
      return

    if path == "/api/config":
      try:
        payload = self._read_json_body()
        if not isinstance(payload, dict):
          raise ValueError("JSON object required")
        _save_config(payload)
        self._send_json(200, {
          "status": "ok",
          "saved_to": str(CONFIG_PATH),
          "config": payload,
          "curve_profile": get_curve_profile(CONFIG_PATH).to_dict(),
        })
      except Exception as e:
        self._send_json(400, {"status": "error", "error": str(e)})
      return

    if path == "/api/sync":
      try:
        # Trigger sunnypilot's built-in updater check safely (offroad only)
        subprocess.run(["pkill", "-SIGUSR1", "-f", "openpilot.system.updated.updated"], check=False)
        self._send_json(200, {"status": "ok", "action": "updater_check_triggered"})
      except Exception as e:
        self._send_json(500, {"status": "error", "error": str(e)})
      return

    if path == "/api/reboot":
      params = _get_params()
      if params is None:
        self._send_json(503, {"status": "error", "error": "params_unavailable"})
        return
      try:
        params.put_bool("DoReboot", True)
        self._send_json(200, {"status": "ok", "action": "reboot_scheduled"})
      except Exception as e:
        self._send_json(500, {"status": "error", "error": str(e)})
      return

    self._send_json(404, {"status": "error", "error": "not_found"})


def main() -> None:
  server = ReusableThreadingHTTPServer((HOST, PORT), FalconPilotHandler)

  def _handle_signal(signum: int, frame: Any) -> None:
    threading.Thread(target=server.shutdown, daemon=True).start()

  signal.signal(signal.SIGINT, _handle_signal)
  signal.signal(signal.SIGTERM, _handle_signal)

  try:
    server.serve_forever(poll_interval=0.5)
  finally:
    server.server_close()


if __name__ == "__main__":
  main()
