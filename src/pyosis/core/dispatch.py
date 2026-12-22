"""按类型字段分发：表驱动的「选方法」与「字段绑定」。

带类型字段的命令形状都一样::

    Cmd, <上下文字段...>, <类型字段>, <其余字段...>

管理层用一张表把类型字段映射到具体方法，其余字段原样作为位置实参传下去；表里
可以再嵌一层（型钢的 UseCatalog、时程输出的 SubType），用下一个字段继续选。
分发方法自己的签名决定类型字段在哪：默认是 ``*args`` 之前的最后一个形参，
它前面的形参（编号、名称等）是上下文字段，由调用方给出，目标方法按同样的顺序
接收它们；类型字段不止一个时，用 :class:`Dispatch` 指名它对应分发方法的哪个形参。

表统一放在类上（``CREATORS`` / ``TYPE_ALIASES``，或用 :func:`table` 挂到方法上），
于是三处共用同一份定义：

* 管理层的 ``create()`` 用它选方法；
* transfer 生成代码时不必知道方法名；
* 读模型（:mod:`pyosis.model`）用它把命令流字段对到 pyosis 的形参名上。
"""

from __future__ import annotations

import inspect
from functools import lru_cache
from typing import Any, Callable, Mapping, NamedTuple, Sequence

__all__ = [
    "Dispatch",
    "WithType",
    "UnknownType",
    "Binding",
    "resolve",
    "call",
    "bind",
    "table",
    "table_of",
]

#: 表里表示「其余取值都走这个」的兜底键
ANY = "*"


class UnknownType(ValueError):
    """类型字段的取值不在分发表里。"""


class Dispatch:
    """一级分发：按 ``field`` 的值在 ``table`` 里选方法。

    ``table`` 的值是方法名（``str``）、:class:`WithType` 或下一级 :class:`Dispatch`。
    """

    __slots__ = ("field", "table")

    def __init__(self, field: str, table: Mapping[str, Any]) -> None:
        self.field = field
        self.table = dict(table)

    def __repr__(self) -> str:
        return f"Dispatch({self.field!r}, {sorted(self.table)})"


class WithType(NamedTuple):
    """目标方法自己也接收类型字段。

    命令流里类型字段就是方法的第一个形参（加劲肋的 LL / LR 共用一个方法），
    这时类型字段既用来选方法，也原样传下去。
    """

    method: str


class Binding(NamedTuple):
    """命令流字段与 pyosis 方法形参的对应关系。"""

    #: 选中的方法名
    method: str
    #: 与未被分发消耗的字段一一对应的形参名（变长尾参数只出现一次）
    names: list[str]
    #: 被分发消耗的字段下标（类型字段及其后的各级类型字段）
    consumed: list[int]
    #: ``consumed`` 各字段的名字（表里每一级 :class:`Dispatch` 指名的字段名）
    discriminators: list[str]
    #: 变长尾形参名，没有则为 None
    variadic: str | None


def _key(value: Any) -> str:
    return str(value).strip().upper()


def table(attr: Mapping[str, Any]) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """装饰器：把分发表挂到分发方法上。

    类上只有一张表时直接用类属性 ``CREATORS``；一个类里有多个分发方法各管一张表
    （截面对象的加劲肋、纵筋、箍筋）时用它标明。
    """

    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        func.dispatch_table = attr  # type: ignore[attr-defined]
        return func

    return decorator


def table_of(cls: type, entry: str) -> Mapping[str, Any] | None:
    """分发方法用的分发表：方法上挂的优先，仅 create 回退到类上的 ``CREATORS``。"""
    return (
        getattr(getattr(cls, entry), "dispatch_table", None)
        or (getattr(cls, "CREATORS", None) if entry == "create" else None)
    )


def _lookup(node: Any, value: Any, field: str) -> Any:
    table = node.table if isinstance(node, Dispatch) else node
    key = _key(value)
    if key in table:
        return table[key]
    if ANY in table:
        return table[ANY]
    raise UnknownType(f"未知 {field}: {value!r}，支持: {', '.join(sorted(table))}")


def resolve(
    table: Mapping[str, Any],
    values: Sequence[Any],
    *,
    field: str = "type",
    aliases: Mapping[str, str] | None = None,
) -> tuple[str, int, int | None]:
    """按 ``values`` 逐级查表。

    Returns:
        ``(方法名, 消耗的字段数, 需要回传给方法的类型字段下标)``；最后一项在
        没用 :class:`WithType` 时为 None。

    顶层 ``table`` 是普通 dict；深层用 :class:`Dispatch` 包装。
    """
    node: Any = table
    used = 0
    name = field
    while True:
        if used >= len(values):
            raise UnknownType(f"缺少 {name} 字段")
        value = values[used]
        if used == 0 and aliases:
            value = aliases.get(_key(value), _key(value))
        node = _lookup(node, value, name)
        used += 1
        if isinstance(node, Dispatch):
            name = node.field
        elif isinstance(node, WithType):
            return node.method, used, used - 1
        else:
            return node, used, None


