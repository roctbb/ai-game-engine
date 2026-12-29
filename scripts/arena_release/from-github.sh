#!/usr/bin/env bash
# Run in the ZeonDeployment directory. Only the bootstrap travels over SSH.
set -euo pipefail
umask 077
revision=${1:?expected a full SHA on origin/master}
action=${2:---stage}
[[ "$revision" =~ ^[0-9a-f]{40}$ ]]
case "$action" in --stage|--deploy|--verify) ;; *) echo "Use --stage, --deploy or --verify" >&2; exit 2 ;; esac
test -x ./zeon-compose && test -f compose.classroom.yaml || exit 1
remote=https://github.com/roctbb/ai-game-engine.git
mkdir -p releases
exec 9>releases/.arena-rollout.lock
flock -n 9 || { echo "An Arena deployment is already running" >&2; exit 1; }
target="$PWD/releases/arena-$revision"
mkdir -p "$target"
cd "$target"
if [ "$action" = --stage ]; then
  if ! test -d github.git; then
    git init --quiet --bare github.git
    git -C github.git remote add origin "$remote"
  fi
  test "$(git -C github.git remote get-url origin)" = "$remote"
  test "$(git -C github.git ls-remote --exit-code origin refs/heads/master | cut -f1)" = "$revision"
  git -C github.git fetch --quiet --no-tags --depth=1 origin "$revision"
  test "$(git -C github.git rev-parse FETCH_HEAD)" = "$revision"
  git -C github.git update-ref refs/heads/release "$revision"
  printf '%s\n' "$revision" > revision
fi
test "$(cat revision)" = "$revision"
test "$(git -C github.git remote get-url origin)" = "$remote"
test "$(git -C github.git rev-parse refs/heads/release)" = "$revision"
# Always execute and build from a new export of the selected commit.
source_dir=$(mktemp -d "$target/source.XXXXXXXX")
trap 'rm -rf -- "$source_dir"' EXIT
git -C github.git archive "$revision" -- backend services/worker games frontend .dockerignore scripts/arena_release | tar -xf - -C "$source_dir"
chmod -R u+rwX,go+rX "$source_dir"
python3 -u "$source_dir/scripts/arena_release/deploy.py" "$action"
