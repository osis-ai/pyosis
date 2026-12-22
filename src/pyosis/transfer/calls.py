"""短期 Python 调用序列：不执行脚本，不保存 OSIS 实体或跟踪引擎状态。"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any, Iterable, Iterator

from ..core.dispatch import UnknownType
from .binding import _names, bind_values
from .matrix import MatrixAccumulator
from .parser import ParsedCommand, decode_out, parse_text
from .routes import CMD_ALIASES, ROUTES

_ROUTE_ALIASES = {
    "clear": "Clear",
    "clc": "Clc",
    # 5.0 文档/命令流里这些命令以全小写或不同大小写出现
    "combine": "Combine",
    "post": "Post",
    "combinesolve": "CombineSolve",
    "check": "Check",
    "checksolve": "CheckSolve",
    "cdpc": "CdPC",
}
_SKIP_COMMANDS = frozenset({"CalcSecProp"})


@dataclass(slots=True)
class PythonCall:
    """method 为方法路径；链式调用先用 receiver 取得对象。arguments 含分发字段。"""
    command: str
    module: str | None
    method: str
    args: list[Any]
    arguments: dict[str, Any]
    receiver: tuple[str, Any] | None = None
    binding_error: str | None = None


def _call(cmd: ParsedCommand) -> PythonCall:
    key = _ROUTE_ALIASES.get(cmd.name.lower(), cmd.name)
    name = CMD_ALIASES.get(key, key)
    route = ROUTES.get(name)
    values = cmd.fields[1:]
    if name in _SKIP_COMMANDS:
        return PythonCall(name, cmd.module, "", [], {})
    if route is None:
        return PythonCall(name, cmd.module, "engine.run", [cmd.source], {})

    error = None
    try:
        if not isinstance(route, str) and route[0] == "chain" and route[3] >= len(values):
            raise UnknownType("缺少链式调用的对象标识")
        names, variadic, required = _names(name, values)
        args, named = bind_values(name, values, names, variadic)
        if len(values) < required:
            error = "缺少必填参数"
        elif len(names) < len(values) and not variadic:
            error = "多余的位置参数"
    except (UnknownType, AttributeError, TypeError) as exc:
        # 未知子类型保留原命令；荷载仍可识别工况和类型。
        named, error = {}, str(exc)
        if name == "Load" and len(values) >= 2:
            named = {"type": values[0], "name": values[1]}

    if error is not None:
        return PythonCall(name, cmd.module, "engine.run", [cmd.source], named, binding_error=error)
    receiver = None
    if isinstance(route, str):
        method = route
    elif route[0] == "chain":
        _, getter, method, index = route
        receiver = (getter, args.pop(index))
    else:
        _, method, head = route
        args = [*args[:head], args[head:]]
    return PythonCall(name, cmd.module, method, args, named, receiver)


def iter_calls(commands: Iterable[ParsedCommand]) -> Iterator[PythonCall]:
    """依次绑定命令；矩阵维度与赋值合并为一次 API 调用。"""
    matrix = MatrixAccumulator()
    module = None
    for cmd in commands:
        if cmd.kind != "matrix_assign" or cmd.module != module:
            if pair := matrix.flush():
                yield PythonCall("Matrix", module, "engine.matrix", list(pair), {})
        module = cmd.module
        if cmd.kind == "matrix_dim":
            matrix.on_dim(cmd.fields)
        elif cmd.kind == "matrix_assign":
            matrix.on_assign(cmd.matrix_name, cmd.matrix_indices, cmd.matrix_value)
        else:
            yield _call(cmd)
    if pair := matrix.flush():
        yield PythonCall("Matrix", module, "engine.matrix", list(pair), {})


def read_calls(text: str | bytes) -> list[PythonCall]:
    """仅转换，不连接引擎。结果可复用于源码生成和模型快照。"""
    return list(iter_calls(parse_text(decode_out(text) if isinstance(text, bytes) else text)))


def coverage(calls: Iterable[PythonCall]) -> dict:
    """按合并后的调用统计路由覆盖情况，不代表重建或求解验证。"""
    fallback, failed, skipped = Counter(), Counter(), Counter()
    total = 0
    for call in calls:
        total += 1
        if not call.method:
            skipped[call.command] += 1
        elif call.method == "engine.run":
            fallback[call.command] += 1
        if call.binding_error is not None:
            failed[call.command] += 1
    return {"total": total, "bound": total - fallback.total() - skipped.total(),
            "fallback": dict(fallback), "binding_errors": dict(failed), "skipped": dict(skipped)}
