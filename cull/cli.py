#!/usr/bin/env python3
"""allsky-cull 指令列介面：calibrate / scan / delete。

典型流程（cia 清 backlog）：
  1) calibrate  每相機讀取雜訊校正 -> 寫 camera_calib.csv（含 site 欄）
  2) scan       乾跑掃描 -> 產生 manifest.csv（每筆含 label 與 dng/jpg 路徑、大小），不刪
  3) 人工審查 manifest + 邊界樣本
  4) delete     只對「審過的 manifest」執行刪除（--apply 才真正刪），dng+jpg 一起

資料路徑慣例：<root>/<site>/<月>/<日>/AllSkyImage/{L,S}/<時間戳_曝光>.dng（配對 .jpg 同名同夾）。
site = <root> 底下第一層目錄名。只處理 camera_calib.csv 內列出的站點（未列者排除）。
"""
import argparse
import csv
import glob
import os
import random
import sys
from collections import Counter, defaultdict
from multiprocessing import Pool

import numpy as np

from .classify import (DEFAULT_THR_BLACK, NOISE_FACTOR, P99_BLACK_MAX,
                       BLACK, WHITE, KEEP, classify, load_calib)
from .metrics import roi_metrics

DARK_P99 = P99_BLACK_MAX  # 校正時以此篩「暗部」frame 估讀取雜訊


# ---------- 平行 worker（須為模組層級函式才可 pickle） ----------
def _worker(path):
    """回傳 (path, metrics_dict, dng_bytes) 或 (path, None, err_str)。"""
    try:
        m = roi_metrics(path)
        return (path, m, os.path.getsize(path))
    except Exception as e:  # 讀取失敗的檔一律不刪
        return (path, None, f"{type(e).__name__}: {e}")


def _iter_dng(root, sites):
    for site in sites:
        for f in glob.iglob(os.path.join(root, site, "**", "*.dng"), recursive=True):
            yield f


def _site_of(root, path):
    rel = os.path.relpath(path, root)
    return rel.split(os.sep)[0]


def _expo_of(path):
    base = os.path.basename(path)
    return base.split("_")[-1].split(".")[0]


# ---------- calibrate ----------
def cmd_calibrate(a):
    files = glob.glob(os.path.join(a.folder, "**", "*.dng"), recursive=True)
    if not files:
        print(f"無 dng @ {a.folder}", file=sys.stderr)
        return 1
    random.seed(a.seed)
    sample = random.sample(files, min(a.n, len(files)))
    stds, p99s = [], []
    with Pool(a.workers) as pool:
        for i, (_p, m, extra) in enumerate(pool.imap_unordered(_worker, sample, chunksize=4)):
            if m is None:
                continue
            stds.append(m["std"])
            p99s.append(m["p99"])
            if (i + 1) % 20 == 0:
                print(f"  {i + 1}/{len(sample)}", flush=True)
    stds, p99s = np.array(stds), np.array(p99s)
    dark = stds[p99s < DARK_P99]
    read_noise = float(np.median(dark)) if dark.size else float("nan")
    thr_black = read_noise * a.factor

    print("\n===== 讀取雜訊校正 =====")
    print(f"站點: {a.site}   資料夾: {a.folder}")
    print(f"抽樣 {len(stds)} 張；暗部(p99<{DARK_P99:.0f}) {dark.size} 張")
    if dark.size < 5:
        print("⚠️ 暗部樣本太少（可能沒抽到夜間），加大 --n 或換含夜間的資料夾")
    if dark.size:
        print(f"暗部 std：min={dark.min():.1f} p10={np.percentile(dark,10):.1f} median={read_noise:.1f}")
    print(f"→ read_noise ≈ {read_noise:.1f}；thr_black = {read_noise:.1f} × {a.factor} = {thr_black:.1f}")

    if a.out:
        rows = {}
        if os.path.exists(a.out):
            with open(a.out, newline="") as fp:
                for r in csv.DictReader(fp):
                    rows[r["site"]] = r
        rows[a.site] = dict(site=a.site, n=len(stds), n_dark=int(dark.size),
                            read_noise=f"{read_noise:.1f}", factor=a.factor,
                            thr_black=f"{thr_black:.1f}")
        with open(a.out, "w", newline="") as fp:
            w = csv.DictWriter(fp, fieldnames=["site", "n", "n_dark", "read_noise", "factor", "thr_black"])
            w.writeheader()
            for s in sorted(rows):
                w.writerow(rows[s])
        print(f"已更新 {a.out}（site={a.site}）")
    return 0


