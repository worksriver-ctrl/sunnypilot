from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
from typing import Any

CONFIG_PATH = Path(os.getenv("FALCONPILOT_CONFIG_PATH", "/data/falconpilot_config.json"))
DEFAULT_CURVE_MODE = "jp_std"
DEFAULT_TL_CAUTION = "cautious"
DEFAULT_JERK_SMOOTH = "soft"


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


@dataclass(frozen=True)
class TrafficLightProfile:
  caution: str
  enabled: bool
  slow_down_dist_scale: float
  slow_down_prob_mult: float
  emergency_urgency_th: float
  green_smooth_launch: bool

  def to_dict(self) -> dict[str, Any]:
    return {
      "caution": self.caution,
      "enabled": self.enabled,
      "slow_down_dist_scale": self.slow_down_dist_scale,
      "slow_down_prob_mult": self.slow_down_prob_mult,
      "emergency_urgency_th": self.emergency_urgency_th,
      "green_smooth_launch": self.green_smooth_launch,
    }


@dataclass(frozen=True)
class StopSmoothProfile:
  jerk_smooth: str
  enabled: bool
  low_speed_v_max: float          # m/s (~10 km/h = 2.8 m/s)
  min_decel_at_stop: float        # m/s^2 soft decel floor near 0 m/s
  min_decel_at_entry: float       # m/s^2 soft decel floor at low_speed_v_max
  max_decel_step: float           # max negative accel change per 0.05s step
  emergency_bypass_accel: float   # bypass smoothing if target <= this (emergency brake)

  def to_dict(self) -> dict[str, Any]:
    return {
      "jerk_smooth": self.jerk_smooth,
      "enabled": self.enabled,
      "low_speed_v_max": self.low_speed_v_max,
      "min_decel_at_stop": self.min_decel_at_stop,
      "min_decel_at_entry": self.min_decel_at_entry,
      "max_decel_step": self.max_decel_step,
      "emergency_bypass_accel": self.emergency_bypass_accel,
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

_TL_BASE_PROFILES: dict[str, tuple[float, float, float]] = {
  # caution: (slow_down_dist_scale, slow_down_prob_mult, emergency_urgency_th)
  "standard": (1.0, 0.80, 0.70),
  "cautious": (1.18, 0.62, 0.58),
  "strict": (1.35, 0.48, 0.48),
}

_STOP_SMOOTH_PROFILES: dict[str, StopSmoothProfile] = {
  "normal": StopSmoothProfile(
    jerk_smooth="normal",
    enabled=False,
    low_speed_v_max=2.8,
    min_decel_at_stop=-3.5,
    min_decel_at_entry=-3.5,
    max_decel_step=9.9,
    emergency_bypass_accel=-2.2,
  ),
  "soft": StopSmoothProfile(
    jerk_smooth="soft",
    enabled=True,
    low_speed_v_max=2.8,
    min_decel_at_stop=-1.15,
    min_decel_at_entry=-2.0,
    max_decel_step=0.06,
    emergency_bypass_accel=-2.2,
  ),
  "extra_soft": StopSmoothProfile(
    jerk_smooth="extra_soft",
    enabled=True,
    low_speed_v_max=2.8,
    min_decel_at_stop=-0.85,
    min_decel_at_entry=-1.7,
    max_decel_step=0.04,
    emergency_bypass_accel=-2.2,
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


def get_traffic_light_profile(path: Path | None = None) -> TrafficLightProfile:
  cfg = load_falconpilot_config(path)
  tl = cfg.get("traffic_light") if isinstance(cfg, dict) else None
  enabled = bool(tl.get("enabled", True)) if isinstance(tl, dict) else True
  caution = tl.get("caution") if isinstance(tl, dict) else None
  if not isinstance(caution, str) or caution not in _TL_BASE_PROFILES:
    caution = DEFAULT_TL_CAUTION
  green_smooth = bool(tl.get("green_smooth_launch", True)) if isinstance(tl, dict) else True

  if not enabled:
    scale, prob_mult, urg_th = _TL_BASE_PROFILES["standard"]
    return TrafficLightProfile(
      caution="standard",
      enabled=False,
      slow_down_dist_scale=scale,
      slow_down_prob_mult=prob_mult,
      emergency_urgency_th=urg_th,
      green_smooth_launch=False,
    )

  scale, prob_mult, urg_th = _TL_BASE_PROFILES[caution]
  return TrafficLightProfile(
    caution=caution,
    enabled=True,
    slow_down_dist_scale=scale,
    slow_down_prob_mult=prob_mult,
    emergency_urgency_th=urg_th,
    green_smooth_launch=green_smooth,
  )


def get_stop_smooth_profile(path: Path | None = None) -> StopSmoothProfile:
  cfg = load_falconpilot_config(path)
  sl = cfg.get("stop_line") if isinstance(cfg, dict) else None
  enabled = bool(sl.get("enabled", True)) if isinstance(sl, dict) else True
  mode = sl.get("jerk_smooth") if isinstance(sl, dict) else None
  if not enabled or not isinstance(mode, str) or mode not in _STOP_SMOOTH_PROFILES:
    if not enabled:
      return _STOP_SMOOTH_PROFILES["normal"]
    mode = DEFAULT_JERK_SMOOTH
  return _STOP_SMOOTH_PROFILES[mode]


def apply_low_speed_smoothing(
  output_a_target: float,
  prev_output_a_target: float,
  v_ego: float,
  fcw: bool = False,
  force_slow_decel: bool = False,
  path: Path | None = None,
) -> float:
  """Apply low-speed (<=10 km/h) stop jerk smoothing and gentle green-light launch.

  SAFETY: Never softens emergency braking (FCW, force_slow_decel, or hard decel <= emergency_bypass_accel).
  """
  if fcw or force_slow_decel:
    return output_a_target

  stop_p = get_stop_smooth_profile(path)
  if stop_p.enabled and output_a_target < 0.0 and v_ego < stop_p.low_speed_v_max:
    if output_a_target > stop_p.emergency_bypass_accel:
      ratio = max(0.0, min(1.0, v_ego / max(stop_p.low_speed_v_max, 0.1)))
      soft_floor = stop_p.min_decel_at_stop + (stop_p.min_decel_at_entry - stop_p.min_decel_at_stop) * ratio
      smoothed = max(output_a_target, soft_floor)
      if prev_output_a_target > smoothed:
        smoothed = max(smoothed, prev_output_a_target - stop_p.max_decel_step)
      return smoothed

  tl_p = get_traffic_light_profile(path)
  if tl_p.green_smooth_launch and output_a_target > 0.0 and v_ego < 3.5:
    ratio = max(0.0, min(1.0, v_ego / 3.5))
    max_launch_accel = 0.95 + (1.45 - 0.95) * ratio
    return min(output_a_target, max_launch_accel)

  return output_a_target
