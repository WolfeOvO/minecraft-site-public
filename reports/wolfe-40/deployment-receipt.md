# WOLFE-40 生产发布收据（2026-12-02）

本收据只记录实际执行的构建、审计、发布与公网探测结果；不包含凭据或私有日志。

## 构建输入与身份

- 部署机：`ser263687748747`（`38.76.197.147`），run `20261202121213`
- 源码提交：`2d3608307ca8ecef43209bbe168861f49e0fbe61`
- 冻结 source-state：`/data/minecraft-server/runs/20261129183009/sources`
- 分片目录 revision：`c659616185d77e6f9d864ab51c98ff7439f9189e27ad9e97e4503f53dc104a43`
- 快照完整校验：346 个声明分片全部通过；`bytes_read=924,087,005`，`max_resident_parts=1`，`max_resident_bytes=16,777,203`

## 两次独立生成

- 第一次构建：run `20261202121213`，`full-build` 墙钟 7,152.02s
- 第二次构建：run `20261202183039`（独立 clone、独立 `build/full`），墙钟 7,018.3s
- 两次产物逐文件 SHA-256 比较：`mc/game/svdl` 差异均为 **0**
- `reproducibility.json`：`success=true`，`sites_sha256=98c510eeacf286ae8f595bdcbe0c960d474b29f4fd04d523f66571bf5c448221`

## 审计

- `editorial-replay`：3,718/3,718 页通过
- 平台 DOM 审计：3,977 页，失败 0；来源集合一致
- 全源 / 内容 / 兼容 / 静态审计：全部 `success=true`
- 历史路由基线 4,551 条：缺失 0
- 事后保留：14 个旧分组页（`download/java/2-0`、`snapshots-2014..2026`）、46 个历史 CSS/JS、`fleet-fonts/`、`site-assets/`

## 封装与发布

- 事务：`catalog_revision=c6596161…`，`publication_sha256=7fc9af14c95a1f73e25cfab1eb1ce8a2217d48e75e5a495ded4ae2386eb43ed5`，文件数 5,023
- 发布 release：`ced47fa01ecb3eca102d20927e6307253deca175ce42f0cf578cec2b80b8fbe7`
- `publication/previous`：`4f023f6a909335a7090e0376632c12511aafc997b9dbd8f7cd2b0dde6f7241f9`（回滚保留）
- 静态支持目录恢复后 `publication.json` SHA-256：`f026d980d46681ed540bf4c057e73bb3ecc1c7b072a2e13945dc6ce61a62f418`

## 公网探测（2026-12-02 20:48 UTC+8）

| URL | 状态 | 字节 |
| --- | --- | --- |
| `https://mc.wolfeovo.top/` | 200 | 45,117 |
| `https://mc.wolfeovo.top/versions/` | 200 | 75,128 |
| `https://mc.wolfeovo.top/download/android/0-1/0-1-0/index.html` | 200 | 123,711 |
| `https://mc.wolfeovo.top/download/java/snapshots-2014/index.html` | 200 | 28,463 |
| `https://mc.wolfeovo.top/fleet-fonts/fleet-lang-20261119a.css` | 200 | 2,353,443 |
| `https://mc.wolfe.tw.kg/download/android/0-1/0-1-0/index.html` | 200 | 123,710 |

样本页含 48 个 `data-presentation-id` 下载入口与 `data-k` 计数键。

## 未完成/边界

- 全平台处理矩阵、逐阶段全链基准与读取计数表尚未整理进仓库报告。
- 部分共享载荷消费者（`gamewiki`、`launchers` 等直接文件读取）仍使用冻结 source data；平台与主要共享载荷已走 v2 分片读取。
- `game.wolfeovo.top`、`svdl.wolfeovo.top` 返回 503 `Sealed GitHub publication temporarily unavailable`（hk-edge GitHub 只读 relay，与本机发布切换无关），三站公网验收待该 relay 恢复。
