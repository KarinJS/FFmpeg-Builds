<div align="center">

<img src=".github/assets/banner.svg" alt="FFmpeg Builds" width="100%" />

<br />

<a href="https://github.com/KarinJS/FFmpeg-Builds/releases"><img src=".github/assets/badges/release.svg" alt="Release"><img src="https://img.shields.io/github/v/release/KarinJS/FFmpeg-Builds?sort=semver&amp;style=flat-square&amp;label=&amp;color=09313A" alt="Highest stable version (SemVer)" height="22"><img src=".github/assets/badges/end.svg" alt=""></a>
<a href="https://ffmpeg.org/"><img src=".github/assets/badges/ffmpeg.svg" alt="Supports 6.1 – 9.1"></a>
<a href="https://registry.npmmirror.com/binary.html?path=ffmpeg-builds/"><img src=".github/assets/badges/mirror.svg" alt="Mirror · npmmirror"></a>
<a href="LICENSE"><img src=".github/assets/badges/license.svg" alt="License · MIT"></a>

<br />

[下载渠道](#下载渠道) · [选型指南](#选型指南) · [构建流水线](#构建流水线) · [本地构建](#本地构建) · [致谢与许可](#致谢与许可)

</div>

---

## 下载渠道

<table>
  <tr>
    <td width="50%" valign="top">
      <strong>国内镜像（推荐）</strong><br /><br />
      <a href="https://registry.npmmirror.com/binary.html?path=ffmpeg-builds/">
        <img src="https://img.shields.io/badge/npmmirror-前往镜像下载-1677ff?style=for-the-badge" alt="npmmirror" />
      </a>
      <p>由 cnpm / npmmirror 镜像同步，国内网络可免代理直连下载。</p>
    </td>
    <td width="50%" valign="top">
      <strong>GitHub Releases（源站）</strong><br /><br />
      <a href="https://github.com/KarinJS/FFmpeg-Builds/releases">
        <img src="https://img.shields.io/badge/GitHub-Releases-24292f?style=for-the-badge&logo=github&logoColor=white" alt="GitHub Releases" />
      </a>
      <p>第一手构建发布源，每个版本均附带 <code>ffmpeg-&lt;版本&gt;.sha256.txt</code> 校验文件。</p>
    </td>
  </tr>
</table>

> [!TIP]
> - 产物统一采用 `.tar.xz` 压缩：Linux 下执行 `tar -xJf <文件名>` 解压；Windows 可使用系统自带 `tar` 命令或 [7-Zip](https://www.7-zip.org/)。
> - 若在 Node.js / [Karin](https://github.com/KarinJS/Karin) 中使用，可直接安装 [@karinjs/plugin-ffmpeg](https://github.com/KarinJS/karin-plugin-ffmpeg)，运行时会自动从镜像源拉取对应平台的二进制包。

---

## 选型指南

所有发布包均遵循统一命名规范：`ffmpeg-<版本>-<平台>-<架构>-<变体>.tar.xz`。

```mermaid
flowchart LR
    Start(["开始选型"]) --> OS{"目标系统"}
    OS -->|"Windows 10 22H2+"| WinArch{"CPU 架构"}
    OS -->|"Linux (glibc >= 2.28)"| LinArch{"CPU 架构"}

    WinArch -->|"x64"| W64["win32-x64"]
    WinArch -->|"ARM64"| WArm["win32-arm64"]
    LinArch -->|"x64"| L64["linux-x64"]
    LinArch -->|"ARM64"| LArm["linux-arm64"]

    W64 --> Need{"使用场景"}
    WArm --> Need
    L64 --> Need
    LArm --> Need

    Need -->|"命令行直接用 (全功能)"| GPL["-gpl.tar.xz"]
    Need -->|"闭源商业集成 (无 GPL)"| LGPL["-lgpl.tar.xz"]
    Need -->|"二次开发 (含 libav* 动态库)"| Shared["-gpl-shared / -lgpl-shared"]
```

### 支持平台

<table>
  <tr>
    <td width="50%" valign="top">
      <img src="https://img.shields.io/badge/Windows-10%2022H2%2B-0078D4?style=flat-square" alt="Windows" /><br /><br />
      <ul>
        <li><strong>x64</strong>：<code>win32-x64</code>（主流桌面 / 服务器）</li>
        <li><strong>ARM64</strong>：<code>win32-arm64</code>（骁龙等 ARM 设备）</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <img src="https://img.shields.io/badge/Linux-glibc%20%E2%89%A5%202.28%20%C2%B7%20Kernel%20%E2%89%A5%204.18-FCC624?style=flat-square&logo=linux&logoColor=black" alt="Linux" /><br /><br />
      <ul>
        <li><strong>x86_64</strong>：<code>linux-x64</code>（RHEL / CentOS 8 及同代以上）</li>
        <li><strong>ARM64</strong>：<code>linux-arm64</code>（ARM 服务器 / 树莓派等）</li>
      </ul>
    </td>
  </tr>
</table>

### 变体对比

| 变体 | 可执行文件 (`bin/`) | 动态库与头文件 (`lib/` `include/`) | GPL 独占组件 (`x264` / `x265` 等) | 产物协议 |
| --- | :---: | :---: | :---: | :---: |
| `gpl` | ✅ | ❌ | ✅ | GPLv3 |
| `lgpl` | ✅ | ❌ | ❌ | LGPLv3 |
| `gpl-shared` | ✅ | ✅ | ✅ | GPLv3 |
| `lgpl-shared` | ✅ | ✅ | ❌ | LGPLv3 |

<details>
<summary>内置依赖清单与 ARM64 平台差异</summary>

- **全量依赖**：`gpl` 默认包含 `x264`、`x265`、`SVT-AV1`、`dav1d`、`VP8/VP9`、`opus`、`mp3lame` 等常用编解码器与滤镜库，完整脚本见 [`scripts.d/`](scripts.d/)。
- **LGPL 排除项**：`lgpl` / `lgpl-shared` 不包含 `x264`、`x265`、`xvid`、`davs2`、`xavs2`、`avisynth`、`frei0r`、`rubberband`、`vidstab`。
- **ARM64 平台差异**：受上游架构或交叉编译支持限制，`arm64` 会跳过部分依赖（两平台均跳过 `davs2`、`xavs2`、`libvpl`；`linux-arm64` 另不含 `libva`；`win32-arm64` 另不含 `libaom`、`libvpx`、`ffnvcodec` 等）。

</details>

---

## 构建流水线

本仓库仅构建 FFmpeg **官方正式版**（不提供 nightly 构建），每日 UTC 03:00 自动检查上游 tag 并按摘要锁定源码与依赖镜像，复用已有产物并仅补编缺失组合：

```mermaid
flowchart LR
    U["FFmpeg 上游 Tag"] -->|"UTC 03:00"| C["check-upstream"]
    C -->|"6.1 ~ 9.1"| M["build.yaml (复用 / 补编)"]
    M -->|"16 份产物"| R["release.yml"]
    R --> GH["GitHub Releases"]
    R --> SHA["sha256.txt"]
    GH -->|"同步"| NM["npmmirror 国内源"]
```

> [!NOTE]
> - **当前维护系列**：`9.1`（最新）、`9.0`、`8.1`、`8.0`、`7.1`、`6.1`
> - **版本映射规则**：三段式 `vX.Y.Z` 对应上游 tag `nX.Y.Z`（如 `v8.1.2` ↔ `n8.1.2`）；系列首个正式版 `vX.Y.0` 对应上游 `nX.Y`（如 `v9.1.0` ↔ `n9.1`）。

<details>
<summary>工作流入口与产物复用规则</summary>

| 入口 | 默认行为 |
| --- | --- |
| Pull request | 仅执行 [checks.yml](.github/workflows/checks.yml) 离线检查，不编译、不发布 |
| Actions → Build ffmpeg | 选 `master` 与三段式版本，按源码提交与镜像摘要复用已有产物，仅补编缺项，不发布 |
| Actions → Release | 仅限 `master`，默认要求 16 份产物齐全；勾选 `build_missing` 才允许补编并发布 |
| Check upstream | 每日检测白名单内缺失正式版，自动开启 `build_missing` 校验后发布（跳过已有 tag 或近 200 次同版本记录） |

临时产物保存 7 天；源码提交、镜像摘要、构建脚本或当前版本补丁变动后旧产物不再匹配，详见 [构建实测与复用规则](docs/build-performance.md)。

</details>

<details>
<summary>历史快照版本与老版本回移补丁说明</summary>

- **早期两段式 Release**：`v6.1`、`v7.1`、`v8.0`、`v8.1` 为早期基于 release 分支构建的快照，因镜像已同步而保留，后续不再更新，请使用三段式版本。
- **老版本兼容补丁**：构建早期 patch 版本时，会自动应用 [`patches/ffmpeg/`](patches/ffmpeg/) 中来自 FFmpeg 官方提交的回移修复补丁，不修改功能逻辑。
- **6.1.0 / 6.1.1 特例**：因现代驱动头文件已移除当时使用的 Vulkan 临时接口，这两个版本构建时禁用了 `av1_vulkan`、`h264_vulkan`、`hevc_vulkan` 硬件解码；如需该特性请使用 `6.1.2` 及以上版本。

</details>

---

## 本地构建

需提前准备 `bash` 与 `docker` 环境。`9.0`、`9.1` 会优先使用 `makeimage.sh` 生成的本地镜像，未找到时自动复用上游 `9.1` 镜像；CI 始终使用计划阶段固定摘要的上游镜像。

```bash
# 方式一：直接复用预构建基础镜像编译（产物输出至 artifacts/）
./build.sh win64 gpl 9.1.0

# 方式二：从零构建本地 Docker 镜像后再编译
./makeimage.sh win64 gpl 9.1.0
./build.sh win64 gpl 9.1.0
```

| 参数 | 可选值 |
| --- | --- |
| `目标平台` | `win64`、`winarm64`、`linux64`、`linuxarm64`（仓库内另保留 `win32`、`linux32`） |
| `变体` | `gpl`、`lgpl`、`gpl-shared`、`lgpl-shared`（另有 `nonfree`、`nonfree-shared`） |
| `附加项` | 三段式版本号（如 `9.1.0`）、系列分支（如 `9.1`）、`debug`（保留调试符号，体积增加约 250 MB）、`lto`（实验性） |

---

## 致谢与许可

- **上游源码**：[FFmpeg/FFmpeg](https://github.com/FFmpeg/FFmpeg)
- **构建体系**：[BtbN/FFmpeg-Builds](https://github.com/BtbN/FFmpeg-Builds)
- **国内镜像**：[cnpm / npmmirror](https://github.com/cnpm)

构建脚本遵循本仓库 [LICENSE](LICENSE)（MIT 协议）；编译生成的 FFmpeg 产物遵循对应变体的 GPLv3 或 LGPLv3 协议。
