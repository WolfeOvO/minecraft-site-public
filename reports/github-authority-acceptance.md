# GitHub 完整真源迁移验收

> 历史报告：以下运行编号、producer 与 Pages／门禁／私有状态描述仅记录旧阶段，不能当作当前公开仓库的运行。旧 Actions URL 已随旧仓库删除而失效；本公开仓库没有这些 Actions 运行。现行目标是 MC38 服务器本地部署，见根 README 与 `public-source-migration.json`。

## 交付范围

源码、编辑内容、公开版本／来源／目录／身份数据、构建必需输入及采集、核对、生成、发布流程由旧私有仓库的 Git 与不可变 GitHub Release 管理。服务器不再承担整站采集、生成、快照导出或磁盘静态托管；只保留必要后端及其私有运行数据／配置／凭据。共享字体、证书、反代和错误页继续服务其它站点，不当成本项目垃圾删除。

本仓库仍私有。本次没有选择许可证、改变可见性、上传生产数据库／凭据或重新托管游戏安装包。未来开源前仍需检查旧 Git／Release 历史、第三方代码／字体／编辑内容的许可。

## 精确构建与发布证据

| 阶段 | GitHub run | 实际结论 |
| --- | --- | --- |
| 固定公开输入全新检出／离线完整生成 | 旧私库 run `45074222985` | 成功；native Zensical／Ore，4832 个封存文件，4413 个历史 HTML 保全，4148 个 Ore 页面 |
| 云端 hot 采集与完整生成 | 旧私库 run `45085013245` | 成功；4202 个 Ore 页面。MCAPKS／MCPELIFE 超时、MCDownload 阶段失败时完整回退 data/cache/repairs，保留上一份完整输入，未冒称这些来源新采集成功 |
| 来源渠道修复及固定展示资源发布 | 旧私库 run `45147482687` | 成功；追加31页144条渠道，MC5899个文件；原producer及未改动的来源归档记录于派生事务 |
| 默认 main 的精确恢复发布 | 旧私库 run `45152020950` | 成功；MC5899/game118/svdl215，完整真实 Git tree 校验 |
| 星月／BBK 首次独立云更新 | 旧私库 run `45156491864` | 构建／发布成功，但公网发现星月 base 被误投影到 game 域；该轮浏览器结果保留为失败，不计交付通过 |
| 嵌入应用 base-aware 修复及云更新 | 旧私库 run `45158428766` | 成功，主备嵌入页面实际脚本／样式加载、深页控件及BBK实时API通过 |
| 无变化复验 | 旧私库 run `45159637879` | 成功；`EMBEDDED_UPSTREAM_PROBE false`，恢复归档、构建、封存与发布步骤全部跳过 |

部署代码提交：`f0204a49388976d23f6778f0868ed5017412fc1a`。静态发布分支：`pages-release`，精确 publication：`b98817ae33c2569cc06bfb24708d2ba3420338fb`。

Cloudflare `wolfe-minecraft` canonical deployment：`a53c9b0f-dece-47d8-9409-52c4242b13c5`，Git触发 commit 与 publication 相同，build/deploy 阶段均为 success。Pages 从 GitHub封存分支导出，非主机快照／安装器。

最新持久输入：Release `public-state-45158428766`。

- `source-state.tar.gz` SHA256：`42c897ca59ba33cbe0739586b2bef3e69ab6aef19845bdb4708e635951eb5a8f`
- `live.tar.gz` SHA256：`70231849bcbd5576785a85766450d43d366a8bfa01abb54de2acfed193097178`
- 静态文件：MC5887、game118、svdl215。嵌入更新移除的是不再匹配当前投影字节的压缩侧车，并新增组件来源收据；不属于版本下载页丢失。
- 最新嵌入更新之外的5592个MC文件完全未改，全部4164个 `download/**/*.html` 也与已验渠道发布逐文件相同；game／svdl文件清单完全相同。

## 来源修复合同与实证

