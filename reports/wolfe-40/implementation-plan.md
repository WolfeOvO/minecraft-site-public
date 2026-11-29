# WOLFE-40 全平台与共享 JSON 有界读取 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `executing-plans` (Native) or `subagent-driven-development` after human review. Steps use checkbox (`- [ ]`) syntax for tracking. 本文件是待审实施计划，下面的接口、文件和测试标记为 **proposed**，不是已经存在或执行通过的实现。

**Goal:** 在公开仓库实现七平台和全部大共享载荷的流式输入、不可变分片、定向查询及全链有界消费，保持现行数据身份和三站生产行为。

**Architecture:** 保留仓库逐版本 JSON 为编辑源；用流式解析和 run-private SQLite spool 完成跨记录关系、排序及编译，输出同一摘要链下的 JSON 分片、轻量 summary/lookup 和共享 owner 索引。编译、页面、Ore、审计、组装都从统一 CatalogStore 定向读取；不增加重新组装全平台的兼容适配器。旧 producer 收据只作冻结基线，不作为新布局的验收。

**Tech Stack:** 现有 Python 3.12、jsonschema／Markdown／Jinja2／lxml／Zensical、stdlib SQLite、Linux cgroup v2。拟增加 `ijson==3.4.0.post0`；PyPI 元数据已确认 Python >=3.9 及 cp312 Linux wheel 存在，**尚未安装或验证后端行为**，须完成 Task 2 的真实解析对照后才加入生产锁版。

**Spec:** `reports/wolfe-40/design.md`；范围权威为 WOLFE-40 正文与最新人工指令。现行实测矩阵为 `w49-measured-files.csv`，旧 `measured-files.csv` 仅为历史证据。

**Execution status:** 已按 Wolfe 的 WOLFE-49 done 后“进行后续操作”指令完成基线接续与本计划；尚未改产品代码、启动候选编译或发布。**请一次审阅本设计＋计划并选择 Native／Subagent-driven，之后进入实施。推荐 Native：共享接口耦合紧、同机只许一个重任务，可由本代理顺序实现，最终再做独立代码审阅。**

## 测试契约断言示例（proposed，实施时写入各 Task 的测试）

这些断言定义测试预期，不是本轮执行输出；`sample`／`fixture` 为对应 Task 必须新建的小型测试输入，不能当生产数据。

```python
# Task 1: 运行失败不能签成功；输入依赖必须固定
assert receipt['returncode'] == 124 and receipt['success'] is False
assert receipt['source_sha256'] == expected_source_sha256

# Task 2: JSON 字符串／数值身份与 stdlib 完全一致
assert list(iter_array(sample, ('versions',), max_record_bytes=33554432)) == json.loads(sample.read_text())['versions']
assert spool.get('versions', '1.20.0.01')['v'] == '1.20.0.01'

# Task 3: 首页不加载 detail；完整审计必须确实覆盖所有 parts
assert store.read_stats()['detail_parts_opened'] == 0
assert set(store.verify_all()['verified_parts']) == declared_parts

# Task 4: 当前业务对象精确保全，不只比较条数
assert new_record == legacy_record
assert emitted_routes == expected_routes

# Task 5: 平台边界／Stardew 发布序不被数值排序替代
assert group_for('java', weekly_fixture, evidence=reviewed_mapping) == 'snapshots/2023'
assert [row['version_id'] for row in ordered_stardew] == expected_idx_order

# Task 6: 定向 URL／route 查询只读命中分区
assert store.payload_item('download_file_metadata.json', exact_url) == expected_metadata
assert store.read_stats()['unrelated_parts_parsed'] == 0

# Task 7: 只有一个 URL 或 count_key 变化也要失败
assert compare_catalogs(before, mutated_after, output=report_path)['success'] is False

# Task 8: 相同候选字节还须不同独立生成身份
assert first['canonical_files'] == second['canonical_files']
assert first['compile_run_id'] != second['compile_run_id']

# Task 9: stale base 拒绝后生产指针不变
assert publication_digest_after_rejected_promote == publication_digest_before
```

## Global Constraints

