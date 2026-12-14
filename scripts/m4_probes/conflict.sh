#!/bin/sh
cd /home/sandbox/pipe-orchestrator || exit 1
echo '$ git rev-parse 4d12cb5^{commit}'
git rev-parse 4d12cb5^{commit}
echo '$ git log -1 --format=%H %s 4d12cb5'
git log -1 --format='%H %s' 4d12cb5
echo '$ git show --stat 4d12cb5'
git show --stat 4d12cb5 | head -22
echo '$ git cat-file -p 4d12cb5:design/app.css | sha256sum'
git cat-file -p 4d12cb5:design/app.css | sha256sum
echo '$ git cat-file -p 4d12cb5:design/app.css | grep -c focus-visible'
git cat-file -p 4d12cb5:design/app.css | grep -c focus-visible
echo '$ git cat-file -p 4d12cb5:scripts/build_design_css.py | sha256sum'
git cat-file -p 4d12cb5:scripts/build_design_css.py | sha256sum
echo '$ git status --porcelain design scripts'
git status --porcelain design scripts
echo '$ sha256sum design/app.css'
sha256sum design/app.css
echo '$ python3 -c "print the record after hash"'
python3 -c "import json; d=json.load(open('docs/m4/evidence/g2-05-focus-ring.json')); print('after ', d['after']['app_css_sha256']); print('before', d['before']['app_css_sha256'])"
echo '$ git log --oneline -3'
git log --oneline -3
