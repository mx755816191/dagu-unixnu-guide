# 小米平板 5 Pro 12.4 (`dagu`) 刷入原生 iPadOS 17.7.11 完整教程（UniXNU）

基于 [UniXNU/UniXNU](https://github.com/UniXNU/UniXNU) + [hysonli1/UniXNU-dagu](https://github.com/hysonli1/UniXNU-dagu) + [hysonli1/UniXNU-uefi-dagu](https://github.com/hysonli1/UniXNU-uefi-dagu) 的 **GitHub Actions 云编译 + Windows 双系统刷机 + WinUSB `usbmux` 侧载工具链** 完整实战记录。

> **重要说明（为什么本公开仓不含固件与 `boot.img`）**  
> 本仓库为**公开仓库**，仅包含教程、CI 工作流、分区/取日志/Windows WinUSB 工具脚本。以下文件涉及版权、设备私有信息或个人隐私，**必须由你自己在私有仓库/本地生成，切勿上传到公开仓库**：
> - `chip-id.txt`（设备唯一 Chip ID）
> - `dagu-proprietary-blobs.tar.gz`、`vendor_a.img`（从你自己的平板提取的高通私有固件）
> - `dagu-unixnu.sparse.img`、`boot-unixnu-dagu.img`（内含 Apple IPSW 系统镜像 / prelinked kernelcache / 私有固件与你的 Chip ID）

---

## 一、设备与实测结果

| 项目 | 详情 |
|---|---|
| 机型 | 小米平板 5 Pro 12.4（`dagu`，`22081281AC`，SM8250-AC） |
| 目标系统 | 原生 iPadOS **17.7.11**（`21H461`，`iPad7,1` / `iPad Pro 12.9-inch 2nd gen`） |
| 分区方案 | 双系统共存：`sda1..sda33` 与 Android `boot_a`/`boot_b` **完全不改动**，仅缩小 `sda34 userdata` 划出精确 `48.0000 GiB` 的 `sda35 unixnu` 分区 |
| 引导方式 | 非破坏性 `fastboot boot boot-unixnu-dagu.img`（重启回 Android，进 Fastboot 跑脚本回 iPadOS） |
| CI 推荐机型 | **`macos-26`（Apple Silicon）** —— 从零编译全流程仅 **18 分钟**（同配置 Intel 需 54 分钟以上） |

### 已实机验证
- ✅ 原生 iPadOS 17.7.11 锁屏、设置、桌面全彩 Metal 渲染（Adreno 650 + Turnip + `metal2vulkan`）
- ✅ 47 GiB 单 APFS 动态容器（系统内显示 `Capacity: 50 GB`，可用约 `40.82 GB`）
- ✅ `ath11k` Wi-Fi 5 GHz（`en0` 正常联网）
- ✅ QCA6390 蓝牙驱动加载、固件下载、Skywalk 控制口建链（`bluetoothd` 正常连接；部分设备扫描仍待排查）
- ✅ 双 KTZ8866 背光（`0..2047` 手动调光正常）、HX83121A 十指触控、SLPI 传感器、DaguAudio 音频、USB `VID_05AC:PID_8600`
- ✅ `kern_stackshot.c` 多核 SMP 竞态断言已修复（见工作流补丁 `dagu-stackshot-smp-count-safe.patch`）
- ⚠️ **已知注意点**：
  - **自动亮度调节**目前建议**保持关闭**（在 iPadOS 里开关一次自动亮度，`CoreBrightness` 可能把背光写入 `0` 导致黑屏；若已黑屏，按电源键锁屏再亮或进 Fastboot 重启即可恢复到 `level=1023`）。
  - **Apple 官方 App Store / Apple ID / iCloud** 依赖真机硬件 SEP / FairPlay / Image4 认证，在裸机移植上默认无法连接。
  - **Windows `AppleUsb.inf`** 不支持 `PID_8600`，本仓提供了 **WinUSB + Python `DaguUsbMux` 桥接器**（无需修改内核即可直连 `lockdownd` / `AFC` / `dagu-diagd:8766`）。

---

## 二、准备清单

### 硬件与前置条件
1. 已解锁 Bootloader 的小米平板 5 Pro 12.4（`dagu`）
2. 电脑（Windows 10/11）+ 稳定 USB 数据线
3. 工具：`platform-tools`（`adb.exe` / `fastboot.exe`）、`twrp_dagu.img`、`parted`（静态 ARM64 二进制）
4. 一个**私有** GitHub 仓库（**必须为 Private！**），用于运行 macOS 云编译

### 从平板提取私有输入（只需做一次）
在 TWRP / Root 环境下提取：
- `vendor_a.img`（`dd if=/dev/block/by-name/vendor_a of=/tmp/vendor_a.img`）
- `dagu-proprietary-blobs.tar.gz`（按 `UniXNU-dagu` 要求打包的高通私有固件）
- `chip-id.txt`（设备唯一 Chip ID，形如 `0x12345678`，**严格保密**）

将 `dagu-proprietary-blobs.tar.gz` 与 `vendor_a.img` 上传到你**私有 GitHub 仓库**的 Release 标签 **`v0-inputs`** 中。

---

## 三、云端编译（GitHub Actions `macos-26`）

### 1. 放入工作流文件
把本仓的以下文件复制到你的**私有仓库**：
- `.github/workflows/build-unixnu-dagu.yml`
- `ci/extract_and_verify_vendor.py`

### 2. 已内置的关键兼容性修复（无需再手动折腾）
1. **架构自适应 LLVM 20.1.7**：`arm64`（`macos-26`）自动拉取 `LLVM-20.1.7-macOS-ARM64.tar.xz`，`x86_64` 自动拉取 `X64`。
2. **上游版本钉选**：
   - `UniXNU/drivers/GopFramebuffer` → `96c183498769aadd9af774ee71588570afb9b5e3`
   - `UniXNU/Ath12kWifi` → `61c3fac122ccfdc54c4adc70eae93c545918928c`（附 `fetch-sources.py` 重试与固定 SHA 修正）
   - `UniXNU/metal2vulkan` → 按精确 commit `87a869f7fc4b73265d4812c40d8cccb6a83c7b17` 拉取
3. **Pass 2 静态链接桩**：构建 `/tmp/libPass2Stubs.a` 补齐 Xcode 26.6 拒绝的 11 个弱引用符号。
4. **着色器工具垫片**：提供基于 `glslangValidator` 的 `glslc` / `spirv-val` shim。
5. **Adreno Metal 与 Turnip**：
   - 剔除 `dagu-gpu-metal-rotation-shadow.patch` 末尾纯单测 hunk。
   - Rust bridge 使用 `lto = "thin"`、`codegen-units = 4`、`debug = 0`（`macos-26` 上仅 **`01:17`**，并自动缓存）。
   - `macho-self-bind-weak-imports.py` 前移至 `strip -x` 前执行，且在 `libvulkan_freedreno.dylib` 为 `LC_DYLD_INFO_ONLY`（无 `LC_DYLD_CHAINED_FIXUPS`）时安全跳过该优化。
6. **壁纸 PNG 校验兼容**：macOS 26 `sips` 输出的 `J120.png`/`J120-Dark.png` 字节哈希不同时，验证 PNG 魔数后仅更新这两张图哈希（`main.caml`/`index.xml`/`assetManifest.caml` 仍严格校验）。
7. **`kern_stackshot.c` 多核竞态修复**：移除 XNU 10063 `DEBUG || DEVELOPMENT` 下的 `thread wait info count mismatch` / `delta thread snapshot count mismatch` 误报 `panic`，增加数组边界检查与 `bzero` 尾部清零，编译后用 `strings` 强制校验已移除该 panic 字符串。
8. **EDK2 `VfrCompile` 并发竞态重试**：若 `build package` 偶发 `VfrLexer.cpp` 重定义报错，自动删除生成文件并以 `MAKEFLAGS=-j1` 串行重试。
9. **全链路缓存**：Pass 1、Pass 2+UEFI、Turnip、Rust bridge 四层独立缓存。

### 3. 触发编译
进入私有仓库 → **Actions** → **Build dagu iPadOS 17.7.11 (UniXNU)** → **Run workflow**：
- `runner`: 选择 **`macos-26`**（推荐，Apple Silicon 仅需 ~18 分钟）
- `run_bootimg`: `true`
- `run_apfs`: 首次构建选 **`true`**（生成并分卷上传 47 GiB 单 APFS 系统镜像；后续只重编内核时改 `false`）

### 4. 下载并校验产物
从私有仓库 Release **`v1.0.0-ipados`** 下载到 `dagu-unixnu\images\`：
- `boot-unixnu-dagu.img`、`boot.json`、`payload.json`
- `dagu-unixnu.sparse.img.zst.part00..03`、`SHA256SUMS.txt`

解压合并 sparse 镜像（Windows 使用 `zstd.exe`）：
```powershell
cmd /c copy /b dagu-unixnu.sparse.img.zst.part* dagu-unixnu.sparse.img.zst
zstd.exe -d dagu-unixnu.sparse.img.zst -o dagu-unixnu.sparse.img
```

本地必查 3 项：
1. `boot-unixnu-dagu.img` 前 8 字节必须是 **`ANDROID!`**
2. `payload.json` 中 **`trust_cache_sha256` 非空**（含 13 个 owner CDHash）
3. `boot.json` 的 `image_sha256` 与实际文件 SHA-256 一致

---

## 四、分区与刷机（⚠️ 会清空 Android `/data`）

> **危险操作提醒**：缩小 `sda34 userdata` 并新建 `sda35 unixnu` **会清空 Android 的 `/data` 用户数据**！务必先备份平板重要数据。`sda1..sda33` 与 Android `boot_a`/`boot_b` **不会被改动**。

### 1. 备份原机 GPT 并进入 TWRP
```powershell
fastboot boot twrp_dagu.img
adb shell "dd if=/dev/block/sda of=/tmp/gpt_primary.bin bs=4096 count=64"
adb pull /tmp/gpt_primary.bin backups\
adb push parted /tmp/parted
adb shell "chmod 755 /tmp/parted && /tmp/parted -s /dev/block/sda unit s print"
```
确认 `Sector size (logical/physical): 4096B/4096B`，`33 rescue` 结尾 `2686975s`，`34 userdata` 范围 `2686976s..61906938s`（若不同，**不要**盲套下面的扇区号！）。

### 2. 分出精确 `48.0000 GiB` 的 `unixnu` 分区
使用本仓 `scripts/repart_dagu.sh`：
```powershell
adb push scripts\repart_dagu.sh /tmp/repart_dagu.sh
adb shell "chmod 755 /tmp/repart_dagu.sh && /tmp/repart_dagu.sh"
```
精确扇区计算（4096 B/扇区，1 MiB 对齐）：
- `34 userdata`: `2686976s..49323775s`（`46,636,800` 扇区 ≈ `177.905 GiB`）
- `35 unixnu`: `49323776s..61906687s`（`12,582,912` 扇区 = 精确 **`51,539,607,552` B = `48.0000 GiB` = `0xC00000000`**）

### 3. 回 Fastboot 复核分区大小并仅刷入 `unixnu`
```powershell
adb reboot bootloader
fastboot getvar partition-size:unixnu
# 必须返回: 0xC00000000

fastboot flash unixnu images\dagu-unixnu.sparse.img
```
（刷写 12 个 sparse 分块约耗时 3.5 分钟，最后应看到 `Finished.`；期间忽略新版本 fastboot 对 `super` 的 harmless `fetch:super` 提示。）

### 4. 启动原生 iPadOS 17.7.11
```powershell
fastboot boot images\boot-unixnu-dagu.img
```
或直接双击 **`scripts\启动iPadOS.cmd`**。

- **首次启动提示**：会看到白苹果 + 进度条（`SystemAppMigrator` 正在原生安装 29 个内置 App），请耐心等待 5–8 分钟不要断电，进度条走完即进入 iPadOS 17.7.11 锁屏与桌面。
- **双系统切换**：
  - 回 Android：直接重启平板。
  - 进 iPadOS：长按「电源 + 音量下」进 Fastboot，连电脑运行 `启动iPadOS.cmd`。

---

## 五、排障：读取持久化 `bootlog`

`dagu` 会把内核 `msgbuf` 与 panic 回溯持续写入 `unixnu` 分区末尾 **32 MiB**（8192 个 4 KiB 块）。如果卡住或死机，长按「电源 + 音量下」进 Fastboot → `fastboot boot twrp_dagu.img`：
```powershell
adb push scripts\dump_bootlog.sh /tmp/dump_bootlog.sh
adb shell "chmod 755 /tmp/dump_bootlog.sh && /tmp/dump_bootlog.sh"
adb pull /tmp/bootlog_32m.bin .
powershell -ExecutionPolicy Bypass -File scripts\decode_bootlog.ps1 -BinPath .\bootlog_32m.bin
```
可立刻看到 `SHLOG001` header、`SHLOGST1` 存活秒数/状态、以及完整 `msgbuf` 与 panic 调用栈。

---

## 六、Windows 下直连 `dagu` 调试与侧载 `.ipa`（WinUSB 方案）

由于 `dagu` 内核使用自定义 `VID_05AC:PID_8600`（`MI_02` 为 `0xFF/0xFE/0x02` `usbmux` 接口）：
- **macOS / Linux (`usbmuxd`)**：免驱即插即用。
- **Windows**：Apple `AppleUsb.inf` 会拒绝 `PID_8600`（`Error 87`）。可按下面步骤改用系统自带 **WinUSB**：
  1. 设备管理器 → 右键硬件 ID 结尾为 **`MI_02`** 的 `dagu Composite` → 更新驱动程序 → 浏览我的电脑 → 让我从列表中选取 → **通用串行总线设备 → WinUsb 设备**。
  2. 以管理员权限为 `MI_02` 注册 `DeviceInterfaceGUIDs`（`{63B9A1B2-5E10-4D3A-9C4F-DA6005AC8600}`）并重启该设备节点：
     ```powershell
     $id = (Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -match 'VID_05AC&PID_8600&MI_02' }).InstanceId
     New-ItemProperty -Path "HKLM:\SYSTEM\CurrentControlSet\Enum\$id\Device Parameters" -Name 'DeviceInterfaceGUIDs' -PropertyType MultiString -Value @('{63B9A1B2-5E10-4D3A-9C4F-DA6005AC8600}') -Force
     pnputil /restart-device "$id"
     ```
  3. 本仓提供：
     - `tools/winusb_mux.py`：纯 Python（`ctypes` 调用 `winusb.dll`）实现 `DaguUsbMux` v2 协议，可直连 `lockdownd:62078` 与 `dagu-diagd:8766`
     - `tools/dagu_usbmux_server.py`：监听 `127.0.0.1:27016` 的轻量多会话 `usbmuxd` 桥接器（配合 `pymobiledevice3` 使用）
     - `tools/install_ipa_dagu.py`：校验合法/开源/自建的未加密 4K 签名 `.ipa`，提取 `CDHash` 并对接 `dagu-diagd` `POST /api/app/install`（安装后写入 `/private/var/db/dagu/trusted.tsv`，由 `dagu-tcrestore` 开机自动恢复）

> 说明：仅支持安装你自己编译、开源或合法授权的未加密 4K 页签名 `.ipa`；启用 `dagu-diagd` 需通过 AFC 创建空文件 `diag/enable`（即 `/var/mobile/Media/diag/enable`）。

---

## 七、目录结构

```text
.
├── README.md                              # 本教程
├── .github/workflows/build-unixnu-dagu.yml# 完整云编译工作流（含全部修复与缓存）
├── ci/extract_and_verify_vendor.py        # vendor_a.img 固件解包校验脚本
├── scripts/
│   ├── repart_dagu.sh                     # 安全 GPT 分区脚本（精确 48 GiB unixnu）
│   ├── dump_bootlog.sh                    # TWRP 下导出末尾 32 MiB bootlog
│   ├── decode_bootlog.ps1                 # PowerShell 解码 SHLOG001/SHLOGST1/msgbuf
│   └── 启动iPadOS.cmd                      # 双击 fastboot boot 启动脚本
└── tools/
    ├── winusb_mux.py                      # Windows WinUSB -> DaguUsbMux v2 直连客户端
    ├── dagu_usbmux_server.py              # 本地 usbmuxd 桥接器 (127.0.0.1:27016)
    └── install_ipa_dagu.py                # 预检与通过 dagu-diagd 安装 .ipa 工具
```

---

## 八、致谢
- [UniXNU/UniXNU](https://github.com/UniXNU/UniXNU)
- [hysonli1/UniXNU-dagu](https://github.com/hysonli1/UniXNU-dagu)
- [hysonli1/UniXNU-uefi-dagu](https://github.com/hysonli1/UniXNU-uefi-dagu)
- [Denis0x00/UniXNU-j716f](https://github.com/Denis0x00/UniXNU-j716f)
