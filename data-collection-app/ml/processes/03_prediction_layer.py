"""03 予測レイヤー: 予測モードに切り替えられるだけの数が、そろっているかを判定する(今は、判定だけ。モードは切り替えない)

見るもの(しきい値は process_settings.json の min_windows_for_prediction):
  ・学習できたか
  ・通常の窓が、60個以上あるか(AE が通常を覚えるため)
  ・異常の窓が、30個以上あるか(SVM が状態を分けるため)
  ・SVM が、答え(labels)を入力にしていないか(予測のときには、答えがないため。学習フェーズでは、入力にしてよい)
"""


def judge(report: dict, learned: bool, settings: dict) -> dict:
    need = settings["min_windows_for_prediction"]
    normal, abnormal = report["windows"]["normal"], sum(report["windows"]["abnormal"].values())
    checks = [
        {"name": "学習できた", "ok": bool(learned), "value": bool(learned), "need": True},
        {"name": "通常の窓の数", "ok": normal >= need["normal"], "value": normal, "need": need["normal"]},
        {"name": "異常の窓の数", "ok": abnormal >= need["abnormal"], "value": abnormal, "need": need["abnormal"]},
        {"name": "答えを入力にしていない", "ok": not report["answers_as_svm_input"],
         "value": report["answers_as_svm_input"], "need": False},
    ]
    return {"can_predict": all(check["ok"] for check in checks), "checks": checks}
