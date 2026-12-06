# WOLFE-40 设计与公开基线交接

本目录交付待审设计、详细实施计划和发现证据。未实现分片读取器、未运行 WOLFE-40 新全量构建、未发布，不是 WOLFE-40 完成收据。

- `design.md`：七平台／共享载荷设计，最上节是 WOLFE-49 完成后的现行基线，其余历史记录保留原范围。
- `implementation-plan.md`：待审的逐文件／接口／RED-GREEN／保全／基准／恢复／发布计划；新增符号均为 proposed，尚未落地。
- `w49-baseline.json`：当前 producer、固定公开输入、真实 publication／runner／alias 读回及测量范围。
- `w49-measured-files.csv`：W49 冻结 run 在 MC-PROD 实测的 115 个 JSON，51 source-state＋7 平台＋57共享载荷；当前输入的字节、SHA、集合数量、单次 parse／RSS及静态引用点。
- `public-handoff.json`：此前 W47 公开源码交接的 tracked blob/mode／完整文件集合及 catalog manifest 核验。
- `measured-files.csv`：首轮 MC-PROD 实测的 105 个 JSON，已经是历史，不能和新基线拼成同输入前后性能对照。
- `evidence-scope.json`：首轮公开交接的范围；当前范围以 `w49-baseline.json` 为准。

初始公开源码 `f7ae308d6b25ca8141c8095f6f26c32d33bf1aea` 已被 W49 基线接续。当前构建 producer 为 `8d2f2522caed7a9c9ec580e553c9d25bb710c4ad`，source/data/report handoff 为 `dbabe941cf48ef52e106f97eb3bdf90f012d3cff`；本任务分支已保留 W49 全部代码，不从 main 的旧输入覆盖生产。

当前 115 项也不是完整输入盘点。仓库所有 JSON/JSONC/XML、cache/repairs、动态文件名消费者、运行时重复读取计数及各阶段端到端基准仍须按详细计划 Task 1 补齐。新增约40MB的 repair-report 已明确纳入，不能沿旧清单漏掉。

RSS 为完整子进程 ru_maxrss（KiB），含启动／高水位下限；不是增量 JSON 内存。CSV 中 runtime_reads=not_measured 不能解释成零。小配置的 proposed_* 是待验证的设计预算，不是已通过的输出验收。W49本轮只重新下载小收据并核SHA，归档本体沿用前置已验身份；不能声称新布局已双构建／公网通过。

这些材料不进入网站生成 docs/，不应加入导航、搜索或 sitemap。设计 PR 合并也不能自动关闭 WOLFE-40；最终交付仍要求全部平台／共享载荷改造、逐记录保全、两次独立构建、实际 MC-PROD 全链基准、受控发布和三站公网验收。
