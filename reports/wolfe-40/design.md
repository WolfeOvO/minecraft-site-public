# WOLFE-40 全平台与共享载荷有界快照设计草案

状态：**发现与设计阶段，待 Wolfe 审阅；尚未实现、构建或发布。** Android 附件仍是首阶段参考，本设计覆盖七个平台和全部共享输入；不得用 Android 通过替代整个任务验收。

## WOLFE-49 完成后的现行基线（优先于下文历史盘点）

Wolfe 设置的“WOLFE-49 done 后进行后续操作”条件已经满足。本轮接续公开仓库 PR #2 的 `dbabe941cf48ef52e106f97eb3bdf90f012d3cff`；真正构建 producer 是 `8d2f2522caed7a9c9ec580e553c9d25bb710c4ad`，run `20261129170549`，不能以末尾报告提交冒充生产者。已将 WOLFE-49 代码合入本任务分支，不合并或覆盖 main，设计 PR 以 PR #2 的分支为基线。

已在真实 MC-PROD 读回 publication `4f023f6a909335a7090e0376632c12511aafc997b9dbd8f7cd2b0dde6f7241f9`、canonical revision `e77b4aee62ecb7b86c25aeed9af2a63959c2421e7d15d42b5cecf478998cb822`；三站文件数 mc=5921、game=154、svdl=251。`minecraft-build@20261129170549.service` 的 LoadState=loaded、User=build、Delegate=yes，两个兼容 alias 已存在且指向该 run。此前“runner／alias 缺失”是首轮历史观察，已不再是当前阻塞；这次没有启动该 service。

固定输入为公开 Release `upstream-verified-20261129-wolfe49`，source-state SHA-256 `18bb2c19e28e5137fbf8a00b8c14f4592a75580b28747cd02bfbb51344fcf427`、catalog-state SHA-256 `74aca512bdd4c53646f39ddae6168e5c02b4c4ef899a2487e83af7f7e3e96101`；已下载小收据并与附件／SHA256SUMS 对账，大归档本轮未重复下载。旧 hka-state 输入不再作为新候选基线。

本轮在 MC-PROD 串行重测该冻结 run 的 **115 个 JSON（51 source-state＋7 平台＋57 payload）**，前后源码／manifest／publication 一致。Java canonical 现为 1133 条，其余七平台计数见 `w49-baseline.json`；Android 为 299738305 字节、一次解析峰值 RSS 1556064 KiB。新增 `repair-report.json` 为 **39975382 字节**，必须按 owner／记录流式保全证据，不能由于“只是报告”忽略或静默丢弃。其余新增 coverage/progress/status 载荷须显式登记用途及预算。

`w49-measured-files.csv` 是现行实测矩阵；旧 `measured-files.csv` 的 105 项保留为历史，不混用成同输入前后比较。当前矩阵仍缺完整仓库／cache／repairs 分类、动态读取次数及全链基准。实现前先按 `implementation-plan.md` 补齐；当前继续只交付设计／详细计划，未写产品代码、未开始分片编译或发布。WOLFE-49 的双构建／公网绿色收据不证明新布局通过。

## 公开仓库实施边界（根据 Wolfe 的追问补充）

**WOLFE-40 的源码、逐版本 JSON、分片协议、生成器、测试、实施文档和可公开审计证据，均应在公开仓库 `https://github.com/WolfeOvO/minecraft-site-public` 实施和交付。**不是继续在旧私库开发，也不是只在服务器改完后上传静态产物。

`YOUR_SERVER_IP` 只承担实际构建、基准与部署执行；临时 SQLite/spool 不是另一份可编辑真源。完整可公开构建输入必须由公开仓库或其摘要锁定 Release 提供，服务器独占数据不能成为重建前提。凭据、私钥、计数数据库与私有运行日志不进入公开仓库。

WOLFE-47 现已 `done`；公开仓库初始化已完成，当前 `main` 为 `f7ae308d6b25ca8141c8095f6f26c32d33bf1aea`，匿名精确提交读取为 200。此前“PUBLIC 空仓库”的观察已过期，不再作为阻塞。WOLFE-40 已检出该公开基线；不修改仓库可见性、不重做迁移、不恢复旧私库或双套真源。

