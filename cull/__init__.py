"""allsky-cull: AllSky 全黑／全白廢檔偵測與清除。

同一份邏輯三處共用：cia 清 backlog、邊緣端 Pi 即時清、cia 日後滾動清。
核心規則（由實測與跨相機/跨月驗證推出，見 docs/black-white-culling-analysis.md）：
  WHITE : p01 > 40000                      連最暗 1% 都接近飽和
  BLACK : std < thr_black 且 p99 < 6000     無結構 且 很暗
  其餘  : KEEP
thr_black 為每相機讀取雜訊 × 1.6（每相機校正一次）。
所有數值都是 16-bit 尺度；12-bit DNG（WhiteLevel 4095）讀取時先乘 16（見 metrics.py）。
"""
__version__ = "0.2.1"
