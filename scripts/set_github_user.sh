#!/usr/bin/env bash
# Replace the YOUR_GITHUB_USER placeholder everywhere. Usage: scripts/set_github_user.sh <github-username>
set -euo pipefail
[ $# -eq 1 ] || { echo "usage: $0 <github-username>"; exit 1; }
cd "$(dirname "$0")/.."
grep -rIl "YOUR_GITHUB_USER" --exclude-dir=.git --exclude-dir=scripts . | xargs sed -i.bak "s/YOUR_GITHUB_USER/$1/g"
find . -name '*.bak' -delete
echo "Done. Review with: git diff"
