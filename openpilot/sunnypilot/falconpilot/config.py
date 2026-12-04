from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
from typing import Any

CONFIG_PATH = Path(os.getenv("FALCONPILOT_CONFIG_PATH", "/data/falconpilot_config.json"))
DEFAULT_CURVE_MODE = "jp_std"


@dataclass(frozen=True)
class CurveProfile:
  mode: str
  # SCC-M (map_controller.py)
  target_jerk: float
  target_offset: float
  # SCC-V (vision_controller.py)
  entering_pred_lat_acc_th: float
  abort_entering_pred_lat_acc_th: float
  a_lat_reg_max: float

  def to_dict(self) -> dict[str, Any]:
    return {
      "mode": self.mode,
      "target_jerk": self.target_jerk,
      "target_offset": self.target_offset,
      "entering_pred_lat_acc_th": self.entering_pred_lat_acc_th,
      "abort_entering_pred_lat_acc_th": self.abort_entering_pred_lat_acc_th,
      "a_lat_reg_max": self.a_lat_reg_max,
    }


CURVE_PROFILES: dict[str, CurveProfile] = {
  "stock": CurveProfile(
    mode="stock",
    target_jerk=-0.6,
    target_offset=1.0,
    entering_pred_lat_acc_th=1.3,
    abort_entering_pred_lat_acc_th=1.1,
    a_lat_reg_max=2.0,
  ),
  "jp_std": CurveProfile(
    mode="jp_std",
    target_jerk=-0.45,
    target_offset=2.0,
    entering_pred_lat_acc_th=1.0,
    abort_entering_pred_lat_acc_th=0.8,
    a_lat_reg_max=1.65,
  ),
  "gentle": CurveProfile(
    mode="gentle",
    target_jerk=-0.35,
    target_offset=2.8,
    entering_pred_lat_acc_th=0.85,
    abort_entering_pred_lat_acc_th=0.65,
    a_lat_reg_max=1.4,
  ),
}

_cache_key: tuple[str, int, int] | None = None
_cache_data: dict[str, Any] = {}


def get_config_path() -> Path:
  return Path(os.getenv("FALCONPILOT_CONFIG_PATH", str(CONFIG_PATH)))


def load_falconpilot_config(path: Path | None = None) -> dict[str, Any]:
  """Load Falcon Pilot JSON config with stat-based caching. Never raises."""
  global _cache_key, _cache_data
  cfg_path = path or get_config_path()
  try:
    st = cfg_path.stat()
    key = (str(cfg_path), st.st_mtime_ns, st.st_size)
    if key == _cache_key:
      return _cache_data
    raw = json.loads(cfg_path.read_text(encoding="utf-8"))
    if isinstance(raw, dict):
      _cache_key = key
      _cache_data = raw
      return _cache_data
  except FileNotFoundError:
    _cache_key = None
    _cache_data = {}
  except Exception:
    # Keep last known good config or empty fallback on transient/corrupt read
    pass
  return _cache_data


def get_curve_profile(path: Path | None = None) -> CurveProfile:
  cfg = load_falconpilot_config(path)
  curve = cfg.get("curve") if isinstance(cfg, dict) else None
  mode = curve.get("mode") if isinstance(curve, dict) else None
  if isinstance(mode, str) and mode in CURVE_PROFILES:
    return CURVE_PROFILES[mode]
  return CURVE_PROFILES[DEFAULT_CURVE_MODE]
