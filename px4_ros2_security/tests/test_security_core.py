"""Automated unit & scenario tests for MAVLink v2 signing and 3-state safety machine (Cases 3/4/5)."""

from __future__ import annotations

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from px4_ros2_security.mavlink_signer import (
    MSG_ID_AUTH_HEARTBEAT,
    MSG_ID_HEARTBEAT,
    MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
    MavlinkV2Signer,
    MavlinkV2Verifier,
    decode_waypoint_payload,
    encode_auth_heartbeat_payload,
    encode_waypoint_payload,
)
from px4_ros2_security.mock_flight_sim import run_clean_baseline, run_mock_scenario
from px4_ros2_security.safety_logic import SafetyConfig, SafetyState, SafetyStateMachine

KEY = bytes.fromhex("00112233445566778899aabbccddeeff00112233445566778899aabbccddeeff")
WRONG_KEY = bytes.fromhex("ffeeddccbbaa99887766554433221100ffeeddccbbaa99887766554433221100")


class TestMavlinkV2Signing(unittest.TestCase):
    def setUp(self) -> None:
        self.signer = MavlinkV2Signer(KEY, link_id=1, sysid=255, compid=190)
        self.verifier = MavlinkV2Verifier(KEY, trusted_link_id=1, trusted_sysid=255)

    def test_case3_valid_unsigned_badsig_and_exact_replay(self) -> None:
        # 1. Valid signed waypoint passes
        raw_valid = self.signer.build_frame(
            MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
            encode_waypoint_payload(15.0, 0.0, -2.5),
            signed=True,
            timestamp_10us=100000,
        )
        r_ok = self.verifier.verify(raw_valid)
        self.assertTrue(r_ok.ok)
        self.assertEqual(r_ok.reason, "OK")
        x, y, z, _ = decode_waypoint_payload(r_ok.frame.payload)
        self.assertAlmostEqual(x, 15.0)
        self.assertAlmostEqual(z, -2.5)

        # 2. Unsigned waypoint rejected
        raw_unsigned = self.signer.build_frame(
            MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
            encode_waypoint_payload(99.0, 99.0, -2.5),
            signed=False,
        )
        r_un = self.verifier.verify(raw_unsigned)
        self.assertFalse(r_un.ok)
        self.assertEqual(r_un.reason, "UNSIGNED_FRAME")

        # 3. Wrong-key signature rejected
        raw_bad_sig = self.signer.build_frame(
            MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
            encode_waypoint_payload(88.0, -88.0, -2.5),
            signed=True,
            timestamp_10us=100010,
            override_key=WRONG_KEY,
        )
        r_bad = self.verifier.verify(raw_bad_sig)
        self.assertFalse(r_bad.ok)
        self.assertEqual(r_bad.reason, "BAD_SIGNATURE")

        # 4. Exact replay of previously accepted frame rejected as REPLAY_OR_STALE_TIMESTAMP
        r_replay = self.verifier.verify(raw_valid)
        self.assertFalse(r_replay.ok)
        self.assertEqual(r_replay.reason, "REPLAY_OR_STALE_TIMESTAMP")

        # 5. Unsigned plain MAVLink HEARTBEAT (msgid=0) rejected by whitelist
        raw_plain_hb = self.signer.build_frame(MSG_ID_HEARTBEAT, b"\x00" * 9, signed=False)
        r_hb = self.verifier.verify(raw_plain_hb)
        self.assertFalse(r_hb.ok)
        self.assertEqual(r_hb.reason, "MSGID_NOT_WHITELISTED")

    def test_wrong_link_id_and_tampered_payload_rejected(self) -> None:
        raw_wrong_lid = self.signer.build_frame(
            MSG_ID_AUTH_HEARTBEAT,
            encode_auth_heartbeat_payload(1, 1),
            signed=True,
            timestamp_10us=200000,
            override_link_id=2,
        )
        self.assertEqual(self.verifier.verify(raw_wrong_lid).reason, "BAD_LINK_ID")

        raw_ok = bytearray(
            self.signer.build_frame(
                MSG_ID_AUTH_HEARTBEAT,
                encode_auth_heartbeat_payload(2, 1),
                signed=True,
                timestamp_10us=200010,
            )
        )
        raw_ok[10] ^= 0xFF  # flip payload byte
        self.assertEqual(self.verifier.verify(bytes(raw_ok)).reason, "BAD_CRC")

    def test_empty_payload_and_boot_timestamp_floor_rejected(self) -> None:
        # Legitimately signed empty payloads must be rejected cleanly with BAD_PAYLOAD_LEN
        raw_empty_hb = self.signer.build_frame(
            MSG_ID_AUTH_HEARTBEAT,
            b"",
            signed=True,
            timestamp_10us=300000,
        )
        r_hb = self.verifier.verify(raw_empty_hb)
        self.assertFalse(r_hb.ok)
        self.assertEqual(r_hb.reason, "BAD_PAYLOAD_LEN")

        raw_empty_wp = self.signer.build_frame(
            MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
            b"",
            signed=True,
            timestamp_10us=300010,
        )
        r_wp = self.verifier.verify(raw_empty_wp)
        self.assertFalse(r_wp.ok)
        self.assertEqual(r_wp.reason, "BAD_PAYLOAD_LEN")

        # Restarted verifier with boot timestamp floor rejects pre-restart signed frames
        old_valid = self.signer.build_frame(
            MSG_ID_AUTH_HEARTBEAT,
            encode_auth_heartbeat_payload(9, 1),
            signed=True,
            timestamp_10us=400000,
        )
        fresh_verifier = MavlinkV2Verifier(
            KEY, trusted_link_id=1, trusted_sysid=255, min_timestamp_10us=450000
        )
        r_stale = fresh_verifier.verify(old_valid)
        self.assertFalse(r_stale.ok)
        self.assertEqual(r_stale.reason, "REPLAY_OR_STALE_TIMESTAMP")

        newer_valid = self.signer.build_frame(
            MSG_ID_AUTH_HEARTBEAT,
            encode_auth_heartbeat_payload(10, 1),
            signed=True,
            timestamp_10us=450010,
        )
        self.assertTrue(fresh_verifier.verify(newer_valid).ok)

    def test_non_finite_oversized_and_invalid_status_rejected(self) -> None:
        raw_nan = self.signer.build_frame(
            MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
            encode_waypoint_payload(float("nan"), 0.0, -2.5),
            signed=True,
            timestamp_10us=500000,
        )
        self.assertEqual(self.verifier.verify(raw_nan).reason, "BAD_PAYLOAD_VALUE")

        raw_inf = self.signer.build_frame(
            MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
            encode_waypoint_payload(float("inf"), 0.0, -2.5),
            signed=True,
            timestamp_10us=500010,
        )
        self.assertEqual(self.verifier.verify(raw_inf).reason, "BAD_PAYLOAD_VALUE")

        raw_oversized = self.signer.build_frame(
            MSG_ID_SET_POSITION_TARGET_LOCAL_NED,
            encode_waypoint_payload(10.0, 0.0, -2.5) + b"\x00\x00\x00\x00",
            signed=True,
            timestamp_10us=500020,
        )
        self.assertEqual(self.verifier.verify(raw_oversized).reason, "BAD_PAYLOAD_LEN")

        raw_bad_status = self.signer.build_frame(
            MSG_ID_AUTH_HEARTBEAT,
            encode_auth_heartbeat_payload(11, 9),
            signed=True,
            timestamp_10us=500030,
        )
        self.assertEqual(self.verifier.verify(raw_bad_status).reason, "BAD_PAYLOAD_VALUE")