本轮将旧部署源码与公开提交按 tracked Git blob／mode／完整文件集合对账：原 8562 文件全部保留，8551 文件原样、11 文件变更（与公开迁移报告列出的文档／仓库引用调整一致），另增 2 份公开范围／迁移说明；`catalog/` 和 `embedded/` 全部文件身份一致。公开 Release `hka-state-20261129011302` 中 `catalog-manifest.json` 已重新下载并核对 9607 字节与 SHA-256，和首轮测量基线一致。大归档本轮未重复下载；沿用 WOLFE-47 已下载校验收据，不能宣称本轮重新验过所有归档。

下文 `156707c7…`、旧 PR #18 和 MC-PROD 数据只标识此前实测基线，用于证明保全范围，不是 WOLFE-40 的代码交付仓库或公开新提交。源码文件对账与 manifest 身份对齐已完成，但并未执行新编译或新旧候选逐记录／DOM 语义验收；不能直接用私库历史 SHA 冒充公开仓库 commit。

## 1. 首轮实测基线与后续交接（历史，现行基线见上节）

- 三个前置 WOLFE-27、WOLFE-25、WOLFE-32 当前均为人工 `done`，没有这些前置的活动运行。WOLFE-32 最后一份结果明确说未实施全量本地链；随后由人工置 `done`。因此状态只解除排队约束，**不构成 MC-PROD 全量构建成功证据**。
- 实际目标是 `YOUR_SERVER_IP` / `YOUR_BUILD_HOST`，不是 SSH 别名 `old-host` 指向的旧主机。本机主控是 `YOUR_CONTROLLER_HOST`，不在主控执行全量构建。
- 首轮部署源码：`156707c77840da9d6077f1e3a432007c84d34ada`，对应历史 PR #18；当时源码检出为 detached、tracked clean。WOLFE-40 当前公开源码基线为 `f7ae308d6b25ca8141c8095f6f26c32d33bf1aea`，两种 commit 身份不得混用。
- 首轮 canonical revision：`93858b4d50b67d1300810e46e46313e626d1f5df5843197950f32d933e12185c`；manifest SHA-256：`6801d8a1450b935774c40e788165131ad3081e1597f9670abab089ab15d8f94e`。本轮公开 Release manifest 已重新下载核对同一身份。
- 首轮 publication SHA-256：`49147cef2deb96ac857117205549b4839a1fb1e4ac6093eacd723ea79ae3d030`；文件清单 mc=5917、game=154、svdl=251。它包含 WOLFE-25 表现层 overlay，内容 producer 不等于 overlay 源码，不重新签作 WOLFE-40 产物。WOLFE-47 收据报告该 publication 未替换，本轮不额外主张已重验现网。
- 首轮部署树下有 `source/`、`state/`、`catalog/`、`publication/` 和 Python venv；当时兼容绝对路径 `/srv/mc/site`、`/srv/mc/sources` 不存在，`minecraft-build@.service` 为 `not-found`。这是待全量构建前重新核实的具体缺口，不从迁移 done 推定已经补好。本轮未改服务。
- WOLFE-47 已完成公开迁移；本轮实读 `WolfeOvO/minecraft-site-public` 为 PUBLIC、`main` 有精确提交。旧私库删除为 WOLFE-47 的已交付范围，本任务不重新做删除或可见性操作；后续实现、分支和 PR 只进入公开仓库。
- 目标机本次检查未观察到 swap。诊断串行执行，持 build 锁和 publication 共享锁，无产品构建或发布；磁盘余量属于部署方私有运维信息，不写入公开报告。

## 2. 首轮真实测量的边界（历史 105 项）

已逐文件测量部署机 46 个 source-state JSON、7 个 canonical 平台文件、52 个 canonical payload，合计 105 个；清单记录字节数、SHA-256、集合数量、静态引用位置、一次解析墙钟及子进程峰值 RSS。每个文件由独立进程用现行 stdlib `json.load` 测量，绑定前后摘要；不是新的流式实现。

