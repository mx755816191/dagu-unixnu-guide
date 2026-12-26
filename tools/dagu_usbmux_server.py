#!/usr/bin/env python3
"""Minimal multi-session usbmuxd TCP server on 127.0.0.1:27016 backed by WinUsbMux (VID_05AC:PID_8600 MI_02)."""
from __future__ import annotations

import json
import os
import plistlib
import socket
import struct
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from winusb_mux import WinUsbMux, PROTO_TCP, TCP_ACK, TCP_FIN, TCP_PSH, TCP_RST, TCP_SYN

DEVICE_ID = 1
UDID = "00008101-DAGU000000000001"
PAIR_DIR = Path(__file__).resolve().parent / "pair_records"
PAIR_DIR.mkdir(exist_ok=True)
BUID = "DAGU-WINUSB-MUX-0000-000000000001"


class MuxSession:
    def __init__(self, manager: "DaguUsbmuxBridge", client: socket.socket, sport: int, dport: int):
        self.mgr = manager
        self.client = client
        self.sport = sport
        self.dport = dport
        self.seq = 1
        self.ack = 0
        self.connected = threading.Event()
        self.closed = False
        self.rst = False
        self.lock = threading.Lock()
        self.rx_win_end = 0
        self.tx_buf_lock = threading.Lock()

    def on_segment(self, r_seq: int, r_ack: int, flags: int, payload: bytes):
        if flags & TCP_RST:
            self.rst = True
            self.connected.set()
            self.close_client()
            return
        if not self.connected.is_set() and (flags & (TCP_SYN | TCP_ACK)) == (TCP_SYN | TCP_ACK):
            self.ack = (r_seq + 1) & 0xFFFFFFFF
            self.mgr.send_tcp(self.sport, self.dport, self.seq, self.ack, TCP_ACK)
            self.connected.set()
            return
        if payload:
            # Handle only in-order bytes (simple passive protocol matching DaguUsbMux)
            if r_seq == self.ack:
                self.ack = (self.ack + len(payload)) & 0xFFFFFFFF
                self.mgr.send_tcp(self.sport, self.dport, self.seq, self.ack, TCP_ACK)
                try:
                    self.client.sendall(payload)
                except OSError:
                    self.send_fin()
                    return
            else:
                # Re-ACK expected byte on dup/out-of-order
                self.mgr.send_tcp(self.sport, self.dport, self.seq, self.ack, TCP_ACK)
        if flags & TCP_FIN:
            self.ack = (self.ack + 1) & 0xFFFFFFFF
            self.mgr.send_tcp(self.sport, self.dport, self.seq, self.ack, TCP_FIN | TCP_ACK)
            self.close_client()

    def send_data(self, data: bytes):
        off = 0
        while off < len(data) and not self.closed and not self.rst:
            chunk = data[off : off + 4096]
            with self.lock:
                self.mgr.send_tcp(self.sport, self.dport, self.seq, self.ack, TCP_ACK | TCP_PSH, chunk)
                self.seq = (self.seq + len(chunk)) & 0xFFFFFFFF
            off += len(chunk)

    def send_fin(self):
        with self.lock:
            if not self.closed:
                self.closed = True
                try:
                    self.mgr.send_tcp(self.sport, self.dport, self.seq, self.ack, TCP_FIN | TCP_ACK)
                    self.seq = (self.seq + 1) & 0xFFFFFFFF
                except OSError:
                    pass
        self.close_client()

    def close_client(self):
        self.closed = True
        try:
            self.client.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        try:
            self.client.close()
        except OSError:
            pass


