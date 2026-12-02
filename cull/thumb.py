"""被刪影格的稽核縮圖：由 luma 降採樣成小張灰階 PNG（只用 numpy + 標準函式庫）。

刻意用「固定刻度」（0..white_level，gamma 1/2.2），不做百分位拉伸：
死黑看起來就是黑、死白就是白，事後稽核時才看得出判定是否合理。
"""
import struct
import zlib

import numpy as np


def _png_gray8(path, img):
    h, w = img.shape
    raw = b"".join(b"\x00" + img[y].tobytes() for y in range(h))

    def chunk(tag, data):
        c = struct.pack(">I", len(data)) + tag + data
        return c + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    with open(path, "wb") as fp:
        fp.write(b"\x89PNG\r\n\x1a\n")
        fp.write(chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)))
        fp.write(chunk(b"IDAT", zlib.compress(raw, 9)))
        fp.write(chunk(b"IEND", b""))


def write_thumb(L, white, out_path, width=240):
    """L: 2x2 併格 luma；輸出寬約 width px 的 8-bit 灰階 PNG。"""
    h, w = L.shape
    step = max(1, int(np.ceil(w / width)))
    hh, ww = (h // step) * step, (w // step) * step
    small = L[:hh, :ww].reshape(hh // step, step, ww // step, step).mean(axis=(1, 3))
    v = np.clip(small / max(white, 1.0), 0.0, 1.0) ** (1 / 2.2)
    _png_gray8(out_path, (v * 255 + 0.5).astype(np.uint8))
    return out_path
