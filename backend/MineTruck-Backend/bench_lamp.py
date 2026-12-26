"""隔离教学台架专用的前照灯接口。只由主线程使用。

调用方须先确认小车电源和控制线断开、全车静止、引擎关闭、仿真器已停止。
上层负责授权、同步现有灯态和核验新的主板回报。发送成功并不证明灯亮。
"""

import ctypes as _ct
import hashlib as _hashlib
import os as _os
import re as _re
from pathlib import Path as _Path
import platform as _platform
import threading as _threading


__all__ = ["BenchLamp", "check_driver"]

_SHA256 = "558504081b84c582044c2a68745c8e06d97395ab5e1a47175165c8fb1181d618"
_U32, _U8 = _ct.c_uint32, _ct.c_uint8


class _Config(_ct.Structure):
    _fields_ = [
        ("AccCode", _U32), ("AccMask", _U32), ("Reserved", _U32),
        ("Filter", _U8), ("Timing0", _U8), ("Timing1", _U8), ("Mode", _U8),
    ]


class _LampFrame(_ct.Structure):
    _fields_ = [
        ("ID", _U32), ("TimeStamp", _U32), ("TimeFlag", _U8),
        ("SendType", _U8), ("RemoteFlag", _U8), ("ExternFlag", _U8),
        ("DataLen", _U8), ("Data", _U8 * 8), ("Reserved", _U8 * 3),
    ]


def _main_only():
    if _threading.current_thread() is not _threading.main_thread():
        raise RuntimeError("台架灯控只能由主线程调用")


def _course_adapter(requested_port):
    from serial.tools import list_ports

    matches = [p for p in list_ports.comports() if (p.vid, p.pid) == (0x2E3C, 0x5750)]
    if len(matches) != 1 or matches[0].device.upper() != requested_port:
        raise RuntimeError(f"未在 {requested_port} 找到唯一的教学 USB-CAN。请直连电脑、核对端口，并断开多余的同型号适配器。")
    port = matches[0]
    return port.hwid, port.serial_number, port.location


def check_driver(dll_path):
    """检查本地课程原版 x64 DLL 并返回绝对路径。不加载 DLL，不访问适配器。"""
    if (_os.name != "nt" or _ct.sizeof(_ct.c_void_p) != 8
            or _platform.machine().lower() not in ("amd64", "x86_64")):
        raise RuntimeError("仅支持 Windows x64 和 64 位 Python")
    if (_ct.sizeof(_Config) != 16 or _ct.sizeof(_LampFrame) != 24
            or _LampFrame.Data.offset != 13):
        raise RuntimeError("教学 USB-CAN 库的数据结构不匹配")
    try:
        selected = _Path(dll_path)
        if str(selected).startswith(("\\", "//")):
            raise ValueError
        path = selected.resolve(strict=True)
        if (str(path).startswith(("\\", "//")) or not path.is_file()
                or path.name.lower() != "controlcan.dll"):
            raise ValueError
        with path.open("rb") as source:
            digest = _hashlib.file_digest(source, "sha256").hexdigest()
    except (OSError, TypeError, RuntimeError, ValueError):
        raise RuntimeError("请在本机选择课程仿真器目录下的 driver/x64/ControlCAN.dll 文件。") from None
    if digest != _SHA256:
        raise RuntimeError("驱动文件校验失败。请使用课程 CAN_V2_1216 的 x64 版 ControlCAN.dll。")
    return path


def _driver(dll_path):
    path = check_driver(dll_path)
    # 仅载入已核验的绝对路径，依赖项只在 Windows System32 目录查找。
    try:
        dll = _ct.WinDLL(str(path), winmode=0x00000800)
    except OSError:
        raise RuntimeError("无法加载教学驱动。请确认使用 Windows x64、64 位 Python 和配套驱动。") from None
    channel = [_U32, _U32, _U32]
    for fn, args in (
        (dll.VCI_OpenDevice, channel),
        (dll.VCI_InitCAN, channel + [_ct.POINTER(_Config)]),
        (dll.VCI_StartCAN, channel),
        (dll.VCI_Transmit, channel + [_ct.POINTER(_LampFrame), _U32]),
        (dll.VCI_CloseDevice, [_U32, _U32]),
    ):
        fn.argtypes = args
        fn.restype = _U32
    return dll


class BenchLamp:
    """课程 CAN0 500 Kbps 单次灯控。打开和关闭都不发送报文。"""

    __slots__ = ("_dll", "_adapter", "_port", "_path")

    def __init__(self, port, dll_path):
        if not isinstance(port, str) or not _re.fullmatch(r"COM[1-9][0-9]{0,2}", port.strip().upper()):
            raise ValueError("请填写教学 USB-CAN 实际 COM 号。")
        self._port = port.strip().upper()
        self._path = dll_path
        self._dll = None
        self._adapter = None

    def open(self):
        _main_only()
        if self._dll is not None:
            raise RuntimeError("台架灯控已打开")
        adapter = _course_adapter(self._port)
        dll = _driver(self._path)
        if dll.VCI_OpenDevice(4, 0, 0) != 1:
            raise RuntimeError("无法打开教学 USB-CAN，请确认教学仿真器已停止")
        self._dll = dll
        self._adapter = adapter
        try:
            cfg = _Config(AccMask=0xFFFFFFFF, Filter=1, Timing0=0, Timing1=0x1C, Mode=0)
            if dll.VCI_InitCAN(4, 0, 0, _ct.byref(cfg)) != 1:
                raise RuntimeError("教学 CAN0 初始化失败")
            if dll.VCI_StartCAN(4, 0, 0) != 1:
                raise RuntimeError("教学 CAN0 启动失败")
        except BaseException:
            self.close()
            raise

    def light(self, value):
        _main_only()
        if type(value) is not str or value not in ("ON", "OFF"):
            raise ValueError("灯光仅支持 ON 或 OFF")
        if self._dll is None:
            raise RuntimeError("台架灯控未打开")
        try:
            if _course_adapter(self._port) != self._adapter:
                raise RuntimeError("教学 USB-CAN 已变更，已阻止灯控")
            # 授课手册 4.4 的前照灯，HMI 固件只接收标准数据帧。
            # 只发一个单次发送请求，无定时器、重试、通用帧入口或其他控制位。
            lamp = _LampFrame(ID=0x72B, SendType=1, DataLen=8)
            lamp.Data[0] = 0x08 if value == "ON" else 0
            if self._dll.VCI_Transmit(4, 0, 0, _ct.byref(lamp), 1) != 1:
                raise RuntimeError("前照灯发送失败，未收到适配器确认")
        except BaseException:
            self.close()
            raise

    def close(self):
        _main_only()
        dll, self._dll, self._adapter = self._dll, None, None
        if dll is not None and dll.VCI_CloseDevice(4, 0) != 1:
            raise RuntimeError("关闭教学 USB-CAN 失败")
