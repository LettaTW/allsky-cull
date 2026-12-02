"""ROI 指標量測：讀 DNG 原始 CFA(bayer) -> 2x2 併格成 luma -> 置中圓形 ROI -> 統計量。

與已驗證的 Sample/analysis/cull_label.py 的 roi_metrics 位元級一致：
- raw_image_visible：原始 bayer，不做去馬賽克（省時、避免顏色高頻干擾結構判斷）。
- 2x2 併格：消 bayer/顏色高頻，只留空間結構。
- 置中圓 ROI（半徑 0.98×min(H,W)/2）：魚眼圓外四角固定黑，納入會汙染統計。
- std 用 ddof=1 以對齊 MATLAB std。
"""
import numpy as np
import rawpy


def load_luma(path):
    """讀 DNG -> (L, white_level)。L 為 2x2 併格後的 luma（float64）。"""
    with rawpy.imread(path) as raw:
        cfa = raw.raw_image_visible.astype(np.float64)
        white = float(raw.white_level or 65535)
    H, W = cfa.shape
    Hh, Ww = (H // 2) * 2, (W // 2) * 2
    c = cfa[:Hh, :Ww]
    L = (c[0::2, 0::2] + c[1::2, 0::2] + c[0::2, 1::2] + c[1::2, 1::2]) / 4.0
    return L, white


def metrics_from_luma(L):
    h, w = L.shape
    yy, xx = np.ogrid[0:h, 0:w]
    r = 0.98 * min(h, w) / 2.0
    v = L[(xx - w / 2.0) ** 2 + (yy - h / 2.0) ** 2 <= r ** 2]
    return dict(std=float(v.std(ddof=1)), p01=float(np.percentile(v, 1)),
                p99=float(np.percentile(v, 99)), mean=float(v.mean()))


def roi_metrics(path):
    """回傳 dict(std, p01, p99, mean)。對不可讀/壞檔會丟出例外，由呼叫端處理。"""
    L, _white = load_luma(path)
    return metrics_from_luma(L)
