import unittest
from types import SimpleNamespace
from unittest.mock import mock_open, patch

from src import sysinfo


class SystemInfoTests(unittest.TestCase):

    def test__model_cleanup(self):
        with patch("builtins.open", mock_open(read_data="model name : 12th Gen Intel(R) Core(TM) CPU @ 2.10GHz\n")):
            self.assertEqual(sysinfo.cpu_model(), "Intel Core")


    def test_missing_model_entry(self):
        with patch("builtins.open", mock_open(read_data="processor : 0\n")):
            self.assertEqual(sysinfo.cpu_model(), "Processor")


    def test_unreadable_information(self):
        with patch("builtins.open", side_effect=OSError):
            self.assertEqual(sysinfo.cpu_model(), "Processor")


    def test__counter_parsing(self):
        with patch("builtins.open", mock_open(read_data="cpu  1 2 3 4 5 6 7 8 9 10\n")):
            self.assertEqual(sysinfo.CpuSampler._read(), (36, 9))


    def test_malformed_counters(self):
        with patch("builtins.open", mock_open(read_data="cpu bad\n")):
            self.assertIsNone(sysinfo.CpuSampler._read())


    def test__usage_by_counter_delta(self):
        with patch.object(sysinfo.CpuSampler, "_read", side_effect=[(100, 40), (200, 65)]):
            self.assertEqual(sysinfo.CpuSampler().percent(), 75.0)


    def test__usage_without_a_baseline(self):
        with patch.object(sysinfo.CpuSampler, "_read", side_effect=[None, (200, 65)]):
            self.assertEqual(sysinfo.CpuSampler().percent(), 0.0)


    def test_nonincreasing_counters(self):
        with patch.object(sysinfo.CpuSampler, "_read", side_effect=[(100, 40), (99, 40)]):
            self.assertEqual(sysinfo.CpuSampler().percent(), 0.0)


    def test__usage_clamping(self):
        for idle, expected in [(30, 100.0), (75, 0.0)]:
            with self.subTest(idle=idle), patch.object(sysinfo.CpuSampler, "_read", side_effect=[(100, 40), (120, idle)]):
                self.assertEqual(sysinfo.CpuSampler().percent(), expected)


    def test_memory_unit_conversion(self):
        content = "MemTotal: 8192 kB\nMemAvailable: 2048 kB\n"
        with patch("builtins.open", mock_open(read_data=content)):
            self.assertEqual(sysinfo.memory(), (6144 * 1024, 8192 * 1024))


    def test_incomplete_memory_information(self):
        with patch("builtins.open", mock_open(read_data="MemTotal: 8192 kB\n")):
            self.assertIsNone(sysinfo.memory())


    def test_nonpositive_memory_totals(self):
        with patch("builtins.open", mock_open(read_data="MemTotal: 0 kB\nMemAvailable: 0 kB\n")):
            self.assertIsNone(sysinfo.memory())


    def test_unreadable_memory_information(self):
        with patch("builtins.open", side_effect=OSError):
            self.assertIsNone(sysinfo.memory())


    def test_physical_network_counter_aggregation(self):
        def counters(name, received, sent):
            return f"{name}: {received} 0 0 0 0 0 0 0 {sent}\n"
        interfaces = [("lo", 100, 100), ("docker0", 100, 100), ("veth0", 100, 100), ("eth0", 40, 15), ("wlan0", 5, 2)]
        content = "header\nheader\n" + "".join(counters(*row) for row in interfaces)
        with patch("builtins.open", mock_open(read_data=content)):
            self.assertEqual(sysinfo.NetSampler._read(), (45, 17))


    def test_network_rates_per_elapsed_second(self):
        with patch.object(sysinfo.NetSampler, "_read", side_effect=[(100, 50), (300, 100)]), patch.object(sysinfo.time, "monotonic", side_effect=[1, 3]):
            self.assertEqual(sysinfo.NetSampler().rates(), (100.0, 25.0))


    def test_network_rate_baseline_recovery(self):
        with patch.object(sysinfo.NetSampler, "_read", side_effect=[(100, 50), None, (500, 200), (540, 220)]), patch.object(sysinfo.time, "monotonic", side_effect=[1, 2, 3, 4]):
            sampler = sysinfo.NetSampler()
            self.assertEqual(sampler.rates(), (0.0, 0.0))
            self.assertEqual(sampler.rates(), (0.0, 0.0))
            self.assertEqual(sampler.rates(), (40.0, 20.0))


    def test_rapid_network_sample_handling(self):
        with patch.object(sysinfo.NetSampler, "_read", side_effect=[(100, 50), (110, 60), (300, 100)]), patch.object(sysinfo.time, "monotonic", side_effect=[1, 1.01, 3]):
            sampler = sysinfo.NetSampler()
            self.assertEqual(sampler.rates(), (0.0, 0.0))
            self.assertEqual(sampler.rates(), (100.0, 25.0))


    def test_network_counter_resets(self):
        with patch.object(sysinfo.NetSampler, "_read", side_effect=[(100, 50), (10, 5)]), patch.object(sysinfo.time, "monotonic", side_effect=[1, 2]):
            self.assertEqual(sysinfo.NetSampler().rates(), (0.0, 0.0))


    def test_reserved_blocks_in_disk_usage(self):
        stats = SimpleNamespace(f_blocks=100, f_bfree=40, f_bavail=30, f_frsize=4096)
        with patch.object(sysinfo.os, "statvfs", return_value=stats) as statvfs:
            self.assertEqual(sysinfo.disk_usage("/"), (60 * 4096, 90 * 4096))
        statvfs.assert_called_once_with("/")


    def test_disk_usage_errors(self):
        with patch.object(sysinfo.os, "statvfs", side_effect=OSError):
            self.assertIsNone(sysinfo.disk_usage("/missing"))


    def test_empty_disk_capacity(self):
        stats = SimpleNamespace(f_blocks=0, f_bfree=0, f_bavail=0, f_frsize=4096)
        with patch.object(sysinfo.os, "statvfs", return_value=stats):
            self.assertIsNone(sysinfo.disk_usage("/"))


    def test_separate_home_mount_detection(self):
        with patch.object(sysinfo.os.path, "ismount", return_value=True) as ismount:
            self.assertTrue(sysinfo.has_separate_home())
        ismount.assert_called_once_with("/home")

    def test_disk_size_display_units(self):
        for size, expected in [(2**30, "1.0 GB"), (100 * 2**30, "100 GB"), (2**40, "1.0 TB")]:
            with self.subTest(size=size):
                self.assertEqual(sysinfo.fmt_size(size), expected)

    def test_network_rate_display_units(self):
        for rate, expected in [(999, "999 B/s"), (1024, "1 KB/s"), (2**20, "1.0 MB/s")]:
            with self.subTest(rate=rate):
                self.assertEqual(sysinfo.fmt_rate(rate), expected)
