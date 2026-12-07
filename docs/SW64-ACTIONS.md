# SW64 工具链与 Nginx 隔离测试：Actions 整合说明（更新版）

> 产物更新：应用下载请选择 `nginx-packages-<profile>-…`，只含 Nginx 的 RPM、tar.gz、ZIP 和 SHA256SUMS；独立测试程序使用 `runtime-test-packages-<profile>-…`。SDK、源码及诊断分别为 `cross-toolchain-sdk-…`、`toolchain-sources-…`、`build-diagnostics-…`。部署测试文档留在仓库，不随应用包发布。


如果已经克隆本仓库，直接按 [Fork 与 Actions 操作教程](SW64-FORK-QUICKSTART.md) 提交本地变更，无需再上传 ZIP 或手工复制文件。

这是实验构建流程。UOS 目标曾完成云端交叉构建与打包检查；统一入口更新已进行本地流程检查，仍需重新执行 Actions 和目标机运行验证。

本次更新吸收了本地修复：nFPM expand/tree、UOS 动态加载器依赖、st_blocks 类型适配；新增 RPM/tar/ZIP 内容与权限回读校验，支持两套来源明确的 sysroot。不要再使用旧版 ZIP 中的 test-and-package.sh。

## 推荐并行顺序

你先在 Actions 选 **uos-glibc234**，验证与客户 UOS 环境一致的工具链和 Nginx；同时研究 **kylin-glibc228** 低版本候选。也可选择 **both**，两个 job 独立并行，互不取消；旧麒麟目标失败时仍可下载已成功的 UOS Artifact，但自动 Release 要等此次选定目标都成功。

当前 CPU 均为 sw6b。它是目前已有本地工具链构建证据的配置，不代表覆盖所有申威 CPU。麒麟 2.28 与 UOS 2.34 的加载器/SONAME 和部分函数符号版本不同，必须分组测试，见 [兼容性研究](SW64-COMPATIBILITY.md)。

## 上传哪些文件

把更新版 ZIP 解压，在你有写权限的 OpenRestyAndNginx-Packing 仓库中按相同路径合并这些目录：

    .github/workflows/build-sw64.yml
    .github/workflows/build-sw64-toolchain.yml
    scripts/sw64-toolchain/
    scripts/sw64-runtime-test/
    docs/

整合包另保留 packaging/sw64-smoke 参考文件；工作流实际使用 scripts/sw64-runtime-test 下与本地一致的配置。不要上传本机 SDK、dist、日志、input、Docker 数据卷、原始 RPM 和源码归档。ZIP 内已排除这些内容。

没有改动原仓库其他平台的 build-all.yml 或打包逻辑，也没有向 GitHub 远端提交文件。

## GitHub 网页操作

1. 在仓库 Code 页选择 Add file → Upload files，上传上述目录，保留隐藏的 .github 路径；不是上传 ZIP 本身。
2. 提交到默认分支；如果不是自己的仓库，可先 Fork。Actions 手动按钮要求工作流文件在默认分支。
3. 打开 Actions，首次 Fork 可能需要启用 Actions。
4. 选择 **构建 nginx SW64 安装包（手动） → Run workflow**。
5. toolchain_source 选 source，version 留空（固定 1.31.10），target_profile 先选 uos-glibc234，jobs 选 2。publish_release 默认关闭。
6. 等 build job 成功后，在该次运行的 Artifacts 下载 **nginx-packages-uos-glibc234-运行号-重试号**。失败只有 FAILED-logs 前缀诊断 Artifact，不当成可用交付包。

不需要上传本地 SDK，也不需要购买 SW64 runner。GitHub x86 Linux runner 会从公开来源下载锁定输入，编译 x86 宿主使用的 SW64 交叉编译器，再生成 SW64 程序；不会在 x86 上假装运行 SW64 产物。

首次低版本候选构建可能暴露此前没有遇到的 GCC、链接或 ABI 问题，这是当前实验验证的内容；静态检查不能替代这一轮真实构建。

## Release 与 Artifact

Artifact 保存 7 天，适合这次试验和日志。无需手动上传。

