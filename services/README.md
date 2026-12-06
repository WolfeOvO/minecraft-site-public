# 必要后端

后端源码随仓库管理；实际实例、私有配置和运行数据留在部署机，不进入 Git 或 Release。全部只监听 loopback，由现有反向代理按真实域名转发。不要把示例配置覆盖到生产，不为迁移轮换 HMAC、epoch、Turnstile secret 或 GitHub 凭据。

| 组件 | 入口 | 私有运行状态／配置 |
| --- | --- | --- |
| `dlcount/server.py` | `127.0.0.1:18898` | `MINECRAFT_COUNTS_DB` 指定 SQLite 库；WAL/SHM 同样私有 |
- `github_relay/server.py` | `127.0.0.1:18899` | 默认 `MC_RELAY_TOKEN_FILE` 读取 GitHub；回迁模式另设 `MC_RELAY_LOCAL_ROOT` 指向已验不可变 publication/current |
| `github_api/server.py` | `127.0.0.1:18932` | `GH_PROXY_TOKEN_FILE`；`GH_PROXY_CATALOG` 可选公共目录 allowlist；`GH_PROXY_WARM=0` 可关闭目录预热 |
| `turnstile/gate.py` | `127.0.0.1:18799` | `GATE_CONFIG` 指向受限 JSON；nonce/grant/限流只在内存 |

## 运行与配置

- Python 3.12+，上述 HTTP 后端仅用标准库。示例启动：`MC_RELAY_PORT=18899 MC_RELAY_TOKEN_FILE=/secure/read-only-github-token python3 services/github_relay/server.py`。生产应由 systemd 等监督，不由构建流水线启动。
- 计数使用 `MINECRAFT_COUNTS_DB=/private-runtime/counts.db`，接口 `GET /api/dl/health`、`POST /api/dl/counts`、`POST /api/dl/hit`；URL 的 SHA1 前 16 位是原计数键，迁移不得重算成其它规则。备份用 SQLite backup API，不能用正在写的数据库文件 SHA 证明数据一致。
- relay 默认读取本仓库 `pages-release` 的精确 commit 和 `publication.json`；服务器回迁模式读取 `MC_RELAY_LOCAL_ROOT/publication.json` 与对应 `sites/`，仍按每文件 SHA 校验。Host allowlist 分别选择 `mc/game/svdl` 文件命名空间；反代必须覆盖 Host，不接受客户端指定远端 URL。默认每 30 秒刷新发布清单，文件只内存缓存。GitHub 模式不可用返回 503；本地模式只读已验 immutable publication，不恢复任意旧快照。
- `github_api` 是已有共享只读 GitHub API 代理的源码；部署本项目不授权停止其它使用它的站点。凭据不写命令参数／页面。不要将 runtime token 文件、私人 catalog 或 API 日志加入仓库。
- Turnstile 目录包含原 `gate.py`、`checkpoint.html` 和下载弹窗 JS/CSS；`gate-config.example.json` 仅列部署所需字段，秘密值必须通过主机私有配置注入。生产保持 MC 两域严格 Host/IP/UA 绑定、统一 43200 秒入口有效期、每次下载独立 nonce/grant、真实 Siteverify 的 hostname/action/cData/时间校验。

## 反向代理合同

- MC 页面、搜索、API 和嵌入资源保留入口授权；文件扩展名及 `/go/mcdl` 另外执行 download-check。已授权 HTML/JSON 不缓存；共享公开字体例外仍可缓存七天。
- `/__ts/` 只开放 challenge/checkpoint/verify 和 download prepare/verify/commit/modal 端点；内部 check 不公开；Pages 默认域与未认证 anchor 拒绝访问。
- game／svdl 是旧共享生成器的非 MC 消费者，不重新加人机门禁；只替换静态读取，保留各自证书、API、字体、错误页和历史路径。
- 迁移只修改归属本项目的后端代码／路由；现行门禁私有配置、共享 GitHub API 实例和数据库不得从示例重装。先核实际文件摘要／路径，修改后校验配置、回读精确字节并探测业务；不能以 systemd active 代替验收。

## 验证边界

仓库单测覆盖 relay 路由／文件 SHA／Host namespace 和云端发布合同；源码导入不是部署证明。公网主备门禁、prepare→cancel、菜单／搜索／Java 及四视口 QA 的收据须绑定实际 publication。运维签发票据只验证授权链，不等同真人完成生产验证码，也不证明上游安装包下载成功。