- 唯一源码／提交／PR 目标：`WolfeOvO/minecraft-site-public`；不恢复旧私库、Actions/Pages 托管或退役门禁。
- 执行目标 `38.76.197.147` / `ser263687748747.local`，构建用户 hermes；复用现行 MC runner、build.lock、run-private 路径与 `Delegate=yes`，不假设本机主控就是部署机。
- 七平台必须全部通过：android 首个落地，随后 java、ios、windows、edu_uwp、edu_win32、stardew。Android 阶段完成不关闭父任务。
- 详细 part 默认目标 16 MiB、硬上限 32 MiB；完整单记录不截断。单索引／summary／配置目标上限 2 MiB，超限转显式索引分桶，不能静默扩大。
- 默认一普通详情 part＋一个临时跨片依赖 part；两者序列化总量上限 64 MiB。SQLite `cache_size=-32768`（32 MiB）、`temp_store=FILE`，按游标逐行消费，禁止 `fetchall()`。
- RSS 不从文件字节推导通过：单阶段沿现行服务 `MemoryMax=4G`，默认 ORE_WORKERS=1，不增并发；记录真实进程树 peak RSS／memory.peak／swap。工作集测试还须验证最大在用 part 数和读取次数。
- version_id、offer_id、source_record_id、count_key、URL 查询串、字面版本、前导零、channels、排除项、历史路由／alias、正文、来源与证据逐项保全。只允许布局及有明确重建契约的引用变化。
- `manifest → namespace index → summary/lookup/registry/meta/parts` 固定一个 revision；缺／错／多片、重复 ID／key、悬空引用、路径逃逸、符号链接、混合快照与中断均失败关闭。
- 第三方 JSONC／XML／CRLF 输入与动态 fetch 输出保持原字节／原路径；运行态数据库、私钥、Token 与私有日志不入公开证据。
- 不积累全平台对象、所有 offers／controls／正文、全站 Markdown／HTML 字符串；ID、route、排序项增长到预算以上同样落盘，不能将它们当作无限“小索引”。
- 无包 latest 投影不伪造安装包或 canonical version ID；保留平台已发布／本站最近收录的现行差异，教育版与 Stardew 不套普通 latest 规则。
- 现行生产基线已更新：W49 producer `8d2f2522caed7a9c9ec580e553c9d25bb710c4ad`，报告／输入提交 `dbabe941cf48ef52e106f97eb3bdf90f012d3cff`，run `20261129170549`。main 未合并，不能退回 main 的旧输入。
- 固定输入 Release `upstream-verified-20261129-wolfe49`：source-state SHA `18bb2c19e28e5137fbf8a00b8c14f4592a75580b28747cd02bfbb51344fcf427`；catalog-state SHA `74aca512bdd4c53646f39ddae6168e5c02b4c4ef899a2487e83af7f7e3e96101`。
- 当前 catalog revision `e77b4aee62ecb7b86c25aeed9af2a63959c2421e7d15d42b5cecf478998cb822`；publication manifest SHA `4f023f6a909335a7090e0376632c12511aafc997b9dbd8f7cd2b0dde6f7241f9`。发布前再次 CAS 回读；若已变化必须重新对账，不覆盖别人发布。

## Review Focus

1. 同原始字面版本／不同旧 route、slug 冲突及跨系列 release 成员：保留 owner／alias，不能自动合并或删旧路径（Task 3、4、7）。
2. JSON 重复 key、Unicode／大整数／浮点和 JSONC 原始字节：流式结果不得改变身份或引入静默数据损失（Task 2）。
3. 超大单条／巨型目录 descendant tree／超大 release group：不能因为外层已分片而把内层无限驻留；超预算明确失败，渲染分成员流式消费（Task 2、4、6）。
4. same-size 改写、mtime/ctime 伪相同、inotify overflow／不可用及父目录替换：缓存不授权改变的字节，安全打开绑定实际文件（Task 3）。
5. 中断后旧 checkpoint、两次生成实为同一份产物、源码变更后误复用：每阶段依赖身份／输出 SHA 和独立生成 run 必须验证（Task 8、9）。

## 文件职责与现有接缝

以下新路径均已做冲突检查；实施时发现被其它任务占用先回读再调整，不盲写。

| Proposed 新文件 | 单一职责 |
| --- | --- |
| `minecraft/catalog/streaming.py` | 严格逐元素 JSON 解析、重复 key 检查、数字／Unicode／记录预算，不负责业务分组 |
| `minecraft/catalog/spool.py` | SQLite run-private 记录、唯一约束、关系边、轻量顺序与增量统计，完成后可重建 |
| `minecraft/catalog/grouping.py` | 显式七平台存储策略，存储系列不替代 UI major 或 raw route |
| `minecraft/catalog/snapshot_io.py` | 相对路径／nofollow 打开、fstat／SHA 与不可变文件读取 |
| `minecraft/catalog/snapshot_writer.py` | 确定性 JSON parts、描述符、index 与 manifest-last 提交 |
| `minecraft/catalog/read_metrics.py` | 物理打开／字节／parse／cache／resident parts 计数 |
| `minecraft/catalog/compile_records.py` | 两遍逐记录 source→effective canonical 编译，复用已有纯业务函数 |
| `minecraft/catalog/projections.py` | 从 spool 写 UI 顺序、latest、媒体、release/search／route 索引 |
| `minecraft/catalog/page_stream.py` | 单页／major 分块写出和精确 alias 生成，不持全平台文本列表 |
| `cloud/catalog_profile.py` | 只读清单、固定输入前后基准、进程树指标与机器可验证收据 |
| `cloud/catalog_preservation.py` | 旧 v1／新 v2 的独立逻辑记录／字段／多重集保全对账 |

