"""ROI 指標量測：讀 DNG 原始 CFA(bayer) -> 2x2 併格成 luma -> 置中圓形 ROI -> 統計量。

與已驗證的 Sample/analysis/cull_label.py 的 roi_metrics 位元級一致：
- raw_image_visible：原始 bayer，不做去馬賽克（省時、避免顏色高頻干擾結構判斷）。
- 2x2 併格：消 bayer/顏色高頻，只留空間結構。
- 置中圓 ROI（半徑 0.98×min(H,W)/2）：魚眼圓外四角固定黑，納入會汙染統計。
- std 用 ddof=1 以對齊 MATLAB std。

數值尺度（0.2.1 起）：門檻（classify.py）與校正表都是 16-bit 尺度（WhiteLevel 65535、BlackLevel 4096）。
不同版本的 rpicam/libcamera 寫出的 IMX477 DNG 有兩種：16-bit（4096/65535）與 12-bit（256/4095，
同樣的資料沒有左移 4 位）。依 WhiteLevel 的位元數乘上 2^(16-bits)，12-bit 檔就和 16-bit 檔完全等價；
16-bit 檔的結果與 0.2.0 位元級相同。
"""
import math

import numpy as np
import rawpy

FULL_BITS = 16
FULL_WHITE = (1 << FULL_BITS) - 1     # 65535


def scale_for(white):
    """WhiteLevel -> 換算到 16-bit 尺度的倍率（2 的次方；未知或已是 16-bit 時為 1）。"""
    if not white or white <= 0 or white >= FULL_WHITE:
        return 1
    bits = max(1, math.ceil(math.log2(white + 1)))
    return 1 << max(0, FULL_BITS - bits)


def load_frame(path):
    """讀 DNG -> (L, info)。L 為 2x2 併格後、已換算到 16-bit 尺度的 luma（float64）。

    info = dict(raw_white_level, raw_black_level, scale)：DNG 原本的 WhiteLevel、BlackLevel
    （各通道相同時為單一整數，否則為 list）與換算倍率。
    """
    with rawpy.imread(path) as raw:
        cfa = raw.raw_image_visible.astype(np.float64)
        white = int(raw.white_level or FULL_WHITE)
        blacks = [int(round(float(b))) for b in raw.black_level_per_channel]
    H, W = cfa.shape
    Hh, Ww = (H // 2) * 2, (W // 2) * 2
    c = cfa[:Hh, :Ww]
    L = (c[0::2, 0::2] + c[1::2, 0::2] + c[0::2, 1::2] + c[1::2, 1::2]) / 4.0
    s = scale_for(white)
    if s != 1:
        L *= s
    black = blacks[0] if blacks and len(set(blacks)) == 1 else (blacks or None)
    return L, dict(raw_white_level=white, raw_black_level=black, scale=s)


def load_luma(path):
    """讀 DNG -> (L, white_level)，兩者都是 16-bit 尺度（相容 0.2.0 的介面）。"""
    L, info = load_frame(path)
    return L, float(min(FULL_WHITE, info["raw_white_level"] * info["scale"]))


def metrics_from_luma(L):
    h, w = L.shape
    yy, xx = np.ogrid[0:h, 0:w]
    r = 0.98 * min(h, w) / 2.0
    v = L[(xx - w / 2.0) ** 2 + (yy - h / 2.0) ** 2 <= r ** 2]
    return dict(std=float(v.std(ddof=1)), p01=float(np.percentile(v, 1)),
                p99=float(np.percentile(v, 99)), mean=float(v.mean()))


def roi_metrics(path):
    """回傳 dict(std, p01, p99, mean)（16-bit 尺度）。對不可讀/壞檔會丟出例外，由呼叫端處理。"""
    L, _info = load_frame(path)
    return metrics_from_luma(L)
