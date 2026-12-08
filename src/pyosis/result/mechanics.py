"""受力结果的读数量工具。

只读结果、只算指标，不含阈值判定。``metrics(data)`` 的输入是
:func:`collect_results` 采到的 dict（或同结构的 ``to_dict("records")`` 数据），
返回 kN / kN·m / MPa / mm 口径的关键指标。

    >>> from pyosis import OSISEngine
    >>> from pyosis.result import bridge_stage, collect_results, metrics
    >>> engine = OSISEngine()
    >>> last = bridge_stage(engine.stage.all())
    >>> m = metrics(collect_results(engine, last.name, stage_names=[last.name]))
    >>> m["reaction_sum"]
"""

from __future__ import annotations

import math
from typing import Any, Iterable, Sequence

# JTG 3362-2018 表 3.1.3：混凝土等级 → (fck, ftk)，MPa
STRENGTH: dict[int, tuple[float, float]] = {
    20: (13.4, 1.54),
    25: (16.7, 1.78),
    30: (20.1, 2.01),
    35: (23.4, 2.20),
    40: (26.8, 2.40),
    45: (29.6, 2.51),
    50: (32.4, 2.65),
    55: (35.5, 2.74),
    60: (38.5, 2.85),
    65: (41.5, 2.93),
    70: (44.5, 3.00),
    75: (47.4, 3.05),
    80: (50.2, 3.10),
}


def concrete_strength(grade: int | str | None) -> tuple[float | None, float | None]:
    """混凝土 fck / ftk（MPa），按 JTG 3362-2018 表 3.1.3。"""
    if grade is None:
        return None, None
    if isinstance(grade, str):
        digits = "".join(ch for ch in grade if ch.isdigit())
        grade = int(digits) if digits else None
    if grade is None:
        return None, None
    return STRENGTH.get(int(grade), (None, None))


def girder_elements(
    nodes: Iterable[Sequence[float]],
    elements: Iterable[Sequence[Any]],
) -> tuple[set[int], set[int]]:
    """按几何认主梁单元：沿桥向（dx > 0）且竖向坡度 ≤ 0.2 的梁。

    Args:
        nodes: ``[[no, x, y, z], ...]``。
        elements: ``[[no, node_i, node_j], ...]`` 或 ``[{"no", "node1", "node2"}]``。

    Returns:
        ``(主梁单元号集合, 主梁节点号集合)``
    """
    xyz = {n[0]: n[1:] for n in nodes}
    girder: set[int] = set()
    girder_nodes: set[int] = set()
    for item in elements:
        if isinstance(item, dict):
            no, i, j = item.get("no"), item.get("node1"), item.get("node2")
        else:
            no, i, j = item[0], item[1], item[2]
        if i not in xyz or j not in xyz:
            continue
        dx = abs(xyz[i][0] - xyz[j][0])
        dz = abs(xyz[i][2] - xyz[j][2])
        if dx > 1e-6 and dz <= 0.2 * dx:
            girder.add(no)
            girder_nodes |= {i, j}
    return girder, girder_nodes


def _stage_get(stage: Any, key: str, default: Any = None) -> Any:
    if isinstance(stage, dict):
        return stage.get(key, default)
    return getattr(stage, key, default)


def _stage_list(stages: Any) -> list[Any]:
    if isinstance(stages, dict):
        return [stages[no] for no in sorted(stages)]
    return sorted(stages, key=lambda s: _stage_get(s, "no", 0))


def _analysis_cases(stage: Any) -> list[Any]:
    cases = _stage_get(stage, "analysis_cases")
    if cases is None:
        cases = _stage_get(stage, "analyses", [])
    return list(cases or [])


def bridge_stages(stages: Any) -> tuple[list[Any], Any | None]:
    """施工阶段 → (成桥前可求解阶段, 第一个长期/带分析工况的阶段)。

    成桥阶段是最后一个没有长期徐变（≥1000 天）且不带活载/沉降分析的阶段。
    """
    ordered = _stage_list(stages)
    keep = []
    for st in ordered:
        if (_stage_get(st, "duration", 0.0) or 0.0) >= 1000 or _analysis_cases(st):
            return keep, st
        keep.append(st)
    return keep, None