已有接缝必须修改，而不是旁路一套：`pipeline.py:34-125` 整平台／全 payload 编译；`history.py` 全历史／正文聚合；`store.py:110-183` platform/payload 全读；`views.py` 成员字典；`contracts.py` 全 controls；`build.py:68-81`／`pages.py:490-777` 全平台页面列表；`acceptance.py:224-274` 全载荷审计；`ore/history_media.py` 全平台导航；`wikicontent.py`／`version_images.py` 原文件直读；`cloud/reproduce_catalog.py:41-50` 当前复制同一 canonical 给两个渲染检出，**不足以证明两次 canonical 编译确定性**。

---

## Task 1：冻结 W49 输入、完整清单与旧链可复用基准

**Files:** Create `cloud/catalog_profile.py`、`tests/test_catalog_profile.py`；Modify `reports/wolfe-40/`、`cloud/server_build.py`、`cloud/server_stage.py`（仅加指标接线，不改 host admission／现行业务服务）。

**Interfaces (proposed):**
- `inventory_inputs(source: Path, sources: Path, catalog: Path) -> Iterator[dict]`：一文件一行，记录 namespace／字节／SHA／集合计数／producer／consumer／query key／处理策略／预算／状态。
- `profile_command(command: list[str], *, cwd: Path, env: dict, output: Path, timeout: int, cgroup_root: Path) -> dict`：回传 exit／wall／tree RSS／memory.peak／swap／读取统计身份；超时仍写失败收据，不签 success。

- [ ] **1. 写失败回归。** `test_inventory_rejects_unclassified_large_file`：加入未注册大文件必须失败；`test_profile_failure_is_not_success`：子命令 124 不得 success；`test_receipt_binds_source_input_and_outputs`：换源码／输入／输出 SHA 时拒绝复用。
- [ ] **2. 执行 RED。** `PYTHONPATH=. python -m unittest discover -s tests -p 'test_catalog_profile.py' -v`；必须因缺接口／断言失败，不把 import 环境错误当有效 RED。
- [ ] **3. 完成清单实现。** 纳入 repo 所有 JSON/JSONC/XML、source-state data/cache/repairs、canonical 平台／57 payload、嵌入固定输入；默认不解析第三方格式为标准 JSON。动态名字从 `model.load/loads`、构建 CLI 与访问追踪定位，静态 literal 位置只作补充。
- [ ] **4. 逐 schema 明确记录单位。** server 记录区分 cores/versions/offers，render-contract 区分 routes/controls，repair-report 按实际嵌套 disposition 列表；不能把 5 个顶级键叫 5 条业务记录。每个有意保留的小文件给实测大小／解析 RSS 和预算理由。
- [ ] **5. 旧链基准一次完成。** 使用同一 W49 frozen source-state，MC38 单重任务依次记录 compile／Markdown／Ore／audit／assembly；读取计数在所有 Python 子进程贯穿，Zensical/native 的进程 IO 与 Python JSON parse 指标分开，不宣称能从 OS read 次数推导 parse 次数。完整输出及分阶段 receipt 可复用，避免后续每阶段重跑旧链。
- [ ] **6. 执行 GREEN 与清单验收。** 测试通过，所有大文件均有策略；`inventory` 唯一路径数与实际枚举数完全一致，遗漏或 unknown 大文件阻断后续全量声明。stdout 只打汇总，详细行写 JSONL/CSV。
- [ ] **7. 原子保存证据并形成单独提交。** 不提交完整生产环境／私有日志，不改现行 publication，资源峰值必须来自真正执行结果。

## Task 2：严格流式 JSON 与磁盘索引

**Files:** Create `streaming.py`、`spool.py`、`tests/test_catalog_streaming.py`、`tests/test_catalog_spool.py`；Modify `cloud/requirements.txt`。

