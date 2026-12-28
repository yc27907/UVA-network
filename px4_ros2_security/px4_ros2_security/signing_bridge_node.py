"""ROS 2 MAVLink v2 signing bridge node (single external control entry point).

Listens on UDP (default 14555), verifies MAVLink v2 13-byte native signature and monotonic
timestamps, and forwards verified waypoints / 1 Hz heartbeats / rejection events over local ROS 2 topics.
"""

from __future__ import annotations

import json
import socket
import time

import rclpy
from rclpy.node import Node
from geometry_msgs.msg import PointStamped
from std_msgs.msg import String, UInt64

from px4_ros2_security.mavlink_signer import (
    MSG_ID_AUTH_HEARTBEAT,
    MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
    MavlinkV2Verifier,
    decode_auth_heartbeat_payload,
    decode_waypoint_payload,
)


class SigningBridgeNode(Node):
    def __init__(self) -> None:
        super().__init__("signing_bridge")

        self.declare_parameter("listen_host", "0.0.0.0")
        self.declare_parameter("listen_port", 14555)
        self.declare_parameter("trusted_link_id", 1)
        self.declare_parameter("trusted_sysid", 255)
        self.declare_parameter("min_timestamp_10us", 0)
        self.declare_parameter(
            "secret_key_hex",
            "00112233445566778899aabbccddeeff00112233445566778899aabbccddeeff",
        )

        host = str(self.get_parameter("listen_host").value)
        port = int(self.get_parameter("listen_port").value)
        trusted_link_id = int(self.get_parameter("trusted_link_id").value)
        trusted_sysid = int(self.get_parameter("trusted_sysid").value)
        min_timestamp_10us = int(self.get_parameter("min_timestamp_10us").value)
        secret_key = bytes.fromhex(str(self.get_parameter("secret_key_hex").value))

        self.verifier = MavlinkV2Verifier(
            secret_key=secret_key,
            trusted_link_id=trusted_link_id,
            trusted_sysid=trusted_sysid,
            min_timestamp_10us=min_timestamp_10us,
        )

        self.wp_pub = self.create_publisher(PointStamped, "/sec/verified_waypoint", 10)
        self.hb_pub = self.create_publisher(UInt64, "/sec/auth_heartbeat", 10)
        self.evt_pub = self.create_publisher(String, "/sec/security_event", 20)

        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind((host, port))
        self.sock.setblocking(False)

        self.rx_ok = 0
        self.rx_reject = 0
        self.timer = self.create_timer(0.01, self._poll_udp)
        self.get_logger().info(
            f"MAVLink v2 signing bridge listening on udp://{host}:{port} "
            f"(trusted link_id={trusted_link_id}, sysid={trusted_sysid})"
        )

    def _publish_event(self, payload: dict) -> None:
        msg = String()
        msg.data = json.dumps(payload, ensure_ascii=False)
        self.evt_pub.publish(msg)

    def _poll_udp(self) -> None:
        while True:
            try:
                raw, addr = self.sock.recvfrom(1024)
            except BlockingIOError:
                break
            except OSError as exc:
                self.get_logger().error(f"UDP receive error: {exc}")
                break

            res = self.verifier.verify(raw)
            now_ms = int(time.monotonic() * 1000)

            if not res.ok or res.frame is None:
                self.rx_reject += 1
                self.get_logger().warn(
                    f"[REJECT #{self.rx_reject}] from={addr[0]}:{addr[1]} reason={res.reason}"
                )
                self._publish_event(
                    {
                        "event": "REJECT",
                        "reason": res.reason,
                        "src": f"{addr[0]}:{addr[1]}",
                        "reject_total": self.rx_reject,
                        "mono_ms": now_ms,
                    }
                )
                continue

            self.rx_ok += 1
            frame = res.frame
            if frame.msgid == MSG_ID_AUTH_HEARTBEAT:
                hb_seq, link_status = decode_auth_heartbeat_payload(frame.payload)
                hb_msg = UInt64()
                hb_msg.data = now_ms
                self.hb_pub.publish(hb_msg)
                if link_status == 2:
                    self._publish_event({"event": "ROUTE_SWITCH", "hb_seq": hb_seq, "mono_ms": now_ms})
                elif link_status == 0:
                    self._publish_event({"event": "DUAL_LINK_DOWN", "hb_seq": hb_seq, "mono_ms": now_ms})
            elif frame.msgid == MSG_ID_SET_POSITION_TARGET_LOCAL_NED:
                x_ned, y_ned, z_ned, _ = decode_waypoint_payload(frame.payload)
                pt = PointStamped()
                pt.header.stamp = self.get_clock().now().to_msg()
                pt.header.frame_id = "ned_local"
                pt.point.x = float(x_ned)
                pt.point.y = float(y_ned)
                pt.point.z = float(z_ned)
                self.wp_pub.publish(pt)
                self.get_logger().info(
                    f"[ACCEPT WP #{self.rx_ok}] NED=({x_ned:.2f}, {y_ned:.2f}, {z_ned:.2f}) "
                    f"ts={frame.timestamp_10us}"
                )

    def destroy_node(self) -> None:
        try:
            self.sock.close()
        finally:
            super().destroy_node()


def main(args=None) -> None:
    rclpy.init(args=args)
    node = SigningBridgeNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()
