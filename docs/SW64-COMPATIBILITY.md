# SW64 兼容基线研究（2026-12-04）

结论：可以并行验证现有 UOS 2.34 方案与低版本候选，但现阶段应分别发布两个目标，不能把“低版本 glibc”当成所有 SW64 系统都兼容的证明。当前没有执行云端构建，也没有 SW64 实机运行结果。

## 已核实的运行库组合

| 目标 | 证据等级 | glibc | 加载器 | libc SONAME/链接名 | ELF |
|---|---|---|---|---|---|
| UOS Server uel20.8a | 已读取当前 SDK 中实际官方包 ELF | 2.34-45.uel20.8a.12 | /lib/ld-linux-sw-64.so.2 | libc.so.6 | ELF64 LE / 0x9916 |
| 麒麟 V10 SP1 官方 SW64 仓库 | 已下载、匹配 repodata SHA256 并读取 ELF | 2.28-82.ky10 | /lib/ld-linux.so.2 | libc.so.6.1 | ELF64 LE / 0x9916 |
| 银河麒麟桌面 V10 / SW-WY831 | 厂商白皮书信息；尚未分析对应桌面安装包 | 2.28 | 未核实 | 未核实 | 未核实 |
| UOS 桌面 V20 | 厂商资料列有 SW64 和 glibc 2.28；具体发行版包仍需确认 | 资料标示 2.28 | 未核实 | 未核实 | 未核实 |
| openEuler 24.03 LTS SP1 的 SW64 源码移植 | 源码检查；不能等同已发行/实测系统 | spec 为 2.38 | GCC 移植默认 /lib64/ld-linux-sw-64.so.2 | 待核实二进制 | 待核实 |

“主流”在此是优先调查的产品系列，不代表已取得市场覆盖统计或测试认证。不可将一个产品、一个架构的文档版本套用于同名产品的其他版本或架构。

## 低版本为什么仍不能统一

UOS 包保留了 /lib/ld-linux.so.2、libc.so.6.1 等兼容链接，是有利条件，但仍有符号版本差异：

- 麒麟 2.28：gettimeofday@GLIBC_2.0、select@GLIBC_2.0、wait4@GLIBC_2.0。
- 当前 UOS 2.34：对应函数为 GLIBC_2.1，未发现上述旧版本组合。
- 比对麒麟 libc 的 2546 个公开符号/版本组合与 UOS 的 3066 个组合，15 个旧组合未出现在 UOS 中，详见 libc-symbol-compatibility.json。

这里只比较 libc 的导出符号/版本，没有证明结构布局、TLS、线程库、浮点和完整 ABI 相同。仅判断“最高 GLIBC 版本不超过 2.28”不足以判定跨发行版可运行。不得通过手工改符号版本、替换业务服务器 libc 或创建系统级软链接来掩盖这些差异。

## 已建立的候选 sysroot

kylin-glibc228-sysroot-candidate.tar.gz 基于同一官方仓库的七个实际 SW64 RPM：

- glibc / glibc-devel / glibc-headers：2.28-82.ky10
- kernel-headers：4.19.90-25.5.v2101.ky10
- libgcc：8.3.0-4.13.ky10
- libxcrypt / libxcrypt-devel：4.4.8-4.p01.ky10

下载的每个包已与官方 primary 元数据 SHA256 核对，primary 的摘要又与 repomd.xml 核对。此为 HTTPS 官方仓库与摘要核验，不等同另外完成 RPM GPG 发布者签名验证。

已核对 stdio.h、features.h、asm/unistd.h、linux/version.h、crt1.o/crti.o/crtn.o、libc.so 链接脚本、libc_nonshared.a、libc 和加载器。归档保存 Linux 大小写与相对软链接，不向 Windows 或客户服务器安装这些 RPM。对应 JSON 记录：组装和回读通过，编译与运行尚未验证。

这是供编译使用的选定开发文件集，不是一个可以启动的完整系统，也不是完整发行版安装依赖闭包。不要把整个 sysroot 安装或覆盖到客户服务器。

## CPU 基线

公开 GCC 移植明确列出 sw6a、sw6b、sw4d、sw8a，且使用不同目标标志/原子操作实现。名称排序不能证明指令集包含关系。现有成功构建只使用 sw6b，客户机 CPU 具体型号仍待确认，不能声称已经选出了所有 SW64 CPU 的共同最低指令集。

sysroot 中预编译运行库自身也有 CPU 要求，不能仅降低应用的 -mcpu 就忽略它们。

本次保留 sw6b 作为“已构建的工具链配置”，不把它标为全架构通用。后续需结合芯片文档和真实 /proc/cpuinfo 对应关系建立 CPU 测试矩阵；必要时分别重建 GCC、libgcc 及应用，而非只改变应用编译参数。

collect-sw64-env.sh 是只读采集脚本，可在能获得的各目标机上执行：

    bash collect-sw64-env.sh

不安装软件、不修改服务，不读取应用配置或仓库令牌。输出系统版本、CPU、系统加载器、libc 版本、原生 shell ELF 信息；可用于后续分组。

## Actions 路线

更新后的整合包以同一编译和打包流程支持：

- uos-glibc234：现有 UOS RPM sysroot / 新加载器名称。
- kylin-glibc228：旧麒麟官方 RPM sysroot / 旧加载器和库名，实验目标。
- both：两个独立 job 并行，失败互不取消，产物按 profile 区分。

GCC 和 libgcc 都按对应 sysroot 从源码重建。旧麒麟 lib/usr/lib 布局所需的 lib64 搜索别名只在隔离构建 sysroot 中创建，不改动目标机器，也不将库名别名当成运行时 ABI 转换。

本地与 Actions 使用相同 runtime 脚本文件；输入固定 SHA256；新容器测试 SDK 重定位；校验 SW64 ELF、加载器、glibc 版本、目标依赖、RPM 隔离、RPM/tar/ZIP 内容和权限。失败只上传明确标记的日志，成功后才上传可下载的交叉构建包。Release 默认关闭，启用后发布独立 prerelease，不覆盖原项目 latest。

在新 profile 完成 Actions 构建及对应实机测试前，其状态仍是实验；其他产品行没有足够证据时不生成伪装为通用的包。

## 主要来源

- [麒麟官方 SW64 仓库](https://update.cs2c.com.cn/NS/V10/V10SP1/os/adv/lic/base/sw_64/Packages/)
- [麒麟 repomd](https://update.cs2c.com.cn/NS/V10/V10SP1/os/adv/lic/base/sw_64/repodata/repomd.xml)
- [麒麟桌面白皮书](https://kylinos.cn/upload/product/20240730/75b78a2104f8a6ae473187ca0cb43aff.pdf)
- [统信官方资料](https://www.uniontech.com/uploads/files/2024/0426/aXIKgx6vSFwyNTUvKinHQxfUJaUHceuXy3K8Gc7k.pdf)
- [openEuler SW64 glibc 移植](https://gitee.com/src-openeuler/glibc/blob/openEuler-24.03-LTS-SP1/0010-Sw64-Build-Infrastructure.patch)
- [openEuler glibc spec](https://gitee.com/src-openeuler/glibc/blob/openEuler-24.03-LTS-SP1/glibc.spec)

更精确证据：本目录的 RPM-ABI-EVIDENCE.json、libc-symbol-compatibility.json 和锁定清单；当前 UOS SDK 来自之前已下载并校验的官方 UOS RPM。