**Interfaces (proposed):**
- `iter_array(path: Path, pointer: tuple[str, ...], *, max_record_bytes: int) -> Iterator[dict]`。
- `iter_object(path: Path, pointer: tuple[str, ...], *, max_record_bytes: int) -> Iterator[tuple[str, object]]`；pointer 只在容器级解释，URL／Wiki title 作为**原字符串键**发出，不能用含点的 ijson prefix 分割 key。
- `RecordSpool(path: Path, *, cache_kib: int = 32768)`，方法 `put(namespace: str, key: str, value: object) -> None`、`get(namespace: str, key: str) -> object`、`iter_items(namespace: str) -> Iterator[tuple[str, object]]`、`add_edge(kind: str, owner: str, target: str) -> None`、`iter_targets(kind: str, owner: str) -> Iterator[str]`、`close() -> None`。内部保存确定性 JSON text／原键，跨记录全局唯一性由 UNIQUE 约束，不保留全量 Python dict。

- [ ] **1. 写失败回归。** 逐元素解析与 `json.loads` 的数值／类型精确对照：前导零字符串、`2**80` 大整数、非 BMP 字符、escape、空数组、URL `?a=1&a=2`；重复 key（任意深度）、非法 UTF-8、NaN、截断、越过 32 MiB 单记录必须失败。
- [ ] **2. 写磁盘约束回归。** `test_spool_rejects_conflicting_duplicate`、`test_edges_reject_dangling_targets_on_finalize`、`test_order_cursor_does_not_fetchall`，规模扩大时 cache／当前记录上限不变。
- [ ] **3. 执行 RED。** `PYTHONPATH=. python -m unittest discover -s tests -p 'test_catalog_streaming.py' -v`，再运行 spool 文件；确认失败点对应拟新增能力。
- [ ] **4. 实测候选依赖并锁版。** 在 run-private venv 安装 `ijson==3.4.0.post0`，验证纯 Python 和部署使用后端；对 float 按 stdlib float 语义、整数按任意精度保留。不能默认 `use_float=True` 后接受大整数溢出，也不能将 Decimal 当新记录类型写出。若当前后端无法满足，先固定行为适配并再跑对照，再写 requirements，不用 `json.load` 冒充 fallback 流式。
- [ ] **5. 实现流式解析＋spool。** 重复 key 的大集合必要时落 SQLite；单条大 nested tree 的 repeated children 以 `(owner, original_pointer, ordinal)` 暂存，不在目录树检查时重新组装整棵树。JSONC/XML 直接按原字节传递，仅读取已登记的小索引。
- [ ] **6. 执行 GREEN 与内存回归。** 同一个最大记录、递增总记录数的合成**测试数据**验证 live rows／spool cache 不随总数增长；真实 W49 数值／字符串样本精确对照。合成测试数不写成生产实测。
- [ ] **7. 提交这一行为单元。** 保持现有 requirements 全部锁版项，不安装／修改其它 Hermes profile。

## Task 3：快照 v2 容器、分片 writer、定向 store 和完整校验

**Files:** Create `snapshot_io.py`、`snapshot_writer.py`、`grouping.py`、`read_metrics.py`、`schemas/catalog-snapshot-v2.schema.json`、`tests/test_catalog_shards.py`、`tests/test_catalog_shard_integrity.py`、`tests/test_catalog_read_budget.py`；Modify `store.py`、`validate.py`、`compile.py`。

**Interfaces (proposed):**
- `SnapshotWriter(root: Path, spool: RecordSpool, *, target_bytes: int = 16777216, hard_bytes: int = 33554432)`；`write_platform(platform: str) -> dict`、`write_payload(namespace: str) -> dict`、`commit() -> dict`。fresh root；manifest-last；commit 前完整 inventory／semantic 验证。
- `group_for(platform: str, version: dict, *, evidence: dict) -> str`；策略版本和审核映射摘要写 index。初阶段只启用 android 策略，未注册平台显式错误。
- CatalogStore 增加 `summary(platform: str) -> dict`、`list_series(platform: str) -> tuple[dict, ...]`、`iter_versions(platform: str, *, series: str | None = None) -> Iterator[dict]`、`version(platform: str, version_id: str) -> dict`、`resolve_route(platform: str, route: str) -> dict`、`payload_item(namespace: str, key: str) -> object`、`iter_payload(namespace: str, *, partition: str | None = None) -> Iterator[tuple[str, object]]`、`verify_all() -> dict`、`read_stats() -> dict`。
- 逐记录复用 `validate_version(version: dict, platform: str, registry: dict) -> None`，schema／业务规则从 `validate_document` 提取，不能削弱所有 offer／presentation／excluded 校验。跨记录 ID／引用另由 spool 完整验。