# ---------- scan（乾跑） ----------
def cmd_scan(a):
    calib = load_calib(a.calib)
    if not calib:
        print(f"讀不到校正表或內容為空：{a.calib}（請先跑 calibrate）", file=sys.stderr)
        return 1
    all_sites = sorted(d for d in os.listdir(a.root) if os.path.isdir(os.path.join(a.root, d)))
    sites = [s for s in all_sites if s in calib]
    skipped = [s for s in all_sites if s not in calib]
    if a.sites:
        want = set(a.sites)
        sites = [s for s in sites if s in want]
    print(f"處理站點: {sites}")
    print(f"排除(不在校正表): {skipped}")
    for s in sites:
        print(f"  {s}: thr_black={calib[s]:.1f}")

    files = list(_iter_dng(a.root, sites))
    total = len(files)
    print(f"共 {total} 個 dng，開 {a.workers} workers 掃描…", flush=True)

    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    per_site = defaultdict(Counter)
    del_bytes = defaultdict(int)
    errors = []
    n_done = 0
    with open(a.out, "w", newline="") as fp, Pool(a.workers) as pool:
        w = csv.writer(fp)
        w.writerow(["site", "label", "expo", "std", "p01", "p99", "mean",
                    "dng_bytes", "jpg_bytes", "dng", "jpg"])
        for path, m, extra in pool.imap_unordered(_worker, files, chunksize=8):
            n_done += 1
            site = _site_of(a.root, path)
            if m is None:
                errors.append((path, extra))
                lab = "ERROR"
                w.writerow([site, lab, _expo_of(path), "", "", "", "", "", "", path, ""])
            else:
                lab = classify(m, calib[site])
                jpg = path[:-4] + ".jpg"
                jb = os.path.getsize(jpg) if os.path.exists(jpg) else 0
                w.writerow([site, lab, _expo_of(path), f"{m['std']:.1f}", f"{m['p01']:.0f}",
                            f"{m['p99']:.0f}", f"{m['mean']:.0f}", extra, jb, path, jpg])
                per_site[site][lab] += 1
                if lab in (BLACK, WHITE):
                    del_bytes[site] += extra + jb
            if n_done % 500 == 0:
                print(f"  {n_done}/{total}", flush=True)

    print("\n===== 乾跑掃描結果（未刪任何檔） =====")
    gtot = Counter()
    gdel_bytes = 0
    for s in sites:
        c = per_site[s]
        nd = c[BLACK] + c[WHITE]
        n = sum(c.values())
        gb = del_bytes[s]
        gdel_bytes += gb
        gtot.update(c)
        pct = 100 * nd / n if n else 0
        print(f"  {s}: n={n} KEEP={c[KEEP]} BLACK={c[BLACK]} WHITE={c[WHITE]} "
              f"刪={nd} ({pct:.1f}%) 可釋出 {gb/1e9:.1f} GB")
    nd = gtot[BLACK] + gtot[WHITE]
    n = sum(gtot.values())
    print(f"  合計: n={n} 刪={nd} ({100*nd/max(1,n):.1f}%) 可釋出 {gdel_bytes/1e9:.1f} GB")
    if errors:
        print(f"  ⚠️ 讀取失敗 {len(errors)} 檔（標 ERROR、不會被刪）；前幾筆：")
        for p, e in errors[:5]:
            print(f"     {p}: {e}")
    print(f"manifest 已寫入 {a.out}")
    return 0


