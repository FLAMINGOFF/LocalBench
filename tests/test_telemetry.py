"""Host counter fixtures. No privileged process or access to real power sensors."""

import json
import os
import plistlib
import threading
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from localbench import telemetry as t


def reading(elapsed, watts, source="meter", **extra):
    return {"elapsed_s": elapsed, "power_w": watts, "sources": {"power_w": source}, **extra}


class OSReaders(unittest.TestCase):
    def test_host_cpu_and_ram_are_real_and_serializable(self):
        result = t.snapshot(powermetrics=False, sidecar="")
        self.assertTrue(0 <= result["cpu_pct"] <= 100)
        self.assertGreater(result["memory_total_bytes"], 0)
        self.assertLessEqual(result["memory_used_bytes"], result["memory_total_bytes"])
        self.assertEqual(result["sources"]["memory_pct"], "psutil.virtual_memory")
        json.dumps(result, allow_nan=False)

    def test_gpu_preserves_idle_and_rejects_ambiguous_devices(self):
        def gpu(value):
            return {"PerformanceStatistics": {"Device Utilization %": value}}

        self.assertEqual(t._gpu_load(plistlib.dumps([gpu(0)])), 0)
        self.assertEqual(t._gpu_load(plistlib.dumps([gpu(37.5)])), 37.5)
        for data in ([], [gpu(20), gpu(30)], [gpu(101)], [gpu(True)]):
            self.assertIsNone(t._gpu_load(plistlib.dumps(data)))
        self.assertIsNone(t._gpu_load(b"not an ioreg dump"))

    def test_mac_scopes_and_throttle_evidence(self):
        calls = []

        def tool(args):
            calls.append(args)
            if args[0].endswith("ioreg"):
                return plistlib.dumps([{"PerformanceStatistics": {"Device Utilization %": 57}}])
            if args[0].endswith("pmset"):
                return b"CPU_Speed_Limit = 65;\nGPU_Speed_Limit = 83\n"
            return (b"CPU Power: 1000 mW\nGPU Power: 1570 mW\nCombined Power (CPU + GPU + ANE): 2570 mW\n"
                    b"GPU HW active residency: 42.5% (100 MHz)\nGPU die temperature: 61 C\n"
                    b"CPU die temperature: 65.2 C\nDRAM bandwidth: 8000 MB/s\n")

        with patch.object(t.sys, "platform", "darwin"), patch.object(t, "_read", side_effect=tool), \
                patch.object(t, "_thermal_state", return_value="fair"), \
                patch.object(t.psutil, "cpu_percent", return_value=87.1), \
                patch.object(t.capacity, "sample", return_value={"physical": 10, "available": 4, "pressure": "normal"}):
            row = t.snapshot(powermetrics=True, sidecar="", bandwidth_peak_gbps=40)
        self.assertEqual(row["power_w"], 2.57)
        self.assertEqual(row["thermal_state"], "fair")
        self.assertEqual(row["speed_limit_pct"], 65)
        self.assertTrue(row["throttled"])
        self.assertEqual(row["temperature_c"], 65.2)
        self.assertEqual(row["gpu_pct"], 42.5)
        self.assertEqual(row["bandwidth_gbps"], 8)
        self.assertEqual(row["bandwidth_pct"], 20)
        self.assertEqual(row["memory_pct"], 60)
        self.assertEqual(row["memory_pressure"], "normal")
        self.assertTrue(all(args[0] in ("/usr/sbin/ioreg", "/usr/bin/pmset", "/usr/bin/powermetrics")
                            for args in calls))

    def test_no_implicit_powermetrics_or_thermal_guessing(self):
        def tool(args):
            self.assertNotIn("powermetrics", args[0])
            if args[0].endswith("ioreg"):
                return plistlib.dumps([{"PowerTelemetryData": {"SystemLoad": 17200, "SystemPowerIn": 60000}}])
            return b"No CPU power status has been recorded"

        with patch.object(t.sys, "platform", "darwin"), patch.object(t, "_read", side_effect=tool), \
                patch.object(t, "_thermal_state", return_value="serious"), \
                patch.object(t.psutil, "cpu_percent", return_value=87.1), \
                patch.object(t.capacity, "sample", return_value={"physical": 10, "available": 4}):
            row = t.snapshot(powermetrics=False, sidecar="")
        self.assertEqual(row["power_w"], 17.2)
        self.assertEqual(row["thermal_state"], "serious")
        self.assertIsNone(row["throttled"])
        self.assertIsNone(row["gpu_pct"])
        self.assertIsNone(row["temperature_c"])

    def test_no_guess_from_partial_power_domains_or_wrong_units(self):
        row = {"thermal_state": None, "sources": {}}
        t._powermetrics(row, b"GPU Power: 8 W\nCombined Power (CPU + GPU + ANE): 15 mJ\n")
        self.assertNotIn("power_w", row)