- [ ] **1. 写分包回归。** Android `1.20.0.01 [MCARC trial]` 原 v／channel 不变，group 为 `1.20`；a0.10 明确规则；未知值失败；目标边界与外壳字节计入，倒序输入输出字节一致。不得同时写普通 series 文件和该系列 parts。
- [ ] **2. 写完整性负例。** 缺／多／错 part、错误平台／series／part、重复 ID、悬空 group、混合 index/shard、大小写 path 别名、绝对路径／`..`／反斜杠、父目录／leaf 符号链接、same-size 改写、原 inode 替换、inotify 不可用／overflow；每项必须阻断。
- [ ] **3. 写读取验收断言。** 首页 `detail_parts_opened == 0`；详情只读 owner part，跨片查询最多同时一普通＋一临时 part；指定系列不读其它系列。`verify_all` 的 verified parts 集合必须等于 index 声明集合，未读不算通过。
- [ ] **4. 执行 RED。** 三个 `test_catalog_shard*.py`／`test_catalog_read_budget.py` 文件分别 unittest discover，检查缺接口失败。
- [ ] **5. 实现 safe open／hash/cache。** 用目录 fd 与每层 O_NOFOLLOW 安全打开，再从同一 fd 核 fstat／字节／SHA；cache 身份包括 revision、路径、inode／内容摘要。保留 W49 `content_identity` 的写入失效与无 watcher 每次 hash 语义，不回退只信 stat。
- [ ] **6. 实现确定性 writer 和有界索引。** ID 固定排序贪心切片，逻辑系列文件名严格按 spec。summary/meta/index 每文件 <=2 MiB；lookup 用确定性 SHA 前缀桶，桶超预算继续加前缀，不在内存生成整张 lookup。来源注册表与未知合法 meta 保全。
- [ ] **7. 执行 GREEN 和旧接口保护。** 保留 v1 夹具测试；v2 `platform()` 及大 `payload()` 明确 ValueError，不自动 list(iter_versions)。空平台 index／summary 可读、迭代为空，未知 ID KeyError。返回当前记录的变更不得污染缓存。

## Task 4：Android 首个纵向贯通——输入、canonical、页面、Ore、审计

**Files:** Create `compile_records.py`、`projections.py`、`page_stream.py`、`tests/test_android_bounded_pipeline.py`、`tests/test_catalog_streamed_pages.py`；Modify `history.py`、`adapters.py`、`migrate.py`、`pipeline.py`、`facts.py`、`metadata_controls.py`、`views.py`、`contracts.py`、`route_aliases.py`、`minecraft/build.py`、`pages.py`、`model.py`、`directory_links.py`、`release_identity.py`、`raw_source_attachment.py`、`wolfe_mirror.py`、`mcdwei.py`、`ore/history_media.py`、`audit.py`、`acceptance.py`。

**Interfaces (proposed):**
- `compile_records(platform: str, spool: RecordSpool, *, registry: dict, policy: dict) -> dict`：从 source/history/metadata namespaces 读取、写 effective／canonical namespaces；只返回小 receipt。
- `write_projections(platform: str, spool: RecordSpool, writer: SnapshotWriter) -> dict`：冻结 raw route、UI display order、latest、media、release/member／search 关系，返回计数／引用，不返回平台记录。
- `emit_platform(platform: str, store: CatalogStore, *, docs: Path, catalog_summary: dict) -> Iterator[dict]`：每页写出后只 yield `{route, bytes, sha256}`；无 `(platform_page, all_pages)` 返回。

