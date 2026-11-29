# WOLFE-40 设计与公开基线交接

本目录只交付待审设计和发现证据。未实现分片读取器、未运行新全量构建、未发布，不是 WOLFE-40 完成收据。

- `design.md`：七平台／共享载荷的设计草案，更新 WOLFE-47 已完成的公开仓库交接。
- `public-handoff.json`：本轮对公开精确提交、旧部署源码 blob/mode、文件集合及下载的 catalog manifest 的核验。
- `measured-files.csv`：此前在 MC38 实测的 105 个 JSON 的大小、摘要、集合数量、单次解析墙钟、子进程峰值 RSS、静态引用点与拟议处理方式；本轮未重跑测量。
- `evidence-scope.json`：将两轮证据身份、范围和未覆盖项分开。

公开源码基线是 `f7ae308d6b25ca8141c8095f6f26c32d33bf1aea`；历史部署源码 `156707c7…` 仅是对账对象，不是本公开仓库的新 commit。

105 项只涵盖 46 个 source-state、7 个 canonical 平台、52 个 canonical 共享载荷；不是完整输入盘点。仓库所有 JSON/JSONC/XML、cache/repairs、动态文件名消费者、运行时重复读取计数及各阶段端到端基准仍须补齐。

RSS 为完整子进程 ru_maxrss（KiB），含启动／高水位下限；不是增量 JSON 内存。CSV 中 runtime_reads=not_measured 不能解释成零。小配置的 proposed_* 是待验证的设计预算，不是已通过的输出验收。大归档的重新下载 SHA 验证由 WOLFE-47 完成，本轮仅重新下载 catalog manifest，不能合并扩大验证范围。

这些材料不进入网站生成 docs/，不应加入导航、搜索或 sitemap。设计 PR 合并也不能自动关闭 WOLFE-40；最终交付仍要求全部平台／共享载荷改造、逐记录保全、两次独立构建、实际 MC38 全链基准、受控发布和三站公网验收。