RSS 是完整子进程的 `ru_maxrss`（KiB），包含解释器／进程启动，不是“JSON 新增内存”；小文件存在相同测量下限。一次样本不支持加速倍数、稳定耗时或估时。目标无 swap，末态 VmSwap 0 不等于跨主机 swap 性能证明。

**尚未完成的盘点**：仓库逐版本／正文及固定第三方 JSONC/XML 的完整实测矩阵、source-state cache/repairs 内 JSON、动态构造文件名的所有调用链、每阶段真实重复读取次数、编译／Markdown／Ore／审计／组装的端到端旧链基准。静态引用位置不是运行时读取次数；清单对此保留 unknown，不能写成 0 或“完整清单已通过”。

### 七个平台的实测现状

| 平台 | canonical 字节 | versions 数 | 设计中的存储策略 |
| --- | ---: | ---: | --- |
| android | 301045824 | 1388 | `android-series-v1`：数值系列；明确早期格式／trial 例外；Android 首个落地 |
| java | 30616379 | 1131 | `java-series-v1`：正式／pre／rc 沿已核系列，周更快照按年份；远古／特殊使用明确分类映射 |
| ios | 11712655 | 267 | `ios-series-v1`：独立原始身份、渠道和系列，不因显示名相同合并 |
| windows | 96335005 | 1202 | `windows-series-v1`：实际系列、包身份、架构与变体保留 |
| edu_uwp | 1883593 | 67 | `edu-uwp-series-v1`：教育版独立命名空间与 latest 策略 |
| edu_win32 | 1542875 | 87 | `edu-win32-series-v1`：与 UWP 分离，不共享其 latest 决策 |
| stardew | 591852 | 98 | `stardew-order-v1`：有预算单片可行，保留现有发布序／整代语义；另测真正空平台 |

**Stardew 当前不是空数据**：不能沿用旧任务中的 0 条。上述数为 canonical 原始记录数，不是 UI 卡片数或仓库历史路由数。

## 3. 选择与不选择

推荐保留仓库逐版本编辑真源，以磁盘暂存索引支撑两遍编译，输出摘要链绑定的 JSON 分片；各阶段只按 ID／route／URL 取必要记录。

- 不选“只拆输出＋旧 platform() 重组”：不能消除整平台载入和页面字符串峰值。
- 不选“全改为唯一巨型 SQLite 公开格式”：增加可审计／确定性输出的迁移成本，也不符合现有 JSON 可查看边界。
- 选择“JSON 不可变输出＋可重建 SQLite 临时索引”：SQLite 仅承担排序、唯一约束、跨片关系和 spool，不形成第二个可编辑真源。产物不依赖 SQLite 数据库文件字节确定性。

## 4. 共用存储协议

### 提交与摘要

根 manifest schema v2 明确列平台与 payload 的 layout；所有七个平台都必须最终进入新读取契约，不允许未迁平台静默回退。摘要链为 manifest → namespace index → summary／lookup／registry／meta／parts。输出 UTF-8、键排序、紧凑编码、禁止 NaN、末尾单 LF，摘要绑定实际落盘字节。

新目录写到 fresh staging，完整性检查通过后最后提交 manifest；运行入口固定 revision 与不可变根，不在循环中重解 current 指针。新版必须生成新 revision；保留旧 revision 仅作旧语义基线引用。

### 分片

- 目标未压缩 16 MiB、硬上限 32 MiB；按稳定 ID 排序确定性装包，计入 JSON 外壳。单记录不得截断；超目标可独占，超硬上限失败。
- Android 保留 `series/1.18.json`、`1.19.json`、`1.20.json`；超目标转确定性 `series/<id>/part-0000.json`。内部命名不改公网页面 URL。
- 小数据可单片，但与其它命名空间执行相同摘要、查询、缓存和审计契约；超过其显式预算即失败，不自动扩容。
- 未知格式须给出原始身份与策略错误；不自动进 special，也不修改原 v、channel 或前导零。

### 索引与轻量摘要

lookup 保存 ID → part、精确原字符串 → 一个或多个已确认 owner、route → owner、release 成员 ID 与代表 ID，不嵌入正文／offers。原字符串不强行唯一化：合法历史同字面不同路由必须保留，并由明确 owner 表达。

