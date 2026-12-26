#!/usr/bin/env python3
"""Install an unencrypted 4K-signed .ipa onto UniXNU-dagu via usbmux + AFC + dagu-diagd /api/app/install."""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import inspect
import json
import plistlib
import posixpath
import struct
import sys
import tempfile
import time
import zipfile
from pathlib import Path

from pymobiledevice3.lockdown import create_using_usbmux
from pymobiledevice3.services.afc import AfcService
from pymobiledevice3.usbmux import list_devices, select_device


def extract_cdhash(data: bytes) -> tuple[str | None, int | None, int, bool]:
    """Return (cdhash40, page_size, cryptid, is_signed) for thin or FAT arm64 Mach-O."""
    if len(data) < 32:
        return None, None, 0, False
    magic = struct.unpack_from("<I", data, 0)[0]
    base = 0
    if magic == 0xBEBAFECA:  # big-endian fat magic
        nfat = struct.unpack_from(">I", data, 4)[0]
        arm_off = None
        for i in range(nfat):
            cputype, cpusub, foff, fsz, _ = struct.unpack_from(">IIIII", data, 8 + 20 * i)
            if cputype == 0x0100000C and (cpusub & 0xFFFFFF) == 0:
                arm_off = foff
                break
        if arm_off is None:
            for i in range(nfat):
                cputype, _, foff, _, _ = struct.unpack_from(">IIIII", data, 8 + 20 * i)
                if cputype == 0x0100000C:
                    arm_off = foff
                    break
        if arm_off is None:
            return None, None, 0, False
        base = arm_off
        magic = struct.unpack_from("<I", data, base)[0]
    if magic != 0xFEEDFACF:
        return None, None, 0, False

    ncmds = struct.unpack_from("<I", data, base + 16)[0]
    at = base + 32
    sig = None
    cryptid = 0
    for _ in range(ncmds):
        cmd, sz = struct.unpack_from("<II", data, at)
        if cmd == 0x1D:
            sig = struct.unpack_from("<II", data, at + 8)
        elif cmd == 0x2C:
            cryptid = struct.unpack_from("<I", data, at + 16)[0]
        at += sz
    if not sig:
        return None, None, cryptid, False

    off = base + sig[0]
    _, _, scnt = struct.unpack_from(">III", data, off)
    sha256_cd = None
    sha1_cd = None
    for i in range(scnt):
        kind, coff = struct.unpack_from(">II", data, off + 12 + 8 * i)
        if kind == 0 or (0x1000 <= kind <= 0x1005):
            clen = struct.unpack_from(">I", data, off + coff + 4)[0]
            cd = data[off + coff : off + coff + clen]
            ht = cd[37]
            pg = 1 << cd[39]
            if ht == 2 and sha256_cd is None:
                sha256_cd = (hashlib.sha256(cd).digest()[:20].hex(), pg)
            elif ht == 1 and sha1_cd is None:
                sha1_cd = (hashlib.sha1(cd).digest().hex(), pg)
    chosen = sha256_cd or sha1_cd
    if not chosen:
        return None, None, cryptid, False
    return chosen[0], chosen[1], cryptid, True


def is_macho_head(head: bytes) -> bool:
    return head in (b"\xcf\xfa\xed\xfe", b"\xca\xfe\xba\xbe", b"\xbe\xba\xfe\xca")


async def _http_over_usbmux(lockdown, port: int, req_bytes: bytes) -> tuple[int, str]:
    dev = await select_device(lockdown.udid)
    sock = await dev.connect(port)
    try:
        sock.sendall(req_bytes)
        chunks = []
        while True:
            buf = sock.recv(65536)
            if not buf:
                break
            chunks.append(buf)
    finally:
        sock.close()
    raw = b"".join(chunks).decode("utf-8", "replace")
    head, _, resp_body = raw.partition("\r\n\r\n")
    status_line = head.splitlines()[0] if head else ""
    parts = status_line.split(" ", 2)
    status = int(parts[1]) if len(parts) >= 2 and parts[1].isdigit() else 0
    return status, resp_body


async def http_post_over_usbmux(lockdown, port: int, path: str, payload: dict) -> tuple[int, str]:
    body = json.dumps(payload).encode("utf-8")
    req = (
        f"POST {path} HTTP/1.1\r\n"
        f"Host: 127.0.0.1:{port}\r\n"
        f"Content-Type: application/json\r\n"
        f"Content-Length: {len(body)}\r\n"
        f"Connection: close\r\n\r\n"
    ).encode("ascii") + body
    return await _http_over_usbmux(lockdown, port, req)


async def http_get_over_usbmux(lockdown, port: int, path: str) -> tuple[int, str]:
    req = (
        f"GET {path} HTTP/1.1\r\n"
        f"Host: 127.0.0.1:{port}\r\n"
        f"Connection: close\r\n\r\n"
    ).encode("ascii")
    return await _http_over_usbmux(lockdown, port, req)


async def maybe_await(val):
    return await val if inspect.isawaitable(val) else val


