# MC 版本库

公开仓库：<https://github.com/WolfeOvO/minecraft-site-public>

本仓库保存 MC 版本库的源码、逐版本 JSON、编辑内容、来源采集器、模板、静态资源和服务器部署流程。GitHub 用于持久保存源码与可公开输入；生产采集、构建和托管在自托管构建主机上本地运行（主机地址与主机名不在本仓库公布），不依赖 GitHub Actions 或 Cloudflare Pages。

- 站点入口：由部署者自行绑定的自有域名（本仓库不公布生产域名，自托管示例 `https://mc.example.com/`）
- 备用入口：主入口的同机入口别名，仅入口级冗余，不是服务器级容灾

## 版本数据与生成器

- `catalog/versions/<platform>.json` 索引各平台逐版本分片；具体记录包含 `versions[]`、`offers[]`、来源、原始 URL、计数键和历史展示身份。
- `catalog/editorial/` 保存结构化原文，`catalog/compatibility/` 保存历史路由和锚点。
- `minecraft/` 为生成器与独立 Ore 渲染器；`collectors/` 为公开来源采集代码；`content/` 为编辑模板。
- `docs/` 只保留手写文档和静态资源；生成 Markdown/HTML 写入 `build/`，不作为第二套可编辑下载数据。
- `inputs/` 固定来源、嵌入组件、共享资源和兼容输入的摘要；大输入放在本公开仓库的 Release，下载后必须校验 SHA-256。
- `services/`、`deploy/server-hosted/` 保存后端算法、配置示例和服务器部署流程；运行数据库、账户凭据、Token、私钥、临时签名和私有日志不在本仓库。
- 本仓库所有站点域名、主机地址和 origin 主机名均为占位符（见 [`deploy/server-hosted/SITE-IDENTITY.md`](deploy/server-hosted/SITE-IDENTITY.md)），真实值由部署方私有源注入。

## 开发与验证

使用 Python 3.12，在独立虚拟环境安装 `cloud/requirements.txt`，然后运行：

```sh
python -m unittest discover -s tests
node --test cloud/edge/worker.test.mjs
```

这些是单测和边界回归，不等于全量生产构建。完整构建入口是 `cloud/server_build.py`，要求经授权的 MC-PROD 主机、运行私有目录、固定输入、资源预算和 systemd/cgroup 隔离；不得伪造 `GITHUB_ACTIONS=true` 绕过主机守卫。构建成功不自动发布。

## 服务器部署边界

详细说明见 `deploy/server-hosted/README.md`。现行生产使用 MC-PROD、本地不可变 publication 和原子切换；保留下载计数、GitHub/BBK API、原始下载身份及历史路径。旧人机验证已退出，`/__ts/*` 维持 404。

本次仓库迁移不重建或替换在线静态树，不启用定时全量刷新，不恢复旧 Actions/Pages 发布链。`.github/workflows/` 仅保留历史工作流源码供回归和参考，仓库级 Actions 已禁用。历史报告和旧 publication 的 producer/run/commit 保留原身份，不伪装成本公开仓库新生成的结果。旧 Git 提交、PR、Actions 日志和未经本次审核的旧 Release 不随源码公开。

## 公开内容边界

本仓库不接受真实域名、主机地址、内部路径、服务端口、磁盘余量或任何凭据。推送前的扫描门禁、
报告写法与泄漏补救流程见 [`docs/PUBLICATION-POLICY.md`](docs/PUBLICATION-POLICY.md)。

## 公开输入与许可

见 `PUBLIC_SOURCE_SCOPE.md` 及 `reports/public-source-migration.json`。现有版本 JSON、嵌入组件原始字节、来源和许可声明按原样保留；不得将网站公开源码理解为上游游戏安装包或第三方内容的再分发许可。未为原作者或第三方材料另行指定许可证。
