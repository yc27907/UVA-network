"""Pure-Python 3-state flight safety state machine (decoupled from ROS 2 for easy testing).

Implements Stage Report 2 Section 3.4:
  - NORMAL:          horizontal speed <= 3.0 m/s, accepts verified external waypoints
  - ALERT:           entered on ROUTE_SWITCH or >= 3 rejections in 5.0 s window;
                     horizontal speed <= 1.5 m/s, pauses new external waypoints;
                     recovers to NORMAL after 5.0 s without new anomalies & valid 1 Hz heartbeat
  - ISOLATED_RETURN: latched on >= 5.0 s heartbeat timeout or DUAL_LINK_DOWN;
                     blocks all wireless input, returns at cruise altitude (z = -2.5 m)
                     to start point (home_x, home_y), then triggers NAV_LAND;
                     cannot unlock until landed & disarmed + explicit local reset.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from enum import Enum
import math
from typing import Optional


class SafetyState(str, Enum):
    NORMAL = "NORMAL"
    ALERT = "ALERT"
    ISOLATED_RETURN = "ISOLATED_RETURN"


@dataclass
class SafetyConfig:
    normal_max_speed_mps: float = 3.0
    alert_max_speed_mps: float = 1.5
    alert_reject_window_s: float = 5.0
    alert_reject_threshold: int = 3
    alert_recovery_clean_s: float = 5.0
    return_timeout_s: float = 5.0
    cruise_altitude_m: float = 2.5
    arrival_pos_tol_m: float = 0.5
    arrival_vel_tol_mps: float = 0.3


@dataclass(frozen=True)
class GuidanceOutput:
    state: SafetyState
    speed_limit_mps: float
    target_ned: tuple[float, float, float]
    step_setpoint_ned: tuple[float, float, float]
    command_vel_ned: tuple[float, float, float]
    request_land: bool
    latched: bool


class SafetyStateMachine:
    def __init__(
        self,
        config: Optional[SafetyConfig] = None,
        home_ned: tuple[float, float, float] = (0.0, 0.0, 0.0),
    ):
        self.cfg = config or SafetyConfig()
        self.home_xy = (float(home_ned[0]), float(home_ned[1]))
        self.cruise_z_ned = -abs(self.cfg.cruise_altitude_m)

        self.state: SafetyState = SafetyState.NORMAL
        self.latched: bool = False
        self.return_land_triggered: bool = False
        self.last_transition_reason: str = "INIT"

        self._active_target_ned: tuple[float, float, float] = (
            self.home_xy[0],
            self.home_xy[1],
            self.cruise_z_ned,
        )
        self._last_auth_hb_t: Optional[float] = None
        self._last_anomaly_t: Optional[float] = None
        self._reject_timestamps: deque[float] = deque()
        self.total_reject_count: int = 0
        self.total_accepted_waypoints: int = 0

    def set_home_position(self, x_ned: float, y_ned: float) -> None:
        self.home_xy = (float(x_ned), float(y_ned))
        self._active_target_ned = (self.home_xy[0], self.home_xy[1], self.cruise_z_ned)

    @property
    def active_target_ned(self) -> tuple[float, float, float]:
        return self._active_target_ned

    @property
    def speed_limit_mps(self) -> float:
        if self.state == SafetyState.ALERT:
            return self.cfg.alert_max_speed_mps
        return self.cfg.normal_max_speed_mps

    def heartbeat_age_s(self, now_s: float) -> Optional[float]:
        """Seconds elapsed since the last accepted signed confirmation frame."""
        if self._last_auth_hb_t is None:
            return None
        return max(0.0, now_s - self._last_auth_hb_t)

    def active_rejects_in_window(self, now_s: float) -> int:
        """Number of rejected frames inside the current alert sliding window."""
        self._prune_reject_window(now_s)
        return len(self._reject_timestamps)

    def force_reset_for_demo(self) -> None:
        """Reset state machine strictly for starting a brand-new demo/simulation session."""
        self.state = SafetyState.NORMAL
        self.latched = False
        self.return_land_triggered = False
        self.last_transition_reason = "DEMO_SESSION_START"
        self._active_target_ned = (self.home_xy[0], self.home_xy[1], self.cruise_z_ned)
        self._last_auth_hb_t = None
        self._last_anomaly_t = None
        self._reject_timestamps.clear()
        self.total_reject_count = 0
        self.total_accepted_waypoints = 0

    def _prune_reject_window(self, now_s: float) -> None:
        cutoff = now_s - self.cfg.alert_reject_window_s
        while self._reject_timestamps and self._reject_timestamps[0] < cutoff:
            self._reject_timestamps.popleft()

    def _latch_isolated_return(self, reason: str) -> None:
        self.state = SafetyState.ISOLATED_RETURN
        self.latched = True
        self.last_transition_reason = reason
        # Return at cruise altitude directly above start point (home_x, home_y)
        self._active_target_ned = (self.home_xy[0], self.home_xy[1], self.cruise_z_ned)

    def _check_timeout(self, now_s: float) -> bool:
        """Enforce highest-priority 5.0 s confirmation timeout before any state/event update."""
        if not self.latched and self._last_auth_hb_t is not None:
            if (now_s - self._last_auth_hb_t) >= self.cfg.return_timeout_s:
                self._latch_isolated_return("AUTH_HEARTBEAT_TIMEOUT")
                return True
        return self.latched

    def on_auth_heartbeat(self, now_s: float) -> bool:
        """Process a verified 1 Hz signed ground-station confirmation frame.

        Returns False if already timed out or latched in ISOLATED_RETURN (cannot unlock mid-flight).
        """
        if self._check_timeout(now_s):
            return False
        self._last_auth_hb_t = now_s
        return True

    def on_verified_waypoint(self, now_s: float, x_ned: float, y_ned: float, z_ned: float) -> bool:
        """Accept an authenticated waypoint only when confirmed, unlatched, NORMAL, and finite."""
        if self._check_timeout(now_s):
            return False
        if self._last_auth_hb_t is None or self.state != SafetyState.NORMAL:
            return False
        fx, fy, fz = float(x_ned), float(y_ned), float(z_ned)
        if not (math.isfinite(fx) and math.isfinite(fy) and math.isfinite(fz)):
            return False
        self._active_target_ned = (fx, fy, fz)
        self.total_accepted_waypoints += 1
        return True

    def on_signature_reject(self, now_s: float, reason: str = "REJECT") -> None:
        """Record a rejected control frame; >= 3 within 5 s triggers ALERT."""
        self.total_reject_count += 1
        if self._check_timeout(now_s):
            return
        self._last_anomaly_t = now_s
        self._reject_timestamps.append(now_s)
        self._prune_reject_window(now_s)
        if self.state == SafetyState.NORMAL and len(self._reject_timestamps) >= self.cfg.alert_reject_threshold:
            self.state = SafetyState.ALERT
            self.last_transition_reason = f"REJECT_BURST({reason})"

    def on_route_switch(self, now_s: float) -> None:
        """Handle network-layer primary->backup relay switch event."""
        if self._check_timeout(now_s):
            return
        self._last_anomaly_t = now_s
        if self.state == SafetyState.NORMAL:
            self.state = SafetyState.ALERT
            self.last_transition_reason = "ROUTE_SWITCH"

    def on_dual_link_down(self, now_s: float) -> None:
        """Handle network-layer dual-corridor link loss event (immediate latch)."""
        if not self.latched:
            self._latch_isolated_return("DUAL_LINK_DOWN")

    def reset_after_disarm(self, landed: bool, armed: bool) -> bool:
        """Explicit local reset allowed ONLY when latched AND landed AND disarmed."""
        if not self.latched:
            return False
        if landed and not armed:
            self.state = SafetyState.NORMAL
            self.latched = False
            self.return_land_triggered = False
            self._reject_timestamps.clear()
            self._last_anomaly_t = None
            self._last_auth_hb_t = None
            self.last_transition_reason = "LOCAL_RESET_AFTER_DISARM"
            return True
        return False

    def step(
        self,
        now_s: float,
        dt_s: float,
        current_pos_ned: tuple[float, float, float],
        current_vel_ned: tuple[float, float, float],
    ) -> GuidanceOutput:
        """Evaluate timeout/recovery transitions and produce velocity-clamped NED guidance."""
        self._prune_reject_window(now_s)

        # 1. Timeout takes strict precedence over recovery
        self._check_timeout(now_s)

        # 2. ALERT -> NORMAL recovery after 5.0 s clean window with valid heartbeat
        if not self.latched and self.state == SafetyState.ALERT:
            hb_ok = self._last_auth_hb_t is not None and (now_s - self._last_auth_hb_t) < self.cfg.return_timeout_s
            clean_ok = self._last_anomaly_t is not None and (now_s - self._last_anomaly_t) >= self.cfg.alert_recovery_clean_s
            if hb_ok and clean_ok and len(self._reject_timestamps) == 0:
                self.state = SafetyState.NORMAL
                self.last_transition_reason = "CLEAN_RECOVERY"

        # 3. Check return-home arrival in ISOLATED_RETURN before triggering Land
        request_land = False
        if self.state == SafetyState.ISOLATED_RETURN:
            self._active_target_ned = (self.home_xy[0], self.home_xy[1], self.cruise_z_ned)
            dx_h = self.home_xy[0] - current_pos_ned[0]
            dy_h = self.home_xy[1] - current_pos_ned[1]
            dz_h = self.cruise_z_ned - current_pos_ned[2]
            dist_3d = math.sqrt(dx_h * dx_h + dy_h * dy_h + dz_h * dz_h)
            speed_3d = math.sqrt(
                current_vel_ned[0] ** 2 + current_vel_ned[1] ** 2 + current_vel_ned[2] ** 2
            )
            if dist_3d <= self.cfg.arrival_pos_tol_m and speed_3d <= self.cfg.arrival_vel_tol_mps:
                self.return_land_triggered = True
            request_land = self.return_land_triggered

        # 4. Velocity-clamped smooth position guidance toward _active_target_ned
        tx, ty, tz = self._active_target_ned
        cx, cy, cz = current_pos_ned
        dx, dy, dz = tx - cx, ty - cy, tz - cz
        horiz_dist = math.hypot(dx, dy)
        v_cap = self.speed_limit_mps

        if horiz_dist > 1e-4:
            # Smooth proportional braking inside 1.5 m to avoid overshoot
            desired_horiz_speed = min(v_cap, max(0.0, horiz_dist * 1.2))
            vx = desired_horiz_speed * (dx / horiz_dist)
            vy = desired_horiz_speed * (dy / horiz_dist)
        else:
            vx, vy = 0.0, 0.0

        vz = max(-1.0, min(1.0, dz * 1.0))

        # Step setpoint clamped by speed limit * dt
        step_x = cx + vx * dt_s if horiz_dist > abs(vx * dt_s) else tx
        step_y = cy + vy * dt_s if horiz_dist > abs(vy * dt_s) else ty
        step_z = cz + vz * dt_s if abs(dz) > abs(vz * dt_s) else tz

        return GuidanceOutput(
            state=self.state,
            speed_limit_mps=v_cap,
            target_ned=self._active_target_ned,
            step_setpoint_ned=(step_x, step_y, step_z),
            command_vel_ned=(vx, vy, vz),
            request_land=request_land,
            latched=self.latched,
        )