summary 保存原始／展示计数、UI 分组与顺序、导航媒体引用、latest 引用。存储系列、UI major、历史 raw route 是三个不同维度；Java 年度快照与现行展示大版本关系显式保存。latest 沿现行冻结决策；没有当前包的发布投影可保存其最小元数据和引用，不能为凑 ID 发明包记录。

### 安全与缓存

拒绝路径穿越、绝对路径、反斜杠、非规范相对路径、符号链接（包括父目录）、缺／多文件、摘要／长度错、重复 ID、悬空引用、错误 namespace／part 和混合快照。读取时用安全打开与 fstat 身份校验，避免只在初始化时 stat 后再按路径读取的窗口。

缓存键含 revision、文件身份及摘要；初始每个 worker 只保留一个普通详情 part，跨片依赖限额并用后释放。对外返回当前记录可脱离的小对象，不能 deepcopy 平台或把成员全树挂到全局缓存。空平台有显式 index／summary、零项迭代，查询未知 ID 明确失败。

## 5. 编译、查询与渲染接口（拟新增，不是现有实现）

统一 `CatalogStore` 扩展：

- `summary(platform)` / `list_series(platform)`：只读有预算摘要。
- `iter_versions(platform, series=None)`：按声明 parts 有界迭代；不返回全平台列表。
- `version(platform, version_id)` / `resolve_route(platform, route)`：精确定位；多历史路由可共用确认 owner。
- `payload_item(namespace, key)` / `iter_payload(namespace, partition=None)`：路由、URL、control、owner 的精确查询／逐分区迭代。
- `verify_all()`：真实遍历全部声明载荷并验证跨引用，不能用惰性未读替代已验。
- 读取统计报告物理打开／字节、JSON parse、命中／miss、同时驻留 part 数；不能只统计接口调用次数。

旧 `platform()` / 大 payload 整份接口在迁移阶段对 v2 明确拒绝；不提供看似兼容但暗中重组全量的数据适配器。测试构造的小 v1 夹具可继续支持，生产 v2 不回落旧 JSON／旧 HTML。

输入解析采用锁版真实流式库；候选选择 `ijson`，**版本和支持后端须先实际验证再锁定**。当前 requirements 没有该依赖，不写未经验证的锁版号。流式解析保留大整数、精确字符串、URL 查询串并拒绝重复对象 key；临时 SQLite 使用 namespace＋原始 ID／key 唯一约束、磁盘排序、有限 page cache。

编译第一遍收集轻量身份／路由碰撞／来源／latest／release 关系，第二遍逐记录编译 targets、facts、presentation、正文引用和 overlays，完成即写 part。来源注册表与政策固定摘要。完整字段保全逐记录做 canonical 对比，不以计数相同替代。

`minecraft/build.py` 与 `pages.py` 改为页级 emit，单个 major 需要外排时从轻量顺序索引读取；major 的正文也分块写出，不能积累整个站点或平台字符串。release view 按 member_ids 查询；Ore 历史媒体从编译期 summary 读取，不能每个 worker 扫平台。

## 6. 共享 JSON 处理矩阵与实际消费者

机器清单提供逐文件测量；本表的字节数来自首轮历史快照，现行 WOLFE-49 字节／摘要以 `w49-measured-files.csv` 为准。本表给出处理策略，全部仍为**待实施**。

