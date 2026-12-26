"""脱敏合成数据 + 替身测试。无网络、设备操作或 DLL 加载。"""
import json
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import bench_lamp
from importlib.util import find_spec
if not find_spec('serial'):
    raise unittest.SkipTest("需安装台架串口依赖")
import board_codec as codec


BEGIN = b"-" * 20 + b" create JSON tree " + b"-" * 19
END = b"-" * 20 + b"create JSON tree " + b"-" * 19


def sample(**values):
    data = dict(Temp="20.50", Humi="44.4", Lumi="56", carSpd="0", btrNum="89",
                elecST="12", doorSt="OFF", egnSt="OFF", lampSt="OFF", condiStr="OFF",
                demiStr="OFF", faceStr="OFF", wheelSt="0000024", fenDegree="1",
                tempDegree="24", carstaStr="1", traffic="ENGIN")
    data.update(values)
    return json.dumps({"services": [{"service_id": "SmartCockpit", "properties": data}]}).encode("ascii")


class BoardTests(unittest.TestCase):
    def test_fragmented_and_interrupted(self):
        # A voice message interrupts the property key at a USB read boundary.
        raw = sample(lampSt="ON").replace(b"lampSt", b"la" + b"info=0b\r\nusart_su_RXpacket=0b \r\n" + b"mpSt")
        lead = b"[DIAG] can72a=0 canRx=2\r\n" + BEGIN + b"\r\n"
        data = lead + raw + b"\r\n" + END + b"\r\n"
        offset = data.index(b"usart_su")
        s = Mock()
        s.read.side_effect = [data[:offset], data[offset:offset + 9], data[offset + 9:]]
        f = codec.Frames()
        p = next(p for p in (f.feed(line) for line in codec.board_lines(s)) if p is not None)
        self.assertEqual((f.good, f.bad, len(p)), (1, 0, 17))
        self.assertEqual((p["lampSt"], p["Temp"], p["Humi"], p["wheelSt"]), ("ON", 21, 44, "0000024"))
        self.assertEqual(json.loads(codec.payload(p)),
                         {"services": [{"service_id": "SmartCockpit", "properties": p}]})
        s.write.assert_not_called()

    def test_truncated_and_oversized_then_valid(self):
        f = codec.Frames()
        for line in (BEGIN, sample()[:90], BEGIN, b"x"*2001, END, BEGIN, b"{}", END, BEGIN, sample()):
            self.assertIsNone(f.feed(line))
        self.assertEqual(f.feed(END)["lampSt"], "OFF")
        self.assertEqual((f.good, f.bad), (1, 3))

    def test_invalid_telemetry(self):
        for raw in (sample(other="0"), sample(Temp="20.2345"), sample(Humi="100.01"),
                    sample(egnSt="on"), sample(btrNum=80), sample(fenDegree="4444"),
                    sample(traffic="unknown"), sample().replace(b'SmartCockpit', b'Other'),
                    sample().replace(b'"lampSt"', b'"lampSt":"ON","lampSt"'),
                    sample().replace(b'"lampSt"', b'"LampST"')):
            self.assertIsNone(codec.parse_frame(raw))
        props = codec.parse_frame(sample())
        for change in (dict(elecST=True), dict(Temp=101), dict(doorSt=None), dict(extra=1)):
            with self.assertRaises(ValueError):
                codec.payload({**props, **change})

    @patch.object(codec.serial, "Serial")
    @patch.object(codec.list_ports, "comports")
    def test_different_port(self, ports, serial):
        ports.return_value = [SimpleNamespace(device="COM27", description="USB-SERIAL CH340")]
        obj = codec.open_board("com27")
        self.assertEqual(obj.port, "COM27")
        self.assertFalse(obj.dtr)
        self.assertFalse(obj.rts)
        obj.open.assert_called_once_with()
        obj.write.assert_not_called()
        with self.assertRaises(RuntimeError):
            codec.open_board("COM43")
        with self.assertRaises(ValueError):
            codec.open_board("COM0")
        self.assertEqual(serial.call_count, 1)


class LampTests(unittest.TestCase):
    def setUp(self):
        self.ports = self.enterContext(patch.object(codec.list_ports, "comports"))
        self.port = SimpleNamespace(device="COM34", vid=0x2E3C, pid=0x5750, hwid="test",
                                    serial_number="test", location="port-A")
        self.ports.return_value = [self.port]
        self.driver = self.enterContext(patch.object(bench_lamp, "_driver"))
        self.dll = self.driver.return_value
        for fn in ("VCI_OpenDevice", "VCI_InitCAN", "VCI_StartCAN", "VCI_Transmit", "VCI_CloseDevice"):
            getattr(self.dll, fn).return_value = 1
        self.lamp = bench_lamp.BenchLamp("com34", "ControlCAN.dll")
        self.addCleanup(self.lamp.close)

    def test_fixed_light_only(self):
        self.lamp.open()
        self.dll.VCI_Transmit.assert_not_called()
        for bad in ("OPEN", "on", True, 1, None):
            with self.assertRaises(ValueError):
                self.lamp.light(bad)
        self.dll.VCI_Transmit.assert_not_called()
        for state, value in (("ON", 8), ("OFF", 0)):
            self.lamp.light(state)
            dev, index, channel, pointer, size = self.dll.VCI_Transmit.call_args.args
            self.assertEqual((dev, index, channel, size), (4, 0, 0, 1))
            frame = pointer._obj
            self.assertEqual((frame.ID, frame.ExternFlag, frame.RemoteFlag, frame.DataLen), (0x72B, 0, 0, 8))
            self.assertEqual(bytes(frame.Data), bytes([value]) + b"\0"*7)
        self.lamp.close()
        self.assertEqual(self.dll.VCI_Transmit.call_count, 2)
        self.dll.VCI_CloseDevice.assert_called_once_with(4, 0)

    def test_wrong_and_duplicate_adapter(self):
        with self.assertRaises(RuntimeError):
            bench_lamp.BenchLamp("COM4", "unused").open()
        self.ports.return_value = [self.port, self.port]
        with self.assertRaises(RuntimeError):
            self.lamp.open()
        self.driver.assert_not_called()

    def test_adapter_changed(self):
        self.lamp.open()
        self.port.location = "port-B"
        with self.assertRaises(RuntimeError):
            self.lamp.light("ON")
        self.dll.VCI_Transmit.assert_not_called()
        self.dll.VCI_CloseDevice.assert_called_once_with(4, 0)

    def test_reject_non_main_thread(self):
        with ThreadPoolExecutor(1) as pool, self.assertRaises(RuntimeError):
            pool.submit(self.lamp.open).result()
        self.driver.assert_not_called()

    def test_start_failure_closes(self):
        self.dll.VCI_StartCAN.return_value = 0
        with self.assertRaises(RuntimeError):
            self.lamp.open()
        self.dll.VCI_CloseDevice.assert_called_once_with(4, 0)

    def test_invalid_local_file_rejected(self):
        with patch.object(bench_lamp._ct, "WinDLL", create=True) as loader:
            with self.assertRaises(RuntimeError):
                bench_lamp.check_driver(__file__)
            loader.assert_not_called()


if __name__ == "__main__":
    unittest.main()
