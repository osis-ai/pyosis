"""命令流 → pyosis 代码生成器.

只有三类映射(详见 routes.py 的模块说明):
  - direct: engine.method(f0, f1, ...)
  - chain:  engine.get(fk).method(其余字段原序)
  - list:   前 n_head 个字段按位置传,其余聚合成一个 list

生成的调用一律使用位置实参: 第 N 个实参对应命令流第 N 个字段。
矩阵 *dim / 赋值由 MatrixAccumulator 合并为 engine.matrix(...)。
未注册命令 → engine.run("原始命令流")。
"""

from __future__ import annotations

import json
from typing import Iterable

from .calls import PythonCall, iter_calls
from .matrix import MatrixValues
from .parser import ParsedCommand


def _literal(value) -> str:
    if isinstance(value, MatrixValues):
        value = value.as_list()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return repr(value)
    return json.dumps(value, ensure_ascii=False, allow_nan=False)


def render_calls(calls: Iterable[PythonCall]) -> list[str]:
    """生成 Python 源码；不重新解析命令或绑定参数。"""
    lines = []
    for call in calls:
        if not call.method:
            continue
        method = call.method
        if call.receiver:
            getter, key = call.receiver
            method = f"{getter}({_literal(key)}).{method}"
        lines.append(f"{method}({', '.join(map(_literal, call.args))})")
    return lines


def generate_lines(commands: list[ParsedCommand]) -> list[str]:
    return render_calls(iter_calls(commands))


def generate(commands: list[ParsedCommand]) -> str:
    return "\n".join(generate_lines(commands)) + "\n"
