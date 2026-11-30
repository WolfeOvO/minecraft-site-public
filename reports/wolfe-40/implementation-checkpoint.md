## 实施检查点：未完成、未发布

WOLFE-40 已按 Wolfe 的“继续操作啊”授权，以 Native 顺序执行。范围仍为七个平台、全部共享大 JSON 和真实消费者；本检查点不能作为全链验收或上线证明。

### 真实 MC38 结果

候选 run：`20261130003846`；源码清单 SHA-256：`8666ea00e63e635dc624feceff85f3174eb68c6f78711aa703967a64bce83442`。

- 七平台共 **4,242** 条 canonical 版本记录，与 WOLFE-49 冻结基线逐记录全字段比较，均为 `missing=extra=different=0`。
- v2 快照已提交 manifest，revision：`f15ce4a18afbb9065965a419bea80d23e46182f398606787abf1945e84a3411e`。
- 完整文件/分片校验实际遍历 **346/346** 个声明分片，没有缺片、多片或重复。该 verifier 测得同时在用分片最大数为 1，序列化工作集峰值为 **16,777,203 bytes**；该数不是进程 RSS。
- 旧链的 **57** 个共享 payload 均被独立保全器比较，无遗漏或重复：**56 相等，1 失败**。失败项为 `render-contract.json`，原失败收据保留。
- 失败原因已定位：140 个 major route 的 control ID 数组使用 UI display sort，而旧 contract 使用 canonical record 顺序。所有 route 的 control 多重集相等；125,568 个 controls 本身没有差异。
- 修正 `contract_records.py` 后，另一个 MC38 前台回归从原 checkpoint 只读取记录、在独立小 SQLite 索引中重新编译 contract，验证 **4,438 routes / 125,568 controls 全部相等**，无缺失、多余或内容差异。该回归 **不是修正版完整快照**，也不是第二次独立全量编译；原候选仍不合格。

详细摘要和阶段收据摘要见 `v2-checkpoint-evidence.json`。其中的保全器 SHA、producer manifest SHA、候选 revision 和 correction probe 身份彼此分开，不将新检查器结果改签到旧 producer。

### 已实现但只在夹具上验过的后续接线

- v2 DOM/compatibility/editorial/source coverage 审计：当前页面处理，逐页 findings 写 JSONL；visited、source/version 关系和 ancestry 索引落 SQLite，不汇集全站 controls。
- `cloud/audit_catalog.py` 的 v2 validation 入口及平台 DOM 审计：禁止整平台/整 payload 读取，输出计数和 JSONL 摘要。
- shared server 页面按页/块写出；夹具逐字节对照旧 renderer，检查真实 HTML 的来源、href、计数和渠道 ancestry。
- layout-aware payload views：区分有预算 small、literal tree 和 record collection；修复 latest/search/compatibility 被误当成小配置的调用。

这些后续代码 **不在 run `20261130003846` 的冻结源码清单中**，不能借该 run 的收据声称真实全链接通。server emitter 也尚未接到完整 shared build 调度。

### 本地回归

`PYTHONPATH=. build/wolfe40-work/venv/bin/python -m unittest discover -s tests`

- 541 tests，2 environment skips，exit 0；541 是发现并运行的用例数，包含 skips。
- 最终这一轮耗时 131.497s，log SHA-256：`9b8a10ed13240db3c2029230ceb6dda8eaaabb309e5742aee45055392215f7f8`。
- 被测本地源码清单 SHA-256：`9fa14c92de4f463c2ddffff079e827f3ac7eae68a7d95a4958bcbfc9aab7b5f4`。
- `git diff --check` 通过；新增 Python 文件 AST 解析通过。没有配置项目级类型检查器，不能把 AST/单测称作全量 type-check。

### 性能口径

run 中除 verify 外的 20 个编译/写入阶段墙钟相加为 **1108.499205s**；这只包含被 profile 的子阶段，不含源码/输入摘要检查、service admission/startup 和阶段间空档，不是端到端总耗时。

- 上述阶段进程树采样 RSS 最大值：129,800 KiB。
- 上述阶段 cgroup memory peak 最大值：2,159,407,104 bytes，包含页缓存，与 RSS 分开。
- verify：81.597737s，进程树采样 RSS 337,320 KiB。
- 所有这些阶段 swap 指标为 0。

新链 Markdown、Ore、全链审计、assembly 及读取计数前后比较尚未完成，**不宣称全链加速或最终内存收益**。reader 的 physical opens/bytes/parses 和 Python open/parse instrumentation 均不是 OS `read` syscall 次数。

### 当前阻塞及剩余范围

最新 MC38 `/data` 可用 **3,342,340,096 bytes**；fresh runner admission 需 **7,516,192,768 bytes（7 GiB）**，生成阶段另保留 5 GiB 安全线。本任务的候选 SQLite 为 5,283,205,120 bytes。没有降低 fresh generation 门槛、删除旧 run 或修改生产服务。

需要先明确旧 W40 临时 spool/重复副本的保留或外移范围，才能开始新的修正版完整候选。只读盘点的三个旧 run 顶层 spool 合计 allocated bytes 为 3,753,566,208，单删这些仍不足 fresh runner 的 7 GiB admission；这不是已执行清理或可用空间承诺。生产输入、当前 publication、原始失败收据和最后可用 checkpoint 均须保留。

仍未完成：完整清单 consumer/count policy 收口；上游刷新及全部共享消费者迁移；平台 envelope/外置证据保全；新链真实 Markdown/Ore/DOM/assembly；修正版完整快照；两次独立全量生成及全链指标；最终独立审阅；生产发布与三站公网浏览器验收。九项任务均未签完整完成。

生产 publication SHA-256 仍为 `4f023f6a909335a7090e0376632c12511aafc997b9dbd8f7cd2b0dde6f7241f9`。本报告只表示源码/实验检查点，**WOLFE-40 未交付、未发布**。