class TestSafetyStateMachine(unittest.TestCase):
    def test_case4_alert_speed_cap_and_clean_recovery(self) -> None:
        sm = SafetyStateMachine(SafetyConfig(), home_ned=(0.0, 0.0, 0.0))
        sm.on_auth_heartbeat(0.0)
        self.assertTrue(sm.on_verified_waypoint(0.5, 30.0, 0.0, -2.5))
        self.assertEqual(sm.state, SafetyState.NORMAL)
        self.assertEqual(sm.speed_limit_mps, 3.0)

        # 3 bad frames within 5 s trigger ALERT
        sm.on_signature_reject(1.0, "BAD_SIGNATURE")
        sm.on_signature_reject(2.0, "BAD_SIGNATURE")
        self.assertEqual(sm.state, SafetyState.NORMAL)
        sm.on_signature_reject(3.0, "BAD_SIGNATURE")
        self.assertEqual(sm.state, SafetyState.ALERT)
        self.assertEqual(sm.speed_limit_mps, 1.5)

        # New external waypoint paused during ALERT
        self.assertFalse(sm.on_verified_waypoint(3.5, 50.0, 0.0, -2.5))
        self.assertEqual(sm.active_target_ned, (30.0, 0.0, -2.5))

        # Keep 1 Hz heartbeat alive across 5 s clean window -> auto-recovery at t=8.05 s
        for t in (4.0, 5.0, 6.0, 7.0, 8.0):
            sm.on_auth_heartbeat(t)
        out_before = sm.step(7.9, 0.05, (10.0, 0.0, -2.5), (1.5, 0.0, 0.0))
        self.assertEqual(out_before.state, SafetyState.ALERT)
        out_after = sm.step(8.05, 0.05, (10.2, 0.0, -2.5), (1.5, 0.0, 0.0))
        self.assertEqual(out_after.state, SafetyState.NORMAL)
        self.assertEqual(out_after.speed_limit_mps, 3.0)

    def test_case5_five_sec_timeout_latch_and_no_midflight_unlock(self) -> None:
        sm = SafetyStateMachine(SafetyConfig(), home_ned=(0.0, 0.0, 0.0))
        sm.on_auth_heartbeat(10.0)
        sm.on_verified_waypoint(10.1, 25.0, 0.0, -2.5)

        # At t=14.9 s (< 5.0 s since last heartbeat): still NORMAL
        out1 = sm.step(14.9, 0.05, (15.0, 0.0, -2.5), (2.0, 0.0, 0.0))
        self.assertEqual(out1.state, SafetyState.NORMAL)

        # At t=15.05 s (>= 5.0 s): latches ISOLATED_RETURN at cruise height above (0, 0)
        out2 = sm.step(15.05, 0.05, (15.0, 0.0, -2.5), (2.0, 0.0, 0.0))
        self.assertEqual(out2.state, SafetyState.ISOLATED_RETURN)
        self.assertTrue(out2.latched)
        self.assertEqual(out2.target_ned, (0.0, 0.0, -2.5))
        self.assertFalse(out2.request_land)

        # Mid-return resumed valid heartbeat & waypoint MUST NOT unlock latch
        self.assertFalse(sm.on_auth_heartbeat(16.0))
        self.assertFalse(sm.on_verified_waypoint(16.1, 40.0, 0.0, -2.5))
        self.assertEqual(sm.state, SafetyState.ISOLATED_RETURN)

        # Arriving above (0, 0, -2.5) within tolerances triggers Land
        out_home = sm.step(25.0, 0.05, (0.1, -0.1, -2.5), (0.1, 0.0, 0.0))
        self.assertTrue(out_home.request_land)

        # Cannot reset while armed or airborne; only succeeds after landed & disarmed
        self.assertFalse(sm.reset_after_disarm(landed=False, armed=True))
        self.assertFalse(sm.reset_after_disarm(landed=True, armed=True))
        self.assertTrue(sm.reset_after_disarm(landed=True, armed=False))
        self.assertEqual(sm.state, SafetyState.NORMAL)
        self.assertFalse(sm.latched)

    def test_timeout_race_before_heartbeat_and_no_unconfirmed_waypoint(self) -> None:
        sm = SafetyStateMachine(SafetyConfig(), home_ned=(0.0, 0.0, 0.0))
        # Must reject external waypoints before first authenticated heartbeat is established
        self.assertFalse(sm.on_verified_waypoint(1.0, 20.0, 0.0, -2.5))
        self.assertTrue(sm.on_auth_heartbeat(5.0))
        self.assertTrue(sm.on_verified_waypoint(5.5, 20.0, 0.0, -2.5))

        # At t=10.0 s (>= 5.0 s elapsed), heartbeat arriving BEFORE step() MUST still trigger latch
        self.assertFalse(sm.on_auth_heartbeat(10.0))
        self.assertEqual(sm.state, SafetyState.ISOLATED_RETURN)
        self.assertTrue(sm.latched)

    def test_reset_after_disarm_rejected_when_unlatched_or_airborne(self) -> None:
        sm = SafetyStateMachine(SafetyConfig(), home_ned=(0.0, 0.0, 0.0))
        sm.on_auth_heartbeat(0.0)
        sm.on_route_switch(1.0)
        self.assertEqual(sm.state, SafetyState.ALERT)
        # Unlatched ALERT must NOT allow reset_after_disarm to succeed
        self.assertFalse(sm.reset_after_disarm(landed=False, armed=True))
        self.assertFalse(sm.reset_after_disarm(landed=True, armed=False))
        self.assertEqual(sm.state, SafetyState.ALERT)

    def test_mock_closed_loop_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            clean_summary = run_clean_baseline(os.path.join(tmpdir, "clean.csv"))
            self.assertEqual(clean_summary["final_state"], "NORMAL")
            self.assertFalse(clean_summary["latched"])
            self.assertEqual(clean_summary["total_rejects"], 0)
            self.assertEqual(clean_summary["accepted_waypoints"], 1)
            self.assertGreater(clean_summary["final_pos_ned"][0], 38.0)

            csv_path = os.path.join(tmpdir, "sim.csv")
            summary = run_mock_scenario(csv_path)
            self.assertEqual(summary["final_state"], "ISOLATED_RETURN")
            self.assertTrue(summary["latched"])
            self.assertEqual(summary["total_rejects"], 3)
            self.assertIsNotNone(summary["landed_t"])
            # Ensure late waypoint at t=21.0 s (strictly AFTER heartbeat resumed at t=19.0 s) is ignored
            evt_map = dict(summary["events"])
            self.assertEqual(evt_map.get(19.0), "HB_RESUME:ACCEPT:HB")
            self.assertEqual(evt_map.get(21.0), "IGNORED:WP")
            fx, fy, fz = summary["final_pos_ned"]
            self.assertLess(abs(fx), 0.5)
            self.assertLess(abs(fy), 0.5)
            self.assertAlmostEqual(fz, 0.0, delta=0.05)


if __name__ == "__main__":
    unittest.main()
