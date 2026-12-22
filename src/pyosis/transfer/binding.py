"""命令流字段名：取自 pyosis 管理层方法的形参名。

命令流只是传输格式，语义一律来自 pyosis 自己的代码：

* transfer 的 :data:`~pyosis.transfer.routes.ROUTES` 决定一条命令落到哪个方法上；
* 管理层类上的 ``CREATORS`` 分发表决定类型字段落到哪个 ``create_*`` 方法上；
* 目标方法的形参顺序就是命令流的字段顺序。

于是 ``Sec,1,跨中截面,CONVENTIONALBOX,2.6,...`` 读出来就是
``create_conventionalbox(no, name, h, bt_l, ...)`` 的形参名：

    >>> from pyosis.transfer.binding import resolve, parse
    >>> resolve("Sec", ["1", "跨中截面", "CONVENTIONALBOX", "2.6"])[:5]
    ['no', 'name', 'type', 'h', 'bt_l']
    >>> parse("Node", ["1", "0.12", "0", "0"])
    {'no': 1, 'x': 0.12, 'y': 0, 'z': 0}

读模型因此不需要手写任何字段偏移量；管理层改了形参，这里跟着变。
"""

from __future__ import annotations

import inspect
import math
import re
import typing
from functools import lru_cache
from typing import Any, Mapping, NamedTuple

from ..core.dispatch import bind, table_of
from .routes import CMD_ALIASES, ROUTES

_ENGINE: Any = None


class _Target(NamedTuple):
    """一条命令最终落到的 pyosis 方法。"""

    cls: type
    entry: str
    table: Mapping[str, Any] | None
    aliases: Mapping[str, str] | None
    #: chain 路由里用来取对象的字段下标及其形参名
    key_index: int | None
    key_name: str | None
    #: list 路由：最后一个形参收下剩余全部字段
    collapse_tail: bool


class Route(NamedTuple):
    """命令流落到的 pyosis 方法：分发入口 + 最终方法。"""

    cls: type
    entry: str
    method: str
    #: chain 路由里用来取对象的字段名（``engine.load.get(<name>)`` 的形参名）
    key: str | None = None


def _engine() -> Any:
    """全局引擎实例（只用来按名字取管理器，不发任何请求）。"""
    global _ENGINE
    if _ENGINE is None:
        from ..core.engine import OSISEngine

        # 仅反射管理器，不能调用 __init__ 重置当前求解器的全局地址。
        _ENGINE = OSISEngine.__new__(OSISEngine)
        _ENGINE._init_managers()
    return _ENGINE


def _attr(path: str) -> Any:
    obj = _engine()
    for part in path.removeprefix("engine.").split("."):
        obj = getattr(obj, part)
    return obj


def _owner_class(method: Any) -> type:
    return type(method.__self__)


def _first_class(annotation: Any) -> type | None:
    """从返回类型里取出实体类（``Section | list[Section | None] | None`` → Section）。"""
    if isinstance(annotation, type):
        return annotation
    for arg in typing.get_args(annotation):
        found = _first_class(arg)
        if found is not None and found is not type(None):
            return found
    return None


def _return_class(method: Any) -> type:
    """``get`` 之类方法的返回类型（chain 路由的目标对象类）。"""
    cls = _first_class(typing.get_type_hints(method).get("return"))
    if cls is None:
        raise TypeError(f"{method!r} 的返回类型里没有实体类，无法绑定命令流字段")
    return cls


@lru_cache(maxsize=512)
def _entry_params(cls: type, name: str) -> list[inspect.Parameter]:
    return [
        p for p in inspect.signature(getattr(cls, name)).parameters.values()
        if p.name != "self"
    ]


@lru_cache(maxsize=512)
def _target(command: str) -> _Target | None:
    """命令名 → 它落到的 pyosis 方法（按 ROUTES 与分发表）。"""
    name = CMD_ALIASES.get(command, command)
    route = ROUTES.get(name)
    if route is None:
        return None

    if isinstance(route, str):
        method = _attr(route)
        cls = _owner_class(method)
        entry = method.__name__
        return _Target(cls, entry, table_of(cls, entry),
                       getattr(cls, "TYPE_ALIASES", None), None, None, False)

    if route[0] == "chain":
        _, get_path, entry, key_index = route
        getter = _attr(get_path)
        cls = _return_class(getter)
        key_name = _entry_params(type(getter.__self__), getter.__name__)[0].name
        return _Target(cls, entry, table_of(cls, entry),
                       getattr(cls, "TYPE_ALIASES", None), key_index, key_name, False)

    if route[0] == "list":
        _, target_path, _ = route
        method = _attr(target_path)
        cls = _owner_class(method)
        entry = method.__name__
        return _Target(cls, entry, table_of(cls, entry),
                       getattr(cls, "TYPE_ALIASES", None), None, None, True)

    return None


