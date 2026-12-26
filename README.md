<div align="center">

# 📱 小米平板 5 Pro 12.4 (`dagu`) × 原生 iPadOS 17.7.11

**基于 UniXNU 的云端编译 · 无损双系统刷机 · Windows WinUSB 调试侧载完整指南**

<p>
  <strong>✨ 作者：<a href="https://www.coolapk.com/">@酷安 牙酷9527</a></strong>
</p>

<p>
  <img alt="Device" src="https://img.shields.io/badge/Device-Xiaomi%20Pad%205%20Pro%2012.4%20(dagu)-FF6900?style=flat-square&logo=xiaomi&logoColor=white" />
  <img alt="iPadOS" src="https://img.shields.io/badge/iPadOS-17.7.11%20(21H461)-000000?style=flat-square&logo=apple&logoColor=white" />
  <img alt="Architecture" src="https://img.shields.io/badge/SoC-SM8250--AC%20%7C%20Adreno%20650-3253DC?style=flat-square" />
  <img alt="CI" src="https://img.shields.io/badge/CI-macos--26%20~18min-2DA44E?style=flat-square&logo=githubactions&logoColor=white" />
  <img alt="Dual Boot" src="https://img.shields.io/badge/Mode-Dual--Boot%20(48%20GiB)-0969DA?style=flat-square" />
  <img alt="Author" src="https://img.shields.io/badge/作者-%40酷安%20牙酷9527-11AB60?style=flat-square" />
</p>

<p>
  <a href="#一设备与实测状态">实测状态</a> ·
  <a href="#二整体流程总览">流程总览</a> ·
  <a href="#三准备清单">准备清单</a> ·
  <a href="#四云端编译github-actions">云端编译</a> ·
  <a href="#五分区与刷机">分区刷机</a> ·
  <a href="#六排障读取持久化-bootlog">日志排障</a> ·
  <a href="#七windows-winusb-直连与侧载">WinUSB 侧载</a> ·
  <a href="#八仓库目录结构">目录结构</a>
</p>

</div>

---

> [!IMPORTANT]
> **版权与隐私声明（为什么本公开仓库不含固件与 `boot.img`）**  
> 本仓库为**公开教程仓库**，仅包含文档、GitHub Actions 工作流、分区/取日志与 Windows WinUSB 工具脚本。以下文件涉及版权、设备唯一标识或个人隐私，**必须由你自己在私有仓库与本地生成，切勿上传到任何公开仓库**：
> - `chip-id.txt`（设备唯一 Chip ID）
> - `dagu-proprietary-blobs.tar.gz`、`vendor_a.img`（从本人设备提取的高通私有固件）
> - `dagu-unixnu.sparse.img`、`boot-unixnu-dagu.img`（内含 Apple IPSW 系统镜像、prelinked kernelcache、私有固件与设备 Chip ID）