class Sidecar(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "power.json"
        self.enterContext(patch.object(t, "_host"))
        self.enterContext(patch.object(t.time, "time", return_value=123))
        self.enterContext(patch.dict(os.environ, {"LOCALBENCH_TELEMETRY_FILE": str(self.path),
                                                 "LOCALBENCH_BANDWIDTH_PEAK_GBPS": "200"}))

    def write(self, data):
        self.path.write_text(json.dumps(data), encoding="utf-8")

    def test_byte_counter_deltas_have_decimal_units_and_never_use_resets(self):
        reader = t._Reader()
        self.write({"timestamp": 120, "dram_read_bytes": 10, "dram_write_bytes": 20})
        self.assertIsNone(reader.read()["bandwidth_gbps"])
        self.write({"timestamp": 122, "dram_read_bytes": 40_000_000_010, "dram_write_bytes": 60_000_000_020})
        sample = reader.read()
        self.assertEqual(sample["bandwidth_gbps"], 50)
        self.assertEqual(sample["bandwidth_pct"], 25)
        self.assertIsNone(reader.read()["bandwidth_gbps"])
        self.write({"timestamp": 123, "dram_read_bytes": 1, "dram_write_bytes": 80_000_000_020})
        self.assertIsNone(reader.read()["bandwidth_gbps"])

    def test_latest_jsonl_macmon_record_only(self):
        line = json.dumps({"timestamp": "1970-01-01T00:02:03+00:00", "sys_power": 35.5, "chip_power": 8,
                           "temp": {"cpu_temp_avg": 48, "gpu_temp_avg": 57},
                           "gpu_active_ratio": .125, "secret": "SENSITIVE"})
        self.path.write_text("garbage\n" + line + "\n", encoding="utf-8")
        row = t.snapshot()
        self.assertEqual(row["power_w"], 35.5)
        self.assertEqual(row["temperature_c"], 57)
        self.assertEqual(row["gpu_pct"], 12.5)
        self.assertIsNone(row["bandwidth_gbps"])
        self.assertNotIn("SENSITIVE", json.dumps(row))
        self.assertNotIn(str(self.path), json.dumps(row))

    def test_mactop_estimate_is_labeled(self):
        self.write([{"timestamp": 123, "soc_metrics": {"system_power": 41.2, "soc_temp": 45.5,
                                                       "dram_bw_combined_gbs": 60}, "thermal_state": "Normal"}])
        row = t.snapshot()
        self.assertEqual(row["thermal_state"], "nominal")
        self.assertEqual(row["bandwidth_pct"], 30)
        self.assertIn("estimated", row["sources"]["bandwidth_gbps"])

    def test_reject_stale_future_malformed_symlink_and_fifo(self):
        for stamp in (119, 129, "1970-01-01T00:02:03", None):
            self.write({"timestamp": stamp, "power_w": 7})
            self.assertIsNone(t.snapshot()["power_w"])
        self.path.write_text("bad input", encoding="utf-8")
        self.assertIsNone(t.snapshot()["power_w"])
        self.write({"timestamp": 123, "power_w": 7})
        alias = self.path.with_suffix(".link")
        alias.symlink_to(self.path)
        self.assertIsNone(t.snapshot(sidecar=alias)["power_w"])
        fifo = self.path.with_suffix(".fifo")
        os.mkfifo(fifo)
        self.assertIsNone(t.snapshot(sidecar=fifo)["power_w"])

    def test_malformed_values_are_not_readings(self):
        self.write({"timestamp": 123, "gpu_pct": 105, "power_w": "8", "temperature_c": True,
                    "thermal_state": "secret", "throttled": 1, "bandwidth_gbps": float("inf")})
        row = t.snapshot()
        for key in ("gpu_pct", "power_w", "temperature_c", "thermal_state", "throttled", "bandwidth_pct"):
            self.assertIsNone(row[key])
        self.assertNotIn("secret", json.dumps(row, allow_nan=False))

    def test_no_automatic_bandwidth_reference_or_clamping(self):
        self.write({"timestamp": 123, "bandwidth_gbps": 25})
        with patch.dict(os.environ, clear=True):
            self.assertIsNone(t.snapshot(sidecar=self.path)["bandwidth_pct"])
        row = t.snapshot(bandwidth_peak_gbps=20)
        self.assertEqual(row["bandwidth_pct"], 125)
        self.assertTrue(any("reference" in note for note in row["limitations"]))


class EnergyAndTiming(unittest.TestCase):
    def test_different_domains_and_references_do_not_share_a_mean(self):
        stats = t.summarize([
            reading(0, 10, "system", bandwidth_pct=20, bandwidth_peak_gbps=100),
            reading(1, 5, "chip", bandwidth_pct=10, bandwidth_peak_gbps=200),
        ], 20)
        self.assertEqual(stats["stats"]["power_w"]["n"], 2)
        self.assertIsNone(stats["stats"]["power_w"]["mean"])
        self.assertIsNone(stats["stats"]["bandwidth_pct"]["mean"])
        self.assertIsNone(stats["bandwidth_peak_gbps"])

    def test_trapezoid_tail_and_host_status(self):
        series = [reading(0, 10, throttled=False, thermal_state="fair"),
                  reading(1, 20, throttled=True, thermal_state="critical"),
                  reading(2, 30, throttled=False, thermal_state="nominal")]
        result = t.summarize(series, completion_tokens=100, duration_s=2.5)
        self.assertEqual(result["stats"]["power_w"], {"n": 3, "mean": 20, "min": 10, "max": 30})
        self.assertEqual(result["energy_j"], 55)
        self.assertEqual(result["energy_coverage_pct"], 100)
        self.assertEqual(result["joules_per_token"], .55)
        self.assertEqual(result["thermal_state"], "critical")
        self.assertTrue(result["throttled"])

    def test_short_stale_mixed_and_gapped_windows(self):
        for data in ([], [reading(0, 10)], [reading(0, 10), reading(1, None)],
                     [reading(0, 10), reading(4, 10)], [reading(0, 10), reading(1, 5, "chip")],
                     [reading(0, 10, power_timestamp=1), reading(1, 10, power_timestamp=1)]):
            with self.subTest(data=data):
                result = t.summarize(data, 5)
                self.assertIsNone(result["energy_j"])
                self.assertIsNone(result["joules_per_token"])
                self.assertIsNone(result["throttled"])
        partial = t.summarize([reading(0, 10), reading(1, 10), reading(2, None)], 20)
        self.assertEqual(partial["energy_j"], 10)
        self.assertEqual(partial["energy_coverage_pct"], 50)
        self.assertIsNone(partial["joules_per_token"])
        for count in (None, 0, -1, True):
            stats = t.summarize([reading(0, 10), reading(1, 10)], count)
            self.assertIsNone(stats["joules_per_token"])

    def test_live_monitor_and_callback_isolation(self):
        emitted, ready = [], threading.Event()

        def emit(row):
            emitted.append(row["elapsed_s"])
            row["sources"].clear()
            if len(emitted) >= 2:
                ready.set()

        with patch.object(t, "_host", side_effect=lambda r, _: t._put(r, "fixture", power_w=8)), \
                t.Monitor(emit, interval=.1, sidecar="") as monitor:
            self.assertTrue(ready.wait(timeout=3))
        monitor.stop()
        result = monitor.summary(50)
        self.assertEqual(result["count"], len(emitted))
        self.assertEqual(emitted, sorted(emitted))
        self.assertEqual(result["sources"]["power_w"], "fixture")
        self.assertEqual(result["stats"]["power_w"]["mean"], 8)
        self.assertFalse(monitor._thread.is_alive())
        with self.assertRaises(RuntimeError):
            monitor.start()

    def test_callback_and_sensor_errors_do_not_leak(self):
        def emit(_):
            raise OSError("secret callback")

        with patch.object(t, "_host", side_effect=OSError("secret meter")), t.Monitor(emit) as monitor:
            pass
        result = monitor.summary()
        self.assertIsNone(result["energy_j"])
        self.assertNotIn("secret", json.dumps(result))
        self.assertIn("Live telemetry callback failed", result["limitations"])
