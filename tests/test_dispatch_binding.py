"""分发表与命令流绑定的通用测试：管理层、transfer、读模型共用同一份定义。

- 每条 ROUTES 都能在引擎上解析到具体方法；
- 每张分发表指向的方法都存在，且上下文字段与分发方法一致；
- 样例 .out 里的每条命令，字段都能一一对到 pyosis 方法的形参上。
"""
from __future__ import annotations

import inspect
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import pyosis  # noqa: E402,F401  导入即注册全部接口与管理器
from pyosis.core.dispatch import Dispatch, WithType  # noqa: E402
from pyosis.model import fields  # noqa: E402
from pyosis.transfer.parser import parse_text  # noqa: E402
from pyosis.transfer.routes import CMD_ALIASES, ROUTES  # noqa: E402

OUT = ROOT / "tests" / "data" / "cantilever-35+62+35.out"


def _leaves(node):
    """分发表里的方法名（跳过嵌套的分发层）。"""
    if isinstance(node, Dispatch):
        for child in node.table.values():
            yield from _leaves(child)
    elif isinstance(node, dict):
        for child in node.values():
            yield from _leaves(child)
    elif isinstance(node, WithType):
        yield node.method
    else:
        yield node


def _classes():
    """pyosis 里定义的全部类。"""
    for module in list(sys.modules.values()):
        if not getattr(module, "__name__", "").startswith("pyosis."):
            continue
        for obj in vars(module).values():
            if inspect.isclass(obj) and obj.__module__ == module.__name__:
                yield obj


def _tables(cls):
    """类上挂的分发表：类属性 CREATORS，以及方法上挂的 dispatch_table。"""
    table = getattr(cls, "CREATORS", None)
    if isinstance(table, (dict, Dispatch)):
        yield table
    for name, member in vars(cls).items():
        table = getattr(member, "dispatch_table", None)
        if isinstance(table, (dict, Dispatch)):
            yield name, table


def test_every_route_resolves_to_a_method():
    missing = []
    for command in ROUTES:
        target = fields._target(command)
        if target is None:
            missing.append(command)
            continue
        if not callable(getattr(target.cls, target.entry, None)):
            missing.append(f"{command} → {target.cls.__name__}.{target.entry}")
    assert not missing, missing


def test_dispatch_tables_point_to_existing_methods():
    problems = []
    for cls in _classes():
        for item in _tables(cls):
            table = item[1] if isinstance(item, tuple) else item
            for name in _leaves(table):
                if not callable(getattr(cls, name, None)):
                    problems.append(f"{cls.__name__}.{name}")
    assert not problems, problems


def test_sample_out_binds_field_for_field():
    """样例命令流里每条有路由的命令，字段都能对到形参名。"""
    text = OUT.read_text(encoding="utf-8")
    problems = []
    for cmd in parse_text(text):
        name = CMD_ALIASES.get(cmd.name, cmd.name)
        if name not in ROUTES:
            continue
        values = cmd.fields[1:]
        names = fields.resolve(name, values)
        if names is None or len(names) != len(values):
            problems.append(f"{name}: {len(values)} 个字段 → {names}")
    assert not problems, problems