def bridge_stage(stages: Any) -> Any | None:
    """成桥阶段（:func:`bridge_stages` 的最后一个可求解阶段）。"""
    keep, _ = bridge_stages(stages)
    return keep[-1] if keep else None


def _stage_name(stage: Any) -> str:
    return str(_stage_get(stage, "name", ""))


def _stress_rows(engine: Any, stage_name: str) -> list[dict[str, Any]]:
    try:
        df = engine.result.element_stress(f"_合计_{stage_name}")
    except RuntimeError:
        return []
    return df[df["point"].isin(["Min", "Max"])].to_dict("records")


def collect_results(
    engine: Any,
    last: str,
    *,
    stage_names: Sequence[str] | None = None,
    long_stage: str | None = None,
) -> dict[str, Any]:
    """从求解后的 OSIS 实例读结果，整理成 :func:`metrics` 的输入。

    Args:
        engine: :class:`pyosis.OSISEngine`。
        last: 成桥阶段的荷载工况后缀（阶段名）。
        stage_names: 要取施工阶段应力的阶段名；None 不取。
        long_stage: 徐变长期阶段名；给了就取长期应力。

    Returns:
        dict，键与 OSIS 结果表对应：``nodes`` / ``elements`` /
        ``support_reaction`` / ``element_force`` / ``displacement`` /
        ``element_stress`` / ``long_stress`` / ``last``。
    """
    all_elements = engine.element.all()
    data: dict[str, Any] = {
        "last": last,
        "nodes": [[n.no, n.x, n.y, n.z] for n in engine.node.all()],
        "elements": [[e.no, e.node_i, e.node_j] for e in all_elements],
    }
    names = [f"_合计_{last}", f"_恒载_{last}"]
    data["support_reaction"] = engine.result.support_reaction(names).to_dict("records")
    data["element_force"] = engine.result.element_force(names).to_dict("records")
    data["displacement"] = (
        engine.result.node_displacement(names[1])[["loadCase", "no", "uz"]]
        .to_dict("records")
    )
    data["element_stress"] = [
        row for name in (stage_names or []) for row in _stress_rows(engine, name)
    ]
    data["long_stress"] = _stress_rows(engine, long_stage) if long_stage else []
    return data


def _girder_sets(data: dict[str, Any]) -> tuple[set[int], set[int]]:
    return girder_elements(data["nodes"], data["elements"])


def split_dead_prestress(
    data: dict[str, Any], girder: set[int] | None = None
) -> dict[str, Any]:
    """恒载与预应力效应拆分：合计 − 恒载 = 预应力（含时变）。

    Returns:
        ``{"element", "node", "m_dead", "m_ps", "balance"}``，弯矩单位 kN·m；
        ``balance`` = −M_ps / M_dead（预应力抵消恒载弯矩的比例）。
    """
    if girder is None:
        girder, _ = _girder_sets(data)
    last = data["last"]
    total, dead = f"_合计_{last}", f"_恒载_{last}"
    my: dict[str, dict[tuple[int, int], float]] = {total: {}, dead: {}}
    for r in data["element_force"]:
        if r["loadCase"] in my and r["ele"] in girder:
            my[r["loadCase"]][(r["ele"], r["node"])] = r["my"] / 1e3
    if not my[dead]:
        return {}
    key = max(my[dead], key=lambda k: abs(my[dead][k]))
    m_dead = my[dead][key]
    m_ps = my[total].get(key, 0.0) - m_dead
    return {
        "element": key[0],
        "node": key[1],
        "m_dead": m_dead,
        "m_ps": m_ps,
        "balance": -m_ps / m_dead if abs(m_dead) > 1e-6 else None,
    }


