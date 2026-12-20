"""
打鍵データ収集プログラム collect-3（collect-2 をもとに、ADXL355 向けに打鍵の数え方を直した版 v0.4-2）

【collect との違い】
  窓の切り方: **作業の開始・終了の区切りを優先する**。5分は、窓の長さにすぎない。
    - 窓は、計測の開始時刻から数えて、5分ごとに切る(時計の5分区切りには、合わせない)
    - 最後の窓は、止めた時刻で終わる(window_end = 止めた時刻。coverage が1より小さい)
    - 作業が違えば、窓も、raw/ のファイルも、別になる(同じ時計の5分区切りに2つの作業が入っても、混ざらない・上書きしない)
    - 窓どうしは重ならない(COLLECT_HOP_SEC が窓の長さと同じなら)
  --data-dir  : 保存先の置き場(既定は collect-3/data)。data-hub-2 は、フォームごとに ml/data/<フォルダ> を指定する
  state・ログ : collect/ とは別のフォルダ(collect-3/)に持つ(同時には動かせない。センサは1つのため)
  COLLECT_HOP_SEC(窓をずらす間隔): 既定は窓の長さ(=重ならない)。窓の長さより小さくすると、窓が重なる(試験用。
    ただし、「この窓の端で、打鍵の流れが切れた」という情報は、記録しない。重ねても、つなぎ目の情報は増えない)

以下は、collect/ の説明のまま。

打鍵データ収集プログラム（学習用データの収集用・試験版）

普段どおり MacBook で作業している間、ラズパイが裏で振動を記録し続け、
5分ごと（時計の時刻にそろえた窓：10:00:00〜10:05:00 など）に AI 担当が使う特徴量を計算して保存する。
ノイズ除去：大きさの上限・周波数の範囲・閾値の自動調整（実験2で採用）。除いた振動も印をつけて events.csv に残す

コマンド：
  python3 collect.py check                       センサと環境の点検
  python3 collect.py start --name kanato --mac "MacBook Air M2 13インチ"
                                                 計測を始める（裏で動き続ける。SSH を切っても止まらない）
                                                 最初に「静止5秒」と「普段どおりのタイピング30秒」でノイズ除去の基準を決める
                                                 --sensor adxl355：ADXL355 を使う　--bandpass 40 220：検出に使う周波数を絞る
  python3 collect.py status                      動作状況と直近の5分の結果を表示
  python3 collect.py stop                        計測を止める（途中の窓も保存してから終わる）
  python3 collect.py export [--name kanato] [--date 2026-11-25] [--no-raw]
                                                 AI 担当に渡すために zip にまとめる

保存先：data/<名前>/<日付>/ に windows.csv（5分ごとの特徴量）、events.csv（打鍵ごと）、
        raw/（生データ）、meta.json（設定など）、log.txt（動作の記録）
必要なファイル：adxl345.py（同じフォルダに置く）
"""
import argparse, csv, gc, json, math, os, shutil, signal, subprocess, sys, threading, time, zipfile
from collections import deque
from datetime import datetime, timedelta
import numpy as np

VERSION = "0.4-5"
DETECT_VERSION = "0.4"     # 打鍵の数え方の版。準備の結果（calibration）に残し、環境の基準がこの版で作られたかを確かめる
HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, ".collect_state.json")
DATA = os.path.join(HERE, "data")

# ---------------- 計測と特徴量の設定（AI 担当と決めた方法） ----------------
CFG = {
    "rate_hz": 800,             # センサの出力レート
    "range_g": 4,               # 測定レンジ
    "window_sec": int(os.environ.get("COLLECT_WINDOW_SEC", 300)),  # 窓の長さ（5分、時計の時刻にそろえる）
    "window_hop_sec": float(os.environ.get("COLLECT_HOP_SEC", int(os.environ.get("COLLECT_WINDOW_SEC", 300)))),  # 窓をずらす間隔（既定は窓の長さ＝重ならない。窓の長さ以下）
    "k": 5.0,                   # 閾値 = 静止時の包絡線の平均 + k × 標準偏差
    "refractory_sec": 0.08,     # 検出後この時間は次の打鍵と見なさない
    "rise_ratio": 2.0,          # 立ち上がりの判定：直前 rise_win_sec の最小値の何倍を超えたら新しい打鍵とするか（v0.4）
    "rise_win_sec": 0.03,       # 立ち上がりの判定：直前の何秒を見るか
    "key_th_ratio": 0.25,       # 打鍵の閾値 = 強い振動の大きさの中央値 × この値（静止時から決めた閾値より小さくはしない）
    "strong_mult": 3.0,         # 「強い振動」= 静止時から決めた閾値の何倍を超える振動か
    "min_strong_events": 10,    # 打鍵の閾値を決めるのに必要な強い振動の数（足りなければ静止時の閾値を使う）
    # 離したときの振動（v0.4-4）：キーを離したときの揺れ（押してから 0.1〜0.2秒後）も 1回と数えていた
    # （12/20 の確認：1秒に1回、50回打って 91回。寿司打では、単語の最後のキーの分で +14%）。休みの直前の、近すぎる振動を、離したときとみなす
    "release_near_sec": 0.2,    # 直前の打鍵からこの時間以内に来た振動で、
    "release_quiet_sec": 0.3,   # そのあとに、この時間以上の休みがあれば、離したときの振動として除く
    "segment_gap_sec": 0.7,     # 打鍵間隔がこれ未満なら「続いた区間」としてつなぐ
    "peak_pre_sec": 0.03,       # ピークを探す範囲：打鍵の 30ms 前から
    "peak_post_sec": 0.13,      #                   130ms 後まで（合計約160ms）
    "spec_min_hz": 5.0,         # 周波数の重心は 5Hz 以上で計算
    "lowband_hz": [5.0, 60.0],  # 低域の割合の範囲
    "min_intervals_cv": 20,     # 速さの変動係数を出す最小の間隔の数
    "weak_ratio": 1.5,          # 閾値の 1.5 倍未満のピークを「弱いイベント」とする
    "calib_sec": 5.0,           # 開始時のキャリブレーション（静止）の時間
    "hp_sec": 0.1,              # 重力などを除くための移動平均の幅
    "calib_typing_sec": 30.0,   # 開始時のキャリブレーション（普段どおりのタイピング）の時間
    # ノイズ除去（実験2で採用した対策）
    "amp_limit_mult": 1.5,      # 大きさの上限 = 基準の打鍵の上位1%の値 × 1.5（これを超える大きすぎる振動を除く）
    "freq_range_margin": 0.15,  # 周波数の範囲 = 基準の打鍵の周波数の重心の 2.5〜97.5% の範囲を15%広げる（外れた振動を除く）
    "loud_floor_pct": 30,       # 閾値の自動調整：直前1秒の包絡線の何%点を「周りの揺れの大きさ」とするか
    "loud_gate": 1.5,           # 閾値の自動調整：周りの揺れが静止時の何倍を超えたら、閾値をその分上げるか
    "min_ref_events": 30,       # 基準を決めるのに必要な打鍵の数
    # 環境の基準を使うとき（start --reference）：静止の短い確認が、基準から、この範囲に収まれば、30秒のタイピングを省く
    "ref_noise_tol": 0.25,      # 静止時ノイズが、基準の ±25% 以内
    "ref_gravity_deg": 5.0,     # 重力の向き（センサの傾き）が、基準から 5° 以内
    "env_sec": 0.01,            # 包絡線（最大値）の幅
    "bandpass_hz": None,        # 検出に使う周波数を絞る場合 [下限, 上限]（例：[40, 220]）。None = 絞らない（標準）
}

WIN_COLS = ["window_start", "window_end", "coverage", "samples", "expected_samples", "received_ratio", "fifo_overflow",
            "n_detected", "n_removed_amplitude", "n_removed_frequency", "n_removed_loud", "n_events", "n_segment_events", "n_isolated", "n_segments", "active_time_s", "n_intervals",
            "speed", "speed_interval", "speed_cv", "strength_median_g", "strength_cv", "strength_top10_g",
            "interrupt_rate_per_min", "activity_ratio", "centroid_median_hz", "lowband_ratio_median",
            "n_weak", "quiet_noise_mg", "threshold_mg", "tilt_change_deg"]
