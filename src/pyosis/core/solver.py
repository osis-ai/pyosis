"""pyosis/core/solver.py — OSIS solver 配置与生命周期。

用法:

    from pyosis.core.solver import OSISSolver
    from pyosis.core.engine import OSISEngine

    with OSISSolver(osis_install_path=r"D:\\OSIS_Solver\\Rbin64") as solver:
        engine = OSISEngine.from_solver(solver)
        engine.run("Acel,9.8")

无头宿主是独立进程 ``osis-headless.exe``，不在本进程里 ctypes 加载
``osisSdk.dll``。SDK 把触碰模型的请求投递给调用 ``osis_init`` 的线程执行，
只有 ``osis_poll()`` 会消费该队列；进程内加载时调用线程正阻塞在 HTTP 请求
里，没人轮询，请求等满 30s 后由 SDK 回 503。无头宿主自带轮询循环。
"""

from __future__ import annotations

import atexit
import os
import subprocess
import sys
import threading
import time
from collections import deque
from typing import BinaryIO, Deque


_HEADLESS_EXE = "osis-headless.exe"
_PORT_LINE_PREFIX = "PORT="
_DEFAULT_TIMEOUT = 30.0


def _decode(raw: bytes) -> str:
    """宿主输出按 UTF-8 解码,否则退回 Windows ANSI 代码页。

    源码中的中文窄字符串按 MSVC 的执行字符集写入,不同构建下可能是 UTF-8
    或 GBK;两种都兜住,只影响错误信息的可读性。
    """
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        if sys.platform == "win32":
            # mbcs 即当前代码页;个别字节解不开时用替换字符,不影响流程。
            return raw.decode("mbcs", "replace")
        return raw.decode("utf-8", "replace")


def _terminate(proc: subprocess.Popen) -> None:
    """结束宿主进程:先 terminate,不退再 kill。可重复调用。"""
    if proc.poll() is not None:
        return
    try:
        proc.terminate()
        proc.wait(timeout=8)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=4)
    except OSError:
        pass