- [ ] **1. 写跨阶段失败回归。** 小型 Android fixture 同时含 release／beta／preview、前导零、trial、早期格式、unknown、wiki-only、两个跨系列确认成员和两条历史 alias。新逻辑记录与旧编译器逐字段一致；旧 route／opaque count key／source／URL 多重集相等。
- [ ] **2. 核 RED。** `test_android_bounded_pipeline.py` 中 monkeypatch 所有 v2 `platform()`／整份 payload 接口为异常，旧流程必须失败；不是只检 writer 文件大小。
- [ ] **3. 重做两遍编译。** 第一遍把 source 逐版本、repository history、兼容 route、editorial owner 和目录 source evidence 存 spool；按原 raw_routes 的完整 slug 冲突规则外排分配，不为每个 shard 独立起 slug。Wiki-only／record-only 查询 disk identity set，不创建全平台列表。
- [ ] **4. 逐记录复用业务。** targets／delivery／facts／presentation／metadata_control 逻辑按当前记录执行；directory tree／raw attachment／mirror 先归 owner，逐条拼当前记录。保留 W49 Android 26.66 renamed source 证据与 FCL resolver 修复，不回滚为旧 raw 数据。
- [ ] **5. 处理跨系列 release。** 验证关系时按 member ID 查必要当前记录；冻结 overlay 不再复制所有成员 presentation 长列表。详情／major 逐成员渲染，顺序与现行一致；组合序列化工作集超过64 MiB时明确失败或逐成员释放，不扩缓存。逻辑保全器按 owner 流比较，不能为“还原 v1”重新 materialize 整平台。
- [ ] **6. 页级生成。** platform 只 summary＋至多两种 latest 投影；major 的排序先外排轻量字段，用相同 Python tuple／stable tie 顺序，不用 SQLite 默认文本排序冒充当前排序。HTML/Markdown 以每页 chunk 写临时文件后原子 rename；alias 从同一 owner 重新渲染，不能复制已注入 alias 的整页。
- [ ] **7. Ore 与单路由审计接通。** 历史媒体由编译小 summary 读取；download facts／compatibility／editorial／controls 只按 route/key 读。页面 emit 后立即处理并释放，不把全部正文拼进 major_pages/version_pages。
- [ ] **8. 执行 GREEN＋真实 Android 1.18/1.19/1.20 定向验收。** 记录必要 parts、最大 resident 数、单页 DOM href／count/source／prose 比较；完成仅标 Android 阶段，不发布、不关闭 W40。

## Task 5：其余六平台策略与相同全链读取契约

**Files:** Modify `grouping.py`、`projections.py`、`compile_records.py`、`java_versions.py`、`model.py`、`latest.py`、`pages.py`；Create `tests/test_catalog_platform_grouping.py`、`tests/test_catalog_platform_semantics.py`。既有 Java 两份审核映射只读，不因分片重写。

**Interfaces:** 复用 Task 3/4 接口；`group_for` 的每个平台策略独立注册／版本化。统一 reader/writer 不再为六平台新增其它 store。

- [ ] **1. 写数据驱动策略回归。** Java 周更 `23w31a → snapshots/2023`，愚人节 special 先于周更正则；release/pre/rc 用已核系列，archive_contract 与 `java_archive_groups` 严格相等。未知格式失败，不能用 `version_tuple` 随便提数字。
- [ ] **2. 写平台隔离回归。** iOS／Windows／UWP／Win32 同字面记录 ID 仍不同；正式／Preview／包变体／arch 不并；UI 26.X、存储26.10与 raw route 三维独立。两教育版 latest 保留 collected scope。
- [ ] **3. 写 Stardew 反例。** 输入 1.34／1.331／1.321 与 `meta.idx` 明确不同序，结果必须按 idx；存为有1MiB预算单片、整代1.x。真正空 fixture 显式可读，不因当前98条而漏测空数据。
- [ ] **4. 执行 RED 后注册策略。** Native test command：`PYTHONPATH=. python -m unittest discover -s tests -p 'test_catalog_platform_*.py' -v`。只分组通过不够，还要从 source→render→audit 走统一接口。
- [ ] **5. 逐平台执行 GREEN 与逐记录语义比对。** Java1133、Android1388、iOS267、Windows1202、UWP67、Win3287、Stardew98为当前冻结基线，不作为未来硬编码。总量变化须由固定输入／合法 owner 解释，不能只更新期望数凑绿。
- [ ] **6. 七平台 v2 门禁。** 根 manifest 必须恰含显式已注册平台；结束迁移过渡后拒绝 production `monolithic-v1`。保留显式小 v1 测试夹具，不读取旧生产文件补缺。

## Task 6：全部共享载荷及所有消费者清零

**Files:** Modify `ancillary.py`、`editorial.py`、`contracts.py`、`route_aliases.py`、`file_metadata.py`、`wikicontent.py`、`version_images.py`、`resources.py`、`server.py`、`launchers.py`、`mcdwei.py`、`gamewiki.py`、`ore/update_timeline.py`、`ore/search_identity.py`、`ore/build.py`、`hooks/server_nav.py`、`cloud/replay_editorial.py`、`cloud/audit_catalog.py`；Create `tests/test_catalog_shared_queries.py`、`tests/test_catalog_shared_consumers.py`。

**Interfaces:** 所有 query 用 Task 3 `payload_item/iter_payload`；路由控制索引为 `site/route → ordered control IDs`，control／metadata URL 完整键采用确定性 hash桶。namespace结构由显式注册表定义，unknown 大载荷阻断。