勾选 publish_release 后，成功构建会使用 GitHub 自动 GITHUB_TOKEN 发布仅含 Nginx 软件包与校验文件的独立 prerelease：

    sw64-toolchain-gcc12.3.0-目标配置-运行号-重试号

不会覆盖已有 latest。没有 PAT，也不需要把账户密码或令牌交给助手。仓库/组织若禁止 contents:write 或所用 Actions，仍受管理员策略控制。

## 构建了什么

- GCC 12.3.0 + binutils 2.41 + 锁定的公开 SW64 移植补丁。
- 按 profile 选择官方 sysroot 包；GCC/libgcc 都针对该 sysroot 重建。
- SDK 在第二个没有原 /build 的新容器中重定位后，编译共享库、TLS、线程、原子操作、mmap/epoll 等测试。
- 编译官方 Nginx 1.31.10 的 HTTP 基础测试版本。没有 HTTPS、PCRE rewrite 或 gzip，完整生产模块需另行适配验证。
- 工具链测试与 Nginx 均生成独立 RPM、tar.gz、ZIP。
- 实际 RPM 文件只属于 /opt/sw64-toolchain-smoke 和 /opt/nginx-sw64-smoke，不含系统服务、安装脚本或业务 nginx 文件。
- 逐文件比较 RPM、tar、ZIP 与构建目录的字节及权限；检查 ELF64 LE / 0x9916、profile 加载器、glibc 版本上限及 sysroot 内的动态依赖。
- 生成 SHA256SUMS、BUILD-MANIFEST.json、TARGET-PROFILE.txt 和包校验报告。跨发行版是否具有同名同版本函数和一致 ABI 仍需额外验证。

绿色成功表示交叉构建和包检查通过；**真实 SW64 runtime 仍为 NOT RUN**。首次还应查看日志确认 profile、SDK 与所需 CPU 配置，不应直接部署生产。

## 离线 UOS 测试

分别从 uos-glibc234 的 nginx-packages 和 runtime-test-packages Artifact 取得便携 tar.gz 和各自 SHA256SUMS，放在服务器不同目录。测试说明在仓库 scripts/sw64-runtime-test/UOS-TEST.md 查看，不在下载包中。先按清单校验；若只复制部分文件，应按同名条目校验，不能把缺少其他产物的提示误当成已复制文件损坏。

优先便携方式：不安装 RPM，不写包管理数据库。照 UOS-TEST.md 在新 /tmp 目录中运行工具链测试，再运行 Nginx 包内 test-nginx.sh。

测试只监听 127.0.0.1:18080，使用独立临时配置、PID、日志，最后只退出自己的前台子进程。不调用 systemctl，不改业务 nginx 1.21.5。端口冲突报错退出，可显式换成 18081。

kylin-glibc228 的包应首先放到其匹配的旧麒麟环境测试；不能仅因 UOS 有旧库名软链接就假定可用，也不要修改服务器 glibc 或创建系统软链接。

## 后续合并标准

1. 当前本地 UOS 构建成功且 UOS 隔离测试成功。
2. Actions 新 runner 上复用同一套脚本，完整构建成功。
3. Actions 生成的产物在目标 UOS 上重复测试成功。
4. 低版本 profile 在对应麒麟/其他候选环境验证；没有证据的系统不标为支持。
5. 生产需要的模块补齐并测试后，再准备原仓库 PR。

输入清单固定不代表环境永远不变；网络、Docker 包仓库、GitHub 镜像变化仍可能造成构建失败。流程会阻止将失败产物作为成功交付，并保留日志用于修正。


## 统一入口与外部 SDK

手动入口为 `build-sw64.yml`；`build-sw64-toolchain.yml` 仅通过 `workflow_call` 复用，不再单独手动触发。`toolchain_source=source` 自动构建 SDK 和隔离包；`external` 使用仓库变量指定的 SDK，执行原有完整模块构建。外部模式由 SDK 决定目标 ABI，`target_profile` 不参与该分支。两种模式的发布均需勾选 `publish_release`；外部完整模块流程仍需针对所选 SDK 单独验证。
