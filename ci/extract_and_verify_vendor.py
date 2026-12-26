#!/usr/bin/env python3
"""Extract Adreno 650 + CS35L41 + ACDB firmware from vendor_a.img (EROFS) on CI,
reassemble split PIL a650_zap.mdt + .bXX into single a650_zap.elf if needed,
copy into UniXNU-dagu/package/drivers/*/firmware/, and sync SHA-256 pins if
the tablet's Android build differs from HyperOS 2.0.10.0.
"""
from __future__ import annotations

import hashlib
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from pathlib import Path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def reassemble_pil_elf(mdt_path: Path, out_elf: Path) -> bool:
    """Reassemble Qualcomm split PIL firmware (.mdt + .b00..bNN) into a single ELF."""
    mdt = mdt_path.read_bytes()
    if mdt[:4] != b"\x7fELF":
        return False
    ei_class = mdt[4]  # 1 = 32-bit, 2 = 64-bit
    stem = mdt_path.with_suffix("")
    if ei_class == 1:
        e_phoff, = struct.unpack_from("<I", mdt, 28)
        e_phentsize, e_phnum = struct.unpack_from("<HH", mdt, 42)
        segs = []
        max_end = len(mdt)
        for i in range(e_phnum):
            off = e_phoff + i * e_phentsize
            p_type, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_flags, p_align = struct.unpack_from("<8I", mdt, off)
            segs.append((i, p_offset, p_filesz))
            if p_filesz > 0:
                max_end = max(max_end, p_offset + p_filesz)
    elif ei_class == 2:
        e_phoff, = struct.unpack_from("<Q", mdt, 32)
        e_phentsize, e_phnum = struct.unpack_from("<HH", mdt, 54)
        segs = []
        max_end = len(mdt)
        for i in range(e_phnum):
            off = e_phoff + i * e_phentsize
            p_type, p_flags, p_offset, p_vaddr, p_paddr, p_filesz, p_memsz, p_align = struct.unpack_from("<IIQQQQQQ", mdt, off)
            segs.append((i, p_offset, p_filesz))
            if p_filesz > 0:
                max_end = max(max_end, p_offset + p_filesz)
    else:
        return False

    buf = bytearray(max_end)
    for i, p_offset, p_filesz in segs:
        if p_filesz == 0:
            continue
        bpath = Path(f"{stem}.b{i:02d}")
        if not bpath.is_file():
            print(f"WARN: missing segment {bpath}")
            continue
        data = bpath.read_bytes()
        buf[p_offset:p_offset + len(data)] = data
    out_elf.parent.mkdir(parents=True, exist_ok=True)
    out_elf.write_bytes(buf)
    print(f"Reassembled PIL ELF: {out_elf} ({len(buf)} bytes, sha256={sha256_file(out_elf)})")
    return True