| 数据／现行 canonical 字节 | producer → consumer | 查询键与方案 |
| --- | --- | --- |
| render-contract 143844493 | contracts／route_aliases → acceptance | route → control IDs；control ID 散列分桶；页面只取自身控制，完整审计逐 route 验证 |
| editorial-content 59088332 | history/editorial/pipeline → replay_editorial／acceptance | 精确 route/owner，正文单独载荷，不嵌入 summary |
| ancillary-catalog 32013267 | ancillary/pipeline → contracts／acceptance | namespace＋owner／control ID，成员引用与来源 registry 分离 |
| download_file_metadata 31710092 | refresh_file_metadata／facts → adapters／render／file_metadata／source audit | **完整 URL** 确定性散列桶；原 key、查询串、opaque key 不规范化 |
| server 22382846 | sync_server／ancillary → server／server_nav／acceptance | core＋版本／control owner；保留服务端页和折叠范围，不因非七平台就漏掉 |
| wiki_content 16407847 | wiki_content／repair_cache → editorial／wikicontent／update_timeline | 精确 Wiki title/page；按需正文＋轻量时间线投影 |
| compatibility 10249860 | history/route_aliases → store.compatibility／Ore／acceptance | 精确 route；alias 保存确认 owner，不重放旧整页 HTML |
| resources 7287905 | sync／ancillary → resources／contracts | loader＋MC 系列／owner；保留嵌套架构与发行顺序 |
| source_contract 6434544 | refresh_source_contract → metadata/audit | 平台＋原记录身份；不能把“留证据”当整份复制理由 |
| mcdwei 5186722 | mcdwei_refresh／FCL history → ancillary／build／contracts | 平台精确版本／FCL release／tool ID，保留所有真实渠道 |
| wiki_version_images 4317585 | wiki_version_images → version_images／wikicontent | 精确 page，图片证据／alt 原样保留 |
| release_relations 3871780 | release_identity_refresh → views／pages／Ore search | group ID、member ID／代表 ID；显式跨系列成员查询，不重组平台 |
| wolfe_mirrors 1240105 | mirror 数据 → wolfe_mirror.attach | 平台＋原身份／URL；按拥有者索引 |
| wiki_changelog 1332705 | wiki_changelog → wikicontent | 精确 title，长正文按需 |
| release_identity_entries 1015490 | release_identity_refresh → directory_links／source audit | 平台＋原始身份；不按字符串近似并条目 |
| latest-projections 708474 | contracts → model.newest／home | 平台＋分支的轻量引用；教育版／iOS 无包信息保留现行口径 |
| search-projections 79156 | contracts → search_identity | route／canonical identity/aliases；小索引可保留有预算单片 |
| repair-report（WOLFE-49：39975382） | repair pipeline → 冻结审计证据 | owner／记录 disposition；逐记录流式存储与核验，不进入渲染器 summary |
| WOLFE-49 新增 metadata coverage/progress/status、mcdwei-coverage | 元数据／采集阶段 → 审计／断点 | 精确 namespace／stage／owner，显式大小预算；没有运行消费者也须在清单给出处理结论 |
| 其余 52-payload 清单中的小配置／索引 | 各 producer → 清单 static_reference_sites | 按 namespace 显式登记预算与理由；未说明项阻止全量验收 |

额外固定输入：仓库 `catalog/versions`、`catalog/editorial`、`catalog/compatibility`、Java 映射、Markdown headings、公开资产 manifest、导航徽标、BBK／星月 JSONC/XML 等必须加入相同清单。第三方来源文件保留原字节和锁定摘要；生产动态 fetch 路径不因构建内部分片而改写。

## 7. 拟议实施顺序与明确文件范围

本段是有先后关系的设计路线，**不是已经获得审阅的逐测试实施计划**。

1. 补完清单与冻结输入：接续 WOLFE-47 在 `WolfeOvO/minecraft-site-public` 交付的精确公开 commit／source-state tag/asset SHA，与此前 PR18 源码及 publication 实测基线做逐文件／语义对账；补仓库与 cache/repairs 的真实来源边界、查询键和读取计数。后续分支、提交和 PR 只在公开目标，不继续向旧私库写实现，不另建双套。
2. Android 首个纵向切片：新增 grouping／streaming／spool 和 snapshot 容器；改 `pipeline.py`、`store.py`、`validate.py`、`history.py`、`compile.py`，同时接 `build.py`、`pages.py`、`views.py`、`contracts.py`、`audit.py`、`acceptance.py`、`ore/history_media.py`。以单版本／跨片 release／真实系列样本测有界性；不只写小文件。
3. 七平台注册策略：Android 完成后迁 Java、iOS、Windows、两教育版及 Stardew；保留各自的 latest、UI 分组、排序、route/alias。Java 显式映射使用仓库既有 `java_versions.py` 和两份数据映射，不用通用正则替代审核。
4. 所有共享载荷消费者：迁移上一节矩阵以及盘点新发现热点；同时覆盖 `resources.py`、`server.py`、`wikicontent.py`、`file_metadata.py`、`ore/update_timeline.py`、`cloud/replay_editorial.py`、`cloud/audit_catalog.py`、`cloud/seal_catalog.py`、`cloud/assemble_publication.py`，消除旧整份接口。
5. MC-PROD 实际 runner 与基准：WOLFE-49 已建立 unit/alias 并全量发布，本轮已核 LoadState／User／Delegate 和 alias。新构建入口仍须验证委派 cgroup、固定源码／输入／base、公共 build 锁和 run-private 目录，不能通过 `GITHUB_ACTIONS=true` 绕过。只复用当前 MC runner，不重复安装、启停网关或其它服务。
6. 全量联合回归、两次独立生成及发布：使用相同冻结输入分别生成、逐层比语义与产物。以当前 publication manifest 做 CAS；受控原子切换，不依赖 Pages／Actions，也不恢复旧门禁。