- [ ] **1. 写定向查询失败回归。** 100个无关 owner＋一个目标 owner，查询 route／URL／control／Wiki title 时无关桶 parse=0；URL查询顺序、编码、重复参数和 opaque key 均原样。不用 `.strip()`／URL normalize 拼新身份。
- [ ] **2. 写嵌套大集合回归。** metadata descendant tree、server all_builds、Forge／NeoForge rows、FCL assets、repair-report dispositions 保留原 ordinal／JSON pointer，内层也不能变成无界数组。完整证据迭代必须覆盖全部元素，未消费元素报 incomplete。
- [ ] **3. 写正文／媒体／latest 回归。** Wiki `_norm`／redirect 仍仅用保存的明确映射，原title别名保留；typed ASCII literal 经过 normalize 两遍仍逐字符串／属性一致；latest 无包维持明确最小投影，不从相近版本借包。
- [ ] **4. 迁移消费者。** `wikicontent`／`version_images` 不再直接 open 全 payload；render-contract 不再 `controls=all`；server/core、resources/loader、mcdwei/release、正文/route分区产出，用 control ID／owner取相关内容。search/nav 只留有预算轻量数据，超过2MiB显式分桶并顺序生成索引文件。
- [ ] **5. 注册57项及Task1发现项。** repair-report 为逐记录审计证据，不放 render summary也不删；coverage/status/progress 明确属于断点／证据，小数据保持原合法字段。第三方 JSONC/XML 原字节不动，动态 fetch 输出路径不变。
- [ ] **6. 执行 GREEN 与残留扫描。** `test_catalog_shared_*.py` 必须跑真实 renderer/audit 小样；静态搜全 `json.load/json.loads/read_text/payload/platform/deepcopy/list`，按调用链分类，每一个大文件消费者有迁移证明，搜索零结果不替代动态追踪。

## Task 7：独立保全与全片完整审计

**Files:** Create `cloud/catalog_preservation.py`、`tests/test_catalog_shard_preservation.py`；Modify `validate.py`、`audit.py`、`acceptance.py`、`cloud/audit_catalog.py`、`cloud/replay_editorial.py`。

**Interfaces (proposed):** `compare_catalogs(before: Path, after: Path, *, output: Path) -> dict`：v1逐记录流读、v2逐片读，按ID/owner/spool外排精确比较；输出summary＋逐项JSONL差异，不能输出“总数一致”冒充全字段一致。

- [ ] **1. 写保全负例。** 只改一项 offer/source/evidence/count_key/URL/query/channel/prose/excluded，或同总数交换记录、换owner、删 alias，都必须失败；只改变已登记引用布局可通过重建逻辑字段比较。
- [ ] **2. 写完整遍历负例。** 非首片被篡改、一个共享孤儿control、一个未索引part、引用已删除member，全量audit必须发现；不能只访问热点页后签 success。
- [ ] **3. 实现逐记录逻辑重建。** v2 的外置正文／facts／member overlay 以引用逐项比较原对象；长数组逐元素、全局 ID／路线计数落盘；未知原合法字段也进入比较，不用字段 allowlist静默丢弃。
- [ ] **4. 保留现行独立 DOM 审计。** 真实HTML每页一个DOM，与精确route预期比较 source／href／key／tab ancestry／prose／anchors；嵌套 scope 的 success全部检查。输出rows也流式写JSONL，汇总不积全站DOM或正文。
- [ ] **5. 执行 GREEN 与W49固定输入完整保全。** 全部canonical版本／offers／57载荷元素及所有当前三站HTML/资产路径有覆盖账本。来源刷新失败保留旧证据的状态仍保留，不因布局将其改为新鲜认证。

## Task 8：断点恢复、双独立编译生成及全链基准

**Files:** Modify `cloud/server_build.py`、`server_stage.py`、`full_build.py`、`reproduce_catalog.py`、`assemble_publication.py`、`seal_catalog.py`；Create `tests/test_catalog_stage_resume.py`、`tests/test_catalog_independent_compiles.py`；更新既有 `test_frozen_transaction.py`／`test_server_stage.py`／`test_catalog_reproducibility.py`。

**Interfaces (proposed):** 每阶段 receipt 的 dependency key =源码／固定输入／策略／模板／资产／verifier摘要＋完整已写输出SHA。`resume_stage(name: str, dependency_key: str, outputs: Iterator[dict]) -> bool` 拟置 `catalog_profile.py`，只核收据后复用；任何输出缺失／变更返回False且清理范围仅当前未提交阶段。

