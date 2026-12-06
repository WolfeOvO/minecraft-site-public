# 站点身份占位符（Site identity placeholders）

本公开仓库不再包含真实站点域名、主机地址或 origin 主机名。所有站点身份统一使用中性占位符，
由部署方在私有源与私有配置中提供。

| 占位符 | 含义 |
|---|---|
| `example.com` | 站点主域（apex）；`mc.` / `docs.` / `nav.` 等子域同属此域 |
| `example.net` | 同一站点的备用 apex（入口别名，非服务器级容灾） |
| `YOUR_SERVER_IP` | 生产构建/托管主机地址 |
| `YOUR_BUILD_HOST` | 构建主机的主机名（FQDN 与短名） |
| `YOUR_MASTER_IP` / `YOUR_CONTROLLER_HOST` | 站点主控（协调机）地址与主机名 |
| `cf-origin-mc.example.com` | 边缘回源专用主机名 |
| `cf-pages-mc-anchor.example.com` | 认证 Pages 锚点主机名 |
| `MC-PROD` | 构建主机的占位代号（环境变量 `MC_SERVER_BUILD` 的示例值） |
| `/srv/mc/...` | 部署目录占位符；仓库内所有宿主机路径都落在这个前缀下 |
| `18799` / `18897` / `18898` / `18899` / `18932` / `18942` | 回环服务的示例端口，真实端口由私有配置提供 |
| `@YOUR_CHANNEL` | Telegram 推送频道的占位名 |

## 构建约束

- `cloud/execution.py` 从 `MC_SERVER_HOST` 读取构建主机身份；仓库不预置任何主机名。
- 站点域名只用于本地演示与回归测试。生产构建必须使用部署方私有源快照（不在公开仓库），
  或由部署环境注入真实值后再生成。
- 若产物中出现 `example.com` / `example.net`，说明使用了未注入身份的公开默认值，必须中止发布。
- 仓库内所有 `/srv/mc/` 路径、`MC-PROD` 代号与示例端口都只是占位；部署方在私有源里替换为真实值。
- 发布前门禁与完整规则见 [`docs/PUBLICATION-POLICY.md`](../../docs/PUBLICATION-POLICY.md)。