class DaguUsbmuxBridge:
    def __init__(self, host: str = "127.0.0.1", port: int = 27016):
        self.host = host
        self.port = port
        self.usb = WinUsbMux(read_timeout_ms=250, write_timeout_ms=3000)
        self.tx_lock = threading.Lock()
        self.sess_lock = threading.Lock()
        self.sessions: dict[int, MuxSession] = {}
        self.running = True

        print(f"[mux] Opened {self.usb.path} iface={self.usb.iface_info} in=0x{self.usb.ep_in:02x} out=0x{self.usb.ep_out:02x}", flush=True)
        ver = self.usb.send_version()
        self.usb.version = 2
        print(f"[mux] Version handshake: {ver} (using v{self.usb.version})", flush=True)

        self.rx_thread = threading.Thread(target=self._rx_loop, daemon=True)
        self.rx_thread.start()

    def send_tcp(self, sport: int, dport: int, seq: int, ack: int, flags: int, payload: bytes = b""):
        with self.tx_lock:
            self.usb.send_tcp(sport, dport, seq, ack, flags, payload)

    def _rx_loop(self):
        while self.running:
            try:
                r = self.usb.recv_frame(timeout_s=0.3)
            except Exception as e:
                print(f"[mux] RX error: {e}", flush=True)
                time.sleep(0.1)
                continue
            if r is None:
                continue
            proto, _, seg = r
            if proto != PROTO_TCP or len(seg) < 20:
                continue
            s_p, d_p, r_seq, r_ack, doff_b, flags, win, csum, urg = struct.unpack_from(">HHIIBBHHH", seg, 0)
            hlen = (doff_b >> 4) * 4
            payload = seg[hlen:]
            with self.sess_lock:
                sess = self.sessions.get(d_p)
            if sess is not None:
                sess.on_segment(r_seq, r_ack, flags, payload)

    def _read_usbmux_pkt(self, conn: socket.socket):
        hdr = b""
        while len(hdr) < 16:
            c = conn.recv(16 - len(hdr))
            if not c:
                return None
            hdr += c
        length, version, msg_type, tag = struct.unpack("<IIII", hdr)
        rem = length - 16
        body = b""
        while len(body) < rem:
            c = conn.recv(rem - len(body))
            if not c:
                return None
            body += c
        return version, msg_type, tag, body

    def _send_plist(self, conn: socket.socket, tag: int, obj: dict):
        body = plistlib.dumps(obj, fmt=plistlib.FMT_XML)
        hdr = struct.pack("<IIII", 16 + len(body), 1, 8, tag)
        conn.sendall(hdr + body)

    def _handle_client(self, conn: socket.socket):
        try:
            while self.running:
                pkt = self._read_usbmux_pkt(conn)
                if pkt is None:
                    break
                version, msg_type, tag, body = pkt
                if msg_type != 8:
                    continue
                req = plistlib.loads(body)
                mtype = req.get("MessageType")
                if mtype == "ListDevices":
                    self._send_plist(conn, tag, {
                        "DeviceList": [{
                            "DeviceID": DEVICE_ID,
                            "MessageType": "Attached",
                            "Properties": {
                                "ConnectionSpeed": 480000000,
                                "ConnectionType": "USB",
                                "DeviceID": DEVICE_ID,
                                "LocationID": 1,
                                "ProductID": 0x12AB,
                                "SerialNumber": UDID,
                            },
                        }]
                    })
                elif mtype == "ReadBUID":
                    self._send_plist(conn, tag, {"BUID": BUID})
                elif mtype == "ReadPairRecord":
                    pid = req.get("PairRecordID", UDID)
                    p = PAIR_DIR / f"{pid}.plist"
                    if p.is_file():
                        self._send_plist(conn, tag, {"PairRecordData": p.read_bytes()})
                    else:
                        self._send_plist(conn, tag, {"MessageType": "Result", "Number": 2})
                elif mtype == "SavePairRecord":
                    pid = req.get("PairRecordID", UDID)
                    data = req.get("PairRecordData", b"")
                    (PAIR_DIR / f"{pid}.plist").write_bytes(data)
                    self._send_plist(conn, tag, {"MessageType": "Result", "Number": 0})
                elif mtype == "DeletePairRecord":
                    pid = req.get("PairRecordID", UDID)
                    p = PAIR_DIR / f"{pid}.plist"
                    if p.is_file():
                        p.unlink()
                    self._send_plist(conn, tag, {"MessageType": "Result", "Number": 0})
                elif mtype == "Connect":
                    # PortNumber is network byte order (big-endian uint16) inside plist int
                    raw_port = int(req.get("PortNumber", 0)) & 0xFFFF
                    dport = socket.ntohs(raw_port)
                    sport = self.usb.alloc_port()
                    sess = MuxSession(self, conn, sport, dport)
                    with self.sess_lock:
                        self.sessions[sport] = sess
                    # Send SYN
                    sess.mgr.send_tcp(sport, dport, sess.seq, 0, TCP_SYN)
                    sess.seq = (sess.seq + 1) & 0xFFFFFFFF
                    ok = sess.connected.wait(timeout=5.0)
                    if not ok or sess.rst:
                        with self.sess_lock:
                            self.sessions.pop(sport, None)
                        self._send_plist(conn, tag, {"MessageType": "Result", "Number": 3})  # ECONNREFUSED
                        continue
                    self._send_plist(conn, tag, {"MessageType": "Result", "Number": 0})
                    # Relay client -> device until closed
                    try:
                        while self.running and not sess.closed and not sess.rst:
                            data = conn.recv(16384)
                            if not data:
                                break
                            sess.send_data(data)
                    except OSError:
                        pass
                    finally:
                        sess.send_fin()
                        with self.sess_lock:
                            self.sessions.pop(sport, None)
                    return
                elif mtype == "Listen":
                    self._send_plist(conn, tag, {"MessageType": "Result", "Number": 0})
                    # Keep sending Attached event
                    self._send_plist(conn, 0, {
                        "DeviceID": DEVICE_ID,
                        "MessageType": "Attached",
                        "Properties": {
                            "ConnectionSpeed": 480000000,
                            "ConnectionType": "USB",
                            "DeviceID": DEVICE_ID,
                            "LocationID": 1,
                            "ProductID": 0x12AB,
                            "SerialNumber": UDID,
                        },
                    })
                    while self.running:
                        if not conn.recv(1024):
                            break
                    return
                else:
                    self._send_plist(conn, tag, {"MessageType": "Result", "Number": 1})
        except Exception as e:
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def serve(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((self.host, self.port))
        srv.listen(16)
        print(f"[mux] usbmuxd bridge listening on {self.host}:{self.port}", flush=True)
        try:
            while self.running:
                conn, _ = srv.accept()
                threading.Thread(target=self._handle_client, args=(conn,), daemon=True).start()
        finally:
            self.running = False
            srv.close()
            self.usb.close()


if __name__ == "__main__":
    DaguUsbmuxBridge().serve()
