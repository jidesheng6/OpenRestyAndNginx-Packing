# 离线 SW64 隔离验证

先查看 TARGET-PROFILE.txt 与 BUILD-MANIFEST.json，确认包属于哪个目标。本说明中的 UOS 示例针对 uos-glibc234；kylin-glibc228 必须先在对应旧麒麟 ABI 环境验证，不能直接当成 UOS 或全 SW64 通用产物。

构建入口与 Fork 操作见仓库 docs/SW64-FORK-QUICKSTART.md。只有构建检查成功，工作流才上传正常 Artifact；交叉构建成功不表示已通过真实 SW64 测试。

成功产物包含两个独立测试 RPM、对应 portable.tar.gz/ZIP、SHA256SUMS、BUILD-MANIFEST.json、TARGET-PROFILE.txt、依赖和包检查报告。下载 Artifact 并解开外层 ZIP 后，查看 VALIDATION-STATUS.txt，确认构建范围包含 Nginx。FAILED/IN PROGRESS 状态下的残留文件不是完整交付。

SDK 是 x86 Linux 宿主使用的交叉编译器，不是要安装到 SW64 服务器的应用。不要把 SDK sysroot 中的 glibc RPM 安装到服务器。目标机优先运行下面的便携测试；通过后再决定是否验证隔离 RPM 安装。

打包步骤会回读 RPM、tar、ZIP，比对文件内容与权限，并检查架构、加载器、动态依赖和安装范围。更换工具链、sysroot 或应用配置后，需要重新完成构建和实机测试。

Nginx 使用[官方 1.31.10 源码](https://nginx.org/en/download.html)。这是 HTTP 基础测试构建，保留基本静态文件和反向代理能力，没有 HTTPS、PCRE rewrite、gzip。交叉配置只对少数指定特性做真实编译/链接检查，实际运行由 UOS 验证；可选运行时探测保守关闭，类型大小和字节序用目标编译器断言判断。

## 隔离范围

两个包分别只包含 /opt/sw64-toolchain-smoke 和 /opt/nginx-sw64-smoke 下的文件。构建末尾检查实际 RPM 的架构、全部文件路径、安装/卸载脚本、triggers、Provides/Conflicts/Obsoletes，越界即报错。

无系统服务、账户创建、环境变量修改、防火墙修改或系统参数调整。不替换现有 nginx 包，不使用其配置、PID 或日志。不要执行 systemctl、service、killall 或 pkill。测试进程会消耗少量 CPU、内存和磁盘，无法承诺资源消耗为零。

**建议优先使用便携包：不安装 RPM，也不写 RPM 数据库。**

## UOS 便携验证

把解压后的完整 Artifact 复制到独立目录，例如 /tmp/sw64-delivery。若只复制便携包，按 SHA256SUMS 中对应条目核验，清单内其他未复制文件的提示不能当成已复制文件损坏：

    cd /tmp/sw64-delivery
    sha256sum -c SHA256SUMS
    uname -m
    rpm -q glibc nginx

应为 sw_64、glibc 2.34，现有 nginx 仍是 1.21.5。创建独立临时目录，先运行工具链测试：

    TEST_ROOT=$(mktemp -d /tmp/sw64-runtime-test.XXXXXX)
    tar -xzf sw64-toolchain-smoke-portable.tar.gz -C "$TEST_ROOT"
    "$TEST_ROOT/sw64-toolchain-smoke" --version
    "$TEST_ROOT/sw64-toolchain-smoke"

预期最后输出 ALL CHECKS PASSED，覆盖基本 ABI、大小端、64/128 位除法、libgcc、原子操作、共享 mmap、epoll、动态库/TLS、线程互斥和文件读写。失败先保留完整输出，暂不继续 Nginx。

然后运行 Nginx 测试：

    tar -xzf nginx-sw64-smoke-portable.tar.gz -C "$TEST_ROOT"
    bash "$TEST_ROOT/nginx-sw64-smoke/test-nginx.sh"
    rpm -q nginx

test-nginx.sh 执行该测试二进制的 -V、-t，以前台模式启动自己的单个测试进程，执行 HTTP 请求，最后只向该子进程发送 QUIT 并等待退出。不会读取业务 nginx 的 PID。

监听范围仅为 **127.0.0.1:18080**，不需要改防火墙。配置、PID、日志和临时文件全部写到新建的 /tmp/sw64-nginx-check.XXXXXX，结束后保留日志。端口占用时会报错退出，不结束其他应用。可换一个未占用的高位端口：

    bash "$TEST_ROOT/nginx-sw64-smoke/test-nginx.sh" 18081

成功最后输出 PASS: isolated Nginx -V, -t, epoll, HTTP requests and graceful shutdown。前后可以访问平时使用的业务接口，核对业务仍正常；无需调整业务配置或重启服务。

## 可选：验证 RPM 安装

便携测试足以验证程序运行。安装 RPM 另会向两个 /opt 子目录写文件并写入 RPM 数据库，不改动现有 nginx 的文件或服务。

先只读检查：

    rpm -qpi sw64-toolchain-smoke-0.1.0-1.sw_64.rpm
    rpm -qpl sw64-toolchain-smoke-0.1.0-1.sw_64.rpm
    rpm -qp --scripts sw64-toolchain-smoke-0.1.0-1.sw_64.rpm
    rpm -qpi nginx-sw64-smoke-1.31.10-1.sw_64.rpm
    rpm -qpl nginx-sw64-smoke-1.31.10-1.sw_64.rpm
    rpm -qp --scripts nginx-sw64-smoke-1.31.10-1.sw_64.rpm

清单只应在两个独立目录内，scripts 应无输出。先试安装检查：

    rpm -ivh --test sw64-toolchain-smoke-0.1.0-1.sw_64.rpm nginx-sw64-smoke-1.31.10-1.sw_64.rpm

若决定验证实际安装，再执行：

    rpm -ivh sw64-toolchain-smoke-0.1.0-1.sw_64.rpm nginx-sw64-smoke-1.31.10-1.sw_64.rpm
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

