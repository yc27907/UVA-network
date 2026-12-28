"""Real-UDP live runtime engine for the standalone Web Demo Console.

Pure Python standard library. Runs three real concurrent components inside one process:
  1. UDP signing bridge thread (listens on 127.0.0.1:<udp_port>, runs real MavlinkV2Verifier)
  2. 20 Hz flight controller + first-order kinematic plant thread (runs real SafetyStateMachine)
  3. 1 Hz authenticated confirmation sender thread (sends real signed MAVLink v2 UDP frames)

Zero fake/pre-canned data: every packet shown in the UI is received from an actual OS UDP socket,
verified byte-by-byte, and logged to an exportable CSV. OMNeT++ results are strictly read from
../omnetpp_secure_aodv/simulations/results/ when real simulations have been executed.
"""

from __future__ import annotations

import collections
import csv
import glob
import io
import json
import math
import os
import socket
import sys
import threading
import time
from typing import Any, Optional

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
PX4_PKG_ROOT = os.path.join(REPO_ROOT, "px4_ros2_security")
OMNET_ROOT = os.path.join(REPO_ROOT, "omnetpp_secure_aodv")

if PX4_PKG_ROOT not in sys.path:
    sys.path.insert(0, PX4_PKG_ROOT)
if os.path.join(OMNET_ROOT, "scripts") not in sys.path:
    sys.path.insert(0, os.path.join(OMNET_ROOT, "scripts"))

from px4_ros2_security.mavlink_signer import (
    MSG_ID_AUTH_HEARTBEAT,
    MSG_ID_HEARTBEAT,
    MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
    MavlinkV2Signer,
    MavlinkV2Verifier,
    decode_auth_heartbeat_payload,
    decode_waypoint_payload,
    encode_auth_heartbeat_payload,
    encode_waypoint_payload,
)
from px4_ros2_security.safety_logic import SafetyConfig, SafetyState, SafetyStateMachine

SECRET_KEY = bytes.fromhex("00112233445566778899aabbccddeeff00112233445566778899aabbccddeeff")
WRONG_KEY = bytes.fromhex("ffeeddccbbaa99887766554433221100ffeeddccbbaa99887766554433221100")

MSG_NAMES = {
    MSG_ID_HEARTBEAT: "HEARTBEAT(0)",
    MSG_ID_SET_POSITION_TARGET_LOCAL_NED: "WP_LOCAL_NED(84)",
    MSG_ID_AUTH_HEARTBEAT: "AUTH_HB(39001)",
}

# Verified 6+1 topology coordinates matching verify_topology_geometry.py & WorkshopCorridor.ned
OMNET_NODES = [
    {"id": "N0", "role": "巡检无人机", "ip": "10.0.0.1", "x": 0.0, "y": 450.0},
    {"id": "N1", "role": "主走廊中继 1（用例2b黑洞）", "ip": "10.0.0.2", "x": 440.0, "y": 865.0},
    {"id": "N2", "role": "主走廊中继 2", "ip": "10.0.0.3", "x": 900.0, "y": 865.0},
    {"id": "N3", "role": "备走廊中继 1（用例2a伪造）", "ip": "10.0.0.4", "x": 460.0, "y": 35.0},
    {"id": "N4", "role": "备走廊中继 2", "ip": "10.0.0.5", "x": 900.0, "y": 35.0},
    {"id": "N5", "role": "车间外边缘站", "ip": "10.0.0.6", "x": 1350.0, "y": 450.0},
    {"id": "N6", "role": "外部无密攻击机（用例1）", "ip": "10.0.0.7", "x": 220.0, "y": 680.0},
]
OMNET_PRIMARY_EDGES = [("N0", "N1"), ("N1", "N2"), ("N2", "N5")]
OMNET_BACKUP_EDGES = [("N0", "N3"), ("N3", "N4"), ("N4", "N5")]
OMNET_SPOOFER_EDGES = [("N6", "N0")]
LAMBDA_M = 0.12438
TX_POWER_DBM = 13.0103
SENSITIVITY_DBM = -85.0
MEASURED_RANGE_M = 786.0