async def amain() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("ipa", nargs="?", help="Path to .ipa file")
    ap.add_argument("--probe", action="store_true", help="Only probe usbmux + dagu-diagd /api/health")
    ap.add_argument("--category", type=int, default=0)
    ap.add_argument("--port", type=int, default=8766)
    ap.add_argument("--dry-run", action="store_true", help="Inspect IPA and build manifest without uploading")
    args = ap.parse_args()

    if args.probe:
        devs = await list_devices()
        print("USBMUX_DEVICES:", devs)
        if not devs:
            print("No device seen by Windows usbmux (Apple Mobile Device Service).")
            print("Bind MI_02 to AppleUsb.inf -> Apple Mobile Device USB Device (Mux).")
            return 2
        ld = await create_using_usbmux(autopair=True)
        print("LOCKDOWN_OK udid=", ld.udid, "product=", ld.product_type, "ios=", ld.product_version)
        st, body = await http_get_over_usbmux(ld, args.port, "/api/health")
        print(f"DIAGD_HEALTH status={st} body={body}")
        return 0

    if not args.ipa:
        ap.error("ipa path required unless --probe")

    ipa_path = Path(args.ipa)
    if not ipa_path.is_file():
        raise SystemExit(f"IPA not found: {ipa_path}")

    with zipfile.ZipFile(ipa_path, "r") as zf:
        app_prefixes = sorted({
            "/".join(n.split("/")[:2]) + "/"
            for n in zf.namelist()
            if n.startswith("Payload/") and len(n.split("/")) >= 2 and n.split("/")[1].endswith(".app")
        })
        if len(app_prefixes) != 1:
            raise SystemExit(f"Expected 1 .app in Payload/, found: {app_prefixes}")
        prefix = app_prefixes[0]
        app_name = prefix.split("/")[1]
        info = plistlib.loads(zf.read(prefix + "Info.plist"))
        bundle_id = info["CFBundleIdentifier"]
        exe_name = info["CFBundleExecutable"]
        print(f"App: {app_name}  bundle_id={bundle_id}  exe={exe_name}")

        files_manifest = []
        cdhashes_manifest = []
        entries = [n for n in zf.namelist() if n.startswith(prefix) and not n.endswith("/")]
        print(f"Scanning {len(entries)} files...")

        with tempfile.TemporaryDirectory(prefix="dagu-ipa-") as td:
            td_path = Path(td)
            for name in entries:
                rel = name[len(prefix) :]
                if ".." in rel.split("/") or rel.startswith("/"):
                    raise SystemExit(f"Unsafe path in IPA: {rel}")
                data = zf.read(name)
                sha = hashlib.sha256(data).hexdigest()
                is_macho = is_macho_head(data[:4])
                if is_macho:
                    cdh, pg, cryptid, signed = extract_cdhash(data)
                    if cryptid != 0:
                        raise SystemExit(f"Encrypted Mach-O (cryptid={cryptid}): {rel}")
                    if not signed or not cdh:
                        raise SystemExit(f"Unsigned Mach-O: {rel}")
                    if pg != 4096:
                        raise SystemExit(f"Non-4K page size ({pg}) on {rel}; needs 4K re-signing")
                    cdhashes_manifest.append({"path": rel, "cdhash": cdh, "category": args.category})
                mode = "0755" if (is_macho or rel == exe_name) else "0644"
                files_manifest.append({"path": rel, "mode": mode, "sha256": sha})
                if not args.dry_run:
                    out = td_path / rel
                    out.parent.mkdir(parents=True, exist_ok=True)
                    out.write_bytes(data)

            manifest = {
                "bundle_id": bundle_id,
                "app_name": app_name,
                "files": files_manifest,
                "cdhashes": cdhashes_manifest,
            }
            print(f"Manifest ready: {len(files_manifest)} files, {len(cdhashes_manifest)} cdhashes (all cryptid=0, 4K)")
            if args.dry_run:
                return 0

            stage_id = f"{bundle_id}-{int(time.time())}"
            stage_rel = f"diag/_stage/{stage_id}"
            manifest_bytes = json.dumps(manifest, ensure_ascii=False).encode("utf-8")

            print("Connecting via usbmux + lockdown...")
            ld = await create_using_usbmux(autopair=True)
            print("Connected:", ld.udid, ld.product_type, ld.product_version)
            st, hbody = await http_get_over_usbmux(ld, args.port, "/api/health")
            print(f"dagu-diagd /api/health: {st} {hbody}")
            if st != 200:
                raise SystemExit("dagu-diagd is not reachable on port 8766")

            afc = AfcService(lockdown=ld)
            await maybe_await(afc.connect())
            try:
                created_dirs = set()

                async def ensure_dir(d: str) -> None:
                    parts = [p for p in d.split("/") if p]
                    cur = ""
                    for p in parts:
                        cur = f"{cur}/{p}" if cur else p
                        if cur not in created_dirs:
                            try:
                                await maybe_await(afc.makedirs(cur))
                            except Exception:
                                pass
                            created_dirs.add(cur)

                await ensure_dir(stage_rel)
                total = len(files_manifest)
                for idx, entry in enumerate(files_manifest, 1):
                    rel = entry["path"]
                    remote = posixpath.join(stage_rel, rel)
                    parent = posixpath.dirname(remote)
                    await ensure_dir(parent)
                    local_file = td_path / rel
                    await maybe_await(afc.set_file_contents(remote, local_file.read_bytes()))
                    if idx % 200 == 0 or idx == total or local_file.stat().st_size > 10_000_000:
                        print(f"  uploaded [{idx}/{total}] {rel} ({local_file.stat().st_size} B)", flush=True)

                await maybe_await(afc.set_file_contents(posixpath.join(stage_rel, "manifest.json"), manifest_bytes))
            finally:
                await maybe_await(afc.aclose() if hasattr(afc, "aclose") else afc.close())

            print(f"Calling POST /api/app/install for {bundle_id} ({stage_rel})...", flush=True)
            st, resp = await http_post_over_usbmux(
                ld,
                args.port,
                "/api/app/install",
                {"bundle_id": bundle_id, "stage": stage_rel, "overwrite": True},
            )
            print(f"INSTALL_HTTP={st}")
            print(resp)
            return 0 if st == 200 else 1


def main() -> int:
    return asyncio.run(amain())


if __name__ == "__main__":
    raise SystemExit(main())
