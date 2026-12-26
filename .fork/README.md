# IFlClash

本仓库发布独立 Android 应用，包名为 `com.github.aldingtondavid.flclash`，显示名为 **IFlClash**。它与官方应用共存，使用本仓库自己的固定签名。此前从 FlClash AnyTLS REALITY 调整为现名称时保留了包名和签名，可升级旧定制版并沿用数据。

图标、系统 VPN 提示、应用标题和关于页采用安装包中的显示名称。内部 `appName` 保留 FlClash，以保持 WebDAV 备份目录等既有行为。

IFlClash 固定使用 [FlClash v0.9.5](https://github.com/concord-net/FlClash/releases/tag/v0.9.5)（提交 `deba70d80d2af509171f9c6465de9d14719f0399`），继续自动跟进 `aldington-david/mihomo` 的最新正式版和正式修订。上游从 v0.9.6 起改用 Concord，移除了本项目所需的 Mihomo 接口，因此应用版本暂时保持 0.9.5。

每小时第 47 分钟检查自有核心，也可在 Actions 页面手动运行。已发布的版本组合通过来源与文件检查后跳过构建。核心有新版本时，流程使用固定的应用源码准备新组合，通过兼容性、测试、签名和完整性检查后发布一个 Android arm64 APK，附带校验和、签名证书摘要与来源记录。GitHub 排程可能延迟。

FlClash 需要自有 Go API，因此在本仓库用户版 mihomo 正式 tag 上叠加该 FlClash 版本原有的兼容补丁。补丁来自上游对应 submodule commit，而不是取未固定的分支。支持旧版单个 `feat: support FlClash` commit、v0.9.0 已审查的 `88dcbf7 → 86a42fd → 8380d0e` 两层改动，以及 v0.9.2 的 `3f27ef3 → edc32bd → cd1023a → 6aeff17 → 86e5619 → c506292` 五层改动。v0.9.3 在此基础上增加 `25fb069 → 4a8e40c → 04f718e → 024245d`，合计九层，涵盖健康检查超时、节点列表更新后的重新测速和 URLTest 选择缓存修正。固定链逐项校验提交、父提交和标题，从稳定基线到 tip 导出完整差异，并记录 `compatibility_base_sha`。未知提交链、补丁冲突、Go 测试或 Android 构建失败都会停止发布，需审查适配。

v0.9.4 使用从 `0455d0d` 到 `5b453f8` 的十层固定兼容链。前九层与 v0.9.3 内容一致，新增网络切换后重建 WireGuard、Hysteria2 和 TUIC 共享连接的接口；同样逐项验证 SHA、父提交和标题。Android 打包入口为 `tool/package.dart`，使用完整 fork tag，内部版本名和版本码仍取自固定的 `pubspec.yaml`。

v0.9.5 在此链上增加 `1d92711 → 4667e21 → fea2926`，合计十三层，基底仍为 `0455d0d`。新增内容为 fake-IP 默认过滤器拼写修正、拨号最终失败通知宿主，以及仅在 macOS 编译的进程查找回退。完整链继续按提交、父提交和标题固定。

兼容链末端 `fea29264` 与自有核心 `v1.19.35-r1`（`ab8e5139`）或 `v1.19.36-r1`（`a9e2b555`）组合时，使用 `compat-v095-v11935.patch` 修订导出的补丁。它只移除新核心已包含的 DNS 拼写修正，并保留 `UpdateProxies` 新增的旧映射返回接口，在原锁内继续使代理缓存失效。同文件的 `SetProxyNameList` 和其余兼容功能保持原样。仅在兼容链末端和核心的完整提交 SHA 同时匹配上述组合时使用此修订，其他组合继续使用原始补丁。

发布源码中的 `.fork/flclash-compat.patch` 保存实际应用的最终内容；`compatibility_port` 记录所用修订文件，`compatibility_patch_sha256` 校验最终补丁。修订文件同时纳入定制指纹，补丁修订及向核心应用的两层检查都要求严格匹配。

维护分支为 `anytls-reality`。自有核心同时接受 `vX.Y.Z` 和正式修订 `vX.Y.Z-rN`。客户端 Release tag 保持 `应用tag-anytls-核心基础tag-r包修订号`，包修订号为客户端修订 `5` 加核心修订（无后缀时为 `0`）。例如核心 `v1.19.34-r1` 生成 `v0.9.5-anytls-v1.19.34-r6`，继续兼容已安装客户端的单 `-r` 命名规则；此前公开的标签和文件保留原样。tag 保存完整应用源码、核心 gitlink、兼容 patch 及 `.fork/provenance.json`。失败的构建可以重新运行，继续使用同一源码 tag。正式 Release 只在签名、包名、显示名称、ABI 检查通过并上传完全部文件后公开。Android versionCode 使用 `1000000000 + 首次准备该版本的 Actions run_number`，同一应用版本也能接收核心或命名更新。

r3 对齐现有 v0.9.3 客户端的应用内更新规则：例如 `v0.9.3-anytls-v1.19.34-r3` 对应 `FlClash-0.9.3-anytls-v1.19.34-r3-android-arm64-v8a.apk`，`SHA256SUMS` 使用同一个名称。旧 r2 只含应用版本的文件名会在清单查找阶段触发“下载的更新未通过校验”；发布 r3 后，已安装的定制版 v0.9.3 可以直接重新检查并更新。APK 内部版本名仍为 `0.9.3`，包名和签名保持原值，版本码递增。

发布前的 `check_update_asset.py` 直接执行该发布源码中的更新命名、下载地址和校验和解析函数，确认客户端请求的 APK 与校验清单名称、清单条目和实际 APK SHA-256 一致。v0.9.3 使用原有 `releaseAssetName`，v0.9.4 使用 `updateAssetName`、`updateChecksumsName` 及其共享的 `release_asset.dart`。检查在上传公开文件前执行，覆盖同一应用版本的核心升级场景。

v0.9.4 的打包工具与客户端共用文件命名函数。`release-asset.patch` 仅为精确的 `应用版本-anytls-v核心版本-r修订号` 格式保留本 fork 的 Android arm64 APK 名和 `SHA256SUMS`；原有上游标签继续采用上游命名。新发布因此仍提供同一组四个资产，已安装 v0.9.3 与新客户端使用相同的更新地址和校验清单。新增命名回归覆盖应用内更新、打包函数、核心与修订升级、非法标签和校验条目。

v0.9.5 将更新命名和校验清单解析统一到 `release_asset.dart`，对应的 `release-asset-v095.patch` 同时适配参数变更和 `namesReleaseFiles` 过滤；仅精确 fork 版本进入既有命名分支。校验脚本直接执行该共享模块，继续核对实际 APK、清单名称及内容哈希。旧版布局使用原补丁，未知或重复的函数布局会停止准备。

r4 追加已确认的新安装默认值：内核统一延迟、TCP 并发、IPv6 和 Geo 低内存模式启用全局覆写；VPN 系统代理和应用绕过关闭，VPN IPv6 与 DNS 劫持开启，网络 TCP 拥塞控制采用 `bbr3`；主题为深色／柔和，资源自动更新开启。已有明确设置和覆写集合继续沿用，局域网代理关闭、自动运行关闭、最近任务隐藏关闭、通知栏停止按钮开启、自动检查更新开启的原默认值保留。

默认值以独立的 `default-settings.patch` 严格应用到当前上游模型，由 CI 的 build_runner 重新生成模型，再运行新建、缺省字段、存量设置与历史迁移回归。既有基础 overlay 的旧版回放入口保持原样；当前模型的额外回放使用 `test_overlay.py --defaults --repository <上游checkout> --ref v0.9.5`。v0.9.4 起上游已开启资源自动更新，直接保留该值；其余已批准默认值和六小时远程订阅规则继续由补丁与回归验证。手工构建此修订时，按 workflow 执行模型生成和回归后再打包。

TFO 回退逻辑由自有 mihomo 仓库统一维护。核心的 `.anytls-build.json` 标记 `tfo_fallback: true` 时，准备步骤让 `core/go.mod` 引用核心源码内的 `./Clash.Meta/third_party/tfo-go`；FlClash 直接编译这份修正依赖，CI 会检查 Go 实际解析的目录。旧核心继续使用其原有依赖。来源记录同时保存完整 `core_tag`、`core_sha`、`fork_revision`、`core_revision`、`package_revision` 和 TFO 标志；相同标签的实际核心或修订组成不一致时停止，以免把旧包误认成新组合。

手工复现须检出某个发布 tag，执行 `git -c url.https://github.com/.insteadOf=git@github.com: submodule update --init --depth 1`，然后执行 `git -C core/Clash.Meta apply ../../.fork/flclash-compat.patch`，再按对应 workflow 的 Go/Flutter/NDK 版本构建。首次构建和重跑均按发布源码的 gitlink 初始化核心与 UI 子模块，包括 v0.9.3 新增的 `plugins/prism_ui`；命令级 HTTPS 替换支持匿名读取 GitHub 公共仓库，不修改全局 Git 配置，也不跟踪子模块分支的新提交。维护分支保存自动化和改动模板，不能直接视作已经集成对应核心的发布源码。

仓库需要四个 GitHub Actions Secrets：`KEYSTORE`（PKCS12 文件的 base64）、`STORE_PASSWORD`、`KEY_ALIAS`、`KEY_PASSWORD`。固定签名须备份；丢失后无法升级已安装的独立应用。构建显式指定 `PKCS12`，临时文件名沿用上游 `keystore.jks`。缺少签名配置时构建失败，不回退 debug 签名。

另需仓库变量 `ANDROID_CERTIFICATE_SHA256`，其值为签名证书 SHA-256 的 64 位十六进制串。发布前比较实际 APK 的签名证书指纹，变量为空或不一致时停止发布。

`android/gradle.properties` 使用 Flutter 的 `force-version-code-ignoring-abi=true`，关闭拆分 APK 时默认增加的 ABI 编号偏移，使已安装应用与 Release 正文使用同一个 versionCode。该开关按稳定配置行定位，保留上游的 Kotlin 和 Android DSL 设置。`BUILD-PROVENANCE.json` 同时记录实际源码提交、执行 workflow 的提交及 Actions run URL。这里只固定源码与构建参数，不承诺重新打包后的字节完全一致。

此独立版本移除了 Firebase 构建插件和 Android 统计依赖，不需要上游的 `SERVICE_JSON`。更新检查指向本仓库，通过 Release 正文中 `Android version code:` 的数值识别包括核心更新在内的新构建。v0.9.0 的 API 限流回退仍保留；如果只取得标签、没有正文，就读取本仓库该标签的 `BUILD-PROVENANCE.json`，验证 `version_code` 是有效整数后比较。不会按标签语义版本比较，也不会采用响应中任意 `browser_download_url`。

v0.9.5 的自动检查、手动检查和开发菜单测试下载共用 `newestRelease(UpdateChannel)`。本 fork 统一采用正式发布策略：保留通道参数供界面调用，stable 与 pre 都读取本仓库的 `releases/latest`，并检查正式状态和完整 fork tag；升级仍按 Android versionCode 判断。列表与 Atom 底层 helper 保留原实现及独立测试。

签名和 Android 平台改动使用严格的 `app.patch`；仓库和核心链接使用校验出现次数的字面量替换，不依赖“关于”页组件布局。更新比较按旧版内联请求、v0.9.0 `latestRelease()` 和 v0.9.5 带通道入口这三种已知结构适配，保留网络回退及异常处理；未知结构仍停止。`firebase-runtime.patch` 仅在旧版 `GlobalState` 仍导入 `FirebaseApp` 时应用，移除 SDK 依赖并保留旧接口 stub；v0.9.1 已由上游删除这些代码，直接保留该结果。`firebase-native-symbols.patch` 的原有条件不变，移除对应 Crashlytics 导入、扩展配置和上传任务，不改动普通原生调试符号处理。无论走哪个版本分支，`overlay.py` 都检查所有已跟踪 Android 构建脚本与运行时源码，发现残留或未知 Firebase 入口立即停止；APK 打包后另查 releaseRuntimeClasspath，防止统计 SDK 从其他依赖重新引入。

扫码的 ML Kit 依赖链使用 Firebase 的基础 annotations/components/encoders 库，原 v0.8.98 APK 也包含这些基础库。运行时检查只放行这组明确的基础依赖，不全局排除它们，以免破坏扫码；Crashlytics、Analytics、Google measurement 和其他新出现的 Firebase SDK 均拒绝发布。这里的“禁用 Firebase”沿用本 fork 原有的含义：不初始化 Firebase，不加载统计/崩溃上报 SDK，不运行相应构建插件或上传任务。

`.fork/provenance.json` 记录定制文件的规范化文本指纹 `overlay_sha256`。未发布标签若由旧版定制生成，重跑会明确拒绝复用；需先备份并重建该未发布标签。已公开 Release 核对资产完整性和核心来源；历史来源记录缺少新增修订字段时按核心修订 `0`、包修订等于原客户端修订解释。校验一致即跳过，上传前也会再次检查仍为草稿。结构性上游改动仍可能需要人工适配，流程不会模糊匹配或忽略补丁错误。

取得上游标签后，`python .fork/test_overlay.py --ref v0.8.98 --ref v0.8.99 --ref v0.9.0 --ref v0.9.1 --ref v0.9.2 --ref v0.9.3 --ref v0.9.4 --ref v0.9.5` 可回放八版真实源码，并检查未知更新结构、错误内核提交链、新增 Firebase 入口及半删除状态会被拒绝；也可用 `--repository` 指向独立上游 checkout。Windows 运行时将 `TEMP`、`TMP` 指向工作区内的临时目录。生成源码包含公共更新入口的 Flutter 回归测试，覆盖正文、固定来源元数据、非法版本码、302 回退，以及新版两个通道的正式发布选择。核心检查包含 AnyTLS REALITY、provider、outboundgroup 和 singledo 回归测试。旧版保留 CGO shared-library 编译检查；v0.9.0 对 `core/mobile` 与 `core/cmd` 运行上游对应的检查，再由完整 APK 构建实际生成 gomobile AAR。

维护 checkout 超过 30 天无提交时，计划任务创建一次空提交，保持公开仓库的计划任务活跃。不会把上游开发分支当正式发布源。升级所需 Flutter、Go、NDK 版本读取自对应上游正式 tag 的 workflow。

v0.9.1 使用上游固定的 `cacert-2026-09-25.pem` 补充应用信任根。构建下载后校验 SHA-256 `a41b5d356aea97a529fe27e0f7316d2f9d946d75927476cf9cf1b90637d00505`，再把证书包纳入 APK 资产；不修改宿主机证书存储。

本地已通过 v1.19.32 + FlClash v0.8.98 兼容补丁的完整 Go wrapper 测试；最终 Android CGO、Flutter 构建、APK 签名与 ABI 检查由 Actions 执行。`python .fork/prepare.py --self-test` 可执行同步脚本的最小输入检查。

## r5：新订阅默认每 6 小时更新

新导入的远程订阅保持自动更新开启，间隔由 24 小时改为 6 小时（编辑页显示 360 分钟）。URL、批量、扫码和深链入口共用 `Profile.normal()`；仅调整该工厂的远程分支。本地文件、无 URL 的节点配置、Custom 配置及已有订阅／完整备份恢复保持原值，订阅内 provider 的原生刷新参数保持原内容。订阅到期后沿用应用启动和运行期间的检查机制，后台触发仍受应用运行状态影响。