def _compute_edge_info(pairs: list[tuple[str, str]], kind: str) -> list[dict[str, Any]]:
    by_id = {n["id"]: n for n in OMNET_NODES}
    out = []
    for u, v in pairs:
        p1, p2 = by_id[u], by_id[v]
        d = math.hypot(p1["x"] - p2["x"], p1["y"] - p2["y"])
        fspl = 20.0 * math.log10(4.0 * math.pi * d / LAMBDA_M)
        prx = TX_POWER_DBM - fspl
        out.append(
            {
                "u": u,
                "v": v,
                "kind": kind,
                "dist_m": round(d, 1),
                "prx_dbm": round(prx, 2),
                "margin_db": round(prx - SENSITIVITY_DBM, 2),
            }
        )
    return out


class LiveSecurityRuntime:
    def __init__(self, udp_host: str = "127.0.0.1", udp_port: int = 14555):
        self.udp_host = udp_host
        self._lock = threading.RLock()
        self._stop_event = threading.Event()

        # Real UDP sockets (server binds bridge port; client sends signed/attack frames)
        self._bridge_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._bridge_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._bridge_sock.bind((udp_host, udp_port))
        self._bridge_sock.settimeout(0.05)
        self.udp_port = int(self._bridge_sock.getsockname()[1])

        self._client_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._target = (udp_host, self.udp_port)

        self.cfg = SafetyConfig()
        self.sm = SafetyStateMachine(self.cfg, home_ned=(0.0, 0.0, 0.0))
        self.signer = MavlinkV2Signer(SECRET_KEY, link_id=1, sysid=255, compid=190)
        self.verifier = MavlinkV2Verifier(SECRET_KEY, trusted_link_id=1, trusted_sysid=255)

        self._t0 = time.monotonic()
        self._session_id = 0
        self._pos = [0.0, 0.0, -2.5]
        self._vel = [0.0, 0.0, 0.0]
        self._armed = True
        self._landed = False
        self._hb_enabled = True
        self._hb_seq = 1
        self._pkt_counter = 0
        self._last_valid_wp_frame: Optional[bytes] = None
        self._prev_state = self.sm.state
        self._land_logged = False
        self._ok_count = 0
        self._reject_by_reason: dict[str, int] = {}

        self._packet_trace: collections.deque[dict[str, Any]] = collections.deque(maxlen=40)
        self._event_log: collections.deque[dict[str, Any]] = collections.deque(maxlen=40)
        self._telemetry: collections.deque[dict[str, Any]] = collections.deque(maxlen=420)
        self._csv_rows: list[list[Any]] = []
        self._csv_header = [
            "t_s", "state", "latched", "speed_limit_mps", "horiz_speed_mps",
            "pos_x", "pos_y", "pos_z", "tgt_x", "tgt_y", "tgt_z",
            "reject_total", "request_land",
        ]

        # Active timed demo script management
        self._demo_name: Optional[str] = None
        self._demo_phase: str = "就绪（等待手动操作或选择演示场景）"
        self._demo_cancel = threading.Event()
        self._demo_thread: Optional[threading.Thread] = None

        self._threads = [
            threading.Thread(target=self._udp_bridge_loop, name="udp-bridge", daemon=True),
            threading.Thread(target=self._flight_loop, name="flight-plant", daemon=True),
            threading.Thread(target=self._heartbeat_loop, name="auth-hb", daemon=True),
        ]
        for th in self._threads:
            th.start()
        self._log_event("SYS", f"真实 UDP 签名网桥已启动：udp://{self.udp_host}:{self.udp_port}")

    def close(self) -> None:
        self._demo_cancel.set()
        self._stop_event.set()
        for th in self._threads:
            th.join(timeout=1.5)
        if self._demo_thread and self._demo_thread.is_alive():
            self._demo_thread.join(timeout=1.5)
        try:
            self._bridge_sock.close()
        finally:
            self._client_sock.close()

    def _now_s(self) -> float:
        return time.monotonic() - self._t0

    def _log_event(self, level: str, text: str) -> None:
        with self._lock:
            self._event_log.appendleft(
                {"t_s": round(self._now_s(), 2), "level": level, "text": text}
            )

    def _send_udp(self, raw: bytes) -> None:
        self._client_sock.sendto(raw, self._target)

    def _heartbeat_loop(self) -> None:
        while not self._stop_event.is_set():
            with self._lock:
                if self._hb_enabled:
                    frame = self.signer.build_frame(
                        MSG_ID_AUTH_HEARTBEAT,
                        encode_auth_heartbeat_payload(self._hb_seq, link_status=1),
                        signed=True,
                    )
                    try:
                        self._send_udp(frame)
                    except OSError:
                        break
                    self._hb_seq += 1
            self._stop_event.wait(1.0)

    def _udp_bridge_loop(self) -> None:
        while not self._stop_event.is_set():
            with self._lock:
                pre_sess = self._session_id
            try:
                raw, addr = self._bridge_sock.recvfrom(2048)
            except socket.timeout:
                continue
            except OSError:
                break

            with self._lock:
                if self._session_id != pre_sess:
                    continue
                now_s = self._now_s()
                self._pkt_counter += 1
                pkt_no = self._pkt_counter
                res = self.verifier.verify(raw)
                msgid = None
                if len(raw) >= 10 and raw[0] == 0xFD:
                    msgid = int.from_bytes(raw[7:10], byteorder="little", signed=False)
                msg_label = MSG_NAMES.get(msgid, f"MSG({msgid})") if msgid is not None else "UNKNOWN"
                hex_preview = raw[:18].hex(" ").upper() + (" ..." if len(raw) > 18 else "")

                if not res.ok or res.frame is None:
                    self._reject_by_reason[res.reason] = self._reject_by_reason.get(res.reason, 0) + 1
                    self.sm.on_signature_reject(now_s, res.reason)
                    summary = f"拒收：{res.reason}"
                    self._packet_trace.appendleft(
                        {
                            "no": pkt_no,
                            "t_s": round(now_s, 2),
                            "src": f"{addr[0]}:{addr[1]}",
                            "bytes": len(raw),
                            "msg": msg_label,
                            "ok": False,
                            "reason": res.reason,
                            "summary": summary,
                            "hex": hex_preview,
                        }
                    )
                    self._event_log.appendleft(
                        {"t_s": round(now_s, 2), "level": "REJECT", "text": f"[{msg_label}] {res.reason}"}
                    )
                    continue

                self._ok_count += 1
                frame = res.frame
                if frame.msgid == MSG_ID_AUTH_HEARTBEAT:
                    hb_seq, link_status = decode_auth_heartbeat_payload(frame.payload)
                    hb_accepted = self.sm.on_auth_heartbeat(now_s)
                    if link_status == 2:
                        self.sm.on_route_switch(now_s)
                        summary = f"切路通知 seq={hb_seq}"
                        self._event_log.appendleft(
                            {"t_s": round(now_s, 2), "level": "WARN", "text": "收到路由切换通知 -> 触发 ALERT 限速"}
                        )
                    elif link_status == 0:
                        self.sm.on_dual_link_down(now_s)
                        summary = f"双路中断 seq={hb_seq}"
                    else:
                        summary = f"确认帧 seq={hb_seq}" + ("（已锁存，不解锁）" if not hb_accepted else "")
                    self._packet_trace.appendleft(
                        {
                            "no": pkt_no,
                            "t_s": round(now_s, 2),
                            "src": f"{addr[0]}:{addr[1]}",
                            "bytes": len(raw),
                            "msg": msg_label,
                            "ok": hb_accepted,
                            "reason": "OK" if hb_accepted else "IGNORED_LATCHED",
                            "summary": summary,
                            "hex": hex_preview,
                        }
                    )
                elif frame.msgid == MSG_ID_SET_POSITION_TARGET_LOCAL_NED:
                    x, y, z, _ = decode_waypoint_payload(frame.payload)
                    accepted = self.sm.on_verified_waypoint(now_s, x, y, z)
                    if accepted:
                        self._last_valid_wp_frame = raw
                        summary = f"执行航点 ({x:.1f}, {y:.1f}, {z:.1f})"
                        self._event_log.appendleft(
                            {"t_s": round(now_s, 2), "level": "OK", "text": f"验签通过并执行航点 NED=({x:.1f}, {y:.1f}, {z:.1f})"}
                        )
                    else:
                        summary = f"验签通过但在 {self.sm.state.value} 态忽略 ({x:.1f}, {y:.1f})"
                        self._event_log.appendleft(
                            {
                                "t_s": round(now_s, 2),
                                "level": "WARN",
                                "text": f"合法航点 ({x:.1f}, {y:.1f}) 因当前 {self.sm.state.value} 态{'已锁存' if self.sm.latched else '限速'}被忽略",
                            }
                        )
                    self._packet_trace.appendleft(
                        {
                            "no": pkt_no,
                            "t_s": round(now_s, 2),
                            "src": f"{addr[0]}:{addr[1]}",
                            "bytes": len(raw),
                            "msg": msg_label,
                            "ok": accepted,
                            "reason": "OK" if accepted else f"IGNORED_{self.sm.state.value}",
                            "summary": summary,
                            "hex": hex_preview,
                        }
                    )

    def _flight_loop(self) -> None:
        dt = 0.05  # 20 Hz
        tick = 0
        while not self._stop_event.is_set():
            t_start = time.monotonic()
            with self._lock:
                now_s = self._now_s()
                out = self.sm.step(now_s, dt, tuple(self._pos), tuple(self._vel))

                if out.state != self._prev_state:
                    self._event_log.appendleft(
                        {
                            "t_s": round(now_s, 2),
                            "level": "STATE",
                            "text": f"状态切换：{self._prev_state.value} -> {out.state.value} ({self.sm.last_transition_reason})",
                        }
                    )
                    self._prev_state = out.state

                if self._landed:
                    self._vel = [0.0, 0.0, 0.0]
                    self._pos[2] = 0.0
                elif out.request_land:
                    # Idealized vertical descent once arrival tolerance is met
                    self._vel[0] = 0.0
                    self._vel[1] = 0.0
                    self._vel[2] = 0.85 if self._pos[2] < -0.02 else 0.0
                    self._pos[2] = min(0.0, self._pos[2] + self._vel[2] * dt)
                    if self._pos[2] >= -0.02:
                        self._pos[2] = 0.0
                        self._vel = [0.0, 0.0, 0.0]
                        self._landed = True
                        self._armed = False
                        if not self._land_logged:
                            self._event_log.appendleft(
                                {
                                    "t_s": round(now_s, 2),
                                    "level": "STATE",
                                    "text": f"已着陆上锁：NED=({self._pos[0]:.2f}, {self._pos[1]:.2f}, 0.00)，可点击本地复位",
                                }
                            )
                            self._land_logged = True
                else:
                    alpha = 0.25
                    for i in range(3):
                        self._vel[i] += alpha * (out.command_vel_ned[i] - self._vel[i])
                        self._pos[i] += self._vel[i] * dt

                horiz_v = math.hypot(self._vel[0], self._vel[1])
                sample = {
                    "t_s": round(now_s, 2),
                    "state": out.state.value,
                    "latched": out.latched,
                    "v_lim": round(out.speed_limit_mps, 2),
                    "v": round(horiz_v, 3),
                    "x": round(self._pos[0], 3),
                    "y": round(self._pos[1], 3),
                    "z": round(self._pos[2], 3),
                    "tx": round(out.target_ned[0], 2),
                    "ty": round(out.target_ned[1], 2),
                    "tz": round(out.target_ned[2], 2),
                }
                if tick % 2 == 0:  # 10 Hz for smooth UI plots
                    self._telemetry.append(sample)
                self._csv_rows.append(
                    [
                        f"{now_s:.3f}", out.state.value, int(out.latched),
                        f"{out.speed_limit_mps:.2f}", f"{horiz_v:.3f}",
                        f"{self._pos[0]:.3f}", f"{self._pos[1]:.3f}", f"{self._pos[2]:.3f}",
                        f"{out.target_ned[0]:.3f}", f"{out.target_ned[1]:.3f}", f"{out.target_ned[2]:.3f}",
                        self.sm.total_reject_count, int(out.request_land),
                    ]
                )
                if len(self._csv_rows) > 12000:
                    self._csv_rows = self._csv_rows[-8000:]
                tick += 1

            elapsed = time.monotonic() - t_start
            if elapsed < dt:
                self._stop_event.wait(dt - elapsed)

    # ------------------------------------------------------------------
    # Manual & One-Click Action APIs
    # ------------------------------------------------------------------
    def _cancel_active_demo(self) -> None:
        self._demo_cancel.set()
        th = self._demo_thread
        if th is not None and th.is_alive() and th is not threading.current_thread():
            th.join(timeout=1.0)
        self._demo_cancel = threading.Event()
        self._demo_name = None

    def send_valid_waypoint(self, x: float, y: float, z: float = -2.5) -> dict[str, Any]:
        with self._lock:
            frame = self.signer.build_frame(
                MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
                encode_waypoint_payload(x, y, z),
                signed=True,
            )
            self._send_udp(frame)
        return {"ok": True, "message": f"已通过 UDP 发送合法签名航点 ({x:.1f}, {y:.1f}, {z:.1f})"}

    def inject_unsigned(self, x: float = 99.0, y: float = 99.0, z: float = -2.5) -> dict[str, Any]:
        with self._lock:
            frame = self.signer.build_frame(
                MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
                encode_waypoint_payload(x, y, z),
                signed=False,
            )
            self._send_udp(frame)
        return {"ok": True, "message": f"已注入未签名航点 ({x:.1f}, {y:.1f}, {z:.1f})"}

    def inject_bad_signature(self, x: float = 88.0, y: float = -88.0, z: float = -2.5) -> dict[str, Any]:
        with self._lock:
            frame = self.signer.build_frame(
                MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
                encode_waypoint_payload(x, y, z),
                signed=True,
                override_key=WRONG_KEY,
            )
            self._send_udp(frame)
        return {"ok": True, "message": f"已注入错误密钥签名航点 ({x:.1f}, {y:.1f}, {z:.1f})"}

    def inject_exact_replay(self) -> dict[str, Any]:
        with self._lock:
            frame = self._last_valid_wp_frame
            if frame is None:
                return {"ok": False, "message": "尚无已验收合法航点帧，请先发送一条合法航点"}
            self._send_udp(frame)
        return {"ok": True, "message": "已原样重放上一条合法签名航点帧"}

    def inject_route_switch(self) -> dict[str, Any]:
        with self._lock:
            frame = self.signer.build_frame(
                MSG_ID_AUTH_HEARTBEAT,
                encode_auth_heartbeat_payload(self._hb_seq, link_status=2),
                signed=True,
            )
            self._hb_seq += 1
            self._send_udp(frame)
        return {"ok": True, "message": "已发送主备切路通知（link_status=2）"}

    def set_heartbeat_enabled(self, enabled: bool) -> dict[str, Any]:
        with self._lock:
            self._hb_enabled = bool(enabled)
        self._log_event("SYS", "已恢复 1 Hz 签名确认流" if enabled else "已切断 1 Hz 签名确认流（5 s 后将锁存返航）")
        return {"ok": True, "message": "已恢复 1 Hz 签名确认流" if enabled else "已切断 1 Hz 签名确认流"}

    def local_reset_after_disarm(self) -> dict[str, Any]:
        with self._lock:
            ok = self.sm.reset_after_disarm(landed=self._landed, armed=self._armed)
            if ok:
                self._prev_state = self.sm.state
                self._land_logged = False
                self._landed = False
                self._armed = True
                self._pos = [0.0, 0.0, -2.5]
                self._vel = [0.0, 0.0, 0.0]
                self._hb_enabled = True
                self._log_event("SYS", "已执行本地着陆上锁后复位，恢复待命状态")
                return {"ok": True, "message": "已复位至 NORMAL 巡航待命"}
            return {"ok": False, "message": "当前未处于已着陆上锁的锁存返航状态，按安全规则拒绝复位"}

    def restart_fresh_flight(self, start_x: float = 0.0, cancel_demo: bool = True) -> dict[str, Any]:
        if cancel_demo:
            self._cancel_active_demo()
        with self._lock:
            self._session_id += 1
            # Drain stale queued UDP packets
            while True:
                try:
                    self._bridge_sock.recvfrom(2048)
                except (socket.timeout, BlockingIOError, OSError):
                    break
            self._t0 = time.monotonic()
            self.sm.force_reset_for_demo()
            self.signer = MavlinkV2Signer(SECRET_KEY, link_id=1, sysid=255, compid=190)
            self.verifier = MavlinkV2Verifier(SECRET_KEY, trusted_link_id=1, trusted_sysid=255)
            self._pos = [float(start_x), 0.0, -2.5]
            self._vel = [0.0, 0.0, 0.0]
            self._armed = True
            self._landed = False
            self._hb_enabled = True
            self._land_logged = False
            self._last_valid_wp_frame = None
            self._prev_state = self.sm.state
            self._ok_count = 0
            self._reject_by_reason.clear()
            self._packet_trace.clear()
            self._event_log.clear()
            self._telemetry.clear()
            self._csv_rows.clear()
            self._demo_phase = "已重置，正在保持巡航高度 (2.5 m)"
            self._log_event("SYS", "新会话启动：真实 UDP 签名网桥与状态机已就绪")
            hb = self.signer.build_frame(
                MSG_ID_AUTH_HEARTBEAT, encode_auth_heartbeat_payload(self._hb_seq, 1), signed=True
            )
            self._hb_seq += 1
            self._send_udp(hb)
        return {"ok": True, "message": "已重置为全新巡航会话"}

    def _start_demo_worker(self, name: str, fn) -> dict[str, Any]:
        self._cancel_active_demo()
        cancel = self._demo_cancel
        self._demo_name = name

        def runner() -> None:
            try:
                fn(cancel)
            finally:
                with self._lock:
                    if self._demo_name == name:
                        self._demo_name = None

        th = threading.Thread(target=runner, name=f"demo-{name}", daemon=True)
        self._demo_thread = th
        th.start()
        return {"ok": True, "message": f"已启动：{name}"}

    def _set_phase(self, msg: str) -> None:
        with self._lock:
            self._demo_phase = msg

    def run_demo_case_3(self) -> dict[str, Any]:
        def task(cancel: threading.Event) -> None:
            self.restart_fresh_flight(start_x=0.0, cancel_demo=False)
            self._set_phase("演示 3 [1/4] 发送合法签名航点 (18, 0, -2.5) ...")
            if cancel.wait(0.6):
                return
            self.send_valid_waypoint(18.0, 0.0, -2.5)
            if cancel.wait(2.4):
                return
            # 2.8 s spacing keeps 1st-to-3rd span (5.6 s) strictly > 5.0 s alert window
            self._set_phase("演示 3 [2/4] 注入未签名航点 (99, 99, -2.5) -> 应拒收")
            self.inject_unsigned(99.0, 99.0, -2.5)
            if cancel.wait(2.8):
                return
            self._set_phase("演示 3 [3/4] 注入错误签名航点 (88, -88, -2.5) -> 应拒收")
            self.inject_bad_signature(88.0, -88.0, -2.5)
            if cancel.wait(2.8):
                return
            self._set_phase("演示 3 [4/4] 原样重放旧合法航点 -> 应拒收（目标保持 18 m，维持 NORMAL）")
            self.inject_exact_replay()
            if cancel.wait(1.6):
                return
            with self._lock:
                ok_all = (
                    self.sm.state == SafetyState.NORMAL
                    and self.sm.active_target_ned == (18.0, 0.0, -2.5)
                    and self._reject_by_reason.get("UNSIGNED_FRAME", 0) >= 1
                    and self._reject_by_reason.get("BAD_SIGNATURE", 0) >= 1
                    and self._reject_by_reason.get("REPLAY_OR_STALE_TIMESTAMP", 0) >= 1
                )
                cur_state = self.sm.state.value
                cur_tgt = self.sm.active_target_ned[0]
                tot_rej = self.sm.total_reject_count
            if ok_all:
                self._set_phase(f"演示 3 完成：3 类攻击全拒（共 {tot_rej} 次），目标 {cur_tgt:.1f} m，状态 {cur_state}")
            else:
                self._set_phase(f"演示 3 核查异常：state={cur_state} tgt={cur_tgt:.1f} m rejects={tot_rej}")

        return self._start_demo_worker("演示 3：伪造与重放拦截", task)

    def run_demo_case_4(self) -> dict[str, Any]:
        def task(cancel: threading.Event) -> None:
            self.restart_fresh_flight(start_x=0.0, cancel_demo=False)
            self._set_phase("演示 4 [1/4] 正常巡航飞往 (50, 0, -2.5)，速度上限 3.0 m/s")
            if cancel.wait(0.6):
                return
            self.send_valid_waypoint(50.0, 0.0, -2.5)
            if cancel.wait(2.6):
                return
            self._set_phase("演示 4 [2/4] 5 s 内连发 3 次错签帧 -> 切 ALERT 限速 1.5 m/s")
            for i in range(3):
                self.inject_bad_signature(60.0 + i, 8.0, -2.5)
                if cancel.wait(0.45):
                    return
            with self._lock:
                saw_alert = self.sm.state == SafetyState.ALERT
            if cancel.wait(1.4):
                return
            self._set_phase("演示 4 [3/4] ALERT 期间发合法航点 (80, 0) -> 应忽略，等待净空恢复")
            self.send_valid_waypoint(80.0, 0.0, -2.5)
            if cancel.wait(0.3):
                return
            with self._lock:
                ignored_wp = self.sm.active_target_ned == (50.0, 0.0, -2.5)
            if cancel.wait(5.0):
                return
            with self._lock:
                recovered = self.sm.state == SafetyState.NORMAL
                cur_state = self.sm.state.value
            if saw_alert and ignored_wp and recovered:
                self._set_phase("演示 4 完成：已触发 ALERT(1.5 m/s)、忽略新航点并恢复 NORMAL(3.0 m/s)")
            else:
                self._set_phase(
                    f"演示 4 核查未全通过：alert={saw_alert} ignored_wp={ignored_wp} end={cur_state}"
                )

        return self._start_demo_worker("演示 4：警戒限速与恢复", task)

    def run_demo_case_5(self) -> dict[str, Any]:
        def task(cancel: threading.Event) -> None:
            self.restart_fresh_flight(start_x=0.0, cancel_demo=False)
            self._set_phase("演示 5 [1/4] 正常出航前往 AGV 区 (20, 0, -2.5)")
            if cancel.wait(0.5):
                return
            self.send_valid_waypoint(20.0, 0.0, -2.5)
            if cancel.wait(5.0):
                return
            self._set_phase("演示 5 [2/4] 切断 1 Hz 签名确认流，等待 5.0 s 触发锁存返航...")
            self.set_heartbeat_enabled(False)
            if cancel.wait(6.0):
                return
            with self._lock:
                saw_latch = self.sm.state == SafetyState.ISOLATED_RETURN and self.sm.latched
            self._set_phase("演示 5 [3/4] 返航途中恢复确认流、发合法航点 (50, 0) 并试空中复位 -> 均应拒绝")
            self.set_heartbeat_enabled(True)
            with self._lock:
                hb_now = self.signer.build_frame(
                    MSG_ID_AUTH_HEARTBEAT, encode_auth_heartbeat_payload(self._hb_seq, 1), signed=True
                )
                self._hb_seq += 1
                self._send_udp(hb_now)
            if cancel.wait(1.4):
                return
            self.send_valid_waypoint(50.0, 0.0, -2.5)
            reset_try = self.local_reset_after_disarm()
            midflight_reset_blocked = not reset_try["ok"]
            for _ in range(28):
                with self._lock:
                    if self._landed and not self._armed:
                        break
                if cancel.wait(0.5):
                    return
            with self._lock:
                landed_ok = self._landed and not self._armed and self.sm.latched
                xy_err = math.hypot(self._pos[0], self._pos[1])
            if saw_latch and midflight_reset_blocked and landed_ok:
                self._set_phase(
                    f"演示 5 完成：锁存定高折返着陆上锁（XY 误差 {xy_err:.2f} m，中途恢复与复位均拒）"
                )
            else:
                self._set_phase(
                    f"演示 5 核查未全通过：latch={saw_latch} reset_blk={midflight_reset_blocked} landed={landed_ok}"
                )

        return self._start_demo_worker("演示 5：断联 5s 锁存折返", task)

    def get_state(self) -> dict[str, Any]:
        with self._lock:
            now_s = self._now_s()
            hb_age = self.sm.heartbeat_age_s(now_s)
            horiz_v = math.hypot(self._vel[0], self._vel[1])
            return {
                "t_s": round(now_s, 2),
                "udp_endpoint": f"udp://{self.udp_host}:{self.udp_port}",
                "state": self.sm.state.value,
                "latched": self.sm.latched,
                "last_reason": self.sm.last_transition_reason,
                "armed": self._armed,
                "landed": self._landed,
                "hb_enabled": self._hb_enabled,
                "hb_age_s": round(hb_age, 2) if hb_age is not None else 0.0,
                "return_timeout_s": self.cfg.return_timeout_s,
                "active_rejects": self.sm.active_rejects_in_window(now_s),
                "reject_threshold": self.cfg.alert_reject_threshold,
                "total_rejects": self.sm.total_reject_count,
                "accepted_waypoints": self.sm.total_accepted_waypoints,
                "ok_packets": self._ok_count,
                "reject_by_reason": dict(self._reject_by_reason),
                "speed_limit_mps": self.sm.speed_limit_mps,
                "horiz_speed_mps": round(horiz_v, 3),
                "pos_ned": [round(v, 3) for v in self._pos],
                "target_ned": [round(v, 2) for v in self.sm.active_target_ned],
                "demo_name": self._demo_name,
                "demo_phase": self._demo_phase,
                "has_replay_frame": self._last_valid_wp_frame is not None,
                "packet_trace": list(self._packet_trace),
                "event_log": list(self._event_log),
                "telemetry": list(self._telemetry),
            }

    def export_session_csv(self) -> str:
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(self._csv_header)
        with self._lock:
            w.writerows(self._csv_rows)
        return buf.getvalue()

    def get_omnet_status(self) -> dict[str, Any]:
        results_dir = os.path.join(OMNET_ROOT, "simulations", "results")
        summary_json = os.path.join(results_dir, "omnet_summary.json")
        configs: list[dict[str, Any]] = []
        source_status = "waiting"
        source_note = "尚未导入 OMNeT++ 6.2.0 / INET 4.5.4 实测结果文件"

        if os.path.exists(summary_json):
            try:
                with open(summary_json, "r", encoding="utf-8") as f:
                    payload = json.load(f)
                configs = payload.get("configs", [])
                source_status = "loaded_json"
                source_note = f"已加载真实 OMNeT++ 汇总结果：{summary_json}"
            except (OSError, json.JSONDecodeError):
                pass
        elif os.path.isdir(results_dir) and glob.glob(os.path.join(results_dir, "*.sca")):
            try:
                import analyze_omnet_results
                configs = analyze_omnet_results.parse_results_dir(results_dir)
                source_status = "loaded_sca"
                source_note = f"已直接解析真实 .sca/.vec 文件：{results_dir}"
            except Exception as exc:
                source_note = f"发现 .sca 文件但解析出错：{exc}"

        return {
            "range_m": MEASURED_RANGE_M,
            "nodes": OMNET_NODES,
            "edges": (
                _compute_edge_info(OMNET_PRIMARY_EDGES, "primary")
                + _compute_edge_info(OMNET_BACKUP_EDGES, "backup")
                + _compute_edge_info(OMNET_SPOOFER_EDGES, "spoofer")
            ),
            "results_dir": results_dir,
            "source_status": source_status,
            "source_note": source_note,
            "configs": configs,
        }
