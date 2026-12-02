"""分類規則 + 每相機門檻設定。

規則與已驗證邏輯一致。門檻策略：每相機校正一次的固定門檻（非通用硬值、非每日自適應）。
thr_black = 該相機讀取雜訊 × NOISE_FACTOR。
"""
import csv
import os

P01_WHITE = 40000.0      # 白(飽和)：p01 超過此值
P99_BLACK_MAX = 6000.0   # 黑(死黑)：p99 必須低於此值
NOISE_FACTOR = 1.6       # thr_black = read_noise × factor
DEFAULT_THR_BLACK = 150.0

KEEP, BLACK, WHITE = "KEEP", "BLACK", "WHITE"


def classify(m, thr_black):
    """m: dict(std,p01,p99,mean)；回傳 KEEP / BLACK / WHITE。"""
    if m["p01"] > P01_WHITE:
        return WHITE
    if m["std"] < thr_black and m["p99"] < P99_BLACK_MAX:
        return BLACK
    return KEEP


def load_calib(path):
    """讀 camera_calib.csv -> {site: thr_black(float)}。

    欄位需含 site 與 thr_black（calibrate 子指令輸出的格式）。
    只有列在此表的站點會被處理；未列出的站點（如樣本不足的 allsky04）自動排除。
    """
    calib = {}
    if not path or not os.path.exists(path):
        return calib
    with open(path, newline="") as fp:
        for row in csv.DictReader(fp):
            site = (row.get("site") or "").strip()
            thr = row.get("thr_black")
            if site and thr not in (None, ""):
                try:
                    calib[site] = float(thr)
                except ValueError:
                    pass
    return calib