EV_COLS = ["time", "window_start", "peak_g", "centroid_hz", "lowband_ratio", "segment_id", "kept", "removed_by"]


# ======================================================================
# 共通の計算
# ======================================================================
def moving_mean(x, w):
    w = max(1, int(w))
    pad = np.pad(x, (w // 2, w - 1 - w // 2), mode="edge")
    c = np.cumsum(np.insert(pad, 0, 0.0))
    return (c[w:] - c[:-w]) / w


def moving_max(x, w):
    w = max(1, int(w))
    pad = np.pad(x, (w // 2, w - 1 - w // 2), mode="edge")
    return np.lib.stride_tricks.sliding_window_view(pad, w).max(axis=1)


def preprocess(xyz_g, fs):
    """重力などのゆっくりした成分を除き、3軸合成の振動の大きさ [g] と包絡線を返す
    CFG["bandpass_hz"] が設定されていれば、その周波数帯だけを残してから計算する（標準は使わない）"""
    hp = xyz_g - np.column_stack([moving_mean(xyz_g[:, i], CFG["hp_sec"] * fs) for i in range(3)])
    band = CFG.get("bandpass_hz")
    if band and len(hp) > 16:
        spec = np.fft.rfft(hp, axis=0)
        fr = np.fft.rfftfreq(len(hp), 1 / fs)
        spec[(fr < band[0]) | (fr > band[1])] = 0
        hp = np.fft.irfft(spec, len(hp), axis=0)
    mag = np.sqrt((hp ** 2).sum(axis=1))
    return hp, mag, moving_max(mag, CFG["env_sec"] * fs)


def past_min(x, w):
    """各時点の直前 w 点（その時点を含まない）の最小値"""
    w = max(1, int(w))
    pad = np.pad(x, (w, 0), mode="edge")
    return np.lib.stride_tricks.sliding_window_view(pad, w + 1)[:, :w].min(axis=1)


def detect(t, env, th):
    """閾値を超え、かつ直前 rise_win_sec の最小値の rise_ratio 倍以上に立ち上がった瞬間を打鍵とする（v0.4）
    v0.3 までは「閾値を下回ってから再び超えた瞬間」だったため、ADXL355 のように閾値が低いと、前の打鍵の揺れが
    閾値まで下がりきらず、速い打鍵を取りこぼしていた（12/13 の確認で、検出率 57% → 98%）"""
    if len(t) < 2:
        return []
    fs = 1.0 / np.median(np.diff(t))
    above = (env > th) & (env > CFG["rise_ratio"] * past_min(env, CFG["rise_win_sec"] * fs))
    starts = np.flatnonzero(above[1:] & ~above[:-1]) + 1
    out, last = [], -1e18
    for i in starts:
        if t[i] - last >= CFG["refractory_sec"]:
            out.append(int(i)); last = t[i]
    return out


def event_features(hp, mag, fs, onsets):
    """打鍵ごとのピーク・周波数の重心・低域の割合"""
    pre, post = int(CFG["peak_pre_sec"] * fs), int(CFG["peak_post_sec"] * fs)
    n = pre + post
    win = np.hanning(n)[:, None]
    f = np.fft.rfftfreq(n, 1 / fs)
    m_all = f >= CFG["spec_min_hz"]
    m_low = (f >= CFG["lowband_hz"][0]) & (f < CFG["lowband_hz"][1])
    res = []
    for k, i in enumerate(onsets):
        a = max(0, i - pre)
        b = min(len(mag), i + post)
        if k + 1 < len(onsets):                     # 次の打鍵が近いときは、その手前で区切る
            b = min(b, max(i + 1, onsets[k + 1] - pre))
        peak = float(mag[a:b].max())
        seg = hp[max(0, i - pre): max(0, i - pre) + n]
        if len(seg) == n:
            p = (np.abs(np.fft.rfft(seg * win, axis=0)) ** 2).sum(axis=1)
            tot = p[m_all].sum()
            cen = float((f[m_all] * p[m_all]).sum() / tot) if tot > 0 else float("nan")
            low = float(p[m_low].sum() / tot) if tot > 0 else float("nan")
        else:
            cen = low = float("nan")
        res.append((peak, cen, low))
    return res


def segment(times):
    """打鍵間隔が segment_gap_sec 未満でつながる区間に分ける。区間ID（1打鍵だけの区間は -1）を返す"""
    ids = np.full(len(times), -1, int)
    if len(times) == 0:
        return ids, []
    groups, cur = [], [0]
    for j in range(1, len(times)):
        if times[j] - times[j - 1] < CFG["segment_gap_sec"]:
            cur.append(j)
        else:
            groups.append(cur); cur = [j]
    groups.append(cur)
    segs = [g for g in groups if len(g) >= 2]
    for sid, g in enumerate(segs):
        ids[g] = sid
    return ids, segs


def window_features(times, feats, window_sec):
    """5分の窓の特徴量（AI 担当の定義どおり）"""
    times = np.asarray(times, float)
    peaks = np.array([x[0] for x in feats], float)
    cens = np.array([x[1] for x in feats], float)
    lows = np.array([x[2] for x in feats], float)
    ids, segs = segment(times)
    seg_events = int(sum(len(g) for g in segs))
    active = float(sum(times[g[-1]] - times[g[0]] for g in segs))
    intervals = np.concatenate([np.diff(times[g]) for g in segs]) if segs else np.array([])
    r = {
        "n_events": len(times),
        "n_segment_events": seg_events,
        "n_isolated": int((ids < 0).sum()),
        "n_segments": len(segs),
        "active_time_s": round(active, 3),
        "n_intervals": int(len(intervals)),
        # 速さ：打鍵回数 ÷ 続いた区間の合計時間（区間に含まれる打鍵だけを数える）
        "speed": round(seg_events / active, 4) if active > 0 else "",
        # 参考：区間内の打鍵間隔の平均の逆数（区間が短いときの偏りが小さい）
        "speed_interval": round(len(intervals) / intervals.sum(), 4) if len(intervals) and intervals.sum() > 0 else "",
        "speed_cv": round(float(intervals.std() / intervals.mean()), 4) if len(intervals) >= CFG["min_intervals_cv"] else "",
        "strength_median_g": round(float(np.median(peaks)), 5) if len(peaks) else "",
        "strength_cv": round(float(peaks.std() / peaks.mean()), 4) if len(peaks) >= 2 else "",
        "strength_top10_g": "",
        "interrupt_rate_per_min": round(len(segs) / (active / 60), 4) if active > 0 else "",
        "activity_ratio": round(active / window_sec, 5),
        "centroid_median_hz": round(float(np.nanmedian(cens)), 2) if np.isfinite(cens).any() else "",
        "lowband_ratio_median": round(float(np.nanmedian(lows)), 4) if np.isfinite(lows).any() else "",
    }
    if len(peaks) >= 1:                             # 打鍵の数に関わらず出す（少ないときは、強い順に ceil(打鍵数/10) 個の平均。最低1個＝最大値）
        top = np.sort(peaks)[::-1][: math.ceil(len(peaks) / 10)]
        r["strength_top10_g"] = round(float(top.mean()), 5)
    return r, ids


# ======================================================================
# センサの準備（ADXL345 / ADXL355 を切り替えられるようにする）
# ======================================================================
SENSORS = {"adxl345": {"rate_hz": 800, "range_g": 4}, "adxl355": {"rate_hz": 1000, "range_g": 2}}


def open_sensor(sensor):
    """センサを開き、(センサ, 正しく通信できたか, レート, レンジ, 1LSBあたりのg) を返す"""
    rate, rng = SENSORS[sensor]["rate_hz"], SENSORS[sensor]["range_g"]
    if sensor == "adxl355":
        from adxl355 import ADXL355, RANGE_CODE
        s = ADXL355()
        return s, s.device_ok(), rate, rng, RANGE_CODE[rng][1]
    from adxl345 import ADXL345, SCALE_G_PER_LSB
    s = ADXL345()
    return s, s.device_id() == 0xE5, rate, rng, SCALE_G_PER_LSB


# ======================================================================
# センサの読み取り（別プロセス）
#   読み取りだけを独立したプロセスで行い、5分ごとの集計などの重い処理で読み取りが止まらないようにする
# ======================================================================
def reader_process(sensor, q, stop_ev, wall0, mono0):
    """別プロセスで動く読み取り役。約50msごとに、読んだサンプルと読み取り時刻をまとめて本体に送る"""
    gc.disable()                                   # このプロセスではメモリの片づけによる停止を起こさない
    def now():
        return wall0 + (time.monotonic() - mono0)  # 本体と同じ時計（monotonic はプロセス間で共通）
    try:
        s, ok, rate, rng, _ = open_sensor(sensor)
        if not ok:
            q.put(("err", "センサが見つかりません")); return
        s.setup(rate_hz=rate, range_g=rng, use_fifo=True)
        s.read_fifo()
    except Exception as e:
        q.put(("err", f"センサを開けません：{e}")); return
    total, buf, reads, ovs, last = 0, [], [], [], time.monotonic()
    while not stop_ev.is_set():
        try:
            smp, ov = s.read_fifo()
        except Exception as e:                     # 一時的な通信エラーは本体に知らせて再接続する
            q.put(("err", f"センサの読み取りエラー：{e}（再接続します）"))
            time.sleep(1)
            try:
                s, ok, rate, rng, _ = open_sensor(sensor)
                s.setup(rate_hz=rate, range_g=rng, use_fifo=True)
            except Exception as e2:
                q.put(("err", f"再接続に失敗：{e2}"))
            continue
        t = now()
        if smp:
            buf.extend(smp); total += len(smp); reads.append((total - 1, t))
        if ov:
            ovs.append(t)
        if buf and time.monotonic() - last >= 0.05:
            q.put(("data", np.asarray(buf, dtype=np.int32), reads, ovs))
            buf, reads, ovs, last = [], [], [], time.monotonic()
        time.sleep(0.002)
    if buf:
        q.put(("data", np.asarray(buf, dtype=np.int32), reads, ovs))
    try:
        s.close()
    except Exception:
        pass
    q.put(("end",))


class Reader:
    """本体側の窓口。別プロセスから届いたデータを溜め、時刻を指定して取り出せるようにする"""
    def __init__(self, log, sensor):
        import multiprocessing as mp
        self.mp = mp.get_context("spawn")
        self.log, self.sensor = log, sensor
        self.rate, self.range = SENSORS[sensor]["rate_hz"], SENSORS[sensor]["range_g"]
        self.SCALE = None
        self.lock = threading.Lock()
        self.chunks = deque()               # (先頭のサンプル番号, int32 配列 N×3)
        self.reads = deque()                # (その時点までのサンプル数, 時刻[epoch])
        self.total = 0
        self.overflow = deque()             # FIFO 溢れが起きた時刻
        self.errors = 0
        self.running = True

    def start(self):
        if self.sensor == "adxl355":
            from adxl355 import RANGE_CODE
            self.SCALE = RANGE_CODE[self.range][1]
        else:
            from adxl345 import SCALE_G_PER_LSB
            self.SCALE = SCALE_G_PER_LSB
        self.mono0, self.wall0 = time.monotonic(), time.time()
        self.q = self.mp.Queue()
        self.stop_ev = self.mp.Event()
        self.proc = self.mp.Process(target=reader_process, args=(self.sensor, self.q, self.stop_ev, self.wall0, self.mono0), daemon=True)
        self.proc.start()
        self.th = threading.Thread(target=self._drain, daemon=True)
        self.th.start()

    def now(self):
        return self.wall0 + (time.monotonic() - self.mono0)

    def _drain(self):
        import queue as _q
        while self.running or self.proc.is_alive():
            try:
                msg = self.q.get(timeout=0.5)
            except _q.Empty:
                if not self.proc.is_alive():
                    break
                continue
            if msg[0] == "data":
                _, arr, reads, ovs = msg
                with self.lock:
                    self.chunks.append((self.total, arr))
                    base = self.total
                    self.total += len(arr)
                    # 読み取り側のサンプル番号は通し番号なので、そのまま使える
                    self.reads.extend(reads)
                    self.overflow.extend(ovs)
            elif msg[0] == "err":
                self.errors += 1
                self.log(msg[1])
            elif msg[0] == "end":
                break

    def get(self, t_from, t_to):
        """時刻 t_from〜t_to のサンプルを (時刻の配列, 生の値の配列, 推定レート, 溢れ回数) で返す"""
        with self.lock:
            reads = [r for r in self.reads if r[1] >= t_from - 30]
            chunks = list(self.chunks)
            ovs = [o for o in self.overflow if t_from <= o < t_to]
        if len(reads) < 10:
            return np.array([]), np.zeros((0, 3)), float(self.rate), len(ovs)
        r = np.array(reads, float)
        slope, icpt = np.polyfit(r[:, 0], r[:, 1] - r[0, 1], 1)    # サンプル番号 → 時刻（時計のずれを補正）
        base = r[0, 1]
        i_from = int(math.floor((t_from - base - icpt) / slope))
        i_to = int(math.ceil((t_to - base - icpt) / slope))
        parts = []
        for st, arr in chunks:
            en = st + len(arr)
            if en <= i_from or st >= i_to:
                continue
            a, b = max(i_from, st), min(i_to, en)
            parts.append((a, arr[a - st: b - st]))
        if not parts:
            return np.array([]), np.zeros((0, 3)), 1 / slope, len(ovs)
        idx0 = parts[0][0]
        raw = np.concatenate([p[1] for p in parts])
        t = base + icpt + slope * np.arange(idx0, idx0 + len(raw))
        return t, raw, 1 / slope, len(ovs)

    def trim(self, t_keep):
        """t_keep より前のデータを捨てる（メモリの節約）"""
        with self.lock:
            while self.reads and self.reads[0][1] < t_keep - 60:
                self.reads.popleft()
            while self.overflow and self.overflow[0] < t_keep - 60:
                self.overflow.popleft()
            if not self.reads:
                return
            keep_idx = self.reads[0][0] - 2000
            while self.chunks and self.chunks[0][0] + len(self.chunks[0][1]) < keep_idx:
                self.chunks.popleft()

    def stop(self):
        self.running = False
        self.stop_ev.set()
        self.proc.join(timeout=5)
        self.th.join(timeout=3)
        if self.proc.is_alive():
            self.proc.terminate()


# ======================================================================
# 補助
# ======================================================================
def load_state():
    if not os.path.exists(STATE):
        return None
    with open(STATE, encoding="utf-8") as f:
        return json.load(f)


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except (OSError, TypeError):
        return False


def ntp_synced():
    try:
        out = subprocess.run(["timedatectl", "show", "-p", "NTPSynchronized", "--value"], capture_output=True, text=True, timeout=5)
        return out.stdout.strip() == "yes"
    except Exception:
        return None


def record(sec, sensor="adxl345"):
    """指定秒数だけ記録し、(時刻, g の配列, 実際の計測回数, FIFO溢れ) を返す"""
    acc, ok, rate, rng, scale = open_sensor(sensor)
    if not ok:
        raise SystemExit("センサが見つかりません（配線と、adxl345 は i2cdetect -y 1、adxl355 は adxl355_check.py で確認）")
    acc.setup(rate_hz=rate, range_g=rng, use_fifo=True)
    acc.read_fifo()
    samples, reads, ov = [], [], 0
    t0 = time.monotonic()
    while time.monotonic() - t0 < sec:
        s, o = acc.read_fifo(); ov += o
        if s:
            samples.extend(s); reads.append((len(samples) - 1, time.monotonic() - t0))
        time.sleep(0.002)
    acc.close()
    xyz = np.array(samples, float) * scale
    r = np.array(reads)
    slope, icpt = np.polyfit(r[:, 0], r[:, 1], 1)
    return icpt + slope * np.arange(len(xyz)), xyz, 1 / slope, ov


def quiet_stats(t, xyz, fs, ov):
    """静止状態から、閾値・ノイズ・重力の向き・閾値の自動調整の基準を求める"""
    hp, mag, env = preprocess(xyz, fs)
    m = np.arange(len(mag)) > int(0.3 * fs)
    g = xyz[m].mean(axis=0)
    return {"threshold_g": float(env[m].mean() + CFG["k"] * env[m].std()),
            "noise_mg": float(np.sqrt((mag[m] ** 2).mean()) * 1000),
            "floor_ref_g": float(np.percentile(env[m], CFG["loud_floor_pct"])),
            "gravity": [float(v) for v in g], "gravity_g": float(np.linalg.norm(g)),
            "effective_rate_hz": float(fs), "fifo_overflow": int(ov)}


def quiet_measure(sec, sensor="adxl345"):
    return quiet_stats(*record(sec, sensor))


def typing_reference(t, xyz, fs, th):
    """普段どおりのタイピングから、打鍵の閾値・大きさの上限・周波数の重心の範囲の基準を求める
    th は静止時から決めた閾値。打鍵の閾値は「強い振動の大きさの中央値 × key_th_ratio」とし、th より小さくはしない（v0.4）。
    ADXL355 のようにノイズが小さいセンサでは、静止時の閾値（約2 mg）だと、トラックパッド操作などの弱い揺れまで数えてしまうため"""
    hp, mag, env = preprocess(xyz, fs)
    onsets = detect(t, env, th)
    peaks = np.array([f[0] for f in event_features(hp, mag, fs, onsets)])
    strong = peaks[peaks > CFG["strong_mult"] * th] if len(peaks) else peaks
    key_th = th
    if len(strong) >= CFG["min_strong_events"]:
        key_th = max(th, float(np.median(strong)) * CFG["key_th_ratio"])
    onsets = detect(t, env, key_th)
    feats = event_features(hp, mag, fs, onsets)
    peaks = np.array([f[0] for f in feats])
    cens = np.array([f[1] for f in feats if np.isfinite(f[1])])
    ref = {"ref_events": len(onsets), "noise_threshold_g": float(th), "threshold_g": float(key_th),
           "strong_events": int(len(strong)), "detect_version": DETECT_VERSION}
    if len(onsets) >= CFG["min_ref_events"] and len(cens) >= CFG["min_ref_events"]:
        ref["amp_max_g"] = float(np.percentile(peaks, 99) * CFG["amp_limit_mult"])
        ref["centroid_lo_hz"] = float(np.percentile(cens, 2.5) * (1 - CFG["freq_range_margin"]))
        ref["centroid_hi_hz"] = float(np.percentile(cens, 97.5) * (1 + CFG["freq_range_margin"]))
        ref["peak_median_g"] = float(np.median(peaks))
    else:                                           # 打鍵が少なすぎるときは、大きさの上限と周波数の範囲による除去は使わない
        ref["amp_max_g"] = None; ref["centroid_lo_hz"] = None; ref["centroid_hi_hz"] = None
    return ref


REFERENCE_KEYS = ("threshold_g", "noise_threshold_g", "noise_mg", "floor_ref_g", "gravity", "amp_max_g", "centroid_lo_hz", "centroid_hi_hz")


def load_reference(path):
    """環境の基準(data-hub-2 が、直近の使える準備の中央値から作った JSON)を読む。読めない・足りない項目があるときは None（従来どおり、毎回準備する）"""
    try:
        with open(path, encoding="utf-8") as f:
            ref = json.load(f)
    except (OSError, ValueError):
        print(f"  ⚠ 環境の基準を読めません（{path}）。従来どおり、タイピングの準備をします")
        return None
    if str(ref.get("detect_version", "")) != DETECT_VERSION:
        print(f"  ⚠ 環境の基準は、前の版の数え方（{ref.get('detect_version') or '0.3'}）で作られています。従来どおり、タイピングの準備をします")
        return None
    missing = [k for k in REFERENCE_KEYS if ref.get(k) is None]
    if missing:
        print(f"  ⚠ 環境の基準に足りない項目があります（{', '.join(missing)}）。従来どおり、タイピングの準備をします")
        return None
    return ref


def check_against_reference(q, ref):
    """静止の測定 q が、環境の基準 ref と近いか。(近いか, 違うときの理由) を返す。ノイズは割合、傾きは角度で見る"""
    problems = []
    if abs(q["noise_mg"] - ref["noise_mg"]) > CFG["ref_noise_tol"] * ref["noise_mg"]:
        problems.append(f"静止時ノイズ {q['noise_mg']:.1f} mg（基準 {ref['noise_mg']:.1f} mg）")
    now, base = np.array(q["gravity"], float), np.array(ref["gravity"], float)
    cos = float(np.dot(now, base) / (np.linalg.norm(now) * np.linalg.norm(base)))
    angle = math.degrees(math.acos(max(-1.0, min(1.0, cos))))
    if angle > CFG["ref_gravity_deg"]:
        problems.append(f"傾き {angle:.1f}° ずれ（許容 {CFG['ref_gravity_deg']:g}°）")
    return (not problems, "、".join(problems))


def calibration_from_reference(q, ref):
    """基準を使うときの、計測に渡す calibration。閾値・タイピングの基準は環境の基準、ノイズ・レートは今回の静止の測定のもの"""
    calib = {k: ref[k] for k in ("threshold_g", "noise_threshold_g", "floor_ref_g", "gravity", "gravity_g", "amp_max_g", "centroid_lo_hz", "centroid_hi_hz",
                                 "peak_median_g", "detect_version", "tuned") if k in ref}
    calib.update(noise_mg=q["noise_mg"], effective_rate_hz=q["effective_rate_hz"], fifo_overflow=q["fifo_overflow"],
                 from_reference=True, reference_based_on=ref.get("based_on"), ref_events=None)
    return calib


def release_flags(times):
    """各打鍵が「離したときの振動」か（True = 除く）。times は打鍵として残す候補の時刻（昇順）
    直前の打鍵から release_near_sec 以内で、そのあとに release_quiet_sec 以上の休みがあるもの（続いた打鍵の、最後のキーを離したとき）。
    続けて打っている途中は、離したときの揺れが次のキーと重なるので、数えすぎにならない。
    12/20 の確認：ゆっくり50回 182% → 102%、寿司打 114% → 103%（v0.4-3 の「前後とも休み」では、寿司打は 113% のままだった）。
    離したときの揺れが閾値に届かなかった場合は、最後の本当の打鍵を除いてしまう（寿司打で、答えより少なくはならなかった）"""
    near, quiet = CFG["release_near_sec"], CFG["release_quiet_sec"]
    out = [False] * len(times)
    for i in range(1, len(times)):
        after = times[i + 1] - times[i] if i + 1 < len(times) else np.inf
        out[i] = bool(times[i] - times[i - 1] < near and after >= quiet)
    return out


def noise_flags(t, env, onsets, feats, fs, calib):
    """各振動について、ノイズ除去に引っかかったかを返す
    amplitude = 大きさの上限を超えた、frequency = 周波数の重心が範囲外、loud = 周りがうるさく閾値を上げた結果、閾値に届かない
    （空の文字列 = 打鍵として残す）"""
    th, floor_ref = calib.get("noise_threshold_g", calib["threshold_g"]), calib.get("floor_ref_g")
    amp_max, c_lo, c_hi = calib.get("amp_max_g"), calib.get("centroid_lo_hz"), calib.get("centroid_hi_hz")
    # v0.4：周りの揺れは「打鍵の直後（揺れが残っている0.25秒）」を除いて測る。比べる閾値は静止時から決めた閾値
    # （ADXL355 では、続けて打つと打鍵の揺れそのものを「周りの揺れ」と見なし、打鍵を大量に除いていたため）
    quiet = np.ones(len(env), bool)
    for i in onsets:
        quiet[i: i + int(0.25 * fs)] = False
    out = []
    for i, (pk, cen, _) in zip(onsets, feats):
        rej = []
        if amp_max is not None and pk > amp_max:
            rej.append("amplitude")
        if c_lo is not None and np.isfinite(cen) and not (c_lo <= cen <= c_hi):
            rej.append("frequency")
        if floor_ref:
            lo = max(0, i - int(fs))
            if i - lo > 10:
                seg = env[lo:i][quiet[lo:i]]
                ratio = float(np.percentile(seg, CFG["loud_floor_pct"])) / floor_ref if len(seg) > 0.2 * fs else 0.0
                if ratio > CFG["loud_gate"] and pk < th * ratio:
                    rej.append("loud")
        out.append(";".join(rej))
    return out


def check_window_settings() -> None:
    """窓の長さと、ずらす間隔の組を検査する(ずらす間隔は、0 より大きく、窓の長さ以下)"""
    window, hop = CFG["window_sec"], CFG["window_hop_sec"]
    if not 0 < hop <= window:
        raise SystemExit(f"窓をずらす間隔(COLLECT_HOP_SEC={hop:g})は、0 より大きく、窓の長さ({window:g}秒)以下にしてください")


def ensure_header(path, cols):
    """既存の CSV の列が今の版と違うとき（古い版で作ったファイル）、名前を変えて残し、新しいファイルにする"""
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            head = fh.readline().strip().split(",")
        if head != cols:
            base, ext = os.path.splitext(path)
            os.rename(path, f"{base}_old_{datetime.now().strftime('%H%M%S')}{ext}")
    return not os.path.exists(path)


# ======================================================================
# コマンド：check
# ======================================================================
def cmd_check(a):
    print("=== 点検 ===")
    st = load_state()
    if st and alive(st.get("pid")):
        print(f"※ 計測中です（{st['name']}）。check は計測を止めてから行ってください"); return
    sync = ntp_synced()
    print("時刻の同期：", {True: "OK（ネットで合わせ済み）", False: "⚠ 未同期（窓の時刻がずれる可能性。ネットにつないでください）", None: "確認できず"}[sync])
    du = shutil.disk_usage(HERE)
    print(f"空き容量　：{du.free / 1e9:.1f} GB（1日8時間で約0.1GB使います）")
    print(f"\nセンサを貼ったまま、{a.sec:g}秒間 MacBook とセンサに触れないでください…")
    time.sleep(2)
    q = quiet_measure(a.sec, a.sensor)
    print(f"重力　　　：{q['gravity_g']:.2f} g" + ("　OK" if 0.9 < q["gravity_g"] < 1.1 else "　⚠ 1g から大きくずれています"))
    usual = "約1〜4mg" if a.sensor == "adxl355" else "約30mg"
    limit = 8 if a.sensor == "adxl355" else 45
    print(f"静止時ノイズ：{q['noise_mg']:.1f} mg" + (f"　OK（普段は{usual}）" if q["noise_mg"] < limit else f"　⚠ 大きめ（普段は{usual}）。机の揺れ・音楽などがないか確認"))
    print(f"静止時から決めた閾値：{q['threshold_g'] * 1000:.1f} mg（打鍵の閾値は start のときのタイピングで決まります）")
    print(f"実効レート：{q['effective_rate_hz']:.0f} Hz" + ("　※FIFO溢れあり" if q["fifo_overflow"] else ""))


# ======================================================================
# コマンド：start（キャリブレーションをして、裏の計測を起動する）
# ======================================================================
def cmd_start(a):
    st = load_state()
    if st and alive(st.get("pid")):
        print(f"すでに計測中です（{st['name']}、{st['started']} から）。止めるには python3 collect.py stop"); return
    if ntp_synced() is False:
        print("⚠ ラズパイの時刻がネットで合わせられていません。窓の時刻がずれる可能性があります")
    CFG["bandpass_hz"] = list(a.bandpass) if a.bandpass else None
    data_root = os.path.abspath(a.data_dir) if a.data_dir else DATA          # 保存先の置き場(既定は collect-3/data)
    check_window_settings()
    print(f"=== 計測の開始（{a.name}、センサ：{a.sensor}"
          + (f"、検出に使う周波数 {a.bandpass[0]:g}〜{a.bandpass[1]:g}Hz" if a.bandpass else "") + "） ===")
    print(f"キャリブレーション：{CFG['calib_sec']:g}秒間、MacBook とセンサに触れないでください")
    for s in (3, 2, 1):
        print(f"  {s}…", flush=True); time.sleep(1)
    q = quiet_measure(CFG["calib_sec"], a.sensor)
    print(f"  静止時ノイズ {q['noise_mg']:.1f} mg　静止時から決めた閾値 {q['threshold_g'] * 1000:.1f} mg　重力 {q['gravity_g']:.2f} g")
    reference = load_reference(a.reference) if a.reference else None
    if getattr(a, "tuning", False):                     # 閾値決めの寿司打: 閾値はあとで生データから探すので、タイピングの準備はしない
        q["tuning"] = True
        print("  閾値決めの計測です。30秒のタイピングは省きます（このあと寿司打を1ゲームしてください）")
    elif reference is not None and reference.get("tuned"):
        same, why = check_against_reference(q, reference)
        q = calibration_from_reference(q, reference)
        if not same:
            print(f"  ⚠ 閾値を決めたときと違います（{why}）。センサを貼り直した・机を替えたときは、閾値を決め直してください")
        print(f"  環境の閾値を使います（閾値決めの寿司打 {reference.get('based_on', '?')} 回から、{reference['threshold_g'] * 1000:.1f} mg）。30秒のタイピングは省きます")
    elif reference is not None:
        same, why = check_against_reference(q, reference)
        if same:
            q = calibration_from_reference(q, reference)
            print(f"  環境の基準を使います（直近{reference.get('based_on', '?')}回の中央値）。30秒のタイピングは省きます")
        else:
            print(f"  ⚠ 環境の基準と違います（{why}）。今回は、タイピングの準備をします")
    if not q.get("from_reference") and not q.get("tuning"):
        print(f"\n続けて、ノイズ除去の基準を決めます。合図のあと{CFG['calib_typing_sec']:g}秒間、普段どおりに文章を打ってください")
        print("  ※ このターミナルではなく、Mac のメモやテキストエディットなど別のアプリに打ってください")
        for s in (3, 2, 1):
            print(f"  {s}…", flush=True); time.sleep(1)
        print("  ▶ 打ってください", flush=True)
        tt, xx, ff, oo = record(CFG["calib_typing_sec"], a.sensor)
        print("  ■ 終了。手を止めてください")
        try:                                            # 間違ってこのターミナルに打った文字を捨てる（コマンドとして実行されないように）
            import termios
            termios.tcflush(sys.stdin.fileno(), termios.TCIFLUSH)
        except Exception:
            pass
        ref = typing_reference(tt, xx, ff, q["threshold_g"])
        q.update(ref)
        if ref["threshold_g"] > ref["noise_threshold_g"]:
            print(f"  打鍵の閾値：{ref['threshold_g'] * 1000:.1f} mg（強い振動 {ref['strong_events']} 回の大きさから決定。静止時から決めた閾値は {ref['noise_threshold_g'] * 1000:.1f} mg）")
        else:
            print(f"  打鍵の閾値：{ref['threshold_g'] * 1000:.1f} mg（静止時から決めた値。強い振動が {ref['strong_events']} 回と少なかったため）")
        if ref["amp_max_g"] is None:
            print(f"  ⚠ 打鍵が {ref['ref_events']} 回しか検出できなかったため、大きさの上限と周波数の範囲による除去は使わずに計測します（閾値の自動調整は使います）")
        else:
            print(f"  打鍵 {ref['ref_events']} 回から基準を決定：大きさの上限 {ref['amp_max_g'] * 1000:.0f} mg、"
                  f"周波数の重心 {ref['centroid_lo_hz']:.0f}〜{ref['centroid_hi_hz']:.0f} Hz")
    if q["noise_mg"] > (8 if a.sensor == "adxl355" else 45):
        print("  ⚠ ノイズが大きめです。触れていた・机が揺れていた場合は、stop してやり直してください")
    state = {"name": a.name, "data_dir": data_root, "mac": a.mac, "note": a.note, "sensor": a.sensor, "started": datetime.now().astimezone().isoformat(timespec="seconds"),
             "calibration": q, "config": CFG, "version": VERSION}
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    logdir = os.path.join(data_root, a.name)
    os.makedirs(logdir, exist_ok=True)
    out = open(os.path.join(logdir, "process_output.txt"), "a")
    p = subprocess.Popen([sys.executable, os.path.abspath(__file__), "run"], cwd=HERE, stdin=subprocess.DEVNULL,
                         stdout=out, stderr=out, start_new_session=True)
    state["pid"] = p.pid
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    time.sleep(3)
    if p.poll() is not None:
        print(f"⚠ 計測の起動に失敗しました。{os.path.join(logdir, 'process_output.txt')} を確認してください"); return
    print("\n計測を始めました。このまま普段どおり作業してください（SSH を切っても計測は続きます）")
    print("  動作確認：python3 collect.py status　　終了：python3 collect.py stop")


# ======================================================================
# 裏で動く計測本体（start から起動される）
# ======================================================================
def cmd_run(a):
    st = load_state()
    name, calib = st["name"], st["calibration"]
    th = calib["threshold_g"]
    g_ref = np.array(calib["gravity"]); g_ref /= np.linalg.norm(g_ref)
    W, H = CFG["window_sec"], CFG["window_hop_sec"]                 # 窓の長さと、窓をずらす間隔
    check_window_settings()
    data_root = st.get("data_dir") or DATA                          # 保存先の置き場
    stop_flag = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop_flag.set())
    signal.signal(signal.SIGINT, lambda *_: stop_flag.set())
    sys.setswitchinterval(0.001)            # センサを読むスレッドがこまめに動けるようにする
    gc.disable()                            # メモリの片づけによる読み取りの途切れを防ぐ（窓ごとに手動で片づける）

    day_dir = {"path": None}
    logf = {"f": None}

    def dirs(ts):
        d = os.path.join(data_root, name, datetime.fromtimestamp(ts).strftime("%Y-%m-%d"))
        if d != day_dir["path"]:
            os.makedirs(os.path.join(d, "raw"), exist_ok=True)
            day_dir["path"] = d
            if logf["f"]:
                logf["f"].close()
            logf["f"] = open(os.path.join(d, "log.txt"), "a", encoding="utf-8")
            mp = os.path.join(d, "meta.json")
            meta = json.load(open(mp, encoding="utf-8")) if os.path.exists(mp) else {"name": name, "sessions": []}
            meta.update({"mac": st.get("mac", ""), "config": CFG, "version": VERSION,
                         "sensor": {"adxl345": "ADXL345 (GROVE, I2C 400kHz)", "adxl355": "ADXL355 (EVAL-ADXL355-PMDZ, SPI)"}[st.get("sensor", "adxl345")],
                         "position": "MacBook のキーボード奥、ヒンジ側の中央（位置B）",
                         "noise_removal": "大きさの上限（amplitude）・周波数の範囲（frequency）・閾値の自動調整（loud：周りの揺れが静止時の1.5倍以上のとき閾値を上げる）。除いた振動も events.csv に kept=0 として残し、removed_by に理由を書く"})
            if not any(s.get("started") == st["started"] for s in meta["sessions"]):
                meta["sessions"].append({"started": st["started"], "calibration": calib, "note": st.get("note", "")})
            json.dump(meta, open(mp, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
        return d

    def log(msg):
        line = f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} {msg}"
        print(line, flush=True)
        if logf["f"]:
            logf["f"].write(line + "\n"); logf["f"].flush()

    sensor = st.get("sensor", "adxl345")
    CFG["rate_hz"], CFG["range_g"] = SENSORS[sensor]["rate_hz"], SENSORS[sensor]["range_g"]
    CFG["bandpass_hz"] = st.get("config", {}).get("bandpass_hz")      # 開始時と同じ前処理にする
    reader = Reader(log, sensor)
    reader.start()
    dirs(reader.now())
    log(f"計測開始（{name}、センサ {sensor}、閾値 {th * 1000:.0f} mg、静止時ノイズ {calib['noise_mg']:.1f} mg、読み取りは別プロセス）")
    t_start = reader.now()
    ws = t_start                                        # 今の窓の開始（計測の開始時刻から。時計の区切りには合わせない。窓は ws から W 秒）
    # 窓の数え始め(status が、次の窓の保存時刻を出すのに使う)。状態ファイルは、親(start)も書く(pid)ので、書く直前に読み直して、1項目だけ足す
    latest = load_state() or st
    latest["measure_start_epoch"] = t_start
    with open(STATE, "w", encoding="utf-8") as state_file:
        json.dump(latest, state_file, ensure_ascii=False, indent=2)

    def process(ws, we, final=False):
        t_need = min(we + 1.0, reader.now()) if final else we + 1.0
        t, raw, fs, n_ov = reader.get(ws - 1.0, t_need)
        d = dirs(ws)
        x0 = datetime.fromtimestamp(ws)
        row = {"window_start": x0.astimezone().isoformat(timespec="seconds"),
               "window_end": datetime.fromtimestamp(we).astimezone().isoformat(timespec="seconds"),
               "fifo_overflow": n_ov, "threshold_mg": round(th * 1000, 1)}
        inw = (t >= ws) & (t < we) if len(t) else np.array([], bool)
        n_in = int(inw.sum())
        covered = (min(we, t[-1]) - max(ws, t[0])) if n_in else 0.0
        row.update({"coverage": round(max(0.0, covered) / W, 4), "samples": n_in,
                    "expected_samples": int(round(calib["effective_rate_hz"] * max(0.0, covered))),
                    "received_ratio": round(n_in / (calib["effective_rate_hz"] * covered), 4) if covered > 0 else ""})
        if n_in < 100:
            for c in WIN_COLS:
                row.setdefault(c, "")
            row.update({"n_events": 0, "coverage": row["coverage"]})
            write_window(d, row)
            return row
        xyz = raw.astype(float) * reader.SCALE
        hp, mag, env = preprocess(xyz, fs)
        onsets_all = detect(t, env, th)
        det = [i for i in onsets_all if ws <= t[i] < we]          # 閾値で検出したすべての振動
        det_feats = event_features(hp, mag, fs, det)
        flags = noise_flags(t, env, det, det_feats, fs, calib)    # ノイズ除去の対策に引っかかったか
        # 離したときの振動（v0.4-4）。窓の外の前後の振動も、休みの判定に使う（窓の外は、ノイズ除去の前の検出で代用）
        flag_of = dict(zip(det, flags))
        cand = [i for i in onsets_all if not flag_of.get(i)]
        rel = dict(zip(cand, release_flags([t[i] for i in cand])))
        flags = [fl if fl or not rel.get(i) else "release" for i, fl in zip(det, flags)]
        keep = [k for k, fl in enumerate(flags) if not fl]
        onsets = [det[k] for k in keep]
        feats = [det_feats[k] for k in keep]
        times = t[onsets] if onsets else np.array([])
        wf, ids_keep = window_features(times, feats, covered if covered > 0 else W)
        row.update(wf)
        row["n_detected"] = len(det)
        for fk in ("amplitude", "frequency", "loud"):
            row[f"n_removed_{fk}"] = sum(1 for fl in flags if fk in fl.split(";"))
        row["n_weak"] = int(sum(1 for f in feats if f[0] < CFG["weak_ratio"] * th))
        ids = np.full(len(det), -1, int)
        for k, sid in zip(keep, ids_keep):
            ids[k] = sid
        # 打っていない時間の静止時ノイズ（打鍵の前後0.3秒を除く）
        quiet = inw.copy()
        for i in onsets_all:
            quiet &= ~((t >= t[i] - 0.3) & (t <= t[i] + 0.3))
        row["quiet_noise_mg"] = round(float(np.sqrt((mag[quiet] ** 2).mean()) * 1000), 2) if quiet.sum() > fs else ""
        # 傾きの変化（キャリブレーション時の重力の向きとの最大の角度）
        gl = np.column_stack([moving_mean(xyz[:, i], 0.5 * fs) for i in range(3)])[inw][:: max(1, int(fs // 10))]
        cosv = (gl @ g_ref) / np.maximum(np.linalg.norm(gl, axis=1), 1e-9)
        row["tilt_change_deg"] = round(float(np.degrees(np.arccos(np.clip(cosv, -1, 1))).max()), 2) if len(gl) else ""
        write_window(d, row)
        # 打鍵ごとのデータ
        ep = os.path.join(d, "events.csv")
        new = ensure_header(ep, EV_COLS)
        with open(ep, "a", newline="") as f:
            w = csv.writer(f)
            if new:
                w.writerow(EV_COLS)
            for (pk, cen, low), i_on, sid, fl in zip(det_feats, det, ids, flags):
                if t[i_on] >= ws + H:                   # 窓の後半の打鍵は、次の窓の前半として書かれる(二重に書かない)
                    continue
                w.writerow([datetime.fromtimestamp(t[i_on]).astimezone().isoformat(timespec="milliseconds"), row["window_start"],
                            f"{pk:.5f}", "" if np.isnan(cen) else f"{cen:.2f}", "" if np.isnan(low) else f"{low:.4f}",
                            int(sid) if sid >= 0 else "", 0 if fl else 1, fl])
        # 生データ（窓の前半＝ずらす間隔の区間だけを、圧縮して保存。窓は重なるので、後半は次の窓が保存する）
        chunk = (t >= ws) & (t < min(we, ws + H))
        if chunk.any():
            np.savez_compressed(os.path.join(d, "raw", x0.strftime("%H%M%S") + ".npz"),
                                t0=t[chunk][0], t_rel=(t[chunk] - t[chunk][0]).astype(np.float32), xyz=raw[chunk],
                                scale_g_per_lsb=reader.SCALE, rate_hz=fs)
        return row

    def write_window(d, row):
        p = os.path.join(d, "windows.csv")
        new = ensure_header(p, WIN_COLS)
        with open(p, "a", newline="") as f:
            w = csv.DictWriter(f, fieldnames=WIN_COLS, extrasaction="ignore")
            if new:
                w.writeheader()
            w.writerow({c: row.get(c, "") for c in WIN_COLS})

    last_summary = ""
    try:
        while not stop_flag.is_set():
            time.sleep(0.5)
            we = ws + W
            if reader.now() >= we + 1.0:
                try:
                    row = process(ws, we)
                    last_summary = (f"{row['window_start'][11:19]}〜 打鍵 {row.get('n_events', 0)} 回　速さ {row.get('speed', '')}　"
                                    f"強さ {row.get('strength_median_g', '')} g　受信率 {row.get('received_ratio', '')}")
                    log("窓を保存：" + last_summary)
                    if row.get("fifo_overflow"):
                        log(f"⚠ FIFO溢れ {row['fifo_overflow']} 回")
                    if row.get("tilt_change_deg") not in ("", None) and row["tilt_change_deg"] > 5:
                        log(f"⚠ 重力の向きが {row['tilt_change_deg']} 度変化（センサのずれ・本体の移動の可能性）")
                except Exception as e:
                    log(f"⚠ 窓の処理でエラー：{type(e).__name__}: {e}")
                ws += H                         # 次の窓へ(H だけずらす。窓は、前の窓と重なる)
                reader.trim(ws)
                gc.collect()
    finally:
        pending = ws                            # 途中の窓は、複数ある(ずらす間隔ごとに始まっている)。全部、途中まで保存する
        while pending < reader.now():
            try:
                row = process(pending, min(pending + W, reader.now()), final=True)         # 最後の窓は、止めた時刻で終わる
                log("途中の窓を保存：" + f"{row['window_start'][11:19]}〜 打鍵 {row.get('n_events', 0)} 回")
            except Exception as e:
                log(f"⚠ 途中の窓の保存でエラー：{e}")
            pending += H
        reader.stop()
        log(f"計測終了（読み取りエラー {reader.errors} 回）")
        st2 = load_state()
        if st2 and st2.get("pid") == os.getpid():
            st2["pid"] = None; st2["stopped"] = datetime.now().astimezone().isoformat(timespec="seconds")
            json.dump(st2, open(STATE, "w", encoding="utf-8"), ensure_ascii=False, indent=2)


# ======================================================================
# コマンド：status / stop / export
# ======================================================================
def cmd_status(a):
    st = load_state()
    if not st:
        print("まだ一度も計測していません"); return
    run = alive(st.get("pid"))
    print(f"状態　　：{'計測中' if run else '停止中'}（{st['name']}、開始 {st['started']}" + ("" if run else f"、終了 {st.get('stopped', '不明')}") + "）")
    days = sorted(glob_dirs(os.path.join(st.get("data_dir") or DATA, st["name"])))
    if days:
        d = days[-1]
        wp = os.path.join(d, "windows.csv")
        if os.path.exists(wp):
            rows = list(csv.DictReader(open(wp, encoding="utf-8")))
            print(f"今日の窓：{len(rows)} 個　（{os.path.basename(d)}）")
            for r in rows[-3:]:
                print(f"  {r['window_start'][11:19]}〜　打鍵 {r['n_events'] or 0:>4} 回　速さ {r['speed'] or '-':>7}　強さ {r['strength_median_g'] or '-':>8} g"
                      f"　受信率 {r['received_ratio'] or '-'}　溢れ {r['fifo_overflow'] or 0}")
        size = sum(os.path.getsize(os.path.join(dp, f)) for dp, _, fs in os.walk(d) for f in fs)
        print(f"今日のデータ量：{size / 1e6:.1f} MB")
        lp = os.path.join(d, "log.txt")
        if os.path.exists(lp):
            warns = [l.strip() for l in open(lp, encoding="utf-8") if "⚠" in l]
            if warns:
                print("最近の警告：")
                for w in warns[-3:]:
                    print("  " + w)
    if run:
        now = time.time(); hop = CFG["window_hop_sec"]
        origin = st.get("measure_start_epoch") or now                                                       # 窓の数え始め(計測の開始時刻)
        nxt = origin + max(0, math.ceil((now - 1.0 - origin - CFG["window_sec"]) / hop)) * hop + CFG["window_sec"]   # 次に終わる窓の終わり
        print(f"次の窓の保存：{datetime.fromtimestamp(nxt + 1).strftime('%H:%M:%S')} ごろ（窓 {CFG['window_sec']:g}秒" + ("" if hop == CFG["window_sec"] else f"を、{hop:g}秒ごとにずらして切る") + "）")


def glob_dirs(p):
    return [os.path.join(p, d) for d in os.listdir(p) if os.path.isdir(os.path.join(p, d)) and d[:4].isdigit()] if os.path.isdir(p) else []


def cmd_stop(a):
    st = load_state()
    if not st or not alive(st.get("pid")):
        print("計測は動いていません"); return
    os.kill(st["pid"], signal.SIGTERM)
    print("止めています（途中の窓を保存中）…", flush=True)
    for _ in range(40):
        if not alive(st["pid"]):
            print("計測を止めました"); return
        time.sleep(0.5)
    print("⚠ 止まりませんでした。もう一度 stop を実行してください")


def cmd_export(a):
    st = load_state()
    name = a.name or (st and st["name"])
    if not name:
        raise SystemExit("--name を指定してください")
    data_root = a.data_dir or (st and st.get("data_dir")) or DATA
    base = os.path.join(data_root, name)
    days = sorted(glob_dirs(base))
    if a.date:
        days = [d for d in days if os.path.basename(d) == a.date]
    if not days:
        raise SystemExit("まとめるデータがありません")
    suffix = "_noraw" if a.no_raw else ""
    out = os.path.join(HERE, f"export_{name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}{suffix}.zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        for d in days:
            for dp, _, fs in os.walk(d):
                if a.no_raw and os.path.basename(dp) == "raw":
                    continue
                for f in fs:
                    full = os.path.join(dp, f)
                    z.write(full, os.path.relpath(full, data_root))
    print(f"作成しました：{out}（{os.path.getsize(out) / 1e6:.1f} MB、{len(days)} 日分）")
    print(f"Mac に持ってくる（Mac のターミナルで）：/usr/bin/scp <ユーザー名>@<ラズパイのIP>:{out} ~/Desktop/")


# ======================================================================
# ======================================================================
# コマンド：tune（環境の閾値を、閾値決めの寿司打から探す）
# ======================================================================
TUNE_GRID_MG = (2.0, 10.0, 0.25)       # 粗く探す範囲（mg）。一番よいところの前後を 0.05 mg 刻みで探し直す
TUNE_TOLERANCE = 0.10                  # 全部の回が、答えの ±10% に入れば「合っている」


def _tune_load_game(data_dir, name, game):
    """1回分の生データ（窓ごとの raw/*.npz をつなぐ）と、その回の静止の結果（meta.json）"""
    t0, t1 = datetime.fromisoformat(game["started"]).timestamp(), datetime.fromisoformat(game["ended"]).timestamp()
    ts, xs, calib = [], [], None
    for day in sorted(glob_dirs(os.path.join(data_dir, name))):
        for f in sorted(os.listdir(os.path.join(day, "raw")) if os.path.isdir(os.path.join(day, "raw")) else []):
            z = np.load(os.path.join(day, "raw", f), allow_pickle=False)
            t = float(z["t0"]) + z["t_rel"].astype(np.float64)
            if t[-1] >= t0 and t[0] <= t1 + 5:
                ts.append(t); xs.append(z["xyz"] * float(z["scale_g_per_lsb"]))
        mp = os.path.join(day, "meta.json")
        if os.path.exists(mp):
            for sess in json.load(open(mp, encoding="utf-8")).get("sessions", []):
                if datetime.fromisoformat(sess["started"]).timestamp() <= t1:
                    if calib is None or sess["started"] > calib[0]:
                        calib = (sess["started"], sess["calibration"])
    if not ts or calib is None:
        return None
    order = np.argsort([t[0] for t in ts])
    t = np.concatenate([ts[i] for i in order]); xyz = np.concatenate([xs[i] for i in order])
    fs = 1.0 / np.median(np.diff(t))
    hp, mag, env = preprocess(xyz, fs)
    return {"id": game.get("id"), "answer": int(game["answer"]), "t": t, "hp": hp, "mag": mag, "env": env, "fs": fs,
            "from": t0, "to": t1 + 5, "calib": calib[1]}


def _tune_count(g, th, ranges):
    """閾値 th で数えたときの、打鍵として残す振動（計測と同じ：ノイズ除去 → 離したときの振動を除く）"""
    t, env, fs = g["t"], g["env"], g["fs"]
    on = detect(t, env, th)
    feats = event_features(g["hp"], g["mag"], fs, on)
    cal = dict(g["calib"]); cal.update(ranges)
    cal["noise_threshold_g"] = min(cal.get("noise_threshold_g", th), th)
    flags = noise_flags(t, env, on, feats, fs, cal)
    cand = [(i, f) for i, f, fl in zip(on, feats, flags) if not fl]
    rel = release_flags([t[i] for i, _ in cand])
    return [(t[i], f) for (i, f), r in zip(cand, rel) if not r and g["from"] <= t[i] <= g["to"]]


def _tune_search(games, ranges):
    """答えとの比の対数の二乗和が一番小さい閾値（どの回も同じくらい合うように）"""
    def score(th):
        return sum(math.log(max(len(_tune_count(g, th, ranges)), 1) / g["answer"]) ** 2 for g in games)
    lo, hi, step = TUNE_GRID_MG
    coarse = min(np.arange(lo, hi + 1e-9, step), key=lambda mg: score(mg / 1000))
    fine = min(np.arange(max(lo, coarse - step), coarse + step + 1e-9, 0.05), key=lambda mg: score(mg / 1000))
    return float(fine) / 1000


def cmd_tune(a):
    """閾値決めの寿司打（答えの打鍵数つき）の生データを、閾値を変えて数え直し、答えに一番合う閾値と、ノイズ除去の範囲を決める"""
    req = json.load(open(a.input, encoding="utf-8"))
    games = [g for g in (_tune_load_game(req["data_dir"], req["name"], game) for game in req["games"]) if g is not None]
    missing = [game.get("id") for game in req["games"] if not any(g["id"] == game.get("id") for g in games)]
    if not games:
        print(json.dumps({"ok": False, "reason": "生データが見つかりませんでした", "missing": missing}, ensure_ascii=False)); return
    # 1. ノイズ除去の範囲を使わずに探す → 2. その閾値で残した振動から、範囲を決める → 3. 範囲を入れて、探し直す
    th = _tune_search(games, {})
    kept = [f for g in games for _, f in _tune_count(g, th, {})]
    peaks = np.array([f[0] for f in kept]); cens = np.array([f[1] for f in kept if np.isfinite(f[1])])
    ranges = {}
    if len(kept) >= CFG["min_ref_events"] and len(cens) >= CFG["min_ref_events"]:
        ranges = {"amp_max_g": float(np.percentile(peaks, 99) * CFG["amp_limit_mult"]),
                  "centroid_lo_hz": float(np.percentile(cens, 2.5) * (1 - CFG["freq_range_margin"])),
                  "centroid_hi_hz": float(np.percentile(cens, 97.5) * (1 + CFG["freq_range_margin"]))}
        th = _tune_search(games, ranges)
    results = []
    for g in games:
        n = len(_tune_count(g, th, ranges))
        results.append({"id": g["id"], "answer": g["answer"], "counted": n, "ratio": round(n / g["answer"], 4)})
    cals = [g["calib"] for g in games]
    med = lambda key: float(np.median([c[key] for c in cals]))
    gravity = [float(np.median([c["gravity"][k] for c in cals])) for k in range(3)]
    reference = {"threshold_g": th, "noise_threshold_g": min(med("threshold_g"), th), "noise_mg": med("noise_mg"), "floor_ref_g": med("floor_ref_g"),
                 "effective_rate_hz": med("effective_rate_hz"), "gravity": gravity, "gravity_g": float(np.linalg.norm(gravity)),
                 "amp_max_g": ranges.get("amp_max_g"), "centroid_lo_hz": ranges.get("centroid_lo_hz"), "centroid_hi_hz": ranges.get("centroid_hi_hz"),
                 "peak_median_g": float(np.median(peaks)) if len(peaks) else None,
                 "detect_version": DETECT_VERSION, "tuned": True, "based_on": len(games)}
    print(json.dumps({"ok": True, "threshold_mg": round(th * 1000, 2), "within": all(abs(r["ratio"] - 1) <= TUNE_TOLERANCE for r in results),
                      "tolerance": TUNE_TOLERANCE, "games": results, "missing": missing, "reference": reference, "version": VERSION}, ensure_ascii=False))


def main():
    p = argparse.ArgumentParser(description="打鍵データ収集プログラム（試験版）")
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check", help="センサと環境の点検"); c.add_argument("--sec", type=float, default=5)
    c.add_argument("--sensor", choices=list(SENSORS), default="adxl345", help="使うセンサ（adxl345 / adxl355）")
    s = sub.add_parser("start", help="計測を始める")
    s.add_argument("--name", required=True, help="名前（例：kanato）")
    s.add_argument("--mac", default="", help="MacBook の機種（例：MacBook Air M2 13インチ）")
    s.add_argument("--note", default="", help="メモ")
    s.add_argument("--data-dir", default="", help="保存先の置き場（既定：collect-3/data。この下に <名前>/<日付>/ ができる）")
    s.add_argument("--sensor", choices=list(SENSORS), default="adxl345", help="使うセンサ（adxl345 / adxl355）")
    s.add_argument("--reference", default="", help="環境の基準の JSON（data-hub-2 が渡す）。静止の短い確認が基準に近ければ、30秒のタイピングを省く")
    s.add_argument("--bandpass", type=float, nargs=2, metavar=("LO", "HI"), help="検出に使う周波数を絞る（例：--bandpass 40 220）。省略時は絞らない")
    s.add_argument("--tuning", action="store_true", help="閾値決めの計測（data-hub-2 が使う）。静止5秒だけ測り、タイピングの準備はしない")
    tu = sub.add_parser("tune", help="閾値決めの計測の生データから、答えの打鍵数に合う閾値を探す（data-hub-2 が使う。結果は JSON）")
    tu.add_argument("--input", required=True, help="JSON：{data_dir, name, games: [{id, started, ended, answer}]}")
    sub.add_parser("status", help="動作状況")
    sub.add_parser("stop", help="計測を止める")
    e = sub.add_parser("export", help="zip にまとめる")
    e.add_argument("--data-dir", default="", help="保存先の置き場（省略時は、直近の計測の保存先）")
    e.add_argument("--name"); e.add_argument("--date", help="日付（例：2026-11-25）"); e.add_argument("--no-raw", action="store_true")
    sub.add_parser("run", help="（start から自動で使われる。直接は使わない）")
    a = p.parse_args()
    {"check": cmd_check, "start": cmd_start, "status": cmd_status, "stop": cmd_stop, "export": cmd_export, "run": cmd_run, "tune": cmd_tune}[a.cmd](a)


if __name__ == "__main__":
    main()
