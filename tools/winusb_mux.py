#!/usr/bin/env python3
"""Direct Windows WinUSB client for UniXNU-dagu's DaguUsbMux interface (VID_05AC:PID_8600 MI_02)."""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import struct
import sys
import threading
import time

# GUID registered on USB\VID_05AC&PID_8600&MI_02\6&98EA0C0&1&0002
IF_GUID_STR = "{63B9A1B2-5E10-4D3A-9C4F-DA6005AC8600}"

DIGCF_PRESENT = 0x02
DIGCF_DEVICEINTERFACE = 0x10
GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x01
FILE_SHARE_WRITE = 0x02
OPEN_EXISTING = 3
FILE_ATTRIBUTE_NORMAL = 0x80
FILE_FLAG_OVERLAPPED = 0x40000000
PIPE_TRANSFER_TIMEOUT = 0x03
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

PROTO_VERSION = 0
PROTO_TCP = 6
MAGIC_TX = 0xFEEDFACE
TCP_FIN = 0x01
TCP_SYN = 0x02
TCP_RST = 0x04
TCP_PSH = 0x08
TCP_ACK = 0x10


class GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", wt.DWORD),
        ("Data2", wt.WORD),
        ("Data3", wt.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    @classmethod
    def from_str(cls, s: str) -> "GUID":
        import uuid
        u = uuid.UUID(s)
        b = u.bytes_le
        d1, d2, d3 = struct.unpack_from("<IHH", b, 0)
        d4 = (ctypes.c_ubyte * 8).from_buffer_copy(b[8:16])
        return cls(d1, d2, d3, d4)


class SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.DWORD),
        ("InterfaceClassGuid", GUID),
        ("Flags", wt.DWORD),
        ("Reserved", ctypes.POINTER(wt.ULONG)),
    ]


class USB_INTERFACE_DESCRIPTOR(ctypes.Structure):
    _fields_ = [
        ("bLength", ctypes.c_ubyte),
        ("bDescriptorType", ctypes.c_ubyte),
        ("bInterfaceNumber", ctypes.c_ubyte),
        ("bAlternateSetting", ctypes.c_ubyte),
        ("bNumEndpoints", ctypes.c_ubyte),
        ("bInterfaceClass", ctypes.c_ubyte),
        ("bInterfaceSubClass", ctypes.c_ubyte),
        ("bInterfaceProtocol", ctypes.c_ubyte),
        ("iInterface", ctypes.c_ubyte),
    ]


class WINUSB_PIPE_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("PipeType", ctypes.c_int),
        ("PipeId", ctypes.c_ubyte),
        ("MaximumPacketSize", wt.USHORT),
        ("Interval", ctypes.c_ubyte),
    ]


k32 = ctypes.windll.kernel32
setupapi = ctypes.windll.setupapi
winusb = ctypes.windll.winusb

setupapi.SetupDiGetClassDevsW.argtypes = [ctypes.POINTER(GUID), wt.LPCWSTR, wt.HWND, wt.DWORD]
setupapi.SetupDiGetClassDevsW.restype = wt.HANDLE
setupapi.SetupDiEnumDeviceInterfaces.argtypes = [
    wt.HANDLE, ctypes.c_void_p, ctypes.POINTER(GUID), wt.DWORD, ctypes.POINTER(SP_DEVICE_INTERFACE_DATA)
]
setupapi.SetupDiEnumDeviceInterfaces.restype = wt.BOOL
setupapi.SetupDiGetDeviceInterfaceDetailW.argtypes = [
    wt.HANDLE, ctypes.POINTER(SP_DEVICE_INTERFACE_DATA), ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD), ctypes.c_void_p
]
setupapi.SetupDiGetDeviceInterfaceDetailW.restype = wt.BOOL
setupapi.SetupDiDestroyDeviceInfoList.argtypes = [wt.HANDLE]

k32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, wt.HANDLE]
k32.CreateFileW.restype = wt.HANDLE
k32.CloseHandle.argtypes = [wt.HANDLE]

