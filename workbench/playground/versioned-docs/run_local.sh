#!/bin/sh
# Local proof: mike --deploy-prefix docs on a gh-pages branch that holds the marketplace feed
# at its root and today's unversioned docs under docs/.
# Usage: run_local.sh <venv dir> <run name> [symlink|redirect|copy]
# <venv dir> holds mkdocs + mkdocs-material + mike 2.2.0 (PyPI), or the Zensical fork of mike
# (which installs zensical); put its bin/ on PATH too. Runs land in $TMPDIR/versioned-docs-runs/.
set -e
H=$(cd "$(dirname "$0")" && pwd)
V=$(cd "$1" && pwd)
T=${TMPDIR:-/tmp}/versioned-docs-runs/$2
TYPE=${3:-symlink}
rm -rf "$T"
mkdir -p "$T"
git init -q --bare "$T/remote.git"
git init -q "$T/seed"
cd "$T/seed"
git checkout -q -b gh-pages
mkdir -p stalls docs/use/first-graph
touch .nojekyll
echo feed > marketplace.toml
echo stall > stalls/haywire.toml
echo old-home > docs/index.html
echo old-page > docs/use/first-graph/index.html
git add -A && git commit -qm seed && git push -q "$T/remote.git" gh-pages
git clone -q "$T/remote.git" "$T/work" 2>/dev/null
cd "$T/work"
git checkout -q -b master
mkdir -p docs/use
printf '# Home\n' > docs/index.md
printf '# First graph\n' > docs/use/first-graph.md
cp "$H/mkdocs.yml" mkdocs.yml
git add -A && git commit -qm src
"$V/bin/mike" deploy --deploy-prefix docs --alias-type "$TYPE" --push --update-aliases 0.6 latest 2>&1 | tail -1
"$V/bin/mike" deploy --deploy-prefix docs --alias-type "$TYPE" --push dev 2>&1 | tail -1
"$V/bin/mike" set-default --deploy-prefix docs --push latest 2>&1 | tail -1
git fetch -q
echo "--- files outside assets/search:"
git ls-tree -r --name-only origin/gh-pages | grep -v -E "/assets/|/search/|sitemap"
echo "--- docs/latest entry:"; git ls-tree origin/gh-pages docs/latest
echo "--- versions.json:"; git show origin/gh-pages:docs/versions.json; echo
echo "--- docs/index.html:"; git show origin/gh-pages:docs/index.html | head -8
echo "--- feed:"; git show origin/gh-pages:marketplace.toml; git show origin/gh-pages:stalls/haywire.toml
echo "--- old page:"; git show origin/gh-pages:docs/use/first-graph/index.html
