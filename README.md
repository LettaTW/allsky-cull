# allsky-cull

AllSky 全天相機「全黑／全白」無資訊廢檔的偵測與清除工具。

同一份邏輯三處共用：**cia 清歷史 backlog**、**邊緣端 Raspberry Pi 即時清**、**cia 日後滾動清**。
以 Docker 封裝，邏輯零分岔；Pi 端用 `docker run`，cia 端亦同。

> 方法學、實測與跨相機/跨月驗證見主專案文件 `docs/black-white-culling-analysis.md`。

## 判別規則

讀 DNG 原始 CFA(bayer) → 2×2 併格成 luma → 置中圓形 ROI（半徑 0.98×min(H,W)/2）→ 統計：

```
WHITE : p01 > 40000                      連最暗 1% 都接近飽和(65535) → 死白(長曝白天過曝)
BLACK : std < thr_black 且 p99 < 6000    無結構 且 很暗             → 死黑(短曝夜間)
其餘  : KEEP
```

- 所有數值都是 **16-bit 尺度**（BlackLevel 4096、WhiteLevel 65535）。0.2.1 起，12-bit DNG（256／4095，
  部分 rpicam/libcamera 版本會這樣寫）讀取時先乘 16，門檻與校正表因此通用；`frame` 另外輸出
  `raw_white_level`、`raw_black_level`（DNG 原值）與 `scale`。16-bit 檔的結果與 0.2.0 相同。
  實檔驗證：`python -m tests.check_scale <dng>...`（需 rawpy、numpy）。
- `thr_black` **每相機校正一次** = 該相機讀取雜訊 × 1.6（非通用硬值、非每日自適應）。
- 短曝(S,_2000)夜間死黑、長曝(L,_8004)白天死白，兩者互補 → 約一半影像為結構性廢檔。
- 原則：**盡量保留、寧可少刪**；1.6 係數安全落在「死黑叢集」與「最暗該留 frame」之間。

## 資料路徑慣例

```
<root>/<site>/<月>/<日>/AllSkyImage/{L,S}/<時間戳_曝光>.dng   （配對 .jpg 同名同夾）
```
`site` = `<root>` 底下第一層目錄名。**只處理 `camera_calib.csv` 內列出的站點**，未列出者（如樣本不足的 allsky04）自動排除。

## 指令

```
cull calibrate <folder> --site <name> [--n 120] [--factor 1.6] --out camera_calib.csv
cull scan <root> --calib camera_calib.csv --out manifest.csv [--sites ...] [--workers N]
cull delete <manifest.csv> [--labels BLACK,WHITE] [--sites ...] [--limit N] [--log del.log] [--apply]
```

- `calibrate`：抽樣估該相機讀取雜訊 → 寫/更新 `camera_calib.csv`（含 `site` 欄）。
- `scan`：**乾跑**，掃全部 → 產 `manifest.csv`（每筆含 label 與 dng/jpg 路徑、大小），**不刪任何檔**。
- `delete`：**只吃審過的 manifest**；不加 `--apply` 僅試算。刪前安全檢查（存在、非符號連結、大小與掃描時一致），dng+jpg 一起刪，逐筆寫 log。

## cia 清 backlog（Docker，amd64）

image 於 home-server 建好後以 `docker save | ssh cia docker load` 搬入；cia 以 `sudo docker` 執行。

```bash
WORK=$HOME/cull-work && mkdir -p "$WORK"

# 1) 每相機校正（讀唯讀即可）
for s in allsky01ncus4 allsky02ncyuls allsky03tgcsh; do
  sudo docker run --rm -v /mnt/AllSkyData:/data:ro -v "$WORK":/work allsky-cull \
    calibrate /data/$s --site $s --n 200 --out /work/camera_calib.csv
done

# 2) 乾跑掃描 → manifest（不刪）
sudo docker run --rm -v /mnt/AllSkyData:/data:ro -v "$WORK":/work allsky-cull \
  scan /data --calib /work/camera_calib.csv --out /work/manifest.csv --workers 6

# 3) 人工審查 $WORK/manifest.csv 與邊界樣本後，先小批試手
sudo docker run --rm -v /mnt/AllSkyData:/data -v "$WORK":/work \
  --user 1000:1000 allsky-cull \
  delete /work/manifest.csv --sites allsky01ncus4 --limit 500 --log /work/del.log   # 試算
# 確認後加 --apply 真刪：
sudo docker run --rm -v /mnt/AllSkyData:/data -v "$WORK":/work \
  --user 1000:1000 allsky-cull \
  delete /work/manifest.csv --sites allsky01ncus4 --log /work/del.log --apply
```

- 刪除容器加 `--user 1000:1000`（= allskymom，資料擁有者）→ 刪得動、不留 root 檔。
- `delete` 的安全檢查會擋掉「掃描後又被改動」的檔（大小漂移則跳過）。

## 邊緣端 Pi（aarch64）：`frame` 子指令

邊緣端由 [allsky-edge](https://github.com/LettaTW/allsky-edge) 整合（安裝、排程、上傳前刪除都在那邊），
本工具只負責判定：

```
cull frame <dng> [<dng> ...] --site <camera_id> --calib camera_calib.csv [--thumb-dir DIR]
```

- 每張輸出一行 JSON：`label`（KEEP / BLACK / WHITE / UNCALIBRATED / ERROR）、`rule_label`、
  `std/p01/p99/mean`（16-bit 尺度）、`thr_black`、`raw_white_level`、`raw_black_level`、`scale`，
  BLACK/WHITE 時另附 `thumb`（稽核用灰階 PNG 縮圖）。
- **不刪任何檔**；刪不刪由呼叫端決定。`--site` 不在校正表 → `UNCALIBRATED`（呼叫端不得刪）。

Image：`ghcr.io/lettatw/allsky-cull`（GitHub Actions 建 amd64 + arm64，`main` → `latest`、`v*` tag → 版號；
映像的 version 標籤一律是 `cull/__init__.py` 版本 + commit，例如 `0.2.1+abc1234`，allsky-edge 會記進 site.yaml）。

## 開發/測試（home-server）

`Sample/analysis/.venv` 已含 rawpy/numpy，可不經 Docker 直接：
```bash
.venv/bin/python -m cull.cli scan <root> --calib ... --out ...
```

## License

[MIT](LICENSE) © Communications and Intelligence for the Atmosphere (CIA) Lab, Department of Space Science and Engineering, National Central University, Taiwan.
