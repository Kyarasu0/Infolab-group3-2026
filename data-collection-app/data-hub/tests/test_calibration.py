"""計測の準備（キャリブレーション）の合図を、collect のログから読み取るテスト"""
import subprocess
import sys
import time

import calibration

# 12/6 に林の Raspberry Pi で実際に出たログ（collect.py start の出力）
LOW = """=== 計測の開始（hayashi、センサ：adxl345） ===
キャリブレーション：5秒間、MacBook とセンサに触れないでください
  3…
  2…
  1…
  静止時ノイズ 34.5 mg　閾値 169 mg　重力 1.01 g

続けて、ノイズ除去の基準を決めます。合図のあと30秒間、普段どおりに文章を打ってください
  ※ このターミナルではなく、Mac のメモやテキストエディットなど別のアプリに打ってください
  3…
  2…
  1…
  ▶ 打ってください
  ■ 終了。手を止めてください
  ⚠ 打鍵が 5 回しか検出できなかったため、大きさの上限と周波数の範囲による除去は使わずに計測します（閾値の自動調整は使います）

計測を始めました。このまま普段どおり作業してください（SSH を切っても計測は続きます）
"""
OK = LOW.replace("  ⚠ 打鍵が 5 回しか検出できなかったため、大きさの上限と周波数の範囲による除去は使わずに計測します（閾値の自動調整は使います）",
                 "  打鍵 51 回から基準を決定：大きさの上限 833 mg、周波数の重心 154〜314 Hz")


def replay(user, text):
    calibration.mark_preparing(user)
    seen = [calibration.status(user)["phase"]]
    for line in text.splitlines():
        calibration.apply_line(user, line)
        phase = calibration.status(user)["phase"]
        if phase != seen[-1]:
            seen.append(phase)
    return seen


def test_成功したときの段階の進み方():
    assert replay("calib_ok", OK) == ["preparing", "quiet", "typing_soon", "typing", "analyzing", "ok"]
    assert calibration.status("calib_ok")["events"] == 51


def test_打鍵が少なかったときは_やり直しをすすめる():
    assert replay("calib_low", LOW)[-1] == "low"
    assert calibration.status("calib_low")["events"] == 5


def test_計測を自動で動かしていない人は_none():
    assert calibration.status("never_started") == {"phase": "none"}


def test_始め直すと_前の結果が消える():
    replay("calib_again", LOW)
    calibration.mark_preparing("calib_again")
    st = calibration.status("calib_again")
    assert st["phase"] == "preparing" and st["events"] is None


def test_ログを見張って_書かれた順に段階が進む(tmp_path):
    """本物と同じように、別のプログラムがログに少しずつ書く"""
    log = tmp_path / "start.log"
    log.write_text("前回の計測のログ\n計測を始めました。\n", encoding="utf-8")   # 前回の分は読まない
    offset = log.stat().st_size
    script = tmp_path / "fake_start.py"
    script.write_text(
        "import sys, time\n"
        f"for line in {OK.splitlines()!r}:\n"
        "    print(line, flush=True)\n"
        "    if '▶' in line: time.sleep(0.6)\n"
        "    elif '3…' in line: time.sleep(0.3)\n", encoding="utf-8")
    with open(log, "a", encoding="utf-8") as out:
        proc = subprocess.Popen([sys.executable, str(script)], stdout=out, stderr=out)
    calibration.mark_preparing("calib_watch")
    calibration.watch("calib_watch", log, offset, proc)
    seen = []
    for _ in range(60):
        phase = calibration.status("calib_watch")["phase"]
        if not seen or seen[-1] != phase:
            seen.append(phase)
        if phase in calibration.FINAL:
            break
        time.sleep(0.05)
    assert "typing" in seen and seen[-1] == "ok"


def test_計測のプログラムが途中で終わったら_error(tmp_path):
    log = tmp_path / "start.log"
    log.write_text("", encoding="utf-8")
    with open(log, "a", encoding="utf-8") as out:
        proc = subprocess.Popen([sys.executable, "-c", "print('キャリブレーション：…', flush=True)"], stdout=out, stderr=out)
    calibration.mark_preparing("calib_crash")
    calibration.watch("calib_crash", log, 0, proc)
    for _ in range(60):
        if calibration.status("calib_crash")["phase"] in calibration.FINAL:
            break
        time.sleep(0.05)
    assert calibration.status("calib_crash")["phase"] == "error"
