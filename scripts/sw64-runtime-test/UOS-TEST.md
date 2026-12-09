# 离线 SW64 隔离验证

> 下文 `test-both-profiles.py` / `test-rpm-profiles.py` 针对历史 `nginx-sw64-smoke` 基础 HTTP 测试包。主线打包的新产物内部包名是 `nginx`，含系统服务脚本，不能在业务服务器上直接安装。新产物请使用 `test-mainline-portable.py`（与 `test-both-profiles.py` 同目录），将两套新的 `nginx-packages-…zip` 放入单独目录，执行 `python3 test-mainline-portable.py ./新产物目录`。它只解压目标二进制到临时目录，隔离验证 HTTP、PCRE、反向代理、gzip、HTTPS 和 HTTP/2 ALPN 后清理；不安装系统包。需要 Python 3.6+ 与服务器已有 openssl 命令，结果日志保留。

## 同时验证 UOS 与麒麟候选包（自动清理）

在 Actions 选择 `toolchain_source=source`、`target_profile=both`，下载两套目标各自的 `nginx-packages-…` 和 `runtime-test-packages-…`（共四个外层 ZIP）。最简单的方式是保留下载文件名，直接把四个 ZIP 放在同一目录，无需手动解压：

```text
test-both-profiles.py
sw64-packages/
├── nginx-packages-uos-glibc234-<运行号>-<重试号>.zip
├── runtime-test-packages-uos-glibc234-<运行号>-<重试号>.zip
├── nginx-packages-kylin-glibc228-<运行号>-<重试号>.zip
└── runtime-test-packages-kylin-glibc228-<运行号>-<重试号>.zip
```

同一目标和用途只保留一个 ZIP，避免混入旧运行产物。也支持已分别解压的目录结构，保留各自 SHA256SUMS：

```text
sw64-packages/
├── uos-glibc234/
│   ├── nginx/     # nginx-packages-uos-glibc234-…zip 的解压内容
│   └── runtime/   # runtime-test-packages-uos-glibc234-…zip 的解压内容
└── kylin-glibc228/
    ├── nginx/     # nginx-packages-kylin-glibc228-…zip 的解压内容
    └── runtime/   # runtime-test-packages-kylin-glibc228-…zip 的解压内容
```

每个目录只需对应 tar.gz 与 SHA256SUMS。把整个目录及本目录中的 `test-both-profiles.py` 复制到 SW64 服务器，在同一个父目录执行（需要 Python 3.6+，不联网）：

```bash
python3 test-both-profiles.py ./sw64-packages
```

脚本依次核验两套包的 SHA256、SW64 ELF 和加载器，运行测试程序及 Nginx 的 `-V`、`-t`、epoll、HTTP 和正常退出检查。Nginx 仅监听 `127.0.0.1`，默认每项由内核分配空闲端口，实际端口记录在日志中。四项独立记录，某项失败会继续其他项。退出码为 0 表示四项全部通过，1 表示测试失败或中断；参数或环境错误为 2。

测试结束、报错或正常处理中断时会关闭本次测试进程、删除解压目录及临时配置；当前目录保留 `sw64-test-results-…/` 结果与日志，原始压缩包保留。不安装 RPM，不调用系统服务，不改业务 Nginx。端口可用 `--port 18082` 指定；端口被占用时不结束占用进程。强制断电或 SIGKILL 无法执行自动清理。

在 UOS 上测试旧麒麟候选包属于跨 ABI 验证。缺少加载器、符号版本不匹配或指令错误会记录失败；不要替换系统库或创建系统软链接。通过仅代表当前主机和这些测试功能可用。以下为单套 UOS 包的手动验证步骤。

## 单套 UOS 包准备

按 Artifact 名称中的目标配置选择下载包。本说明针对 uos-glibc234；kylin-glibc228 必须先在对应旧麒麟 ABI 环境验证，不能直接当成 UOS 或全 SW64 通用产物。

构建入口与 Fork 操作见仓库 docs/SW64-FORK-QUICKSTART.md。只有构建检查成功，工作流才上传正常 Artifact；交叉构建成功不表示已通过真实 SW64 测试。

从同一次成功运行下载下面两项，各自解开 GitHub 外层 ZIP，保留各自的 SHA256SUMS：

| Artifact 名称 | 解开后包含 |
|---|---|
| `nginx-packages-uos-glibc234-<运行号>-<重试号>` | `nginx-1.31.10-1.sw_64.rpm`、`nginx-1.31.10-linux-sw64.tar.gz`、`nginx-1.31.10-linux-sw64.zip`、`SHA256SUMS` |
| `runtime-test-packages-uos-glibc234-<运行号>-<重试号>` | `sw64-toolchain-smoke-0.1.0-1.sw_64.rpm`、`sw64-toolchain-smoke-portable.tar.gz`、`sw64-toolchain-smoke-portable.zip`、`SHA256SUMS` |

