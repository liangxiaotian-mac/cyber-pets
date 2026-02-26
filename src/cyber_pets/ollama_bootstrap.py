from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import time
from typing import Callable, Optional, Tuple
from urllib import error, request


def ensure_ollama_ready(
    model: str,
    base_url: str = "http://127.0.0.1:11434",
    timeout_sec: int = 900,
    auto_install: bool = True,
    auto_pull: bool = True,
    on_progress: Optional[Callable[[str], None]] = None,
) -> Tuple[bool, str]:
    normalized_url = base_url.rstrip("/")
    if not model:
        return False, "missing model"

    _notify(on_progress, "1/5 检查 Ollama 服务状态")
    if ollama_reachable(normalized_url):
        if auto_pull:
            _notify(on_progress, "2/5 服务可用，检查模型")
            ok = _ensure_model_exists(model, normalized_url, timeout_sec, on_progress)
            if not ok:
                return False, "model pull failed"
        return True, "ready"

    _notify(on_progress, "2/5 本机未检测到 Ollama 服务")
    ollama_bin = find_ollama_binary()
    if ollama_bin is None and auto_install:
        _notify(on_progress, "3/5 尝试自动安装 Ollama（可能需要 1-3 分钟）")
        ollama_bin = _install_ollama_macos(on_progress)

    if ollama_bin is None:
        return False, "ollama binary not found"

    _notify(on_progress, "4/5 启动 Ollama 服务")
    _start_ollama_service(ollama_bin)
    if not _wait_until_reachable(normalized_url, 20):
        return False, "ollama service unreachable"

    if auto_pull:
        _notify(on_progress, "5/5 拉取模型中（首次下载可能较慢）")
        ok = _ensure_model_exists(model, normalized_url, timeout_sec, on_progress)
        if not ok:
            return False, "model pull failed"
    return True, "ready"


def ollama_reachable(base_url: str) -> bool:
    try:
        req = request.Request(url=f"{base_url}/api/tags", method="GET")
        with request.urlopen(req, timeout=2):
            return True
    except (error.URLError, error.HTTPError, TimeoutError, OSError):
        return False


def find_ollama_binary() -> Optional[str]:
    binary = shutil.which("ollama")
    if binary:
        return binary
    candidates = [
        "/opt/homebrew/bin/ollama",
        "/usr/local/bin/ollama",
        "/Applications/Ollama.app/Contents/Resources/ollama",
    ]
    for path in candidates:
        if shutil.which(path) or _is_executable(path):
            return path
    return None


def _install_ollama_macos(on_progress: Optional[Callable[[str], None]]) -> Optional[str]:
    if platform.system() != "Darwin":
        return None
    brew = shutil.which("brew")
    if not brew:
        return None
    ok = _run_with_progress(
        [brew, "install", "--cask", "ollama"],
        timeout_sec=600,
        heartbeat_sec=8,
        label="安装 Ollama",
        on_progress=on_progress,
    )
    if not ok:
        return None
    return find_ollama_binary()


def _start_ollama_service(ollama_bin: str) -> None:
    if ollama_reachable("http://127.0.0.1:11434"):
        return
    try:
        subprocess.Popen(
            [ollama_bin, "serve"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except (subprocess.SubprocessError, OSError):
        return


def _wait_until_reachable(base_url: str, seconds: int) -> bool:
    deadline = time.time() + seconds
    while time.time() < deadline:
        if ollama_reachable(base_url):
            return True
        time.sleep(0.5)
    return False


def _ensure_model_exists(
    model: str,
    base_url: str,
    timeout_sec: int,
    on_progress: Optional[Callable[[str], None]] = None,
) -> bool:
    tags = _list_models(base_url)
    if model in tags:
        _notify(on_progress, f"模型已存在：{model}")
        return True
    ollama_bin = find_ollama_binary()
    if ollama_bin is None:
        return False
    _notify(on_progress, f"开始拉取模型：{model}")
    ok = _run_with_progress(
        [ollama_bin, "pull", model],
        timeout_sec=timeout_sec,
        heartbeat_sec=5,
        label=f"拉取模型 {model}",
        on_progress=on_progress,
    )
    if not ok:
        return False
    # 拉取完成后再次确认
    tags = _list_models(base_url)
    return model in tags


def _list_models(base_url: str) -> list:
    try:
        req = request.Request(url=f"{base_url}/api/tags", method="GET")
        with request.urlopen(req, timeout=3) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
        return [m.get("name", "") for m in payload.get("models", [])]
    except (error.URLError, error.HTTPError, TimeoutError, OSError, ValueError):
        return []


def _is_executable(path: str) -> bool:
    return os.path.isfile(path) and os.access(path, os.X_OK)


def _run_with_progress(
    cmd: list,
    timeout_sec: int,
    heartbeat_sec: int,
    label: str,
    on_progress: Optional[Callable[[str], None]],
) -> bool:
    start = time.time()
    last_tick = 0.0
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except (subprocess.SubprocessError, OSError):
        return False

    while True:
        code = proc.poll()
        if code is not None:
            if code == 0:
                _notify(on_progress, f"{label}完成")
                return True
            return False

        elapsed = int(time.time() - start)
        if elapsed - last_tick >= heartbeat_sec:
            last_tick = float(elapsed)
            _notify(on_progress, f"{label}进行中... 已等待 {elapsed}s")

        if elapsed >= timeout_sec:
            try:
                proc.kill()
            except (subprocess.SubprocessError, OSError):
                pass
            _notify(on_progress, f"{label}超时（>{timeout_sec}s）")
            return False

        time.sleep(1)


def _notify(on_progress: Optional[Callable[[str], None]], message: str) -> None:
    if on_progress:
        on_progress(message)
