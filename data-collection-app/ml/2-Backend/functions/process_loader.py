"""processes/ のファイル(名前が数字で始まるので、普通の import ができない)を、パスから読み込む"""
import importlib.util
import threading
from pathlib import Path

PROCESSES_DIR = Path(__file__).resolve().parents[2] / "processes"
_modules: dict = {}
_orchestrator = None
_lock = threading.Lock()


def load_process(name: str):
    """processes/<name>.py を読み込む(2回目以降は、同じものを返す)。例: load_process("01_selection_layer")"""
    with _lock:
        if name not in _modules:
            spec = importlib.util.spec_from_file_location(f"process_{name}", PROCESSES_DIR / f"{name}.py")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            _modules[name] = module
        return _modules[name]


def get_orchestrator():
    """アプリ全体で1つだけの、オーケストレーター(設定は backend_settings から)"""
    global _orchestrator
    with _lock:
        existing = _orchestrator
    if existing is None:
        from functions import backend_settings
        module = load_process("00_orchestrator")
        created = module.Orchestrator(role=backend_settings.ROLE, user_id=backend_settings.USER_ID,
                                      interval_sec=backend_settings.ORCHESTRATOR_INTERVAL_SEC)
        with _lock:
            _orchestrator = _orchestrator or created
            existing = _orchestrator
    return existing


def reset_orchestrator() -> None:
    """(テスト用)オーケストレーターを作り直せるようにする"""
    global _orchestrator
    with _lock:
        old, _orchestrator = _orchestrator, None
    if old is not None:
        old.stop()
