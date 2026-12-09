> 当前应用产物使用主线 nginx 包名和安装/服务规则。详细构建与安全验证步骤以 [SW64-ACTIONS.md](SW64-ACTIONS.md) 为准；不要在业务服务器直接安装新系统包。

# 从本地改动到 Fork、Actions 和 PR

> 产物更新：应用下载请选择 `nginx-packages-<profile>-…`，只含主线格式 Nginx RPM、DEB、tar.gz 和 SHA256SUMS；独立测试程序使用 `runtime-test-packages-<profile>-…`。SDK、源码及诊断分别为 `cross-toolchain-sdk-…`、`toolchain-sources-…`、`build-diagnostics-…`。部署测试文档留在仓库，不随应用包发布。


以下以从原仓库创建 Fork 和功能分支为例；已有 Fork 或分支可复用，执行前通过 git status、git branch 和 git remote -v 核对本地状态。

Fork 是你账号下的项目副本；推送 Fork 不会修改原作者仓库。PR 是请原作者审查并决定是否合并。Actions 则在你的 Fork 中运行构建任务。

## 1. 在 GitHub 创建自己的 Fork

1. 登录 GitHub，打开 [原仓库](https://github.com/jidesheng6/OpenRestyAndNginx-Packing)。
2. 右上角点 Fork → Create a new fork。
3. Owner 选择自己的账号，仓库名保留 OpenRestyAndNginx-Packing，复制默认分支即可。
4. 点 Create fork。完成后地址应是 https://github.com/你的用户名/OpenRestyAndNginx-Packing。
5. 如果已经 Fork 过，不重复创建，进入自己已有的 Fork。

本地已经克隆了原仓库，不需要再克隆一次，也不需要复制本机 SDK 或编译缓存。

## 2. 在 PowerShell 创建分支并提交本地改动

逐段执行。Git 命令若报错先停止，不要跳过错误继续推送。

    Set-Location -LiteralPath (Join-Path $env:USERPROFILE 'Desktop\OpenRestyAndNginx-Packing')
    git status --short
    git switch -c sw64-toolchain-ci

分支名为 sw64-toolchain-ci。如果提示分支已存在，先确认是你之前创建的同一分支，再用 git switch sw64-toolchain-ci。

只添加本次整合文件：

    git add -- README.md .gitignore .github/workflows/build-sw64.yml .github/workflows/build-sw64-toolchain.yml scripts/sw64-toolchain scripts/sw64-runtime-test docs
    git diff --cached --stat
    git diff --cached --check
    git commit -m "Add experimental SW64 toolchain and isolated nginx CI"

本次新增约 2 MB 的源代码和补丁，不应包含编译后的 SDK、输入 RPM、源码大归档、dist 或日志。上面的 stat 是给你最后核对文件清单用的。

如果 Git 提示缺少提交身份，先为本仓库配置自己的名字和邮箱再重试 commit：

    git config user.name "你的名字"
    git config user.email "你的GitHub提交邮箱"

邮箱可使用 GitHub Settings → Emails 中提供的 noreply 邮箱。此配置仅作用于当前仓库，不会发送邮件。

## 3. 添加自己 Fork 的远端并推送

以下脚本会让你输入 GitHub 用户名：

    $githubUser = Read-Host '输入你的 GitHub 用户名'
    git remote add fork "https://github.com/$githubUser/OpenRestyAndNginx-Packing.git"
    git remote -v
    git push -u fork sw64-toolchain-ci

origin 继续指向原作者，fork 指向你。推送命令明确写 fork，不向原作者 main 推送。

若提示 fork remote 已存在，用 git remote get-url fork 核对；如确实是旧地址，可执行：

    git remote set-url fork "https://github.com/$githubUser/OpenRestyAndNginx-Packing.git"

HTTPS 首次推送可能打开 Git Credential Manager 的浏览器登录，按 GitHub 页面自行完成。不要把密码、PAT 或验证码发给助手。若认证提示缺少 workflow 权限，重新按 GitHub 的提示授权工作流文件推送；不要将令牌写进 remote URL。

Git push 默认会拒绝非快进更新；不要使用 --force。遇到分支冲突，把完整错误发回处理。

## 4. 让自己的 Fork 可以手动运行新工作流

新工作流使用 workflow_dispatch，GitHub 要求它存在于默认分支才显示手动入口。刚推送的功能分支包含它，而 Fork 的 main 还没有。

**推荐做法：仅在自己的 Fork 中，把默认分支临时改为 sw64-toolchain-ci。**

1. 打开自己账号下的 Fork，确认网址 Owner 是自己。
2. Settings → General → Default branch，点击编辑按钮。
3. 选择 sw64-toolchain-ci，保存。不要在原作者仓库改设置。
4. 进入 Actions；若首次 Fork 显示工作流未启用，点击允许运行自己 Fork 的工作流。
5. 左侧选择 **构建 nginx SW64 安装包（手动）**。

本次没有自动 push、schedule 或 PR 触发，因此推送代码本身不会开始这套耗时构建。原仓库还有其他工作流，首次测试只运行新工作流；无需启用旧的定时发布任务。

也可以先把功能分支合并到自己 Fork 的 main，让 main 含有该工作流；这是另一种解决方式，不需要同时执行两种。

## 5. 首次运行参数

点击 Run workflow，选择：

| 参数 | 首次选择 |
|---|---|
| Branch | sw64-toolchain-ci |
| toolchain_source | source |
| version | 留空（默认 1.31.10） |
| target_profile | uos-glibc234 |
| jobs | 2 |
| publish_release | 不勾选 |

再点绿色 Run workflow 开始。编译由 GitHub 的 x86 Linux runner 执行，不使用这台 Windows 的 Docker，也不占本机编译磁盘。

uos-glibc234 与客户的 UOS glibc 2.34 基线一致。kylin-glibc228 是实验性旧 ABI 目标；后续可单独选择，或 both 并行试验。不应将旧麒麟包直接认定为所有 SW64 通用。

流程大致为：下载并核对固定输入 → 构建 GCC/binutils/sysroot → 新容器重定位 SDK → 编译工具链测试和基础 HTTP Nginx → 检查 ELF/依赖/RPM/tar/ZIP → 上传产物。

未使用 SW64 模拟器。日志中 host-smoke 的 ALL CHECKS PASSED 是 x86 测试；真实 SW64 测试仍须在目标机器完成。

## 6. 看结果、下载产物

点开该次运行：

- 全部通过：页面下方 Artifacts 下载 nginx-packages-uos-glibc234-运行号-重试号。
- 失败：下载 FAILED-logs-uos-glibc234-运行号-重试号，或打开失败步骤复制最后的完整报错。
- both 模式中某一目标失败，另一目标不会被自动取消，成功目标的 Artifact 可以单独下载。
- 未勾选 publish_release 时，没有 Release 是正常现象。

Nginx Artifact 只含 Nginx RPM、tar.gz、ZIP 和 SHA256SUMS。运行库测试、SDK、源码、诊断资料在各自独立 Artifact 中，按需下载。

先在自己的电脑解开 Artifact 的外层 ZIP，按 Artifact 名称中的 profile 确认目标；详细构建记录在独立诊断 Artifact 中。**sw64-public-gcc12-linux-x86_64.tar.gz 是在 x86 Linux 上运行的编译工具，不是在 SW64 UOS 上安装的应用。** 客户机测试只需对应 profile 的便携测试包和校验文件，说明在仓库 scripts/sw64-runtime-test/UOS-TEST.md 中查看。

Actions 绿色只证明交叉编译和包结构检查成功，不代表客户 UOS 已通过。把 UOS 的 portable.tar.gz 拷过去，按仓库 UOS-TEST.md 隔离测试；优先便携方式，业务 nginx 1.21.5 不用卸载或重启。不要把源码 sysroot RPM 安装到服务器。

## 7. 是否需要 Release

首次不需要，Artifact 足够验证。测试流程确认后，下次运行可勾选 publish_release，工作流会用 GitHub 自动提供的 GITHUB_TOKEN 创建独立 prerelease，仅附 Nginx 的 RPM、tar.gz、ZIP 与校验文件，无需手工上传。

标签包括 profile、运行号和重试号，不覆盖原项目 latest。仓库/组织若限制 contents:write，publish 步骤可能被策略拒绝；build Artifact 仍可用于检查。正常情况下不需配置 Secrets 或外部工具链 URL。

## 8. 测试通过后提交 PR

推荐先拿到：Actions 成功链接、UOS 实测输出、已验证的 CPU/OS/glibc 信息。不要把测试中发现的新问题隐藏成“通用支持”。

1. 打开 [原仓库 Pull requests](https://github.com/jidesheng6/OpenRestyAndNginx-Packing/pulls) → New pull request。
2. 点 compare across forks。
3. 明确选择：
   - base repository：jidesheng6/OpenRestyAndNginx-Packing
   - base：main
   - head repository：你的用户名/OpenRestyAndNginx-Packing
   - compare：sw64-toolchain-ci
4. 查看 Files changed，只包含 SW64 新流程及文档，不应修改其他平台业务逻辑。
5. 标题可用 Add experimental SW64 toolchain and isolated nginx CI。
6. 描述参考本仓库 docs/SW64-PR-DESCRIPTION.md，补上实际构建和实测结果。
7. 点 Create pull request。尚未实测时用 Draft，并清楚标注未验证项；合并由原作者决定。

后续修正仍在同一分支提交并推送：

    git add -- 修改过的文件路径
    git commit -m "Fix SW64 CI build issue"
    git push fork sw64-toolchain-ci

这会更新同一个 PR。上游合并并在原仓库默认分支含有新工作流后，原作者也能从自己的 Actions 页面手动运行。此时你可以把 Fork 的默认分支改回 main，再同步上游。

## 本次整合范围与当前验证状态

新增 .github/workflows/build-sw64-toolchain.yml、scripts/sw64-toolchain、scripts/sw64-runtime-test 和 docs；README 加入口说明，.gitignore 排除 SW64 下载和输出。原 build-all.yml、build-sw64.yml、build-nginx.sh 与现有系统包逻辑没有替换。

本地检查包括工作流语法、Bash/Python 语法、锁定补丁和已下载麒麟输入 SHA256、nFPM 实际打包回归、归档内容和权限检查。UOS 目标已有云端交叉构建记录；统一入口更新仍需重新执行 Actions，并完成 SW64 实机测试。

主流程：公开 GCC 12.3.0/binutils 2.41 移植，CPU 配置 sw6b，按 profile 分别编译。Nginx 当前固定 1.31.10，正式应用调用主线 build-nginx.sh，静态链接 OpenSSL/PCRE2/zlib/libxcrypt；旧隔离包仅作历史工具链测试；OpenResty/LuaJIT 不在本次支持范围。

## 官方操作参考

- [Fork 和提交贡献](https://docs.github.com/en/get-started/exploring-projects-on-github/contributing-to-a-project)
- [手动触发工作流](https://docs.github.com/en/actions/how-tos/manage-workflow-runs/manually-running-a-workflow)
- [工作流语法：workflow_dispatch](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#onworkflow_dispatch)

