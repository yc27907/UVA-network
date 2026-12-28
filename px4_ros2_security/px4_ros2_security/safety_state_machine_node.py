"""ROS 2 3-state safety controller interfacing with PX4 1.18 uXRCE-DDS topics.

Auto-detects PX4 1.18 suffixed topics (/fmu/out/vehicle_local_position_v1 vs unsuffixed),
streams 20 Hz OffboardControlMode + velocity-clamped TrajectorySetpoint, enforces
NORMAL / ALERT / ISOLATED_RETURN transitions, and triggers VEHICLE_CMD_NAV_LAND upon return.
"""

from __future__ import annotations

import csv
import json
import math
import os
import time
from typing import Optional

import rclpy
from rclpy.node import Node
from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy
from geometry_msgs.msg import PointStamped
from std_msgs.msg import String, UInt64

from px4_msgs.msg import (
    OffboardControlMode,
    TrajectorySetpoint,
    VehicleCommand,
    VehicleLocalPosition,
    VehicleStatus,
)

from px4_ros2_security.safety_logic import SafetyConfig, SafetyState, SafetyStateMachine


class SafetyStateMachineNode(Node):
    def __init__(self) -> None:
        super().__init__("safety_state_machine")

        self.declare_parameter("control_rate_hz", 20.0)
        self.declare_parameter("normal_max_speed_mps", 3.0)
        self.declare_parameter("alert_max_speed_mps", 1.5)
        self.declare_parameter("alert_reject_window_s", 5.0)
        self.declare_parameter("alert_reject_threshold", 3)
        self.declare_parameter("alert_recovery_clean_s", 5.0)
        self.declare_parameter("return_timeout_s", 5.0)
        self.declare_parameter("cruise_altitude_m", 2.5)
        self.declare_parameter("arrival_pos_tol_m", 0.5)
        self.declare_parameter("arrival_vel_tol_mps", 0.3)
        self.declare_parameter("csv_log_path", "/tmp/px4_security_flight_log.csv")
        self.declare_parameter("auto_arm_and_offboard", True)

        cfg = SafetyConfig(
            normal_max_speed_mps=float(self.get_parameter("normal_max_speed_mps").value),
            alert_max_speed_mps=float(self.get_parameter("alert_max_speed_mps").value),
            alert_reject_window_s=float(self.get_parameter("alert_reject_window_s").value),
            alert_reject_threshold=int(self.get_parameter("alert_reject_threshold").value),
            alert_recovery_clean_s=float(self.get_parameter("alert_recovery_clean_s").value),
            return_timeout_s=float(self.get_parameter("return_timeout_s").value),
            cruise_altitude_m=float(self.get_parameter("cruise_altitude_m").value),
            arrival_pos_tol_m=float(self.get_parameter("arrival_pos_tol_m").value),
            arrival_vel_tol_mps=float(self.get_parameter("arrival_vel_tol_mps").value),
        )
        self.sm = SafetyStateMachine(cfg)
        self.control_rate_hz = float(self.get_parameter("control_rate_hz").value)
        self.dt_s = 1.0 / self.control_rate_hz
        self.auto_arm_and_offboard = bool(self.get_parameter("auto_arm_and_offboard").value)

        px4_qos = QoSProfile(
            reliability=ReliabilityPolicy.BEST_EFFORT,
            durability=DurabilityPolicy.TRANSIENT_LOCAL,
            history=HistoryPolicy.KEEP_LAST,
            depth=1,
        )

        # Auto-select _v1 vs unsuffixed PX4 topic names (PX4 1.18 dev build uses _v1)
        pos_topic = self._pick_topic(
            "/fmu/out/vehicle_local_position_v1", "/fmu/out/vehicle_local_position"
        )
        status_topic = self._pick_topic(
            "/fmu/out/vehicle_status_v1", "/fmu/out/vehicle_status"
        )

        self.pos_sub = self.create_subscription(
            VehicleLocalPosition, pos_topic, self._on_local_pos, px4_qos
        )
        self.status_sub = self.create_subscription(
            VehicleStatus, status_topic, self._on_status, px4_qos
        )

        self.wp_sub = self.create_subscription(
            PointStamped, "/sec/verified_waypoint", self._on_verified_wp, 10
        )
        self.hb_sub = self.create_subscription(
            UInt64, "/sec/auth_heartbeat", self._on_auth_hb, 10
        )
        self.evt_sub = self.create_subscription(
            String, "/sec/security_event", self._on_security_event, 20
        )

        self.offboard_pub = self.create_publisher(
            OffboardControlMode, "/fmu/in/offboard_control_mode", px4_qos
        )
        self.traj_pub = self.create_publisher(
            TrajectorySetpoint, "/fmu/in/trajectory_setpoint", px4_qos
        )
        self.cmd_pub = self.create_publisher(
            VehicleCommand, "/fmu/in/vehicle_command", px4_qos
        )
        self.state_pub = self.create_publisher(String, "/sec/state", 10)

        self.current_pos = (0.0, 0.0, 0.0)
        self.current_vel = (0.0, 0.0, 0.0)
        self.pos_valid = False
        self.home_recorded = False
        self.armed = False
        self.nav_state = 0
        self.setpoint_ticks = 0
        self._loop_ticks = 0
        self._land_retry_ticks = 0
        self._land_cmds_sent = 0
        self.prev_state = self.sm.state
        self.t0 = time.monotonic()

        csv_path = str(self.get_parameter("csv_log_path").value)
        os.makedirs(os.path.dirname(csv_path) or ".", exist_ok=True)
        self._csv_file = open(csv_path, "w", newline="", encoding="utf-8")
        self._csv_writer = csv.writer(self._csv_file)
        self._csv_writer.writerow(
            [
                "t_s", "state", "latched", "speed_limit_mps", "horiz_speed_mps",
                "pos_x", "pos_y", "pos_z", "tgt_x", "tgt_y", "tgt_z",
                "reject_total", "request_land",
            ]
        )

        self.timer = self.create_timer(self.dt_s, self._control_loop)
        self.get_logger().info(
            f"SafetyStateMachineNode started (pos={pos_topic}, status={status_topic}, csv={csv_path})"
        )

    def _pick_topic(self, preferred: str, fallback: str) -> str:
        topics = {name for name, _ in self.get_topic_names_and_types()}
        if preferred in topics:
            return preferred
        if fallback in topics:
            return fallback
        return preferred

    def _now_s(self) -> float:
        return time.monotonic() - self.t0

    def _px4_timestamp_us(self) -> int:
        return int(self.get_clock().now().nanoseconds // 1000)

    def _on_local_pos(self, msg: VehicleLocalPosition) -> None:
        self.current_pos = (float(msg.x), float(msg.y), float(msg.z))
        self.current_vel = (float(msg.vx), float(msg.vy), float(msg.vz))
        self.pos_valid = bool(msg.xy_valid and msg.z_valid)
        if self.pos_valid and not self.home_recorded:
            self.sm.set_home_position(msg.x, msg.y)
            self.home_recorded = True
            self.get_logger().info(
                f"Recorded home NED XY=({msg.x:.2f}, {msg.y:.2f}), cruise_z={self.sm.cruise_z_ned:.2f}"
            )

    def _on_status(self, msg: VehicleStatus) -> None:
        self.armed = int(msg.arming_state) == 2  # ARMING_STATE_ARMED
        self.nav_state = int(msg.nav_state)

    def _on_verified_wp(self, msg: PointStamped) -> None:
        accepted = self.sm.on_verified_waypoint(
            self._now_s(), msg.point.x, msg.point.y, msg.point.z
        )
        if not accepted:
            self.get_logger().warn(
                f"Ignored verified waypoint in state={self.sm.state.value} (latched={self.sm.latched})"
            )

    def _on_auth_hb(self, _msg: UInt64) -> None:
        self.sm.on_auth_heartbeat(self._now_s())

    def _on_security_event(self, msg: String) -> None:
        try:
            evt = json.loads(msg.data)
        except json.JSONDecodeError:
            return
        kind = evt.get("event", "")
        now_s = self._now_s()
        if kind == "REJECT":
            self.sm.on_signature_reject(now_s, str(evt.get("reason", "REJECT")))
        elif kind == "ROUTE_SWITCH":
            self.sm.on_route_switch(now_s)
        elif kind == "DUAL_LINK_DOWN":
            self.sm.on_dual_link_down(now_s)

    def _send_vehicle_command(self, command: int, param1: float = 0.0, param2: float = 0.0) -> None:
        cmd = VehicleCommand()
        cmd.timestamp = self._px4_timestamp_us()
        cmd.command = int(command)
        cmd.param1 = float(param1)
        cmd.param2 = float(param2)
        cmd.target_system = 1
        cmd.target_component = 1
        cmd.source_system = 1
        cmd.source_component = 1
        cmd.from_external = True
        self.cmd_pub.publish(cmd)

    def _publish_state(self, now_s: float, out, horiz_v: float) -> None:
        s_msg = String()
        s_msg.data = json.dumps(
            {
                "t_s": round(now_s, 2),
                "state": out.state.value,
                "latched": out.latched,
                "speed_limit_mps": out.speed_limit_mps,
                "horiz_speed_mps": round(horiz_v, 3),
                "pos_ned": [round(v, 3) for v in self.current_pos],
                "reject_total": self.sm.total_reject_count,
            }
        )
        self.state_pub.publish(s_msg)

    def _control_loop(self) -> None:
        now_s = self._now_s()
        out = self.sm.step(now_s, self.dt_s, self.current_pos, self.current_vel)
        horiz_v = math.hypot(self.current_vel[0], self.current_vel[1])
        state_changed = out.state != self.prev_state

        if state_changed:
            self.get_logger().warn(
                f"[STATE CHANGE] {self.prev_state.value} -> {out.state.value} "
                f"(reason={self.sm.last_transition_reason}, latched={out.latched})"
            )
            self.prev_state = out.state

        if out.request_land:
            # Retry VEHICLE_CMD_NAV_LAND at 1 Hz (up to 5 attempts) while armed
            if self._land_cmds_sent == 0 or (
                self.armed and self._land_cmds_sent < 5 and self._land_retry_ticks >= 20
            ):
                self._land_cmds_sent += 1
                self._land_retry_ticks = 0
                self.get_logger().warn(
                    f"[ISOLATED_RETURN] Reached home XY={self.sm.home_xy}; "
                    f"sending VEHICLE_CMD_NAV_LAND (attempt {self._land_cmds_sent}/5)"
                )
                self._send_vehicle_command(VehicleCommand.VEHICLE_CMD_NAV_LAND)
            else:
                self._land_retry_ticks += 1
        else:
            # Stream OffboardControlMode + velocity-clamped TrajectorySetpoint at 20 Hz
            ocm = OffboardControlMode()
            ocm.timestamp = self._px4_timestamp_us()
            ocm.position = True
            ocm.velocity = True
            ocm.acceleration = False
            ocm.attitude = False
            ocm.body_rate = False
            self.offboard_pub.publish(ocm)

            sp = TrajectorySetpoint()
            sp.timestamp = self._px4_timestamp_us()
            sp.position = [
                float(out.step_setpoint_ned[0]),
                float(out.step_setpoint_ned[1]),
                float(out.step_setpoint_ned[2]),
            ]
            sp.velocity = [
                float(out.command_vel_ned[0]),
                float(out.command_vel_ned[1]),
                float(out.command_vel_ned[2]),
            ]
            sp.yaw = 0.0
            self.traj_pub.publish(sp)

            if self.auto_arm_and_offboard and self.pos_valid and self.sm.heartbeat_age_s(now_s) is not None:
                if self.setpoint_ticks == 30:  # ~1.5 s warmup before Offboard + Arm
                    self._send_vehicle_command(VehicleCommand.VEHICLE_CMD_DO_SET_MODE, 1.0, 6.0)
                    self._send_vehicle_command(VehicleCommand.VEHICLE_CMD_COMPONENT_ARM_DISARM, 1.0)
                self.setpoint_ticks += 1

        self._csv_writer.writerow(
            [
                f"{now_s:.3f}",
                out.state.value,
                int(out.latched),
                f"{out.speed_limit_mps:.2f}",
                f"{horiz_v:.3f}",
                f"{self.current_pos[0]:.3f}",
                f"{self.current_pos[1]:.3f}",
                f"{self.current_pos[2]:.3f}",
                f"{out.target_ned[0]:.3f}",
                f"{out.target_ned[1]:.3f}",
                f"{out.target_ned[2]:.3f}",
                self.sm.total_reject_count,
                int(out.request_land),
            ]
        )

        if state_changed or self._loop_ticks % 4 == 0:
            self._publish_state(now_s, out, horiz_v)
        self._loop_ticks += 1

    def destroy_node(self) -> None:
        try:
            self._csv_file.flush()
            self._csv_file.close()
        finally:
            super().destroy_node()


def main(args=None) -> None:
    rclpy.init(args=args)
    node = SafetyStateMachineNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
