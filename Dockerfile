# allsky-cull：rawpy+numpy 的最小執行環境。
# 同一 image 兩種用法：cia(amd64) 清 backlog、邊緣 Pi(aarch64) 即時清。
# 保持精簡（不含 matplotlib）；邊界樣本審查在 home-server 另做。
FROM python:3.12-slim

ARG VERSION=dev
LABEL org.opencontainers.image.title="allsky-cull" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.source="https://github.com/LettaTW/allsky-cull"

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt && rm -rf /root/.cache

WORKDIR /app
COPY cull/ /app/cull/

# 資料掛 /data（scan 唯讀即可、delete 需可寫）；工作檔(manifest/calib/log)掛 /work。
# 範例：
#   docker run --rm -v /mnt/AllSkyData:/data -v $PWD/work:/work allsky-cull \
#       scan /data --calib /work/camera_calib.csv --out /work/manifest.csv
ENTRYPOINT ["python", "-m", "cull.cli"]
CMD ["--help"]