- [ ] **1. 写恢复负例。** 在part写出、index前、manifest前、单页写到一半时终止；没有commit marker不可读。相同依赖resume仅续缺片，改一个模板／策略／源使相关阶段失效；校验器变化不无条件重渲已确定相同producer输出。
- [ ] **2. 写两次编译负例。** 故意让第二次使用第一份canonical或同inode缓存，独立性审计必须失败。现在 reproduce_catalog复制一个catalog给两次render的行为只作旧链参考，不能沿用为新canonical确定性证明。
- [ ] **3. 实现完整独立路径。** 两个fresh无hardlink检出，同source-state各自流式编译v2、各自Markdown／Ore／audit／assemble；比较全部平台、payload index/parts、全三站文件map精确SHA。避免 capture clock污染身份，保留原时钟证据但不发明新语义剔除规则。
- [ ] **4. 接续基准。** Task1旧链与新链同MC38/同W49输入，每阶段报告wall、进程树RSS、cgroup memory.peak/swap、物理打开／bytes／JSON parse／cache/resident parts，另报SQLite磁盘与archive组装IO。没有实测就留unknown，不从Android文件缩小算全站加速倍数。
- [ ] **5. cgroup失败闭环。** 超时必须kill/reap所有后代再释放lock，checkpoint保持失败身份，MemoryMax／预算不通过不得启第二重任务。writer与publisher分离，重复入口不自动发布。
- [ ] **6. 执行 GREEN 和全部回归。** 相关unittest＋既有Python/Node边界测试；报实际运行数／fail/error/skip，不复述W49 420项当本轮结果。新代码必须在真实部署机完整执行后才称构建通过。

## Task 9：受控发布、GitHub持久交付、三站公网验收

**Files:** Modify `cloud/server_candidate.py`、`cloud/catalog_contract.py` 及相关tests；公开证据写 `reports/wolfe-40/`／新不可变 Release，不替换W49旧资产；网站源或后端策略不作无关改动。

- [ ] **1. 写失败回归。** stale publication base、file map不匹配、semantic audit失败、candidate修改、promotion前publication改变均拒绝；中途失败不覆盖当前服务root；精确旧root rollback不改计数库。
- [ ] **2. 固定当前base再stage。** 发布时再次回读manifest；若仍为 `4f023f6a…` 才使用它，不把这份计划值当永久base。先验证完整candidate／必需路由／资源／全部semantic审计，再同filesystem原子切换，保留previous。
- [ ] **3. 公网验收。** mc／game／svdl全部既有路径与共享资源；MC主备1440/1024/834/390、菜单／设置／搜索／latest／详情／真实下载DOM来源和count key；不下载安装包、不恢复可用性探测；备域屏蔽主域后API与BBK／星月真实JS运行数据仍可用，`/__ts/*`仍404。
- [ ] **4. 完成输出回读。** GitHub精确commit／PR、不可变输入/产物archive大小SHA／逐成员file map、publication/root读回、公网浏览器收据分别记录；内容producer与最终verifier／报告提交分开。
- [ ] **5. 最终验收矩阵闭合。** Task1清单每项status=verified或经明确理由保留有预算单片；七平台和每个大共享namespace有读数/工作集/语义/失败回归；无悬空“后续再做”范围。
- [ ] **6. 交付父任务。** 只有全部验收通过才转 `in_review`；done留人工。设计PR／Android阶段／接口单测／派发／进程active均不满足。WOLFE-50是本任务之后的独立缺陷，不能把UI修复偷塞本次分片变更或反向当作本任务已通过。

## 自检与实施顺序

- [x] 已覆盖正文九项验收：处理矩阵→Task1/6；平台语义→Task4/5；逐记录保全→Task7；读取预算→Task3/4/6；失败/恢复→Task3/8/9；全链基准→Task1/8；独立生成→Task8；发布/公网→Task9；公开PR证据→Task9。
- [x] 七平台、最新57 payload和新增repair-report已纳入；其余未知输入由Task1失败关闭，不假装当前115项已完整。
- [x] 所有新增接口和新测试路径标为proposed；现有文件／接缝已由源码核对，没有声称新符号已经存在。
- [x] 单PR接续W49分支，功能按纵向可验检查点组织，不拆成互相不可验的backend/frontend子任务。
- [x] 方案选择／执行方式在同一次计划审阅确认；本轮不冒称已批准或已实施。

**审阅建议：**确认本设计＋计划并选择 **Native** 后按Task1起跑；各任务做RED→GREEN，Android先贯通，再迁全平台与共享消费，最后同冻结输入两次独立生成／受控发布／公网验收。实现过程中如暴露原规格无法满足的真实数据边界，保留证据并仅就该具体选择确认，不重复索要整项授权。
