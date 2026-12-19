# FFmpeg 构建耗时与产物复用

## 先省掉重复的任务

[2026-12-19 的全量验证](https://github.com/KarinJS/FFmpeg-Builds/actions/runs/50486871291) 在 18 分 30 秒内完成了 32 个任务。按各 Job 的开始和结束时间求和，共占用 284.23 个 Runner 分钟。下表按平台汇总，每格包含 GPL、LGPL 及各自的 shared 变体，单位为分钟。

| 版本 | Windows x64 | Windows ARM64 | Linux x64 | Linux ARM64 | 合计 |
|---|---:|---:|---:|---:|---:|
| 9.0.3 | 33.38 | 26.97 | 39.37 | 32.62 | 132.33 |
| 9.1.0 | 41.98 | 31.57 | 38.05 | 40.30 | 151.90 |

原工作流把镜像拉取、源码下载、配置、编译、安装和压缩都算进同一个步骤，共 280.42 分钟，占 98.7%。无法从这组历史数据单独算出 make 的耗时。这次验证未上传产物，无法找回已销毁 Runner 中的文件。

新流程先检查 16 个组合，再创建缺项的矩阵。全部命中时无需申请编译 Runner。命中 15 个时只补一个，按这次单项记录约需 5.2 至 13.2 个 Runner 分钟，另计计划、上传与发布开销。减少并发主要延长排队时间，并不能按比例减少总用量。

## 复用条件和失败处理

1. 在 master 手动运行 Build ffmpeg，输入三段式版本。在摘要中查看源码提交、复用的 Artifact ID 和缺项。若只想检查，取消勾选 build_missing。此时存在缺项会报错退出。
2. 计划阶段解析上游 tag 对应的提交及每个镜像的 digest。编译时按 digest 拉取镜像，浅克隆后再核对 Git 提交。版本、平台、许可证、源码提交、镜像、构建脚本、变体、addin 与当前版本补丁共同决定产物名。纯文档变更不影响复用。复用保留原编译日期。
3. 只信任本仓库 master 上通过 workflow_dispatch 运行的 build.yaml 和 release.yml。只取已完成运行中的未过期产物，同次重跑也允许使用之前成功上传的文件。其他组合失败不影响已上传的组合。PR、外部仓库、旧命名和没有摘要的产物不进入发布。
4. 手动 Release 默认禁止补编。自动跟版允许补全缺项。发布前检查完整矩阵、Artifact ZIP 的 SHA-256、文件名和非空大小。过期、缺件、错包或校验失败时停止，重新执行构建计划。仅修改 README 后可复用，依赖镜像更新后需重建受影响的组合。
5. 临时产物保留 7 天，复用不会延长有效期。以 [8.0.4 的 16 个 Artifact](https://github.com/KarinJS/FFmpeg-Builds/actions/runs/47011838441) 为例，总量约 1,342 MiB。优先重跑失败任务，避免重复上传。老版本在新工作流首次执行时没有匹配的产物。

## 实测与取舍

以下为本地 Linux 环境的单次对照，网络、CPU 和磁盘负载与托管 Runner 不同，不能把差值直接当成线上承诺。

### Git

在两个空目录分别克隆 FFmpeg 官方 n9.1。两份 HEAD 均为 `74e4393595cf2b5857f0da925c4e0dd74ea306e5`，Git 树 ID 一致，git describe 均输出 n9.1。

| clone 参数 | 墙钟时间 | .git 占用 |
|---|---:|---:|
| --filter=blob:none | 49.34 秒 | 197 MiB |
| --depth=1 --single-branch | 14.66 秒 | 22 MiB |

CI 只需要固定 tag 的源码，采用第二种方式。开发分支和本地普通构建保留原方式。仓库计划只解析一次 tag，各 Job 最终都检查提交，防止中途 tag 变更造成混用。

### 压缩和上传

取 [8.0.4 Linux x64 GPL 包](https://github.com/KarinJS/FFmpeg-Builds/releases/download/v8.0.4/ffmpeg-8.0.4-linux-x64-gpl.tar.xz)，解压出 513.4 MiB 的原始 tar，在 AMD EPYC 9V74、XZ 5.8.1 下用同一文件重新压缩。

| XZ 参数 | 时间 | 输出大小 |
|---|---:|---:|
| -T1 -6 | 243.37 秒 | 142.6 MiB |
| -T4 -6 | 59.45 秒 | 143.5 MiB |
| -T4 -3 | 39.55 秒 | 159.3 MiB |
| -T4 -1 | 11.25 秒 | 165.7 MiB |

原包含 22 个 XZ 块，四线程 -6 重压结果与原包的 SHA-256 完全相同。该样本已有多块压缩特征，不能把单线程和四线程的差额算成新增收益。降到 -3 会增加约 11% 下载体积，保留现有发布包压缩设置。

用 Python zipfile 以 DEFLATE 对同一 tar.xz 做上传封装对照。级别 6 用 3.95 秒，输出 150,507,594 字节。级别 0 用 0.26 秒，输出 150,485,576 字节。上传时选 0，保留内部 tar.xz 原样。实际上传耗时还取决于网络和 Actions 客户端。

### 下一步如何判断是否值得引入编译缓存

- 镜像单独计时，build.sh 记录 source、configure、make、install、archive 的秒数。先按同一目标和同一镜像比较，避免跨平台平均值掩盖差异。
- 第三方依赖已经预编译进 GHCR 镜像。全量导出 Docker 层到 Actions Cache 要额外下载、解压和上传，先看镜像拉取时间再决定。
- ccache 或 sccache 只可能节约编译阶段的部分工作。跨版本复用要区分编译器、参数、生成头文件和目标架构。GitHub 默认缓存空间 10 GB，16 路均分约 625 MB，连续 7 天未访问还会被清理。低频发版先采用成品复用。
- 如需评估增量编译，固定 linux64/gpl 和一份镜像，依次测无缓存、冷缓存、同版本热缓存、相邻补丁热缓存。每组至少 3 次，比较包含恢复和上传在内的中位总耗时、命中率和占用，并核对版本、编解码器列表和最小转码结果。当前没有开启这一实验。

## 参考

[Git clone](https://git-scm.com/docs/git-clone) · [Docker 镜像摘要](https://docs.docker.com/reference/cli/docker/buildx/imagetools/inspect/) · [GitHub Artifact API](https://docs.github.com/en/rest/actions/artifacts) · [上传参数](https://github.com/actions/upload-artifact/blob/main/README.md) · [缓存范围和回收](https://docs.github.com/en/actions/reference/workflows-and-actions/dependency-caching)