## 8. 接口验收与失败回归

- 分组：Android 1.18/1.19/1.20、Beta/Preview、前导零、trial、a0.x；Java 快照年份／pre/rc／远古／特殊；iOS 同名不同记录；Windows 架构／变体；两教育版独立；Stardew 现有 98 条顺序和真正空样本。
- 身份保全：逐记录核全部字段、offer/source/source_record_id、URL、count_key、excluded、正文、证据、路由；新增布局不生成新版本或修改原始字符串。
- 读取预算：summary 不开 detail；指定系列只开其 parts；单路由只取 owner 和必要依赖；跨系列成员不触发整平台；每个命名空间报告真实读取／解析计数与 peak resident parts。
- 摘要失败：缺／错／多片、重复 ID／key、悬空成员、索引计数错误、混合快照、路径逃逸、父目录／文件符号链接、same-size 改写和替换文件均失败关闭。
- 中断与恢复：writer 在 manifest 前退出无可读快照；resume 校验源码／输入／策略／模板／资产摘要，输出摘要缺失即重做对应阶段；不继承不匹配的旧绿色收据。
- 发布失败：stale base、审计失败、切换前后读回失败不得覆盖已验生产版本；回滚只切回精确上一 immutable root，不重建或改计数库。

## 9. 基准与最终交付

同一 MC-PROD、同一输入分别记录编译、Markdown、Ore、独立审计、组装：墙钟、进程树峰值 RSS、swap（该机目前无 swap，需明确记不适用）、打开／解析次数、工作集。当前附件的单文件 parse 测量不替代它们。

端到端旧链先失败关闭；缺 service、输入或已有缺陷单列，不伪造“before”。新旧字节差异只允许存储布局／明确派生引用变化，业务内容逐记录、逐路由核对。两次独立生成不能复用前一次产物冒充第二次。

三站公网验收覆盖全部既有路径和共享资源、真实 DOM 的来源／下载 href／count key、搜索别名、嵌入应用真实 JS 数据消费；MC 主备四档视口与现行 API 另验。不把 200、进程 active、单测通过或本地候选当作发布完成。

最后在 `WolfeOvO/minecraft-site-public` 交付 PR／提交、处理矩阵、各阶段 tests/benchmark、不可变生成／发布收据和公网验收，状态转 in_review；Android 单阶段完成保留 in_progress。只附 Multica 文件或只改服务器不能替代 GitHub 持久源码交付。

## 10. 本次审阅问题

公开基线交接与 WOLFE-49 前置已完成，按照 Wolfe 的后续操作指令推进到详细实施计划 `implementation-plan.md`。本设计及计划仍须最终审阅与执行方式确认，不能将条件唤醒或依赖 done 等同于新候选已通过。请确认计划中的 **Android 首个纵向落地→其余六平台→共享消费者清零→联合双构建与发布** 顺序及 Native／Subagent-driven 执行方式；确认前不写产品代码或启动全量构建／发布。

设计与证据存放在公开仓库 `reports/wolfe-40/`，不放入供网站生成的 `docs/`，避免内部规格进入公开站点导航、搜索或 sitemap。设计 PR 只交付待审方案和基线交接证明，不能因该 PR 合并而关闭整个 WOLFE-40。