@lru_cache(maxsize=512)
def _required(cls: type, entry: str) -> int:
    return sum(p.default is inspect.Parameter.empty and p.kind in (
        inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD
    ) for p in _entry_params(cls, entry))


def _names(command: str, values: list[str]) -> tuple[list[str], str | None, int] | None:
    """返回 ``(与命令字段对齐的形参名, 变长尾形参名, 最少字段数)``；命令没路由时返回 None。"""
    target = _target(command)
    if target is None:
        return None

    fields = list(values)
    key_value = None
    if target.key_index is not None and target.key_index < len(fields):
        key_value = fields[target.key_index]
        fields = fields[: target.key_index] + fields[target.key_index + 1 :]

    consumed: dict[int, str] = {}
    variadic: str | None = None
    if target.table is not None:
        binding = bind(target.cls, target.table, fields, entry=target.entry,
                       aliases=target.aliases)
        required = _required(target.cls, binding.method) + len(binding.consumed)
        names = binding.names
        variadic = binding.variadic
        consumed = dict(zip(binding.consumed, binding.discriminators))
    else:
        required = _required(target.cls, target.entry)
        params = _entry_params(target.cls, target.entry)
        names = [p.name for p in params]
        for p in params:
            if p.kind is inspect.Parameter.VAR_POSITIONAL:
                variadic = p.name

    if target.collapse_tail and names:
        variadic = names[-1]

    aligned: list[str] = []
    index = 0
    for i in range(len(fields)):
        if i in consumed:
            aligned.append(consumed[i])
            continue
        if index < len(names):
            name = names[index]
            index += 1
        elif variadic is not None:
            name = variadic
        else:
            break
        aligned.append(name)

    if key_value is not None or target.key_index is not None:
        aligned.insert(target.key_index, target.key_name or "key")
    return aligned, variadic, required + int(target.key_index is not None)


def method(command: str, values: list[str]) -> "Route | None":
    """命令流落到哪个类的哪个方法上（按 ROUTES 与分发表逐级选出来）。

    Args:
        command: 命令名（缩写或全名均可）。
        values: ``ParsedCommand.fields[1:]``。

    Returns:
        :class:`Route`；命令没有路由时返回 None。
    """
    target = _target(command)
    if target is None:
        return None
    fields_ = list(values)
    if target.key_index is not None and target.key_index < len(fields_):
        fields_ = fields_[: target.key_index] + fields_[target.key_index + 1 :]
    if target.table is None:
        return Route(target.cls, target.entry, target.entry, target.key_name)
    binding = bind(target.cls, target.table, fields_, entry=target.entry,
                   aliases=target.aliases)
    return Route(target.cls, target.entry, binding.method, target.key_name)


def resolve(command: str, values: list[str]) -> list[str] | None:
    """命令名 + 字段（不含命令名本身）→ 该命令的字段名列表。

    Args:
        command: 命令名（缩写或全名均可，如 ``Sec`` / ``Section``）。
        values: ``ParsedCommand.fields[1:]``。

    Returns:
        字段名列表；命令没有路由时返回 None。
    """
    found = _names(command, values)
    return found[0] if found else None


def convert(raw: str) -> Any:
    """命令流字段 → int / float / str。"""
    text = str(raw).strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
        return text[1:-1]
    if not text:
        return ""
    try:
        number = float(text)
    except ValueError:
        return text
    if not math.isfinite(number):
        return text
    return int(text) if re.fullmatch(r"[+-]?\d+", text) else number


def parse(command: str, values: list[str]) -> dict[str, Any] | None:
    """按 pyosis 形参名把一条命令读成 dict；变长尾参数聚成 list。

    Args:
        command: 命令名（缩写或全名均可）。
        values: ``ParsedCommand.fields[1:]``。

    Returns:
        ``{形参名: 值}``；命令没有路由时返回 None。
    """
    found = _names(command, values)
    if found is None:
        return None
    names, variadic, _ = found

    return bind_values(command, values, names, variadic)[1]


def bind_values(command: str, values: list[str], names: list[str], variadic: str | None) -> tuple[list[Any], dict[str, Any]]:
    """同一份类型转换结果同时用于位置调用和按名称查询。"""
    args = [convert(v) for v in values]
    out: dict[str, Any] = {}
    for i, name in enumerate(names[:len(args)]):
        if name == variadic:
            out[name] = args[i:]
            break
        if name == "name" and command.lower() in ("sec", "section", "stage", "loadcase", "load"):
            if not isinstance(args[i], str):
                args[i] = values[i].strip()
        out[name] = args[i]
    return args, out
