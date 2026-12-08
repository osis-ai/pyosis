"""两个模型的比较：对象级增删改 + 构造量前后值。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .schema import Model
from .quantities import quantities, snapshot


def _as_model(x: Model | str | Path) -> Model:
    if isinstance(x, Model):
        return x
    from .reader import read_model

    return read_model(x)


def _same(a: Any, b: Any) -> bool:
    return json.dumps(a, sort_keys=True, ensure_ascii=False, default=str) == json.dumps(
        b, sort_keys=True, ensure_ascii=False, default=str
    )


def _flatten(value: Any, prefix: str = "") -> dict[str, Any]:
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in value.items():
            out.update(_flatten(v, f"{prefix}.{k}" if prefix else str(k)))
        return out or {prefix: value}
    if isinstance(value, (list, tuple)):
        out = {}
        for i, v in enumerate(value):
            out.update(_flatten(v, f"{prefix}[{i}]"))
        return out or {prefix: value}
    return {prefix: value}


def _diff_mapping(a: dict[Any, Any], b: dict[Any, Any]) -> dict[str, Any]:
    removed, added, modified = [], [], []
    for key in sorted(a, key=str):
        if key not in b:
            removed.append({"key": key, "value": a[key]})
            continue
        if _same(a[key], b[key]):
            continue
        fa, fb = _flatten(a[key]), _flatten(b[key])
        for field in sorted(set(fa) | set(fb), key=str):
            if field in fa and field in fb and _same(fa[field], fb[field]):
                continue
            modified.append(
                {"key": key, "field": field, "before": fa.get(field), "after": fb.get(field)}
            )
    for key in sorted(b, key=str):
        if key not in a:
            added.append({"key": key, "value": b[key]})
    return {"removed": removed, "added": added, "modified": modified}


def _diff_sequence(a: list[Any], b: list[Any]) -> dict[str, Any]:
    ca: dict[str, Any] = {}
    cb: dict[str, Any] = {}
    for item in a:
        ca.setdefault(json.dumps(item, sort_keys=True, ensure_ascii=False, default=str), item)
    for item in b:
        cb.setdefault(json.dumps(item, sort_keys=True, ensure_ascii=False, default=str), item)
    return {
        "removed": [v for k, v in ca.items() if k not in cb],
        "added": [v for k, v in cb.items() if k not in ca],
        "modified": [],
    }


_EXTRA_DISPLAY = {
    "height_exponent": ("截面尺寸", "梁高曲线指数", ""),
    "deck_width": ("截面尺寸", "桥面宽", "m"),
    "cantilever_width": ("截面尺寸", "悬臂宽", "m"),
    "plate_clear_span": ("截面尺寸", "板净跨", "m"),
    "web_clear_h": ("截面尺寸", "承托间净高", "m"),
    "n_webs": ("截面尺寸", "腹板块数", ""),
    "tw_total": ("截面尺寸", "腹板总厚", "m"),
    "support_tw": ("截面尺寸", "支点腹板厚", "m"),
    "support_top": ("截面尺寸", "支点顶板厚", "m"),
    "two_end_tension_ratio": ("材料配筋", "两端张拉力比", ""),
    "self_weight_factor": ("建模参数", "自重系数", ""),
    "pavement_load_kn_m2": ("建模参数", "桥面铺装集度", "kN/m²"),
    "guardrail_line_kn_m": ("建模参数", "护栏线荷载", "kN/m"),
}


def _display_quantities(model: Model) -> dict[tuple[str, str], dict[str, Any]]:
    out: dict[tuple[str, str], dict[str, Any]] = {}
    for row in snapshot(model):
        out[(row["group"], row["name"])] = {
            "value": row["value"],
            "unit": row["unit"],
        }
    q = quantities(model)
    for key, (group, name, unit) in _EXTRA_DISPLAY.items():
        value = q.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            out[(group, name)] = {"value": value, "unit": unit}
    if q.get("end_diaphragm"):
        out[("截面尺寸", "梁端横隔板")] = {
            "value": bool(q["end_diaphragm"].get("present")),
            "unit": "",
        }
    constraints = q.get("support_constraints") or {}
    if constraints:
        out[("建模参数", "约束矩阵秩")] = {"value": constraints.get("rank"), "unit": ""}
    element = q.get("element_length") or {}
    if element:
        out[("建模参数", "最长梁单元")] = {"value": element.get("length"), "unit": "m"}
    if q.get("tension_ages"):
        out[("建模参数", "张拉时龄期")] = {
            "value": "/".join(f"{v:g}" for v in q["tension_ages"]),
            "unit": "天",
        }
    if q.get("gradient_temperature"):
        out[("建模参数", "梯度温度 T1")] = {
            "value": q["gradient_temperature"][0].get("T1"),
            "unit": "°C",
        }
    return out


def diff_models(a: Model | str | Path, b: Model | str | Path) -> dict[str, Any]:
    """比较两个模型。

    Args:
        a: 旧模型（:class:`Model` 或 .out 路径）。
        b: 新模型（:class:`Model` 或 .out 路径）。

    Returns:
        ``{"objects": {...}, "quantities": [{"group", "name", "before", "after", "unit"}]}``

        ``objects`` 的每个键给出 ``removed`` / ``added`` / ``modified``；``modified``
        每项是 ``{"key", "field", "before", "after"}``。节点、单元、截面、材料、
        边界、阶段按编号，组、钢束特性/形状/线形、荷载工况按名字，荷载与预应力
        张拉按整条记录比对。

    Examples:
        >>> from pyosis import diff_models
        >>> d = diff_models("old.out", "new.out")
        >>> d["quantities"][0]
        {'group': '总体布置', 'name': '主跨', 'before': 62.0, 'after': 65.0, 'unit': 'm'}
    """
    ma, mb = _as_model(a), _as_model(b)
    objects = {
        "nodes": _diff_mapping(ma.nodes, mb.nodes),
        "elements": _diff_mapping(
            {e["no"]: e for e in ma.elements}, {e["no"]: e for e in mb.elements}
        ),
        "sections": _diff_mapping(ma.sections, mb.sections),
        "materials": _diff_mapping(ma.materials, mb.materials),
        "rebar": _diff_mapping(ma.rebar, mb.rebar),
        "element_groups": _diff_mapping(ma.element_groups, mb.element_groups),
        "boundary_groups": _diff_mapping(ma.boundary_groups, mb.boundary_groups),
        "boundaries": _diff_mapping(ma.boundaries, mb.boundaries),
        "load_cases": _diff_mapping(ma.load_cases, mb.load_cases),
        "loads": _diff_sequence(ma.loads, mb.loads),
        "tendon_props": _diff_mapping(ma.tendon_props, mb.tendon_props),
        "tendon_shapes": _diff_mapping(ma.tendon_shapes, mb.tendon_shapes),
        "curves": _diff_mapping(ma.curves, mb.curves),
        "pst": _diff_sequence(ma.pst, mb.pst),
        "stages": _diff_mapping(ma.stages, mb.stages),
        "trans_reduction": _diff_sequence(ma.trans_reduction, mb.trans_reduction),
        "component_thickness": _diff_mapping(
            ma.component_thickness, mb.component_thickness
        ),
    }
    qa, qb = _display_quantities(ma), _display_quantities(mb)
    qdiff = []
    for key in sorted(set(qa) | set(qb), key=str):
        va, vb = qa.get(key), qb.get(key)
        if va is not None and vb is not None and _same(va["value"], vb["value"]):
            continue
        qdiff.append(
            {
                "group": key[0],
                "name": key[1],
                "before": va["value"] if va else None,
                "after": vb["value"] if vb else None,
                "unit": (va or vb or {}).get("unit", ""),
            }
        )
    return {"objects": objects, "quantities": qdiff}