# ---------- delete（只吃審過的 manifest） ----------
def cmd_delete(a):
    labels = set(x.strip().upper() for x in a.labels.split(","))
    if not labels <= {BLACK, WHITE}:
        print(f"--labels 僅允許 BLACK/WHITE，收到 {labels}", file=sys.stderr)
        return 1
    with open(a.manifest, newline="") as fp:
        rows = [r for r in csv.DictReader(fp) if r["label"] in labels]
    if a.sites:
        want = set(a.sites)
        rows = [r for r in rows if r["site"] in want]
    if a.limit:
        rows = rows[: a.limit]
    print(f"manifest 命中 {len(rows)} 筆（labels={labels}"
          + (f", sites={a.sites}" if a.sites else "")
          + (f", limit={a.limit}" if a.limit else "") + "）")

    freed = 0
    n_dng = n_jpg = 0
    skipped_missing = skipped_drift = skipped_link = 0
    logfp = open(a.log, "a", newline="") if a.log else None
    logw = csv.writer(logfp) if logfp else None
    if logw:
        logw.writerow(["action", "label", "dng", "jpg", "bytes"])

    for r in rows:
        dng, jpg = r["dng"], r["jpg"]
        # 安全檢查：必須存在、是普通檔、非符號連結；大小需與掃描時一致（偵測漂移）
        if not os.path.exists(dng):
            skipped_missing += 1
            continue
        if os.path.islink(dng) or not os.path.isfile(dng):
            skipped_link += 1
            continue
        try:
            cur = os.path.getsize(dng)
            want = int(r["dng_bytes"]) if r["dng_bytes"] else cur
            if cur != want:
                skipped_drift += 1
                continue
        except OSError:
            skipped_missing += 1
            continue

        b = cur
        has_jpg = jpg and os.path.exists(jpg) and os.path.isfile(jpg) and not os.path.islink(jpg)
        if has_jpg:
            b += os.path.getsize(jpg)

        if a.apply:
            os.remove(dng)
            n_dng += 1
            if has_jpg:
                os.remove(jpg)
                n_jpg += 1
        freed += b
        if logw:
            logw.writerow(["DELETE" if a.apply else "WOULD", r["label"], dng,
                           jpg if has_jpg else "", b])

    if logfp:
        logfp.close()
    mode = "已刪除" if a.apply else "試算(未加 --apply，未刪)"
    print(f"\n===== {mode} =====")
    print(f"  dng {n_dng if a.apply else len(rows)-skipped_missing-skipped_drift-skipped_link} / jpg {n_jpg}  "
          f"釋出 {freed/1e9:.2f} GB")
    if skipped_missing or skipped_drift or skipped_link:
        print(f"  跳過：不存在 {skipped_missing}、大小漂移 {skipped_drift}、符號連結/非檔 {skipped_link}")
    if not a.apply:
        print("  這是試算。確認無誤後加 --apply 才會真的刪除。")
    if a.log:
        print(f"  紀錄寫入 {a.log}")
    return 0


# ---------- frame（edge 即時：逐張判定，輸出 JSON lines，不刪檔） ----------
UNCALIBRATED = "UNCALIBRATED"


