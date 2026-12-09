# SW64 构建与验证

## Actions 入口

手动运行 **构建 nginx SW64 安装包（手动）**（`build-sw64.yml`）。

| 参数 | 说明 |
|---|---|
| `toolchain_source` | `source` 从锁定源码构建工具链；`external` 使用仓库变量指定的 SDK |
| `version` | 自动模式默认 1.31.10；外部模式留空取 latest 中的 mainline 版本 |
| `target_profile` | 自动模式选择 `uos-glibc234`、`kylin-glibc228` 或 `both` |
| `jobs` | 编译并行数，默认 2 |
| `publish_release` | 默认关闭；自动模式创建按 ABI 区分的 prerelease，外部模式追加 latest |

`build-sw64-toolchain.yml` 是内部可复用流程，不再单独手动触发。代码推送本身不触发 SW64 构建。

外部模式配置 `SW64_TOOLCHAIN_URL`、`SW64_TOOLCHAIN_PREFIX`、`SW64_SYSROOT_REL`；受限下载可另设 `SW64_TOOLCHAIN_TOKEN`。自动模式不需要这些变量。

## 与主线共用的构建规则

两种模式均调用 `scripts/build-nginx.sh`，沿用主线安装目录、配置模板、systemd/logrotate 文件和安装/卸载脚本。自动模式先构建并重定位 GCC 12.3.0/binutils 2.41 SDK，再交叉编译依赖和 Nginx。

OpenSSL、PCRE2、zlib、libxcrypt 静态链接。SW64 不启用 PCRE2 JIT 与可选 xslt/image_filter 动态模块；OpenResty/LuaJIT 不包含在本次适配中。目标编译器负责特性和类型的编译/链接检查，不执行 SW64 程序，也不复制 x86 configure 结果冒充目标探测。

CPU 配置为 `sw6b`。两套 sysroot 的加载器、libc SONAME 与符号版本存在差异，分别出包；不声明兼容所有 SW64 环境。具体证据见 [ABI 说明](SW64-COMPATIBILITY.md)。

## 下载内容

每个目标的 `nginx-packages-<profile>-<运行号>-<重试号>` 仅包含：

```text
nginx-<version>-1.sw_64.rpm
nginx_<version>-1_sw64.deb
nginx-<version>-linux-sw64.tar.gz
SHA256SUMS
```

SDK、输入源码、运行库测试程序和构建诊断分别保存在 `cross-toolchain-sdk-…`、`toolchain-sources-…`、`runtime-test-packages-…`、`build-diagnostics-…`。Artifact 保留 7 天。失败构建仅保留 `FAILED-logs-…`；失败产物不发布。部署文档保留在仓库中。

自动模式的可选 prerelease 与现有 latest 分开，避免不同 ABI 的同名文件互相覆盖。软件包格式和内容沿用主线；后续目标矩阵是否并入统一滚动发布，由上游维护者决定。

## 验证与业务隔离

构建检查包括 ELF64 小端 SW64、目标加载器、运行库依赖，以及 RPM/DEB/tar 与实际安装暂存树的文件和权限比对、RPM 配置保留标记。云端交叉构建成功不表示目标机运行验证完成。

新系统包内部名称为 **nginx**，包含主线系统服务脚本。**不要在已有业务 Nginx 的服务器上直接安装它来测试**；历史的 `test-rpm-profiles.py` 仅允许独立 smoke 包，会拒绝正式包。

离线实机验证优先使用 `test-mainline-portable.py`，与 `test-both-profiles.py` 放在同一目录，将两套新的 nginx Artifact ZIP 放在单独目录后执行：

```bash
python3 test-mainline-portable.py ./release-packages
```

需要 Python 3.6+ 与服务器已有 openssl 命令。脚本仅解压正式便携包中的二进制到临时目录，使用回环地址随机空闲端口测试 HTTP、PCRE rewrite、反向代理、gzip、HTTPS、HTTP/2 ALPN 和正常退出；不调用系统服务，不安装 RPM。临时配置、证书、进程和文件自动清理，结果日志保留。SIGKILL/断电无法执行自动清理。

历史基础 HTTP 隔离包说明见 [UOS-TEST.md](../scripts/sw64-runtime-test/UOS-TEST.md)。两套历史包已由用户在一台 UOS glibc 2.34 主机上报告便携和隔离 RPM 安装/运行/卸载通过；这份证据不替代新完整功能包的实机测试，也不代表麒麟系统本身已验证。