def stress_extremes(
    data: dict[str, Any], girder: set[int] | None = None
) -> dict[str, Any]:
    """主梁应力极值（MPa）：成桥 final、施工阶段 stage、长期 long。"""
    if girder is None:
        girder, _ = _girder_sets(data)
    total = f"_合计_{data['last']}"
    rows = [r for r in data.get("element_stress", []) if r["ele"] in girder]
    parts = {
        "final": [r for r in rows if r["loadCase"] == total],
        "stage": rows,
        "long": [r for r in data.get("long_stress", []) if r["ele"] in girder],
    }
    out: dict[str, Any] = {}
    for key, part in parts.items():
        if not part:
            continue
        hi = max(part, key=lambda r: r["sxComp"])
        lo = min(part, key=lambda r: r["sxComp"])
        where = lambda r: f"{r['loadCase'][len('_合计_'):]} 单元 {r['ele']}"  # noqa: E731
        out[f"{key}_max"] = hi["sxComp"] / 1e6
        out[f"{key}_max_at"] = where(hi)
        out[f"{key}_min"] = lo["sxComp"] / 1e6
        out[f"{key}_min_at"] = where(lo)
    return out


def metrics(data: dict[str, Any]) -> dict[str, Any]:
    """求解结果 → 关键指标（kN、kN·m、MPa、mm）。只看数，不做判定。"""
    xyz = {n[0]: n[1:] for n in data["nodes"]}
    girder, girder_nodes = _girder_sets(data)
    last = data["last"]
    total, dead = f"_合计_{last}", f"_恒载_{last}"
    out: dict[str, Any] = {}

    reactions: dict[int, float] = {}
    for r in data["support_reaction"]:
        if r["loadCase"] == total:
            reactions[r["no"]] = reactions.get(r["no"], 0.0) + r["fz"] / 1e3
    out["reaction_sum"] = sum(reactions.values())
    out["reactions"] = {no: round(v, 1) for no, v in sorted(reactions.items())}
    if data.get("weight"):
        out["weight"] = data["weight"] / 1e3
        out["weight_ratio"] = out["reaction_sum"] / out["weight"]

    xs = sorted({round(xyz[no][0], 2) for no in reactions if no in xyz})
    span = max((b - a for a, b in zip(xs, xs[1:])), default=0.0)
    uz = [
        abs(r["uz"])
        for r in data.get("displacement", [])
        if r["loadCase"] == dead and r["no"] in girder_nodes
    ]
    if span > 0 and uz:
        out["span"] = span
        out["deflection"] = max(uz) * 1e3
        out["sag"] = max(uz) / span

    split = split_dead_prestress(data, girder)
    if split:
        out.update(
            balance_ele=split["element"],
            m_dead=split["m_dead"],
            m_ps=split["m_ps"],
            balance=split["balance"],
        )

    out.update(stress_extremes(data, girder))
    return out


def estimate_self_weight(
    model: Any, *, default_unit_weight: float = 26.0
) -> float:
    """按 单元长度 × 两端截面平均面积 × 材料容重 估算结构自重（kN）。

    Args:
        model: :class:`pyosis.model.Model`。
        default_unit_weight: 材料没有 ``unit_weight`` 时的容重（kN/m³），默认 26。

    Returns:
        自重合计（kN）。
    """
    from ..model.quantities import section_area

    nodes = model.nodes
    areas: dict[int, float] = {}
    for no, sec in model.sections.items():
        a = sec.get("area")
        if a is None:
            a = section_area(sec)
        areas[no] = float(a) if a is not None else 0.0
    unit_weights = {
        no: float(m.get("unit_weight") or default_unit_weight)
        for no, m in model.materials.items()
    }
    total = 0.0
    for e in model.elements:
        if e.get("type") != "BEAM3D":
            continue
        n1, n2 = nodes.get(e["node1"]), nodes.get(e["node2"])
        if not n1 or not n2:
            continue
        secs = [s for s in (e.get("sec1"), e.get("sec2")) if s in areas]
        if not secs:
            continue
        avg_area = sum(areas[s] for s in secs) / len(secs)
        total += math.dist(n1, n2) * avg_area * unit_weights.get(e.get("mat"), default_unit_weight)
    return total