def cmd_frame(a):
    """逐張判定 -> stdout 每行一個 JSON。刪不刪由呼叫端（allsky-edge）決定。

    - --site 在校正表內：label = KEEP/BLACK/WHITE，BLACK/WHITE 且給 --thumb-dir 時寫稽核縮圖。
    - 不在校正表：label = UNCALIBRATED（呼叫端不得刪除）；rule_label 以預設門檻供參考。
    - 讀檔失敗：label = ERROR（呼叫端不得刪除）。
    - std/p01/p99/mean 一律是 16-bit 尺度；raw_white_level／raw_black_level 為 DNG 原值，scale 為換算倍率。
    """
    import json
    from .metrics import FULL_WHITE, load_frame, metrics_from_luma
    from .thumb import write_thumb

    calib = load_calib(a.calib)
    thr = calib.get(a.site)
    for path in a.dng:
        out = dict(dng=path, site=a.site, thr_black=thr)
        try:
            L, info = load_frame(path)
            white = float(min(FULL_WHITE, info["raw_white_level"] * info["scale"]))
            m = metrics_from_luma(L)
            out.update({k: round(v, 2) for k, v in m.items()})   # 16-bit 尺度
            out.update(info)                                      # raw_white_level, raw_black_level, scale
            rule = classify(m, thr if thr is not None else DEFAULT_THR_BLACK)
            out["rule_label"] = rule
            out["label"] = rule if thr is not None else UNCALIBRATED
            if a.thumb_dir and out["label"] in (BLACK, WHITE):
                os.makedirs(a.thumb_dir, exist_ok=True)
                base = os.path.splitext(os.path.basename(path))[0]
                out["thumb"] = write_thumb(L, white, os.path.join(a.thumb_dir, base + "_thumb.png"))
        except Exception as e:  # 讀不了的檔一律不刪
            out["label"] = "ERROR"
            out["error"] = f"{type(e).__name__}: {e}"
        print(json.dumps(out, ensure_ascii=False), flush=True)
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog="cull", description="AllSky 全黑/全白廢檔清洗")
    sub = p.add_subparsers(dest="cmd", required=True)

    c = sub.add_parser("calibrate", help="每相機讀取雜訊校正 -> camera_calib.csv")
    c.add_argument("folder", help="該相機的資料夾（需含夜間 frame）")
    c.add_argument("--site", required=True, help="站點名（寫入 csv 的 site 欄）")
    c.add_argument("--n", type=int, default=120)
    c.add_argument("--factor", type=float, default=NOISE_FACTOR)
    c.add_argument("--workers", type=int, default=6)
    c.add_argument("--out", default="config/camera_calib.csv")
    c.add_argument("--seed", type=int, default=0)
    c.set_defaults(func=cmd_calibrate)

    s = sub.add_parser("scan", help="乾跑掃描 -> manifest.csv（不刪）")
    s.add_argument("root", help="資料根目錄（底下為各站點目錄）")
    s.add_argument("--calib", default="config/camera_calib.csv")
    s.add_argument("--out", default="manifest.csv")
    s.add_argument("--sites", nargs="*", help="只掃這些站點（預設：校正表內全部）")
    s.add_argument("--workers", type=int, default=6)
    s.set_defaults(func=cmd_scan)

    d = sub.add_parser("delete", help="依審過的 manifest 刪除（--apply 才真刪）")
    d.add_argument("manifest")
    d.add_argument("--labels", default="BLACK,WHITE")
    d.add_argument("--sites", nargs="*", help="只刪這些站點")
    d.add_argument("--limit", type=int, default=0, help="最多處理前 N 筆（先小批試手）")
    d.add_argument("--log", default=None, help="刪除紀錄 csv")
    d.add_argument("--apply", action="store_true", help="真的刪除；不加則僅試算")
    d.set_defaults(func=cmd_delete)

    f = sub.add_parser("frame", help="edge 即時逐張判定 -> JSON lines（不刪）")
    f.add_argument("dng", nargs="+")
    f.add_argument("--site", required=True, help="相機/stream 名（對應校正表 site 欄）")
    f.add_argument("--calib", default="config/camera_calib.csv")
    f.add_argument("--thumb-dir", default=None, help="BLACK/WHITE 時寫稽核縮圖到此目錄")
    f.set_defaults(func=cmd_frame)
    return p


def main(argv=None):
    # rawpy 的 OpenMP 與 fork 併用在大量檔案時可能死鎖；改用 forkserver（官方建議）。
    import multiprocessing as mp
    try:
        mp.set_start_method("forkserver")
    except RuntimeError:
        pass  # 已設定過就沿用
    a = build_parser().parse_args(argv)
    return a.func(a)


if __name__ == "__main__":
    sys.exit(main())