winusb.WinUsb_Initialize.argtypes = [wt.HANDLE, ctypes.POINTER(wt.HANDLE)]
winusb.WinUsb_Initialize.restype = wt.BOOL
winusb.WinUsb_Free.argtypes = [wt.HANDLE]
winusb.WinUsb_QueryInterfaceSettings.argtypes = [wt.HANDLE, ctypes.c_ubyte, ctypes.POINTER(USB_INTERFACE_DESCRIPTOR)]
winusb.WinUsb_QueryInterfaceSettings.restype = wt.BOOL
winusb.WinUsb_QueryPipe.argtypes = [wt.HANDLE, ctypes.c_ubyte, ctypes.c_ubyte, ctypes.POINTER(WINUSB_PIPE_INFORMATION)]
winusb.WinUsb_QueryPipe.restype = wt.BOOL
winusb.WinUsb_SetPipePolicy.argtypes = [wt.HANDLE, ctypes.c_ubyte, wt.ULONG, wt.ULONG, ctypes.c_void_p]
winusb.WinUsb_SetPipePolicy.restype = wt.BOOL
winusb.WinUsb_WritePipe.argtypes = [wt.HANDLE, ctypes.c_ubyte, ctypes.c_void_p, wt.ULONG, ctypes.POINTER(wt.ULONG), ctypes.c_void_p]
winusb.WinUsb_WritePipe.restype = wt.BOOL
winusb.WinUsb_ReadPipe.argtypes = [wt.HANDLE, ctypes.c_ubyte, ctypes.c_void_p, wt.ULONG, ctypes.POINTER(wt.ULONG), ctypes.c_void_p]
winusb.WinUsb_ReadPipe.restype = wt.BOOL


def find_device_path(guid_str: str = IF_GUID_STR) -> str:
    g = GUID.from_str(guid_str)
    hinfo = setupapi.SetupDiGetClassDevsW(ctypes.byref(g), None, None, DIGCF_PRESENT | DIGCF_DEVICEINTERFACE)
    if not hinfo or hinfo == INVALID_HANDLE_VALUE:
        raise OSError("SetupDiGetClassDevsW failed")
    try:
        did = SP_DEVICE_INTERFACE_DATA()
        did.cbSize = ctypes.sizeof(did)
        if not setupapi.SetupDiEnumDeviceInterfaces(hinfo, None, ctypes.byref(g), 0, ctypes.byref(did)):
            raise OSError(f"Device interface {guid_str} not found (err={k32.GetLastError()})")
        req = wt.DWORD(0)
        setupapi.SetupDiGetDeviceInterfaceDetailW(hinfo, ctypes.byref(did), None, 0, ctypes.byref(req), None)
        buf = ctypes.create_string_buffer(req.value)
        # cbSize is 8 on 64-bit Windows, 6 on 32-bit
        cb = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 6
        struct.pack_into("<I", buf, 0, cb)
        if not setupapi.SetupDiGetDeviceInterfaceDetailW(hinfo, ctypes.byref(did), buf, req.value, ctypes.byref(req), None):
            raise OSError(f"SetupDiGetDeviceInterfaceDetailW failed (err={k32.GetLastError()})")
        return ctypes.wstring_at(ctypes.addressof(buf) + 4)
    finally:
        setupapi.SetupDiDestroyDeviceInfoList(hinfo)


