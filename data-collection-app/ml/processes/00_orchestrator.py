"""00 オーケストレーター: 作業終了を見つけたら、選定 → 学習 → 予測の判定を、順に動かす

休憩ではなく「作業終了」(アンケートの終了ボタン、または押し忘れの自動終了)になった作業を見つけた途端に、始める。
  01 選定レイヤー: どの窓を、何の学習に使うかを決める
  02 学習レイヤー: 学習して、評価して、重みを保存する(画面の学習状況に出る)
  03 予測レイヤー: 予測モードに切り替えられる数がそろったかを判定する(今は、判定だけ)
個人用(personal)は、その人のデータだけで、AE と SVM を学習する。全体用(global)は、全員のデータをまとめてクラスタリングする。
学習モードのときだけ動く(予測モードでは、学習しない)。

使い方: サーバ起動時に start() で見張りを始める(ML_ORCHESTRATOR=0 で、動かさない)。tick() で、1回だけ見に行く。
"""
import threading
import time
from datetime import datetime

from scenarios.scenario_loader import load_scenario

from functions import app_state, data_store, process_loader
from functions.job_tracker import JobAlreadyRunningError

MAX_RUNS_KEPT = 20


class Orchestrator:
    def __init__(self, role: str = "personal", user_id=None, interval_sec: float = 10):
        self.role, self.user_id, self.interval_sec = role, user_id, interval_sec
        self._runs: list = []
        self._busy = threading.Lock()
        self._stop = threading.Event()
        self._thread = None

    # ---------------- 見張り ----------------
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="orchestrator")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def _loop(self) -> None:
        while not self._stop.wait(self.interval_sec):
            try:
                self.tick()
            except Exception as error:                      # 1回の失敗で、見張りを止めない
                self._remember({"status": "failed", "reason": f"見張りの処理で失敗: {error}"})

    # ---------------- 1回の見回り ----------------
    def tick(self, force: bool = False):
        """終了したのに、まだ学習していない作業があれば、学習を動かす。なければ None。force なら、学習済みの作業も、もう一度"""
        if app_state.mode_state.mode != "train":
            return None
        sessions = data_store.unprocessed_ended_sessions(self.user_id if self.role == "personal" else None, include_processed=force)
        if not sessions or not self._busy.acquire(blocking=False):
            return None
        try:
            groups = {"global": sessions} if self.role == "global" else {}
            if self.role == "personal":
                for session in sessions:
                    groups.setdefault(session["user_id"], []).append(session)
            results = [self._run(None if key == "global" else key, [s["session_id"] for s in members])
                       for key, members in groups.items()]
            return results[-1] if len(results) == 1 else results
        finally:
            self._busy.release()

    def _run(self, user_id, session_ids: list) -> dict:
        selection_layer = process_loader.load_process("01_selection_layer")
        learning_layer = process_loader.load_process("02_learning_layer")
        prediction_layer = process_loader.load_process("03_prediction_layer")
        started = time.perf_counter()
        run = {"at": datetime.now().isoformat(timespec="seconds"), "role": self.role, "user_id": user_id, "sessions": session_ids}

        # 01 選定: どの窓を、何の学習に使うか
        settings = selection_layer.load_settings()
        high_score = (load_scenario(settings["scenario"]).get("data") or {}).get("high_score")    # シナリオの「高いとみなす点」
        if high_score is not None:
            settings = {**settings, "high_score": high_score}
        selection = selection_layer.select(user_id, settings)
        run["selection"] = selection.report
        if not selection.ready:
            return self._finish(run, session_ids, "not_ready", selection.reason, started)
        if self.role == "global" and not selection.report["parts"]["clustering"]:
            return self._finish(run, session_ids, "not_ready", "クラスタリングする異常な窓が足りません", started)

        # 02 学習(別スレッドの「作業」として動かし、画面の学習状況に、進み具合を出す)
        scenario = settings["scenario"] if self.role == "personal" else "global-clustering"
        work = ((lambda on_epoch: learning_layer.learn_personal(selection, settings, on_epoch)) if self.role == "personal"
                else (lambda on_epoch: learning_layer.learn_global(selection, settings)))
        try:
            app_state.job_tracker.start("auto", scenario, work)
        except JobAlreadyRunningError:
            return {**run, "status": "busy", "reason": "別の処理を実行中のため、次の見回りでやり直します"}    # 学習済みにはしない
        while app_state.job_tracker.is_running():
            time.sleep(0.2)
        job = app_state.job_tracker.status()
        if job["state"] != "finished":
            return self._finish(run, session_ids, "failed", job.get("error", "学習に失敗しました"), started)
        run["learning"] = job["result"]

        # 03 予測: 予測モードに切り替えられる数があるか(判定だけ)
        run["prediction"] = prediction_layer.judge(selection.report, not run["learning"].get("partial"), settings)
        return self._finish(run, session_ids, "learned", "", started)

    def _finish(self, run: dict, session_ids: list, status: str, reason: str, started: float) -> dict:
        run.update(status=status, reason=reason, seconds=round(time.perf_counter() - started, 2))
        data_store.mark_processed(session_ids, status)
        self._remember(run)
        return run

    def _remember(self, run: dict) -> None:
        self._runs = ([run] + self._runs)[:MAX_RUNS_KEPT]

    def status(self) -> dict:
        """見張りの状態と、直近の実行(新しい順)"""
        return {"role": self.role, "user_id": self.user_id, "interval_sec": self.interval_sec,
                "watching": bool(self._thread and self._thread.is_alive()), "runs": self._runs}
