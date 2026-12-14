#!/bin/sh
# $1 mode (as|data|none) $2 MB $3 cpu $4 wall
set -u
TC=/home/sandbox/pipe-orchestrator/var/toolchain
REPO=/home/sandbox/pipe-orchestrator
mode=${1:-data}; mb=${2:-1024}; cpu=${3:-30}; wall=${4:-60}
bytes=$((mb * 1024 * 1024))
case "$mode" in
  as) lim="--as=$bytes:$bytes" ;;
  data) lim="--data=$bytes:$bytes" ;;
  *) lim="" ;;
esac
start=$(date +%s)
timeout "$wall" /usr/bin/bwrap --unshare-all --die-with-parent --cap-drop ALL --clearenv \
  --setenv PATH /usr/bin:/bin --setenv HOME /tmp \
  --setenv TC_MODULES /toolchain/node_modules/ \
  --setenv PLAYWRIGHT_BROWSERS_PATH /toolchain/node_modules/playwright-core/.local-browsers \
  --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
  --proc /proc --dev /dev --tmpfs /tmp \
  --ro-bind /tmp/probe /probe --ro-bind "$REPO" /work --ro-bind "$TC" /toolchain --chdir /work \
  -- /usr/bin/prlimit --cpu=$cpu:$cpu $lim --fsize=1048576:1048576 --core=0:0 -- \
  /usr/bin/node /probe/axe3.cjs /work/design/screens
rc=$?
echo "MODE=$mode MB=$mb RC=$rc elapsed=$(( $(date +%s) - start ))s"