- 目录文件观察必须反向关联到对应版本；原目录条目已采集而文字版本表滞后，不能继续以文字表为唯一入口。
- 历史HTML保全后还需把当前精确catalog渠道追加回下载来源面板。保留原始版本、完整原offers、href、计数key、锚点和正文；不以新raw覆盖较完整历史页。
- 冻结真实输入补齐31页144条渠道，重复执行幂等。星月／MineBBS跨六平台目录到页面语义对账7129/7129显示命中；校验来源、网盘、架构及变体祖先，不仅检查URL是否在全文出现。
- 581个MineBBS资源的已存解析目标相对catalog缺口为0。Windows包编号与页面编号不一致时，只用唯一完整同源URL集合定位既有渠道，未新增版本等价断言。
- MineBBS资源588（Android26.51.1）已保留夸克2条、光鸭、迅雷、123共5条，不能概括为只有123／猫盘。
- 审计范围明确为星月／MineBBS，未适配来源单列在audit中；不得将7129/7129说成所有来源、所有上游文件均已验证可下载。短期redirect逐lane仍有未解析／无当前精确证据项，明确保留状态，不自动删来源或猜目标。
- 公开脱敏保留 `redacted:mcdl:<resource_id>:<sha256>`，身份编译支持严格格式，临时token不进入新绑定表。目录命中说明仍写“包内版本未验证”。

## 公网验收与权限

- MC主备各1440/1024/834/390：8组实际浏览器结果全通过，包含菜单、搜索、设置、Java Ore、星月26.60／26.62目录命中、MineBBS五线路、新追加架构／变体切换、下载prepare200、取消及后台搜索阻断。
- 星月／BBK主备桌面／手机：4组全通过，base与资源同源、深页控件、BBK版本卡片和 `POST /bbk/api/get_version` 的真实参数 `v=larversion` 业务status200；没有JS pageerror。首轮错误收据未覆盖删除。
- game／svdl桌面／手机：4组全通过，原内容、无整体溢出、无JS错误、无重新添加Turnstile；全部旧HTML字节保留，各4个search JSON仅格式变化，解析对象全等。
- 16项公网负例全通过：无票据、错误Host/IP/UA、缺provider token／single-use grant、无文件grant、pages.dev默认域及未认证anchor均拒绝。
- 公网QA屏蔽 `/api/dl/hit`，不写测试点击计数。签发的运维Host/IP/UA绑定入口票据只证明授权链，不等于真人通过生产验证码或上游安装包下载成功。
- 源码验证：91项Python、8项Node通过；嵌入BBK真实构建在GitHub-hosted runner执行，不在控制机／港A执行重构建。

## 调度与部署边界

- full/hot在GitHub默认main：台北09:00 full；hot保留02:17/05:17/08:17/11:17/14:17/17:17/23:17。
- 星月／BBK每五分钟核对代码commit、data commit及patch/projection摘要，无变化不下载完整归档、不构建、不发布。与完整流水线共用concurrency，避免两个publisher覆盖。
- 这些计划配置与手工真实执行已验；未把尚未发生的未来定时触发说成已验，GitHub计划也不保证准点。
- 主域Cloudflare独立提供静态字节；备域、game、svdl是只读GitHub relay，仅内存缓存。GitHub失联时返回503，没有偷偷保留的本地静态快照，备域不再拥有旧本地副本的独立可用性。

## 港A退出与清理

- MC full/hot和星月／BBK分钟cron已注释；旧snapshot／生成GC service/timer及专属helper已移除。
- 旧工程、source/cache/repair、完整静态与发布树、嵌入源码／构建／数据、专属历史修复工作区及临时配置副本已移除。删除前核真实主机、精确目录、当前进程／打开文件、挂载、软链、生效nginx和项目锁；删除后 `lexists` 全回读为不存在。独立镜像writer曾重建repositories，已迁云端并停旧writer后重新清理，未将初次删除当终态。
- 分批删除逻辑字节合计约19.02GiB；硬链接／跨文件系统及并行写入使它不等于实际释放量。`/data`实际可用由约1.3G变为约15G；根分区仍只有约1.8G，不扩展本任务做全机清理。
- 保留 `/data/minecraft-backend` 的计数／relay、原8799 gate、8932共享GitHub API、其私有运行状态和凭据。后端健康端点均HTTP200；relay三站按当前publication返回200。迁移时111keys/196hits全行摘要一致，随后112keys/197hits属真实流量增长，未重置或用旧库覆盖。
- 共享字体、site-assets、错误页、证书和其它服务未删除。只保留简短运维验收／删除清单，不留服务器静态回滚副本；需要恢复时从GitHub封存输入和对应代码部署。

## 尚未包含的结论

本轮不是全站二进制可用性扫描、不是全部来源都已新鲜抓取、不是真人生产Turnstile验证，也不是已经开源。部分上游超时／限流继续保留可靠旧数据；页面可展示来源不证明安装包安全或身份已由包内元数据验证。未来公开须另行完成历史敏感信息和许可审计。
