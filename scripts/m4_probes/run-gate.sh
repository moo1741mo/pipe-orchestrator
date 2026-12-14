#!/bin/sh
# $1 producer path (repo-relative), $2 work root (repo-relative), $3 output file
set -u
TC=/home/sandbox/pipe-orchestrator/var/toolchain
REPO=/home/sandbox/pipe-orchestrator
PRODUCER=$1
ROOT=$2
OUT=$3
timeout 120 /usr/bin/bwrap --unshare-all --die-with-parent --cap-drop ALL --clearenv \
  --setenv PATH /usr/bin:/bin --setenv HOME /tmp \
  --setenv TC_MODULES /toolchain/node_modules/ \
  --setenv PLAYWRIGHT_BROWSERS_PATH /toolchain/node_modules/playwright-core/.local-browsers \
  --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
  --proc /proc --dev /dev --tmpfs /tmp \
  --ro-bind "$REPO" /work --ro-bind "$TC" /toolchain --chdir /work \
  -- /usr/bin/prlimit --cpu=60:60 --data=1073741824:1073741824 --fsize=1048576:1048576 --core=0:0 -- \
  /usr/bin/node "/work/$PRODUCER" --root "/work/$ROOT" > "$OUT" 2> "$OUT.stderr"
echo "exit=$? producer=$PRODUCER root=$ROOT out=$OUT"
tail -2 "$OUT.stderr"
