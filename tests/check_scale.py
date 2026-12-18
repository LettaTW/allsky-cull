#!/usr/bin/env python3
"""Check the 16-bit scale normalisation (0.2.1) on real DNGs.

    python -m tests.check_scale A.dng B.dng ...      (run from the repo root; needs rawpy + numpy)

For every file: 16-bit DNGs (WhiteLevel 65535) must be read unchanged (scale 1); 12-bit DNGs
(WhiteLevel 4095) must get scale 16 and statistics exactly 16 x those of the raw values.
Exit 1 on any mismatch.
"""
import sys

import numpy as np
import rawpy

from cull.metrics import load_frame, metrics_from_luma, scale_for


def raw_luma(path):
    with rawpy.imread(path) as raw:
        c = raw.raw_image_visible.astype(np.float64)
    H, W = c.shape
    c = c[:(H // 2) * 2, :(W // 2) * 2]
    return (c[0::2, 0::2] + c[1::2, 0::2] + c[0::2, 1::2] + c[1::2, 1::2]) / 4.0


def main(paths):
    bad = 0
    assert [scale_for(w) for w in (65535, 4095, 1023, 0, None, 70000)] == [1, 16, 64, 1, 1, 1]
    for p in paths:
        L, info = load_frame(p)
        m = metrics_from_luma(L)
        m0 = metrics_from_luma(raw_luma(p))
        want = {4095: 16, 65535: 1}.get(info["raw_white_level"])
        ok = want is not None and info["scale"] == want and all(
            abs(m[k] - m0[k] * want) <= 1e-6 * max(1.0, abs(m[k])) for k in m)
        bad += not ok
        print(("ok  " if ok else "BAD ") + p.rsplit("/", 1)[-1], info,
              {k: round(v, 1) for k, v in m.items()})
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