def call(
    obj: Any,
    table: Mapping[str, Any],
    type_value: Any,
    *args: Any,
    ctx: Sequence[Any] = (),
    field: str = "type",
    aliases: Mapping[str, str] | None = None,
    **kwargs: Any,
) -> Any:
    """按类型字段选方法并调用。

    Args:
        obj: 管理层实例
        table: 分发表
        type_value: 类型字段的值
        *args: 类型字段之后的字段，原样透传
        ctx: 上下文字段（编号、名称等），作为目标方法的前几个位置实参
    """
    values = (type_value, *args)
    name, used, keep = resolve(table, values, field=field, aliases=aliases)
    tail = list(args[used - 1:])
    if keep is not None:
        tail.insert(0, values[keep])
    return getattr(obj, name)(*ctx, *tail, **kwargs)


_signature = lru_cache(maxsize=1024)(inspect.signature)


def _split_signature(func: Callable[..., Any]) -> tuple[list[str], int]:
    """返回 ``(去掉 self 的形参名, 类型字段形参的下标)``。

    类型字段 = ``*args`` 之前的最后一个形参；它前面的都是上下文字段。
    """
    params = [p for p in _signature(func).parameters.values() if p.name != "self"]
    for i in range(len(params) - 1, -1, -1):
        if params[i].kind is inspect.Parameter.VAR_POSITIONAL:
            return [p.name for p in params], i - 1
    raise TypeError(f"{func.__qualname__} 没有 *args，不是分发方法")


def bind(
    cls: type,
    table: Mapping[str, Any],
    fields: Sequence[Any],
    *,
    entry: str = "create",
    aliases: Mapping[str, str] | None = None,
) -> Binding:
    """把命令流字段对到 ``cls`` 上分发方法选中的目标方法形参名。

    分发方法的形参顺序就是命令流字段顺序；类型字段可能是一个（``type``），
    也可能是连着或隔着上下文形参的几个（``s_type`` / ``area``）。表里每一级
    :class:`Dispatch` 如果指名了分发方法的某个形参，就按那个形参的位置取字段，
    否则取上一级之后的下一个字段。

    Args:
        cls: 管理层类（``SectionManager`` / ``LoadCase`` …）
        table: 类上的分发表
        fields: 命令流字段（不含命令名）
        entry: 分发方法名
        aliases: 类型别名表（``TYPE_ALIASES``）

    Returns:
        :class:`Binding`；字段数与形参数对不上时由调用方判断。
    """
    _, disc = _split_signature(getattr(cls, entry))
    entry_params = [
        p for p in _signature(getattr(cls, entry)).parameters.values()
        if p.name != "self"
    ]
    entry_names = [p.name for p in entry_params]

    positions: list[int] = []
    discriminators: list[str] = []
    node: Any = table
    field = table.field if isinstance(table, Dispatch) else entry_names[disc]
    pos = entry_names.index(field) if field in entry_names else disc

    # 旧版命令流的类型名与新版重名，按字段数改走历史方法（与 create 的处理一致）
    legacy = getattr(cls, "LEGACY_BY_ARITY", None)
    type_value = fields[pos] if pos < len(fields) else None
    if aliases and type_value is not None:
        type_value = aliases.get(_key(type_value), _key(type_value))
    legacy_key = (_key(type_value), len(fields) - pos - 1) if type_value is not None else None
    if legacy and legacy_key in legacy:
        positions = [pos]
        discriminators = [field]
        node = legacy[legacy_key]
    else:
        while True:
            if field in entry_names:
                pos = entry_names.index(field)
            if pos >= len(fields):
                raise UnknownType(f"缺少 {field} 字段")
            value = fields[pos]
            if not positions and aliases:
                value = aliases.get(_key(value), _key(value))
            positions.append(pos)
            discriminators.append(field)
            node = _lookup(node, value, field)
            if not isinstance(node, Dispatch):
                break
            field = node.field
            pos += 1

    keep = positions[-1] if isinstance(node, WithType) else None
    method = node.method if isinstance(node, WithType) else node

    head = [
        p.name
        for i, p in enumerate(entry_params)
        if i not in positions
        and p.kind not in (inspect.Parameter.VAR_POSITIONAL, inspect.Parameter.VAR_KEYWORD)
    ]

    target = _signature(getattr(cls, method)).parameters
    names = [p.name for p in target.values() if p.name != "self"]
    if names[: len(head)] != head:
        raise TypeError(
            f"{cls.__name__}.{method} 的前 {len(head)} 个形参 {names[:len(head)]} "
            f"与 {entry} 的上下文字段 {head} 不一致"
        )
    tail = names[len(head):]
    variadic = None
    for p in target.values():
        if p.kind is inspect.Parameter.VAR_POSITIONAL:
            variadic = p.name

    consumed = [p for p in positions if p != keep]
    consumed_names = [d for p, d in zip(positions, discriminators) if p != keep]

    return Binding(
        method=method,
        names=head + tail,
        consumed=consumed,
        discriminators=consumed_names,
        variadic=variadic,
    )