> [!NOTE]
> 本教程基于 [UniXNU/UniXNU](https://github.com/UniXNU/UniXNU)、[hysonli1/UniXNU-dagu](https://github.com/hysonli1/UniXNU-dagu) 与 [hysonli1/UniXNU-uefi-dagu](https://github.com/hysonli1/UniXNU-uefi-dagu) 实机验证整理。若转载或二改，请保留署名 **作者：@酷安 牙酷9527** 与上游仓库链接。

---

## 一、设备与实测状态

| 项目 | 实机规格 / 结果 |
| :--- | :--- |
| **机型** | 小米平板 5 Pro 12.4（`dagu`，`22081281AC`，SM8250-AC，256 GB UFS 4K 扇区） |
| **目标系统** | 原生 **iPadOS 17.7.11**（`21H461`，伪装 `iPad7,1` / `iPad Pro 12.9-inch 2nd gen`） |
| **分区方案** | 双系统共存：`sda1..sda33` 与 Android `boot_a`/`boot_b` **完全不动**，仅缩小 `sda34 userdata` 划出精确 **`48.0000 GiB`** 的 `sda35 unixnu` |
| **引导方式** | 非破坏性 `fastboot boot boot-unixnu-dagu.img`（重启回 Android，进 Fastboot 跑脚本回 iPadOS） |
| **CI 推荐环境** | **`macos-26`（Apple Silicon）** —— 从零全量编译仅 **~18 分钟**（同配置 Intel 需 54 分钟以上） |

### 实机功能验证一览

| 子系统 | 状态 | 说明 |
| :--- | :---: | :--- |
| **系统桌面与图形渲染** | ✅ | 原生 iPadOS 17.7.11 锁屏、设置、桌面全彩 Metal 渲染（Adreno 650 + Turnip + `metal2vulkan`） |
| **存储空间** | ✅ | 47 GiB 单 APFS 动态容器（系统内显示 `Capacity: 50 GB`，可用约 `40.82 GB`） |
| **Wi-Fi 网络** | ✅ | `ath11k` 5 GHz（`en0` 正常连接上网） |
| **蓝牙** | 🟡 | QCA6390 驱动加载、固件下载、Skywalk 控制口建链（`bluetoothd` 已连接；部分设备扫描待排查） |
| **屏幕与触控** | ✅ | 双 KTZ8866 手动背光（`0..2047`）、HX83121A 十指触控 |
| **传感器与音频** | ✅ | SLPI 传感器、DaguAudio 音频驱动已发布 |
| **USB 调试与侧载** | ✅ | `VID_05AC:PID_8600` + Windows `WinUSB` → `DaguUsbMux` v2 → `lockdownd` / `AFC` / `dagu-diagd:8766` |
| **SMP 稳定性补丁** | ✅ | `kern_stackshot.c` 多核竞态断言已修复（`dagu-stackshot-smp-count-safe.patch`） |
| **自动亮度调节** | ⚠️ | 建议**保持关闭**（在系统内开关一次可能把背光写入 `0` 导致黑屏；锁屏重亮或重启即可恢复） |
| **App Store / iCloud** | ⛔ | 依赖真机硬件 SEP / FairPlay / Image4 认证，裸机移植默认无法连接 |

---

## 二、整体流程总览

```mermaid
flowchart LR
    A["1. 提取设备私有输入<br/>vendor_a.img / blobs / chip-id"] --> B["2. 私有仓 GitHub Actions<br/>macos-26 云编译 (~18 min)"]
    B --> C["3. 下载并校验产物<br/>boot.img + sparse.img"]
    C --> D["4. TWRP 安全重分区<br/>划出 48 GiB unixnu"]
    D --> E["5. Fastboot 刷入 unixnu<br/>non-destructive boot"]
    E --> F["6. 原生 iPadOS 17.7.11<br/>双系统自由切换"]
    F -.-> G["可选：WinUSB 桥接<br/>AFC / diagd 侧载与排障"]
```

---

## 三、准备清单

### 硬件与工具
- [x] 已解锁 Bootloader 的小米平板 5 Pro 12.4（`dagu`）
- [x] Windows 10/11 电脑 + 稳定 USB 数据线
- [x] `platform-tools`（`adb.exe` / `fastboot.exe`）、`twrp_dagu.img`、静态 ARM64 版 `parted`、`zstd.exe`
- [x] 一个**私有（Private）** GitHub 仓库，用于运行 `macos-26` 云端编译

### 提取私有输入（仅需一次）
在 TWRP 或 Root 环境下从平板提取以下 3 项，上传前务必再次确认目标仓库为 **Private**：

| 文件 | 获取方式 | 存放位置 |
| :--- | :--- | :--- |
| `vendor_a.img` | `dd if=/dev/block/by-name/vendor_a of=/tmp/vendor_a.img` | 私有仓 Release `v0-inputs` |
| `dagu-proprietary-blobs.tar.gz` | 按 `UniXNU-dagu` 说明打包的高通私有固件 | 私有仓 Release `v0-inputs` |
| `chip-id.txt` | 设备唯一 Chip ID（形如 `0x12345678`，**严格保密**） | 私有仓 Secret / 私有输入 |

---

## 四、云端编译（GitHub Actions）

### 1. 部署工作流文件
将本仓以下两个文件复制到你的**私有仓库**对应路径：
- `.github/workflows/build-unixnu-dagu.yml`
- `ci/extract_and_verify_vendor.py`

<details>
<summary><b>🔧 展开查看工作流已内置的 9 项关键兼容性修复（点击展开）</b></summary>

1. **架构自适应 LLVM 20.1.7**：`arm64`（`macos-26`）自动拉取 `ARM64` 包，`x86_64` 自动拉取 `X64` 包。
2. **上游提交精确钉选**：
   - `UniXNU/drivers/GopFramebuffer` → `96c183498769aadd9af774ee71588570afb9b5e3`
   - `UniXNU/Ath12kWifi` → `61c3fac122ccfdc54c4adc70eae93c545918928c`（附 `fetch-sources.py` 重试与固定 SHA 修正）
   - `UniXNU/metal2vulkan` → `87a869f7fc4b73265d4812c40d8cccb6a83c7b17`
3. **Pass 2 静态链接桩**：构建 `/tmp/libPass2Stubs.a`，补齐 Xcode 26.6 拒绝的 11 个弱引用符号。
4. **着色器工具垫片**：提供基于 `glslangValidator` 的 `glslc` / `spirv-val` shim。
5. **Adreno Metal & Turnip**：
   - 剔除 `dagu-gpu-metal-rotation-shadow.patch` 末尾纯单测 hunk。
   - Rust bridge 使用 `lto = "thin"`、`codegen-units = 4`、`debug = 0`（`macos-26` 上仅 **`01:17`**，并自动缓存）。
   - `macho-self-bind-weak-imports.py` 前移至 `strip -x` 前执行，遇到 `LC_DYLD_INFO_ONLY`（无 `LC_DYLD_CHAINED_FIXUPS`）时安全跳过。
6. **壁纸 PNG 校验兼容**：macOS 26 `sips` 输出字节哈希差异时，验证 PNG 魔数后仅更新 `J120.png` / `J120-Dark.png` 哈希（`main.caml` / `index.xml` / `assetManifest.caml` 仍严格校验）。
7. **`kern_stackshot.c` 多核竞态修复**：移除 XNU 10063 `DEBUG || DEVELOPMENT` 下的 `thread wait info count mismatch` / `delta thread snapshot count mismatch` 误报 `panic`，增加边界检查与尾部 `bzero`，编译后强制校验 panic 字符串已移除。
8. **EDK2 `VfrCompile` 并发竞态重试**：若偶发 `VfrLexer.cpp` 重定义报错，自动删除生成文件并以 `MAKEFLAGS=-j1` 串行重试。
9. **四层独立缓存**：Pass 1 内核、Pass 2 + UEFI、Turnip、Rust bridge 分层缓存，二改重编极快。

</details>

### 2. 触发构建
进入私有仓库 → **Actions** → **Build dagu iPadOS 17.7.11 (UniXNU)** → **Run workflow**：

| 参数 | 推荐值 | 说明 |
| :--- | :--- | :--- |
| `runner` | **`macos-26`** | Apple Silicon，全流程仅约 **18 分钟**（速度是 Intel 的 3–4 倍） |
| `run_bootimg` | `true` | 构建可引导的 `boot-unixnu-dagu.img` |
| `run_apfs` | 首次 `true` / 后续 `false` | 首次构建生成 47 GiB APFS 分卷镜像；后续只重编内核可跳过 |

### 3. 下载、解压与本地校验
从私有仓库 Release **`v1.0.0-ipados`** 下载到 `dagu-unixnu\images\`：
- `boot-unixnu-dagu.img`、`boot.json`、`payload.json`
- `dagu-unixnu.sparse.img.zst.part00..03`、`SHA256SUMS.txt`

```powershell
cmd /c copy /b dagu-unixnu.sparse.img.zst.part* dagu-unixnu.sparse.img.zst
zstd.exe -d dagu-unixnu.sparse.img.zst -o dagu-unixnu.sparse.img
```

> [!TIP]
> **刷机前必查 3 项**
> 1. `boot-unixnu-dagu.img` 前 8 字节必须为 **`ANDROID!`**
> 2. `payload.json` 中 **`trust_cache_sha256` 非空**（含 13 个 owner CDHash）
> 3. `boot.json` 记录的 `image_sha256` 与实际文件 SHA-256 完全一致

---

## 五、分区与刷机

> [!WARNING]
> **数据安全提示**：缩小 `sda34 userdata` 并新建 `sda35 unixnu` **会清空 Android 的 `/data` 用户数据**！操作前请务必完整备份平板个人数据。`sda1..sda33` 与 Android `boot_a` / `boot_b` **不会被改动**。

### 1. 进入 TWRP 并备份原机 GPT
```powershell
fastboot boot twrp_dagu.img
adb shell "dd if=/dev/block/sda of=/tmp/gpt_primary.bin bs=4096 count=64"
adb pull /tmp/gpt_primary.bin backups\
adb push parted /tmp/parted
adb shell "chmod 755 /tmp/parted && /tmp/parted -s /dev/block/sda unit s print"
```
确认以下扇区参数完全一致（**若不一致，请勿盲套脚本**）：
- `Sector size (logical/physical): 4096B/4096B`
- `33 rescue` 结尾为 `2686975s`
- `34 userdata` 范围为 `2686976s..61906938s`

### 2. 划分精确 `48.0000 GiB` 的 `unixnu` 分区
```powershell
adb push scripts\repart_dagu.sh /tmp/repart_dagu.sh
adb shell "chmod 755 /tmp/repart_dagu.sh && /tmp/repart_dagu.sh"
```

| 分区号 | 名称 | 扇区范围（4096 B/扇区，1 MiB 对齐） | 精确容量 |
| :---: | :--- | :--- | :--- |
| `1..33` | `...` / `rescue` | `..2686975s` | 保持原样，**未改动** |
| `34` | `userdata` | `2686976s..49323775s` | `46,636,800` 扇区（约 `177.905 GiB`） |
| `35` | `unixnu` | `49323776s..61906687s` | **`12,582,912` 扇区 = `51,539,607,552` B = `48.0000 GiB`（`0xC00000000`）** |

### 3. 复核大小并刷入 `unixnu`
```powershell
adb reboot bootloader
fastboot getvar partition-size:unixnu
# 必须返回: 0xC00000000

fastboot flash unixnu images\dagu-unixnu.sparse.img
```
（约 12 个 sparse 分块，耗时约 3.5 分钟，结尾出现 `Finished.` 即可；新版 `fastboot` 对 `super` 的 `fetch:super` 提示可安全忽略。）

### 4. 启动原生 iPadOS 17.7.11
```powershell
fastboot boot images\boot-unixnu-dagu.img
```
也可直接双击仓库内的 **`scripts\启动iPadOS.cmd`**。

- **首次启动**：白苹果 + 进度条为 `SystemAppMigrator` 正在原生安装 29 个内置 App，请耐心等待 **5–8 分钟**勿断电。
- **双系统切换**：
  - 🔙 **回 Android**：直接重启平板。
  - 🍎 **进 iPadOS**：长按「电源 + 音量下」进 Fastboot，连电脑双击 `启动iPadOS.cmd`。

---

## 六、排障：读取持久化 `bootlog`

`dagu` 会持续把内核 `msgbuf` 与 panic 回溯写入 `unixnu` 分区末尾 **32 MiB**（8192 个 4 KiB 块）。若遇到卡 logo 或异常重启，进 Fastboot → `fastboot boot twrp_dagu.img` 后执行：

```powershell
adb push scripts\dump_bootlog.sh /tmp/dump_bootlog.sh
adb shell "chmod 755 /tmp/dump_bootlog.sh && /tmp/dump_bootlog.sh"
adb pull /tmp/bootlog_32m.bin .
powershell -ExecutionPolicy Bypass -File scripts\decode_bootlog.ps1 -BinPath .\bootlog_32m.bin
```
脚本将解码输出 `SHLOG001` header、`SHLOGST1` 存活秒数与状态、以及完整的内核 `msgbuf` 与调用栈。

---

## 七、Windows WinUSB 直连与侧载

`dagu` 内核使用自定义 `VID_05AC:PID_8600`（`MI_02` 为 `0xFF/0xFE/0x02` `usbmux` 接口）：
- **macOS / Linux (`usbmuxd`)**：免驱即插即用。
- **Windows**：Apple 官方 `AppleUsb.inf` 会拒绝 `PID_8600`（报 `Error 87 参数错误`）。改用系统自带 **WinUSB** 即可免改内核直连：

<details>
<summary><b>🪟 展开查看 Windows WinUSB 绑定与桥接步骤（点击展开）</b></summary>

1. 打开**设备管理器** → 右键硬件 ID 结尾为 **`MI_02`** 的 `dagu Composite` → **更新驱动程序** → **浏览我的电脑** → **让我从列表中选取** → **通用串行总线设备 → WinUsb 设备**。
2. 以管理员权限打开 PowerShell，为 `MI_02` 注册 `DeviceInterfaceGUIDs` 并重启节点：
   ```powershell
   $id = (Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -match 'VID_05AC&PID_8600&MI_02' }).InstanceId
   New-ItemProperty -Path "HKLM:\SYSTEM\CurrentControlSet\Enum\$id\Device Parameters" -Name 'DeviceInterfaceGUIDs' -PropertyType MultiString -Value @('{63B9A1B2-5E10-4D3A-9C4F-DA6005AC8600}') -Force
   pnputil /restart-device "$id"
   ```
3. 启动本地桥接器并配合 `pymobiledevice3` 使用：
   - `tools/winusb_mux.py`：纯 Python（`ctypes` 调用 `winusb.dll`）实现 `DaguUsbMux` v2 协议，直连 `lockdownd:62078` 与 `dagu-diagd:8766`
   - `tools/dagu_usbmux_server.py`：监听 `127.0.0.1:27016` 的多会话 `usbmuxd` 桥接器
   - `tools/install_ipa_dagu.py`：校验未加密 4K 页签名 `.ipa`，提取 `CDHash` 并对接 `dagu-diagd` `POST /api/app/install`（安装后写入 `/private/var/db/dagu/trusted.tsv`，开机由 `dagu-tcrestore` 自动恢复）

> [!NOTE]
> `dagu-diagd` 默认不随开机自启；通过 AFC 创建文件 `/diag/enable`（即 `/var/mobile/Media/diag/enable`）后，数秒内自动在 `127.0.0.1:8766` 启动。仅支持你自行编译、开源或合法授权的未加密 4K 签名 `.ipa`。

</details>

---

## 八、仓库目录结构

```text
.
├── README.md                               # 本教程文档
├── .github/
│   └── workflows/
│       └── build-unixnu-dagu.yml           # macos-26 云编译工作流（含全部修复与缓存）
├── ci/
│   └── extract_and_verify_vendor.py        # vendor_a.img 固件解包与校验脚本
├── scripts/
│   ├── repart_dagu.sh                      # 安全 GPT 分区脚本（精确 48 GiB unixnu）
│   ├── dump_bootlog.sh                     # TWRP 下导出末尾 32 MiB bootlog
│   ├── decode_bootlog.ps1                  # PowerShell 解码 SHLOG001 / SHLOGST1 / msgbuf
│   └── 启动iPadOS.cmd                       # 双击 fastboot boot 一键启动脚本
└── tools/
    ├── winusb_mux.py                       # Windows WinUSB → DaguUsbMux v2 直连客户端
    ├── dagu_usbmux_server.py               # 本地 usbmuxd 桥接器 (127.0.0.1:27016)
    └── install_ipa_dagu.py                 # 预检与通过 dagu-diagd 安装 .ipa 工具
```

---

## 九、致谢与上游项目

- [UniXNU/UniXNU](https://github.com/UniXNU/UniXNU)
- [hysonli1/UniXNU-dagu](https://github.com/hysonli1/UniXNU-dagu)
- [hysonli1/UniXNU-uefi-dagu](https://github.com/hysonli1/UniXNU-uefi-dagu)
- [Denis0x00/UniXNU-j716f](https://github.com/Denis0x00/UniXNU-j716f)

---

<div align="center">

<sub>整理与实战验证作者：<strong>@酷安 牙酷9527</strong> &nbsp;|&nbsp; 仅供学习与个人设备折腾交流，刷机有风险请提前备份数据</sub>

</div>