class WinUsbMux:
    def __init__(self, read_timeout_ms: int = 1500, write_timeout_ms: int = 3000):
        self.path = find_device_path()
        self.hdev = k32.CreateFileW(
            self.path,
            GENERIC_READ | GENERIC_WRITE,
            FILE_SHARE_READ | FILE_SHARE_WRITE,
            None,
            OPEN_EXISTING,
            FILE_ATTRIBUTE_NORMAL | FILE_FLAG_OVERLAPPED,
            None,
        )
        if not self.hdev or self.hdev == INVALID_HANDLE_VALUE:
            raise OSError(f"CreateFileW({self.path}) failed (err={k32.GetLastError()})")
        self.hwin = wt.HANDLE()
        if not winusb.WinUsb_Initialize(self.hdev, ctypes.byref(self.hwin)):
            err = k32.GetLastError()
            k32.CloseHandle(self.hdev)
            raise OSError(f"WinUsb_Initialize failed (err={err})")

        iface = USB_INTERFACE_DESCRIPTOR()
        if not winusb.WinUsb_QueryInterfaceSettings(self.hwin, 0, ctypes.byref(iface)):
            raise OSError(f"QueryInterfaceSettings failed (err={k32.GetLastError()})")
        self.iface_info = (iface.bInterfaceNumber, iface.bInterfaceClass, iface.bInterfaceSubClass, iface.bInterfaceProtocol)
        self.ep_in = None
        self.ep_out = None
        for i in range(iface.bNumEndpoints):
            pi = WINUSB_PIPE_INFORMATION()
            if winusb.WinUsb_QueryPipe(self.hwin, 0, i, ctypes.byref(pi)):
                if pi.PipeId & 0x80:
                    self.ep_in = pi.PipeId
                else:
                    self.ep_out = pi.PipeId
        if self.ep_in is None or self.ep_out is None:
            raise RuntimeError(f"Bulk endpoints missing: in={self.ep_in} out={self.ep_out}")

        rt = wt.ULONG(read_timeout_ms)
        wt_ = wt.ULONG(write_timeout_ms)
        winusb.WinUsb_SetPipePolicy(self.hwin, self.ep_in, PIPE_TRANSFER_TIMEOUT, ctypes.sizeof(rt), ctypes.byref(rt))
        winusb.WinUsb_SetPipePolicy(self.hwin, self.ep_out, PIPE_TRANSFER_TIMEOUT, ctypes.sizeof(wt_), ctypes.byref(wt_))

        self.rx_buf = bytearray()
        self.tx_seq = 0
        self.rx_seq = 0
        self.version = 1
        self.lock = threading.Lock()
        self._next_port = 40000

    def close(self):
        if getattr(self, "hwin", None):
            winusb.WinUsb_Free(self.hwin)
            self.hwin = None
        if getattr(self, "hdev", None):
            k32.CloseHandle(self.hdev)
            self.hdev = None

    def write_raw(self, data: bytes):
        if not data:
            return
        mv = memoryview(data)
        off = 0
        while off < len(data):
            chunk = data[off : off + 65536]
            sent = wt.ULONG(0)
            ok = winusb.WinUsb_WritePipe(self.hwin, self.ep_out, chunk, len(chunk), ctypes.byref(sent), None)
            if not ok:
                raise OSError(f"WinUsb_WritePipe failed (err={k32.GetLastError()})")
            off += sent.value

    def read_chunk(self, size: int = 65536) -> bytes:
        buf = ctypes.create_string_buffer(size)
        got = wt.ULONG(0)
        ok = winusb.WinUsb_ReadPipe(self.hwin, self.ep_in, buf, size, ctypes.byref(got), None)
        if not ok:
            err = k32.GetLastError()
            if err == 121:  # ERROR_SEM_TIMEOUT
                return b""
            raise OSError(f"WinUsb_ReadPipe failed (err={err})")
        return buf.raw[: got.value]

    def recv_frame(self, timeout_s: float = 2.0):
        deadline = time.monotonic() + timeout_s
        while True:
            if len(self.rx_buf) >= 8:
                proto, length = struct.unpack_from(">II", self.rx_buf, 0)
                if len(self.rx_buf) >= length:
                    raw = bytes(self.rx_buf[:length])
                    del self.rx_buf[:length]
                    if proto == PROTO_VERSION:
                        return proto, 1, raw[8:]
                    if length >= 16:
                        magic, txs, rxs = struct.unpack_from(">IHH", raw, 8)
                        if magic in (0xFACEFACE, 0xFEEDFACE):
                            self.rx_seq = txs
                            return proto, 2, raw[16:]
                    return proto, 1, raw[8:]
            if time.monotonic() >= deadline:
                return None
            chunk = self.read_chunk()
            if chunk:
                self.rx_buf.extend(chunk)

    def send_version(self):
        frame = struct.pack(">5I", PROTO_VERSION, 20, 2, 8, 0)
        self.write_raw(frame)
        # Drain reply
        for _ in range(5):
            r = self.recv_frame(timeout_s=1.0)
            if r is None:
                break
            proto, ver, payload = r
            if proto == PROTO_VERSION and len(payload) >= 12:
                dv, feat, _ = struct.unpack_from(">III", payload, 0)
                self.version = 2 if dv >= 2 else 1
                return dv, feat
        return None

    def send_tcp(self, sport: int, dport: int, seq: int, ack: int, flags: int, payload: bytes = b""):
        hdr = struct.pack(">HHIIBBHHH", sport, dport, seq & 0xFFFFFFFF, ack & 0xFFFFFFFF, 0x50, flags, 0x4000, 0, 0)
        seg = hdr + payload
        if self.version >= 2:
            self.tx_seq = (self.tx_seq + 1) & 0xFFFF
            total = 16 + len(seg)
            fh = struct.pack(">IIIHH", PROTO_TCP, total, MAGIC_TX, self.tx_seq, self.rx_seq)
        else:
            total = 8 + len(seg)
            fh = struct.pack(">II", PROTO_TCP, total)
        self.write_raw(fh + seg)

    def alloc_port(self) -> int:
        p = self._next_port
        self._next_port = 40000 if p >= 60000 else p + 1
        return p

    def tcp_exchange(self, dport: int, send_data: bytes, timeout_s: float = 10.0) -> bytes:
        sport = self.alloc_port()
        seq = 1
        ack = 0
        # 1. SYN
        self.send_tcp(sport, dport, seq, 0, TCP_SYN)
        seq += 1
        deadline = time.monotonic() + timeout_s
        connected = False
        while time.monotonic() < deadline:
            r = self.recv_frame(timeout_s=1.0)
            if r is None:
                continue
            proto, _, seg = r
            if proto != PROTO_TCP or len(seg) < 20:
                continue
            s_p, d_p, r_seq, r_ack, doff_b, flags, win, csum, urg = struct.unpack_from(">HHIIBBHHH", seg, 0)
            if s_p != dport or d_p != sport:
                continue
            if flags & TCP_RST:
                raise ConnectionRefusedError(f"Device RST port {dport}")
            if (flags & (TCP_SYN | TCP_ACK)) == (TCP_SYN | TCP_ACK):
                ack = (r_seq + 1) & 0xFFFFFFFF
                self.send_tcp(sport, dport, seq, ack, TCP_ACK)
                connected = True
                break
        if not connected:
            raise TimeoutError(f"SYN-ACK timeout on port {dport}")

        # 2. Send data in 4096-byte chunks
        off = 0
        while off < len(send_data):
            chunk = send_data[off : off + 4096]
            self.send_tcp(sport, dport, seq, ack, TCP_ACK | TCP_PSH, chunk)
            seq = (seq + len(chunk)) & 0xFFFFFFFF
            off += len(chunk)

        # 3. Receive until FIN or idle after receiving response
        out = bytearray()
        last_rx = time.monotonic()
        while time.monotonic() < deadline:
            r = self.recv_frame(timeout_s=0.6)
            if r is None:
                if out and time.monotonic() - last_rx > 1.2:
                    break
                continue
            proto, _, seg = r
            if proto != PROTO_TCP or len(seg) < 20:
                continue
            s_p, d_p, r_seq, r_ack, doff_b, flags, win, csum, urg = struct.unpack_from(">HHIIBBHHH", seg, 0)
            if s_p != dport or d_p != sport:
                continue
            hlen = (doff_b >> 4) * 4
            payload = seg[hlen:]
            if payload:
                out.extend(payload)
                ack = (r_seq + len(payload)) & 0xFFFFFFFF
                self.send_tcp(sport, dport, seq, ack, TCP_ACK)
                last_rx = time.monotonic()
            if flags & TCP_FIN:
                ack = (ack + 1) & 0xFFFFFFFF
                self.send_tcp(sport, dport, seq, ack, TCP_FIN | TCP_ACK)
                break
            if flags & TCP_RST:
                break
        return bytes(out)


def main():
    m = WinUsbMux()
    try:
        print(f"OPENED path={m.path} iface={m.iface_info} ep_in=0x{m.ep_in:02x} ep_out=0x{m.ep_out:02x}")
        ver = m.send_version()
        print(f"VERSION_HANDSHAKE={ver} mux_version={m.version}")
        req = b"GET /api/health HTTP/1.1\r\nHost: 127.0.0.1:8766\r\nConnection: close\r\n\r\n"
        resp = m.tcp_exchange(8766, req, timeout_s=8.0)
        print("=== /api/health ===")
        print(resp.decode("utf-8", "replace"))
    finally:
        m.close()


if __name__ == "__main__":
    main()