class OSISSolver:
    """OSIS solver 实例的配置 + 启动入口。

    Args:
        osis_install_path: 运行时根目录,需含 ``osis-headless.exe`` 与 ``config/``
            （SDK 包里的 ``runtime/``，或安装目录下的 ``Rbin64``）。相对路径按
            当前工作目录解析为绝对路径。
        port: HTTP server 端口;<=0 由系统随机分配，实际端口以宿主打印的
            ``PORT=`` 为准并回写 self.port;默认 18080。指定端口被占会失败。
        host: 监听地址,默认 127.0.0.1。

    Raises:
        FileNotFoundError: osis-headless.exe 不在指定位置。
        RuntimeError: 进程启动失败、许可校验失败导致宿主退出,或 30s 内未收到 PORT=。

    许可: 宿主按环境变量 ``OSIS_LICENSE_FILE`` → ``%ProgramData%\\OSIS\\osis.lic``
    → 安装目录下 osis.lic 的顺序查找,本类不做任何许可注入。
    """

    def __init__(
        self,
        osis_install_path: str,
        port: int = 18080,
        host: str = "127.0.0.1",
    ) -> None:
        self._install_path = os.path.abspath(osis_install_path)
        self._requested_port = port
        self._port = port
        self._host = host
        self._proc: subprocess.Popen | None = None
        self._readers: list[threading.Thread] = []
        self._stdout: Deque[str] = deque(maxlen=200)
        self._stderr: Deque[str] = deque(maxlen=200)
        self._output_lock = threading.Lock()
        self._port_seen = threading.Event()
        self._announced_port = 0
        self.start()

    @property
    def port(self) -> int:
        """宿主实际监听的端口(port<=0 时由系统分配)。"""
        return self._port

    @property
    def host(self) -> str:
        return self._host

    @property
    def url(self) -> str:
        return f"http://{self._host}:{self._port}"

    @property
    def started(self) -> bool:
        """宿主进程是否仍在运行。"""
        proc = self._proc
        return proc is not None and proc.poll() is None

    @property
    def install_path(self) -> str:
        return self._install_path

    def start(self) -> "OSISSolver":
        """拉起 ``osis-headless.exe`` 并等待它打印 PORT=。幂等。__init__ 已自动调用。

        Raises:
            FileNotFoundError: <install>/osis-headless.exe 不存在。
            RuntimeError: 进程启动失败,或 30s 内未收到 PORT=。
        """
        if self.started:
            return self

        exe = os.path.join(self._install_path, _HEADLESS_EXE)
        if not os.path.isfile(exe):
            raise FileNotFoundError(
                f"OSISSolver: 找不到 {exe}。"
                f"请把 osis_install_path 指到含 osis-headless.exe 与 config/ 的运行时目录"
                f"（SDK 包的 runtime/，或安装目录下的 Rbin64）。"
            )

        # port<=0 一律传 0 交给系统分配,实际端口从宿主的 PORT= 读取。
        cmd = [
            exe,
            "--runtime",
            self._install_path,
            "--host",
            self._host,
            "--port",
            str(self._requested_port if self._requested_port > 0 else 0),
        ]
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0
        try:
            proc = subprocess.Popen(
                cmd,
                cwd=self._install_path,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                creationflags=creationflags,
            )
        except OSError as e:
            raise RuntimeError(f"OSISSolver: 启动 {exe} 失败: {e}") from e

        with self._output_lock:
            self._stdout.clear()
            self._stderr.clear()
        self._port_seen.clear()
        self._announced_port = 0
        self._port = self._requested_port
        self._proc = proc
        # stdout/stderr 都单独抽干:stdout 里找 PORT=,stderr 留作失败诊断;
        # 两路管道都不读会被子进程写满而卡死。
        self._readers = [
            threading.Thread(
                target=self._pump,
                args=(proc.stdout, self._stdout, True),
                daemon=True,
                name="pyosis-solver-stdout",
            ),
            threading.Thread(
                target=self._pump,
                args=(proc.stderr, self._stderr, False),
                daemon=True,
                name="pyosis-solver-stderr",
            ),
        ]
        for reader in self._readers:
            reader.start()
        # 调用方忘记 stop() 时,解释器正常退出也要收掉宿主,避免残留进程占端口。
        atexit.register(_terminate, proc)

        try:
            self._port = self._wait_port(proc)
        except Exception:
            self.stop()
            raise
        return self

    def stop(self) -> None:
        """结束宿主进程;HTTP 随即不再监听。幂等。"""
        proc, self._proc = self._proc, None
        if proc is not None:
            _terminate(proc)
        for reader in self._readers:
            reader.join(timeout=2.0)
        self._readers = []

    def _pump(self, stream: BinaryIO | None, sink: Deque[str], watch_port: bool) -> None:
        """后台读取一路宿主输出,收进 sink;watch_port 时解析 PORT= 行。"""
        if stream is None:
            return
        try:
            for raw in iter(stream.readline, b""):
                line = _decode(raw).rstrip("\r\n")
                with self._output_lock:
                    sink.append(line)
                if watch_port and line.startswith(_PORT_LINE_PREFIX):
                    try:
                        port = int(line[len(_PORT_LINE_PREFIX):].strip())
                    except ValueError:
                        continue
                    if port > 0:
                        self._announced_port = port
                        self._port_seen.set()
        except (OSError, ValueError):
            # stop() 关管道时读取线程会抛错,属于正常收尾路径。
            pass

    def _wait_port(self, proc: subprocess.Popen, timeout: float = _DEFAULT_TIMEOUT) -> int:
        """等宿主打出 ``PORT=<n>``;宿主提前退出(如许可失败)时带输出报错。"""
        deadline = time.monotonic() + timeout
        while True:
            if self._port_seen.wait(0.1):
                rc = proc.poll()
                if rc is None:
                    return self._announced_port
                raise RuntimeError(
                    f"OSISSolver: osis-headless 打印 PORT= 后退出,退出码 {rc}"
                    f"\n{self._captured_output()}"
                )
            rc = proc.poll()
            if rc is not None:
                # 让读取线程把残留输出收完,错误信息里才带得上宿主自己的报错。
                for reader in self._readers:
                    reader.join(timeout=1.0)
                raise RuntimeError(
                    f"OSISSolver: osis-headless 退出,退出码 {rc}"
                    f"\n{self._captured_output()}"
                )
            if time.monotonic() >= deadline:
                raise RuntimeError(
                    f"OSISSolver: {timeout}s 内未收到 PORT="
                    f"\n{self._captured_output()}"
                )

    def _captured_output(self) -> str:
        with self._output_lock:
            out = list(self._stdout)
            err = list(self._stderr)
        parts = []
        if out:
            parts.append("stdout:\n" + "\n".join(out))
        if err:
            parts.append("stderr:\n" + "\n".join(err))
        return "\n".join(parts) if parts else "(宿主无输出)"

    def __enter__(self) -> "OSISSolver":
        return self

    def __exit__(self, *exc) -> None:
        self.stop()

    def __repr__(self) -> str:
        state = "started" if self.started else "not-started"
        return f"OSISSolver({self._install_path!r}, {self.url}, {state})"
