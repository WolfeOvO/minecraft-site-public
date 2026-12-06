# 公开内容发布守则

本仓库以及后续任何推到 GitHub 公开仓库、公开 Release、公开 PR/Issue 的内容，都按本文执行。
违反本守则的内容一律不得推送；发现后按「补救」一节处理。

## 1. 适用范围

守则覆盖的不只是源码文件：

- 仓库文件树（含生成物、数据 JSON、示例配置、测试夹具、文档、截图）
- 提交信息、分支名、标签名
- PR / Issue 的标题与正文、评审评论
- Release 的标题、说明与**附件**（尤其是生成的站点压缩包）
- 仓库 About、Homepage、Topics、社交预览图

## 2. 禁止出现的内容

| 类别 | 具体禁止项 |
|---|---|
| 站点身份 | 真实域名、子域名、备用域、回源专用域名、站点 URL |
| 主机身份 | 公网 IPv4/IPv6、主机名/FQDN、机器代号（内部编号、机房代号）、云厂商实例 ID |
| 部署布局 | 宿主机绝对路径（`/data/...`、`/home/<用户>/...`、`/opt/<面板>/...`）、服务账号名、systemd 单元里的真实 `User=` |
| 内部端口 | 回环地址上的真实服务端口；请改为占位端口并写进站点身份表 |
| 容量与资源 | 「某目录可用 X GB」「还需要 Y GB」「根分区只剩 Z G」这类磁盘、内存、分区自述；构建产物的**绝对**体积也不写 |
| 凭据 | Token、Cookie、私钥、HMAC/Siteverify secret、账号密码、一次性下载签名、OAuth 授权头 |
| 个人隐私 | 邮箱、手机号、QQ/Telegram 数字 ID、真实姓名、住址、订单号；第三方用户的同类信息同样禁止 |
| 第三方隐私 | 上游 fork 继承的用户邮箱、封禁名单等；不要因为「上游也有」就保留 |

允许的占位符：`example.com` / `example.net`、`YOUR_SERVER_IP`、`YOUR_BUILD_HOST`、
`YOUR_CHANNEL`、`/srv/mc/...`、`18799` 这类非生产示例端口。完整对照见
[`deploy/server-hosted/SITE-IDENTITY.md`](../deploy/server-hosted/SITE-IDENTITY.md)。

## 3. 报告的写法

运维与构建报告要证明「做了什么、结果如何」，不需要公开机器的账本：

- 写「磁盘余量低于 fresh runner 准入线，未降低门槛」，不写具体可用字节数。
- 写「候选 SQLite 接近准入预算」，不写具体字节数。
- 写「删除后旧源数据不再占用该主机」，不写「可用由 1.3G 变为 15G」。
- 需要保留精确数值时，放进部署方私有运维记录，不进公开仓库。

## 4. 生成物与 Release 附件

站点构建产物（`live.tar.gz` 等）里的每一页都带真实的 canonical、sitemap、分享链接，
**默认不能直接作为公开 Release 附件**。发布前必须二选一：

1. 用占位域名重新生成一份公开演示产物；或
2. 只发布结构化 JSON、manifest、SHA-256 收据，不发布渲染后的 HTML 树。

无论哪种，附件上传前都要落盘扫描：

```sh
python tools/public_privacy_scan.py --root <解包目录> --deny-file ~/.config/public-repo-denylist.txt
```

## 5. 推送前门禁

```sh
# 一次性安装 pre-push 钩子（写入 .git/hooks/pre-push，不随仓库分发）
sh scripts/install_privacy_hook.sh

# 手动全量自查
python tools/public_privacy_scan.py --root . --deny-file ~/.config/public-repo-denylist.txt
```

禁用清单放在仓库外（默认 `~/.config/public-repo-denylist.txt`），逐行写真实域名、IP、
主机名、账号名；`re:` 前缀表示正则。清单本身不能提交，也不要在 PR 里贴出。

## 6. 补救

一旦发现已推送的泄漏：

1. 先改内容（工作树 + 分支 HEAD），再改 PR/Issue 正文、Release 说明。
2. 删除或替换含泄漏的 Release 附件；删掉指向旧树的标签和已合并分支。
3. 记住：**force-push 不会删除旧提交对象**。旧 SHA 仍可通过 API 直接读取，
   PR/Release 缓存、fork 也可能保留。需要彻底清除时，删除并重建仓库（推荐），
   或联系 GitHub Support 清理缓存对象。
4. 若泄漏过凭据：立即轮换，不要只删文件。

## 7. 复核清单

- [ ] `public_privacy_scan.py` 全量 0 命中（critical/high）
- [ ] PR 正文、标题、截图无主机信息
- [ ] Release 名称/说明/附件已扫描
- [ ] 标签与分支没有指向未清洗的历史
- [ ] 新增示例配置全部使用占位符
- [ ] 生成物里的 canonical/sitemap 指向占位域