两项应分别放在不同目录，避免 SHA256SUMS 相互覆盖。构建清单、TARGET-PROFILE.txt、VALIDATION-STATUS.txt 和依赖检查报告位于单独的 `build-diagnostics-…` Artifact，应用下载包内不含这些文件。失败构建的 `FAILED-logs-…` 不是可用软件包。

SDK 是 x86 Linux 宿主使用的交叉编译器，不是要安装到 SW64 服务器的应用。不要把 SDK sysroot 中的 glibc RPM 安装到服务器。目标机优先运行下面的便携测试；通过后再决定是否验证隔离 RPM 安装。

打包步骤会回读 RPM、tar、ZIP，比对文件内容与权限，并检查架构、加载器、动态依赖和安装范围。更换工具链、sysroot 或应用配置后，需要重新完成构建和实机测试。

Nginx 使用[官方 1.31.10 源码](https://nginx.org/en/download.html)。这是 HTTP 基础测试构建，保留基本静态文件和反向代理能力，没有 HTTPS、PCRE rewrite、gzip。交叉配置只对少数指定特性做真实编译/链接检查，实际运行由 UOS 验证；可选运行时探测保守关闭，类型大小和字节序用目标编译器断言判断。

## 隔离范围

两个包分别只包含 /opt/sw64-toolchain-smoke 和 /opt/nginx-sw64-smoke 下的文件。构建末尾检查实际 RPM 的架构、全部文件路径、安装/卸载脚本、triggers、Provides/Conflicts/Obsoletes，越界即报错。

无系统服务、账户创建、环境变量修改、防火墙修改或系统参数调整。不替换现有 nginx 包，不使用其配置、PID 或日志。不要执行 systemctl、service、killall 或 pkill。测试进程会消耗少量 CPU、内存和磁盘，无法承诺资源消耗为零。

**建议优先使用便携包：不安装 RPM，也不写 RPM 数据库。**

## UOS 便携验证

在 UOS 上新建独立目录，将两项 Artifact 的解压内容分别复制到以下位置（目录名是人为指定的，不是下载包内自带的）：

```text
/tmp/sw64-delivery/
├── nginx/
│   ├── nginx-1.31.10-1.sw_64.rpm
│   ├── nginx-1.31.10-linux-sw64.tar.gz
│   ├── nginx-1.31.10-linux-sw64.zip
│   └── SHA256SUMS
└── runtime/
    ├── sw64-toolchain-smoke-0.1.0-1.sw_64.rpm
    ├── sw64-toolchain-smoke-portable.tar.gz
    ├── sw64-toolchain-smoke-portable.zip
    └── SHA256SUMS
```

在同一个终端中执行后续命令。先检查环境与两个目录的校验清单；校验失败时停止，不继续运行程序：

    DELIVERY=/tmp/sw64-delivery
    uname -m
    rpm -q glibc nginx
    (cd "$DELIVERY/runtime" && sha256sum -c SHA256SUMS)
    (cd "$DELIVERY/nginx" && sha256sum -c SHA256SUMS)

如果只复制了 tar.gz 和 SHA256SUMS，改用下面两条命令，只核验便携包条目（每条应输出一个 OK）：

    (cd "$DELIVERY/runtime" && awk '$2 == "sw64-toolchain-smoke-portable.tar.gz"' SHA256SUMS | sha256sum -c -)
    (cd "$DELIVERY/nginx" && awk '$2 == "nginx-1.31.10-linux-sw64.tar.gz"' SHA256SUMS | sha256sum -c -)

目标架构应为 sw_64，运行库基线为 glibc 2.34。记录现有 nginx 版本，测试后核对。创建独立临时目录，先运行工具链测试；失败时停止，不继续 Nginx：

    TEST_ROOT=$(mktemp -d /tmp/sw64-runtime-test.XXXXXX)
    tar -xzf "$DELIVERY/runtime/sw64-toolchain-smoke-portable.tar.gz" -C "$TEST_ROOT"
    "$TEST_ROOT/sw64-toolchain-smoke" --version
    "$TEST_ROOT/sw64-toolchain-smoke"

预期最后输出 ALL CHECKS PASSED，覆盖基本 ABI、大小端、64/128 位除法、libgcc、原子操作、共享 mmap、epoll、动态库/TLS、线程互斥和文件读写。失败先保留完整输出，暂不继续 Nginx。

然后运行 Nginx 测试：

    tar -xzf "$DELIVERY/nginx/nginx-1.31.10-linux-sw64.tar.gz" -C "$TEST_ROOT"
    bash "$TEST_ROOT/nginx-sw64-smoke/test-nginx.sh"
    rpm -q nginx

test-nginx.sh 执行该测试二进制的 -V、-t，以前台模式启动自己的单个测试进程，执行 HTTP 请求，最后只向该子进程发送 QUIT 并等待退出。不会读取业务 nginx 的 PID。

下载文件已采用标准名称，解压后的内部目录仍为 `nginx-sw64-smoke/`，因此测试命令中的这个目录名保持不变。

监听范围仅为 **127.0.0.1:18080**，不需要改防火墙。配置、PID、日志和临时文件全部写到新建的 /tmp/sw64-nginx-check.XXXXXX，结束后保留日志。端口占用时会报错退出，不结束其他应用。可换一个未占用的高位端口：

    bash "$TEST_ROOT/nginx-sw64-smoke/test-nginx.sh" 18081

成功最后输出 PASS: isolated Nginx -V, -t, epoll, HTTP requests and graceful shutdown。前后可以访问平时使用的业务接口，核对业务仍正常；无需调整业务配置或重启服务。

## 可选：验证 RPM 安装

### 自动验证两套 RPM

便携运行验证通过后，可使用 `test-rpm-profiles.py` 验证安装、运行和卸载。它与同目录的 `test-both-profiles.py` 配套使用，需要 Python 3.6+、rpm 和 root 权限，完全离线。

将两个脚本与之前的四个原始 Artifact ZIP 放在同一目录，执行：

```bash
python3 test-rpm-profiles.py .
```

也可先验证一套：

```bash
python3 test-rpm-profiles.py . --profile uos-glibc234
```

脚本先校验 RPM 的 SHA256、包名、架构、文件清单、权限及脚本/触发器，拒绝已有测试包、已有 `/opt` 测试目录或越界文件。然后依次执行模拟安装、实际安装、已安装文件验证、运行库测试和独立 Nginx HTTP 测试，每套完成后卸载再开始下一套。使用 `rpm -i`，保留依赖/冲突检查；事务禁用脚本与触发器，不升级或替换其他包，不自动安装缺少的依赖。

仅使用 `/opt/sw64-toolchain-smoke` 和 `/opt/nginx-sw64-smoke` 安装目录，临时 HTTP 配置/PID 写入独立 `/tmp` 目录，监听回环地址自动选择的空闲端口。不调用 systemctl、service 或业务 Nginx 的管理命令。实际安装会短暂写 RPM 数据库；测试会消耗少量资源。

成功、失败或正常处理中断后会停止本次测试进程，并尝试卸载本次安装的测试包；清理不完整时明确报错并停止后续安装，不强制删除剩余文件或包。不要在测试期间另行安装/卸载这两个同名测试包。强制断电、SIGKILL 或 RPM 数据库故障无法保证自动清理。

结果保留在当前目录的 `sw64-rpm-results-…/`，含每套完整日志和 JSON，以及系统 nginx 包标识的前后对比。`install/runtime/nginx/uninstall` 均为 PASS 表示当前隔离 RPM 的安装、基础功能和卸载验证通过；不等同完整业务功能验收。四个原始 ZIP 保留。

### 手动验证单套 RPM

便携测试足以验证程序运行。安装 RPM 另会向两个 /opt 子目录写文件并写入 RPM 数据库，不改动现有 nginx 的文件或服务。

先只读检查：

    rpm -qpi "$DELIVERY/runtime/sw64-toolchain-smoke-0.1.0-1.sw_64.rpm"
    rpm -qpl "$DELIVERY/runtime/sw64-toolchain-smoke-0.1.0-1.sw_64.rpm"
    rpm -qp --scripts "$DELIVERY/runtime/sw64-toolchain-smoke-0.1.0-1.sw_64.rpm"
    rpm -qpi "$DELIVERY/nginx/nginx-1.31.10-1.sw_64.rpm"
    rpm -qpl "$DELIVERY/nginx/nginx-1.31.10-1.sw_64.rpm"
    rpm -qp --scripts "$DELIVERY/nginx/nginx-1.31.10-1.sw_64.rpm"

清单只应在两个独立目录内，scripts 应无输出。先试安装检查：

    rpm -ivh --test "$DELIVERY/runtime/sw64-toolchain-smoke-0.1.0-1.sw_64.rpm" "$DELIVERY/nginx/nginx-1.31.10-1.sw_64.rpm"

若决定验证实际安装，再执行：

    rpm -ivh "$DELIVERY/runtime/sw64-toolchain-smoke-0.1.0-1.sw_64.rpm" "$DELIVERY/nginx/nginx-1.31.10-1.sw_64.rpm"
    /opt/sw64-toolchain-smoke/sw64-toolchain-smoke
    bash /opt/nginx-sw64-smoke/test-nginx.sh
    rpm -q nginx

测试结束可只卸载这两个独立包：

    rpm -e nginx-sw64-smoke sw64-toolchain-smoke
    rpm -q nginx

不要使用 rpm -U、--force、--replacefiles 或 --nodeps，本测试不需要替换任何现有组件。

## 如何解释结果

实机通过说明**当前编译器配置、sysroot 和这两个程序用到的功能**在该 UOS 上通过验证，不代表工具链全部功能或完整 Nginx/OpenResty 都已验证。后续再编译和验证实际所需 HTTPS、正则等模块，通过后再整合仓库、准备 PR。

保存工具链测试完整输出、Nginx 测试输出和日志路径、uname -a、rpm -q glibc nginx。出现 Illegal instruction、加载器缺失或 GLIBC 版本错误时，把完整输出发回，无需调整现有环境。

