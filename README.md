# OpenResty & nginx Packaging

为 **OpenResty** 和 **nginx（mainline + stable）** 三条产品线统一提供 Windows 与 Linux 安装包。GitHub Actions 每天检查各上游最新版本，任一产品线有新版本即全量构建，并把所有产物发布到同一个滚动 Release `latest`。

仓库地址：`https://github.com/jidesheng6/OpenRestyAndNginx-Packing`

## 交付产物

统一发布在 [`latest`](https://github.com/jidesheng6/OpenRestyAndNginx-Packing/releases/tag/latest) Release，文件名自带产品线与版本号：

| 产品线 | Windows x64 | Linux |
|---|---|---|
| OpenResty | `OpenResty-Setup-<ver>-win64.exe` | `openresty-<ver>-1.<arch>.rpm` / `openresty_<ver>-1_<debarch>.deb` / `openresty-<ver>-linux-<arch>.tar.gz` |
| nginx mainline | `nginx-mainline-Setup-<ver>-win64.exe` | `nginx-mainline-<ver>-1.<arch>.rpm` / `nginx-mainline-<ver>-1_<debarch>.deb` / `nginx-mainline-<ver>-linux-<arch>.tar.gz` |
| nginx stable | `nginx-stable-Setup-<ver>-win64.exe` | `nginx-stable-<ver>-1.<arch>.rpm` / `nginx-stable-<ver>-1_<debarch>.deb` / `nginx-stable-<ver>-linux-<arch>.tar.gz` |

- `<arch>` 为 `x86_64` / `aarch64`，`<debarch>` 为 `amd64` / `arm64`。
- 每个 Windows 安装包另有 `.sha256`；整个 Release 附 `SHA256SUMS`。
- 当前版本示例：OpenResty 1.31.9.1、nginx mainline 1.31.10、nginx stable 1.30.8。

## 核心特性

- **单一工作流** `.github/workflows/build-all.yml`：解析三条线版本 → 并行构建 → 统一发布。
- **滚动 Release**：tag 固定 `latest`，每次构建覆盖更新；产物文件名带产品线与版本（如 `nginx-stable-1.30.8-...`），双线同屏不混淆；手动可勾选 `force` 强制重建。
- **Windows 安装器**：简体中文 Inno Setup；服务由 WinSW 注册；支持自定义端口（`/PORT=`）、加入 PATH、桌面快捷方式、完成页自动打开测试页。
- **升级保留配置**：`conf/`（含 `conf/vhost/`）、`html/`、`logs/` 升级不覆盖；Windows 卸载时可选择保留。
- **默认 vhost 支持**：主配置通过 `include vhost/*.conf;` 加载自定义虚拟主机。
- **完整烟测**：构建后自动安装、启动、`/healthz` 检查、升级保留配置验证、卸载清理。

## Windows 与 Linux 构建方式差异

- **OpenResty**：官方 Windows 二进制长期滞后，故 Windows 与 Linux 均从官方源码编译（MSYS2/MinGW64 + AlmaLinux 8）。Linux 静态内置 OpenSSL、PCRE2、zlib、libxcrypt。
- **nginx**：官方 Windows zip 与源码版本同步发布，故 Windows 直接使用官方二进制打包；Linux 从源码编译，开启**全部内置模块**（HTTP/2、HTTP/3、stream、mail、ssl、realip 等），`xslt` / `image_filter` 以动态模块随包提供，OpenSSL/PCRE2/zlib 静态内置。

两条 Linux 产品线的包都采用“自包含”策略：在 AlmaLinux 8 容器构建，基线 glibc 2.28，覆盖 RHEL/AlmaLinux/Rocky 8/9/10、Debian 10+、Ubuntu 20.04+。由于第三方库静态内置，OpenSSL 等发布安全更新后需重新构建发版。

## 仓库结构

工作流：

- `.github/workflows/build-all.yml`：三产品线版本解析、Windows/Linux 构建、烟测、统一发布到 `latest`
- `.github/workflows/build-sw64.yml`：SW64 交叉编译（手动触发，支持自动构建工具链或外部 SDK）

OpenResty 专用：

- `scripts/build-openresty.sh`：MSYS2 下 Windows 源码编译
- `scripts/build-linux.sh`：AlmaLinux 8 下 Linux 源码编译与打包
- `scripts/smoke-test-linux.sh`：Linux 产物容器烟测
- `scripts/stage-payload.ps1` / `scripts/smoke-test.ps1`：Windows 载荷与安装烟测
- `installer/openresty.iss` / `installer/conf/nginx.conf` / `installer/html/index.html`：安装器与配置模板
- `packaging/linux/`：`nfpm.yaml`、`nginx.conf`、`nginx-portable.conf`、`openresty.service`、`openresty.logrotate`、`scripts/`、`portable/`

nginx 专用：

- `scripts/build-nginx.sh`：AlmaLinux 8 下源码编译（全模块、静态依赖），含 `sw64` 交叉编译支持
- `scripts/stage-nginx-payload.ps1`：下载官方 nginx/Windows zip 并整理载荷
- `scripts/smoke-test-nginx.ps1` / `scripts/smoke-test-nginx-linux.sh`：Windows/Linux 烟测
- `installer/nginx.iss` / `installer/html/nginx-index.html`：nginx 安装器与测试页
- `packaging/linux/nfpm-nginx.yaml`、`nfpm-nginx-sw64.yaml`（SW64 包架构 override）、`nginx-system-nginx.conf`、`nginx-portable-nginx.conf`、`nginx-service-nginx.conf`、`nginx-logrotate-nginx.conf`、`package-README-nginx.txt`、`conf.d/`、`scripts/*-nginx.sh`、`portable/*-nginx.sh`

## 本地构建

### OpenResty Windows（MSYS2 + Inno Setup）

```powershell
# MSYS2 MINGW64 终端
pacman -S --needed base-devel mingw-w64-x86_64-toolchain perl make wget patch zip unzip
$env:OPENRESTY_VERSION = "1.31.9.1"
bash scripts/build-openresty.sh

# PowerShell
./scripts/stage-payload.ps1 -Version 1.31.9.1
& "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" "/DAppVersion=1.31.9.1" "installer\openresty.iss"
```

### nginx Windows（官方 zip + Inno Setup）

```powershell
$env:NGINX_VERSION = "1.31.10"
$env:NGINX_CHANNEL = "mainline" # stable 请同时指定对应版本号
./scripts/stage-nginx-payload.ps1 -Version $env:NGINX_VERSION -Channel $env:NGINX_CHANNEL
& "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe" "/DAppVersion=$env:NGINX_VERSION" "/DChannel=$env:NGINX_CHANNEL" "installer\nginx.iss"
```

### Linux（Docker + AlmaLinux 8）

```bash
# OpenResty（x86_64；aarch64 改 ARCH=aarch64 PKG_GOARCH=arm64）
docker run --rm -v "$PWD:/work" -w /work \
  -e OPENRESTY_VERSION=1.31.9.1 -e ARCH=x86_64 -e PKG_GOARCH=amd64 -e DIST_DIR=/work/dist \
  almalinux:8 bash scripts/build-linux.sh
ARCH=x86_64 OPENRESTY_VERSION=1.31.9.1 bash scripts/smoke-test-linux.sh

# nginx（x86_64；aarch64 同理）
docker run --rm -v "$PWD:/work" -w /work \
  -e NGINX_VERSION=1.31.10 -e NGINX_CHANNEL=mainline -e ARCH=x86_64 -e PKG_GOARCH=amd64 -e DIST_DIR=/work/dist \
  almalinux:8 bash scripts/build-nginx.sh
ARCH=x86_64 VERSION=1.31.10 NGINX_CHANNEL=mainline bash scripts/smoke-test-nginx-linux.sh
```

产物位于 `dist/`。

## 安装与使用

RPM：

```bash
sudo dnf install ./openresty-1.31.9.1-1.x86_64.rpm   # 或 nginx-mainline-1.31.10-1.x86_64.rpm
sudo systemctl enable --now openresty                 # nginx 则为 nginx
curl http://127.0.0.1/healthz
```

DEB：

```bash
sudo apt install ./openresty_1.31.9.1-1_amd64.deb
# nginx 用带产品线标识的包名，例如：
# sudo apt install ./nginx-stable_1.30.8-1_amd64.deb
sudo systemctl enable --now openresty
curl http://127.0.0.1/healthz
```

常用路径：

| | OpenResty | nginx |
|---|---|---|
| 安装目录 | `/usr/local/openresty` | `/usr/local/nginx` |
| 主配置 | `/usr/local/openresty/nginx/conf/nginx.conf` | `/usr/local/nginx/conf/nginx.conf` |
| vhost 目录 | `<prefix>/nginx/conf/vhost/` | `<prefix>/conf/vhost/` |
| systemd 服务 | `openresty.service` | `nginx.service` |
| 健康检查 | `http://127.0.0.1/healthz` | `http://127.0.0.1/healthz` |
| 绿色版默认端口 | 8080 | 8080 |

> 若机器已安装发行版官方同类包，建议先卸载，避免文件路径冲突。

## 版本发布流程

1. 每天 02:00 UTC 自动运行，或在 Actions 手动触发（可勾选 `force`）。
2. 同时解析 OpenResty、nginx mainline、nginx stable 三个最新版本。
3. 与 `latest` Release 现有产物比对；若已是最新则跳过，否则并行构建全部产品线。
4. 并行构建：Windows（OpenResty 源码编译、nginx 用官方 zip）、Linux x86_64/aarch64（AlmaLinux 8 源码编译）、SW64（交叉编译，mainline/stable 两条线，UOS glibc 2.34 ABI）。
5. 容器中执行安装、`nginx -t`、启动、`/healthz`、升级保留配置、卸载等烟测；SW64 产物校验架构、运行库与包内容。
6. 汇总全部产物到 `latest`：nginx 文件以 `nginx-mainline-` / `nginx-stable-` 前缀区分产品线，OpenResty 保留其命名；上传成功后清理旧的未标注产品线的 nginx 附件。生成 `SHA256SUMS` 与中文发布说明（含三条线版本号）。

## 限制与说明

- Windows 版 nginx 仅支持 `select`/`poll` 事件模型，官方定位为 beta，不适合高并发生产；主要用于本地开发测试。
- Windows 安装包与 Linux 包均未做代码签名，SmartScreen 可能提示。
- Windows 的 OpenResty `resty` 命令需要系统安装 Perl（如 Strawberry Perl）；nginx 包不需要。
- Linux 包为自包含构建，静态库安全更新需重新发版；不替代发行版官方仓库包。
- SW64（申威）nginx mainline/stable 随每日任务统一发布至 `latest`（UOS glibc 2.34 ABI）；其他 ABI 可独立手动构建。

## SW64（申威）构建说明

SW64 **不能用 GitHub 标准 runner 或 Docker/binfmt 模拟**：QEMU 上游没有 SW64 guest 目标，`tonistiigi/binfmt` 也不支持 SW64，因此 `--platform linux/sw64` 那套多架构构建对它无效。只有申威社区定制的 `qemu-system-sw64`（全系统模拟）可以运行 SW64 系统，但它需要内核、固件和镜像，不适合放进常规 CI。

本项目采用**交叉编译**产出 SW64 包。每日主流程自动构建 nginx mainline/stable 并统一发布至 `latest`；独立构建时，在 Actions 手动运行 **构建 nginx SW64 安装包（手动）**，明确选择 `channel`（mainline / stable）及对应版本，再选择 `toolchain_source`：

- `source`（默认）：从公开源码构建工具链，无需配置下载地址。`target_profile` 支持 `uos-glibc234`、`kylin-glibc228` 或 `both`；调用同一 `build-nginx.sh` 和 Linux 打包模板，详见 [Actions 说明](docs/SW64.md)。
- `external`：使用已有申威交叉工具链（含 gcc 与 sysroot），在仓库 **Settings → Secrets and variables → Actions** 配置：

- Variables：`SW64_TOOLCHAIN_URL`（工具链 tar.gz 地址）、`SW64_TOOLCHAIN_PREFIX`（本仓库生成的 SDK 为 `sw_64-sunway-linux-gnu-`）、`SW64_SYSROOT_REL`（sysroot 在解压目录中的相对路径，本仓库生成的 SDK 为 `sw_64-sunway-linux-gnu/sysroot`）
- Secret（可选）：`SW64_TOOLCHAIN_TOKEN`（下载工具链所需 token）

产物默认保存为 Artifact。勾选 `publish_release` 后，`source` 模式发布按 ABI 区分的 prerelease，`external` 模式将产物追加到 `latest` Release。应用包使用 `nginx-<channel>-<ver>-1.sw_64.rpm`、`nginx-<channel>-<ver>-1_sw64.deb` 和 `nginx-<channel>-<ver>-linux-sw64.tar.gz` 命名；SDK、源码和日志分别保存。

本地构建步骤（有工具链的环境，对应 `external` 模式）：

```bash
# 交叉编译打包
docker run --rm \
  -v "$PWD:/work" -v /path/to/sw64-toolchain:/opt/sw64-toolchain:ro -w /work \
  -e NGINX_VERSION=1.31.10 -e NGINX_CHANNEL=mainline -e ARCH=sw64 \
  -e CROSS_COMPILE=sw_64-sunway-linux-gnu- \
  -e SW64_SYSROOT=/opt/sw64-toolchain/sw_64-sunway-linux-gnu/sysroot \
  -e "PATH=/opt/sw64-toolchain/bin:$PATH" \
  -e DIST_DIR=/work/dist \
  almalinux:8 bash scripts/build-nginx.sh
```

说明：`build-nginx.sh` 在 sw64 模式下使用目标编译器完成编译/链接探测，OpenSSL、PCRE2、zlib 和 libxcrypt 静态链接；不执行目标程序。PCRE2 JIT 及可选 xslt/image_filter 动态模块不启用。系统包沿用主线 `nginx` 包名、`/usr/local/nginx` 路径与服务脚本；已有业务 Nginx 时，应先解压便携包隔离验证，不能使用旧的隔离 RPM 验证脚本安装正式包。
- 不支持 32 位系统。

## 开发检查

SW64 构建和验证代码的检查入口：

```bash
python3 -m pip install ruff==0.14.10
ruff check .
ruff format --check .
python3 -m unittest discover -s tests/sw64 -v
```

详见 [SW64 文档](docs/SW64.md)。

## 贡献者

感谢所有贡献者，按 GitHub 贡献记录：

- [jidesheng6](https://github.com/jidesheng6) — 项目维护与主体构建流水线
- [leejishnu998-coder](https://github.com/leejishnu998-coder) — SW64 工具链、双线发布与产物命名规范（PR #1）

> 注：GitHub 仓库首页的 Contributors 侧边栏默认只显示部分贡献者，完整列表见 [Insights → Contributors](https://github.com/jidesheng6/OpenRestyAndNginx-Packing/graphs/contributors)。

## License

本项目使用 MIT 协议。OpenResty 与 nginx 均由各自上游以 BSD 协议发布。