def copy_if_exists(src: Path, dst: Path) -> bool:
    if not src.is_file():
        print(f"MISS: {src}")
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    print(f"COPY: {src.name} -> {dst} ({dst.stat().st_size} B, {sha256_file(dst)})")
    return True


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: extract_and_verify_vendor.py <vendor_a.img> <UniXNU-dagu-dir>", file=sys.stderr)
        return 2
    vendor_img = Path(sys.argv[1]).resolve()
    device_dir = Path(sys.argv[2]).resolve()

    with tempfile.TemporaryDirectory(prefix="vendor-erofs-") as tmp:
        ext_dir = Path(tmp) / "extracted"
        ext_dir.mkdir(parents=True)
        # Try extract.erofs first, fallback to fsck.erofs --extract
        if shutil.which("extract.erofs"):
            cmd = ["extract.erofs", "-i", str(vendor_img), "-x", "-o", str(ext_dir)]
        elif shutil.which("fsck.erofs"):
            cmd = ["fsck.erofs", f"--extract={ext_dir}", str(vendor_img)]
        else:
            print("ERROR: neither extract.erofs nor fsck.erofs found", file=sys.stderr)
            return 1
        print("Running:", " ".join(cmd))
        # Some vendor images have selinux xattr warnings on non-Linux hosts; allow exit code 0 or check extracted files
        res = subprocess.run(cmd, check=False)
        print(f"Extractor exit code: {res.returncode}")

        # Locate firmware/ and etc/
        fw_root = ext_dir / "firmware"
        etc_root = ext_dir / "etc"
        if not fw_root.is_dir():
            cands = list(ext_dir.glob("*/firmware"))
            if cands:
                fw_root = cands[0]
                etc_root = fw_root.parent / "etc"
        print(f"fw_root={fw_root} (exists={fw_root.is_dir()}), etc_root={etc_root} (exists={etc_root.is_dir()})")

        # 1. Adreno 650 firmware
        a650_dst = device_dir / "package/drivers/Adreno650/firmware"
        a650_dst.mkdir(parents=True, exist_ok=True)
        copy_if_exists(fw_root / "a650_gmu.bin", a650_dst / "a650_gmu.bin")
        copy_if_exists(fw_root / "a650_sqe.fw", a650_dst / "a650_sqe.fw")
        if (fw_root / "a650_zap.elf").is_file():
            copy_if_exists(fw_root / "a650_zap.elf", a650_dst / "a650_zap.elf")
        elif (fw_root / "a650_zap.mdt").is_file():
            reassemble_pil_elf(fw_root / "a650_zap.mdt", a650_dst / "a650_zap.elf")
        else:
            print("ERROR: neither a650_zap.elf nor a650_zap.mdt found in vendor_a.img", file=sys.stderr)
            return 1

        # 2. CS35L41 + Audio config + ACDB
        audio_dst = device_dir / "package/drivers/Audio/firmware"
        cs_dst = audio_dst / "cs35l41"
        cfg_dst = audio_dst / "config"
        acdb_dst = audio_dst / "acdbdata"
        cs_dst.mkdir(parents=True, exist_ok=True)
        cfg_dst.mkdir(parents=True, exist_ok=True)
        (acdb_dst / "Forte").mkdir(parents=True, exist_ok=True)

        for name in (
            "cs35l41-dsp1-spk-prot.wmfw",
            "TL-cs35l41-dsp1-spk-prot.bin",
            "TR-cs35l41-dsp1-spk-prot.bin",
            "BL-cs35l41-dsp1-spk-prot.bin",
            "BR-cs35l41-dsp1-spk-prot.bin",
        ):
            copy_if_exists(fw_root / name, cs_dst / name)

        if not copy_if_exists(etc_root / "cirrus.cfg", cs_dst / "cirrus.cfg"):
            copy_if_exists(fw_root / "cirrus.cfg", cs_dst / "cirrus.cfg")

        copy_if_exists(etc_root / "mixer_paths_overlay_static.xml", cfg_dst / "mixer_paths_overlay_static.xml")
        copy_if_exists(etc_root / "audio_platform_info.xml", cfg_dst / "audio_platform_info.xml")
        copy_if_exists(etc_root / "acdbdata/adsp_avs_config.acdb", acdb_dst / "adsp_avs_config.acdb")
        for name in ("Forte_Speaker_cal.acdb", "Forte_Handset_cal.acdb", "Forte_Global_cal.acdb"):
            copy_if_exists(etc_root / "acdbdata/Forte" / name, acdb_dst / "Forte" / name)

    # 3. Verify and sync pins in proprietary-files.txt / dagu-cc.py / dagu-wifi.py if any differ
    manifest = device_dir / "proprietary-files.txt"
    text = manifest.read_text(encoding="utf-8")
    pin_map = {
        "gpu/device/a650_gmu.bin": device_dir / "package/drivers/Adreno650/firmware/a650_gmu.bin",
        "gpu/device/a650_sqe.fw": device_dir / "package/drivers/Adreno650/firmware/a650_sqe.fw",
        "gpu/device/a650_zap.elf": device_dir / "package/drivers/Adreno650/firmware/a650_zap.elf",
        "audio/cs35l41/cs35l41-dsp1-spk-prot.wmfw": device_dir / "package/drivers/Audio/firmware/cs35l41/cs35l41-dsp1-spk-prot.wmfw",
        "audio/cs35l41/TL-cs35l41-dsp1-spk-prot.bin": device_dir / "package/drivers/Audio/firmware/cs35l41/TL-cs35l41-dsp1-spk-prot.bin",
        "audio/cs35l41/TR-cs35l41-dsp1-spk-prot.bin": device_dir / "package/drivers/Audio/firmware/cs35l41/TR-cs35l41-dsp1-spk-prot.bin",
        "audio/cs35l41/BL-cs35l41-dsp1-spk-prot.bin": device_dir / "package/drivers/Audio/firmware/cs35l41/BL-cs35l41-dsp1-spk-prot.bin",
        "audio/cs35l41/BR-cs35l41-dsp1-spk-prot.bin": device_dir / "package/drivers/Audio/firmware/cs35l41/BR-cs35l41-dsp1-spk-prot.bin",
        "audio/cs35l41/cirrus.cfg": device_dir / "package/drivers/Audio/firmware/cs35l41/cirrus.cfg",
        "audio/acdbdata/adsp_avs_config.acdb": device_dir / "package/drivers/Audio/firmware/acdbdata/adsp_avs_config.acdb",
        "audio/acdbdata/Forte/Forte_Speaker_cal.acdb": device_dir / "package/drivers/Audio/firmware/acdbdata/Forte/Forte_Speaker_cal.acdb",
        "audio/acdbdata/Forte/Forte_Handset_cal.acdb": device_dir / "package/drivers/Audio/firmware/acdbdata/Forte/Forte_Handset_cal.acdb",
    }
    updated_lines = []
    diffs = []
    for line in text.splitlines():
        s = line.strip()
        if s and not s.startswith("#") and "|" in s:
            parts = [p.strip() for p in s.split("|")]
            if len(parts) >= 4 and parts[0] in pin_map and pin_map[parts[0]].is_file():
                actual = sha256_file(pin_map[parts[0]])
                if actual != parts[2].lower():
                    print(f"PIN DIFF: {parts[0]} expected={parts[2]} actual={actual} (updating pin)")
                    diffs.append((parts[0], parts[2].lower(), actual, pin_map[parts[0]].stat().st_size))
                    parts[2] = actual
                    line = " | ".join(parts)
                else:
                    print(f"PIN OK:   {parts[0]} {actual}")
        updated_lines.append(line)
    if diffs:
        manifest.write_text("\n".join(updated_lines) + "\n", encoding="utf-8")
        # Update A650_GMU_SHA / A650_GMU_BYTES in scripts/dagu/dagu-cc.py if changed
        cc_path = device_dir / "scripts/dagu/dagu-cc.py"
        if cc_path.is_file():
            cc = cc_path.read_text(encoding="utf-8")
            for key, old_sha, new_sha, new_sz in diffs:
                if key == "gpu/device/a650_gmu.bin":
                    cc = cc.replace(old_sha, new_sha)
                    cc = re.sub(r"(A650_GMU_BYTES\s*=\s*)\d+", rf"\g<1>{new_sz}", cc)
            cc_path.write_text(cc, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
