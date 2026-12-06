#!/bin/sh
# 安装公开仓库的 pre-push 隐私门禁。
#
#   sh scripts/install_privacy_hook.sh
#   PUBLIC_DENY_FILE=/path/to/denylist sh scripts/install_privacy_hook.sh
#
# 钩子只写进当前 clone 的 .git/hooks，不随仓库分发；换机器需要重新执行一次。
set -eu

repo_root=$(git rev-parse --show-toplevel)
# 兼容普通 clone 与 git worktree：worktree 的 .git 是文件，钩子目录要用 --git-path 取。
hooks_dir=$(git rev-parse --git-path hooks)
hook="$hooks_dir/pre-push"
deny="${PUBLIC_DENY_FILE:-$HOME/.config/public-repo-denylist.txt}"

mkdir -p "$hooks_dir"
cat > "$hook" <<'HOOK'
#!/bin/sh
# 推送前扫描本次提交改动的文件；发现隐私/服务器信息即中止推送。
set -eu
repo_root=$(git rev-parse --show-toplevel)
deny="${PUBLIC_DENY_FILE:-$HOME/.config/public-repo-denylist.txt}"
scanner="$repo_root/tools/public_privacy_scan.py"

[ -f "$scanner" ] || exit 0
if [ ! -f "$deny" ]; then
  echo "[privacy] 未找到禁用清单：$deny（先跑通用规则）" >&2
fi

tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
status=0

while read -r local_ref local_sha remote_ref remote_sha; do
  [ "$local_sha" = "0000000000000000000000000000000000000000" ] && continue
  if [ "$remote_sha" = "0000000000000000000000000000000000000000" ]; then
    base=$(git rev-list --max-parents=0 "$local_sha" | head -1)
  else
    base="$remote_sha"
  fi
  git diff --name-only --diff-filter=ACM "$base" "$local_sha" > "$tmp" || true
  [ -s "$tmp" ] || continue
  args="--root $repo_root --stdin-files --fail-on critical,high"
  [ -f "$deny" ] && args="$args --deny-file $deny"
  if ! python3 "$scanner" $args < "$tmp"; then
    echo "[privacy] 推送已中止：先按 docs/PUBLICATION-POLICY.md 清洗上述文件。" >&2
    status=1
  fi
done

exit $status
HOOK
chmod +x "$hook"

echo "已安装：$hook"
if [ -f "$deny" ]; then
  echo "禁用清单：$deny"
else
  echo "提示：尚无禁用清单，先创建 $deny（每行一个真实域名/IP/主机名，勿提交）。"
fi
