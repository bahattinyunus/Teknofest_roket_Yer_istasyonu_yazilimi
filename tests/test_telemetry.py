# -*- coding: utf-8 -*-
"""TEKNOFEST Yer İstasyonu protokol, telemetri, kayıtçı ve simülatör birim testleri."""

import csv
import os
import tempfile
import unittest

import data
from simulator import RocketFlightSimulator
from telemetry import FlightTracker, TelemetryLogger, parse_telemetry_line


class TestTeknofestProtocol(unittest.TestCase):
    def setUp(self):
        data.reset_counter(0)

    def test_packet_structure_and_roundtrip(self):
        p1, p2 = data.paket(
            42,
            1523.5,
            1510.2,
            38.3991,
            33.7125,
            1490.0,
            38.3995,
            33.7130,
            1.25,
            -0.5,
            3.75,
            0.1,
            -0.2,
            9.81,
            12.5,
            data.PARACHUTE_DROGUE,
        )
        full = p1 + p2
        self.assertEqual(len(p1), 39)
        self.assertEqual(len(p2), 39)
        self.assertEqual(len(full), data.PACKET_SIZE)
        self.assertTrue(data.verify_checksum(full))

        decoded = data.decode_packet(full)
        self.assertEqual(decoded["takim_id"], 42)
        self.assertEqual(decoded["sayac"], 0)
        self.assertAlmostEqual(decoded["irtifa"], 1523.5, places=3)
        self.assertAlmostEqual(decoded["enlem"], 38.3991, places=4)
        self.assertAlmostEqual(decoded["ivme_z"], 9.81, places=3)
        self.assertEqual(decoded["parasut_durum"], data.PARACHUTE_DROGUE)

    def test_checksum_detects_corruption(self):
        pkt = data.encode_packet(
            7, 100.0, 100.0, 39.9, 32.8, 95.0, 39.9, 32.8, 0, 0, 0, 0, 0, 1.0, 5.0, 1
        )
        self.assertTrue(data.verify_checksum(pkt))
        corrupted = list(pkt)
        corrupted[10] ^= 0xFF
        self.assertFalse(data.verify_checksum(corrupted))
        with self.assertRaises(ValueError):
            data.decode_packet(corrupted)

    def test_counter_wraps_at_255(self):
        data.reset_counter(255)
        p1, p2 = data.paket(1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1)
        self.assertEqual((p1 + p2)[5], 255)
        p3, p4 = data.paket(1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1)
        self.assertEqual((p3 + p4)[5], 0)

    def test_parachute_status_codes(self):
        self.assertEqual(data.compute_parachute_status(False, False), 1)
        self.assertEqual(data.compute_parachute_status(True, False), 2)
        self.assertEqual(data.compute_parachute_status(False, True), 3)
        self.assertEqual(data.compute_parachute_status(True, True), 4)


class TestTelemetryAndTracker(unittest.TestCase):
    def test_parse_valid_and_invalid_lines(self):
        line = "250.5,248.0,39.92,32.83,0.1,0.2,9.8,1.0,2.0,3.0,15.0,1,0,240.0,39.92,32.83,12"
        frame = parse_telemetry_line(line, timestamp=1000.0)
        self.assertAlmostEqual(frame.irtifa, 250.5)
        self.assertTrue(frame.ates_1)
        self.assertFalse(frame.ates_2)
        self.assertEqual(frame.parasut_durum, data.PARACHUTE_DROGUE)
        self.assertEqual(frame.takim_id, 12)

        with self.assertRaises(ValueError):
            parse_telemetry_line("")
        with self.assertRaises(ValueError):
            parse_telemetry_line("1,2,3")

    def test_flight_tracker_velocity_apogee_and_latch(self):
        tracker = FlightTracker()
        f1 = parse_telemetry_line(
            "100,100,39.9,32.8,0,0,1,0,0,0,0,0,0,100,39.9,32.8,5", timestamp=10.0
        )
        f2 = parse_telemetry_line(
            "150,150,39.9,32.8,0,0,1,0,0,0,0,1,0,150,39.9,32.8,5", timestamp=11.0
        )
        f3 = parse_telemetry_line(
            "130,130,39.9,32.8,0,0,1,0,0,0,0,0,1,130,39.9,32.8,5", timestamp=12.0
        )
        tracker.update(f1)
        tracker.update(f2)
        self.assertGreater(tracker.vertical_velocity, 20.0)
        self.assertEqual(tracker.max_altitude, 150.0)
        self.assertEqual(tracker.parachute_status, data.PARACHUTE_DROGUE)

        tracker.update(f3)
        # ates_1 latch edildiği için her iki paraşüt de açık kalmalı
        self.assertEqual(tracker.parachute_status, data.PARACHUTE_BOTH)
        self.assertEqual(tracker.flight_phase, "ANA PARAŞÜT")

    def test_csv_logger_writes_rows(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            logger = TelemetryLogger(log_dir=tmpdir)
            path = logger.start()
            frame = parse_telemetry_line(
                "50,50,39.9,32.8,0,0,1,0,0,0,0,0,0,50,39.9,32.8,7", timestamp=2000.0
            )
            logger.log(frame, vertical_velocity=12.3, parachute_status=1)
            logger.close()

            self.assertTrue(os.path.exists(path))
            with open(path, encoding="utf-8") as fh:
                rows = list(csv.reader(fh))
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0][0], "iso_time")
            self.assertEqual(rows[1][2], "7")


class TestFlightSimulator(unittest.TestCase):
    def test_full_flight_lifecycle(self):
        sim = RocketFlightSimulator(team_id=99, main_chute_alt=600.0, seed=123)
        tracker = FlightTracker()
        for frame in sim.stream(dt=0.2, max_steps=1500):
            tracker.update(frame)

        self.assertTrue(sim.landed)
        self.assertGreater(tracker.max_altitude, 1000.0)
        self.assertTrue(tracker.ates1)
        self.assertTrue(tracker.ates2)
        self.assertEqual(tracker.parachute_status, data.PARACHUTE_BOTH)
        self.assertEqual(tracker.flight_phase, "İNİŞ TAMAMLANDI")


if __name__ == "__main__":
    unittest.main()
