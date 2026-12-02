#!/usr/bin/env bash
# allsky-cull 邊緣端(Raspberry Pi, aarch64)安裝腳本 —— WIP 骨架。
# 目標：git pull -> 準備 image -> 設定校正常數 -> 即時清洗。
# 實際的即時清洗整合（擷取後觸發 / systemd service / cron）待定，先留接口。
set -euo pipefail

IMAGE="${IMAGE:-allsky-cull:latest}"
WORK="${WORK:-$HOME/cull-work}"
CALIB="${CALIB:-$WORK/camera_calib.csv}"

echo "[1/3] 準備工作目錄 $WORK"
mkdir -p "$WORK"

echo "[2/3] 準備 image：$IMAGE"
if docker image inspect "$IMAGE" >/dev/null 2>&1; then
  echo "  已存在 $IMAGE"
elif [ -f "${IMAGE_TAR:-}" ]; then
  echo "  從 $IMAGE_TAR 載入"
  docker load -i "$IMAGE_TAR"
else
  echo "  於本機建置（aarch64）"
  docker build -t "$IMAGE" "$(dirname "$0")"
fi

echo "[3/3] 檢查校正常數：$CALIB"
if [ ! -s "$CALIB" ]; then
  echo "  ⚠️ 尚無 $CALIB。請先對本機相機跑："
  echo "     docker run --rm -v <dng_dir>:/data:ro -v $WORK:/work $IMAGE \\"
  echo "       calibrate /data --site <site> --out /work/camera_calib.csv"
fi

cat <<'EOF'

安裝骨架完成。即時清洗整合(TODO)：
  - 擷取腳本在每次存檔後呼叫 `cull scan` 單日/單檔，或
  - 以 systemd timer 週期性掃 buffer 目錄並 delete。
  thr_black 用 camera_calib.csv 內校正好的固定常數。
EOF
