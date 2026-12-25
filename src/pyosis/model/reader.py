"""从已绑定的 Python API 调用生成临时分析快照，不执行调用或写回 OSIS。

传了 ``path`` 时不连 OSIS，服务器上只有 .out 也能用：

    >>> from pyosis import read_model
    >>> m = read_model("model.out")
    >>> m.nodes[1]
    (0.12, 0.0, 0.0)
"""

from __future__ import annotations

import re
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Any, Iterable

if TYPE_CHECKING:
    from ..core.engine import OSISEngine

from ..transfer.calls import PythonCall, read_calls
from .schema import Model

_RANGE_RE = re.compile(r"^(\d+)\s*(?:to|-)\s*(\d+)(?:by(\d+))?$", re.IGNORECASE)
_STRAND_AREA_MM2 = {
    9.5: 54.8,
    12.7: 98.7,
    12.9: 100.0,
    15.2: 140.0,
    15.7: 150.0,
    17.8: 191.0,
    21.6: 285.0,
}


def _num(value: Any, default: float | None = None) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _int(value: Any, default: int | None = None) -> int | None:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return default


def _bar_diameter_mm(value: Any) -> float | None:
    if isinstance(value, str) and value.upper().startswith("D"):
        return _num(value[1:])
    return _num(value)


def _strand_area_m2(diameter_mm: float) -> float:
    for key, area in _STRAND_AREA_MM2.items():
        if abs(diameter_mm - key) < 0.05:
            return area * 1e-6
    return 3.141592653589793 * (diameter_mm * 1e-3 / 2.0) ** 2


def expand_ids(specs: Iterable[Any], universe: Iterable[int] | None = None) -> list[int]:
    """展开编号参数：3 / "3" / "1to4" / "1to10by2" / "*"（全部，需给 universe）。"""
    out: list[int] = []
    for spec in specs:
        if isinstance(spec, bool):
            continue
        if isinstance(spec, int):
            out.append(spec)
            continue
        if isinstance(spec, float) and spec.is_integer():
            out.append(int(spec))
            continue
        text = str(spec).strip()
        if not text:
            continue
        if text == "*":
            out.extend(universe or ())
            continue
        match = _RANGE_RE.fullmatch(text)
        if match:
            lo, hi = int(match.group(1)), int(match.group(2))
            step = int(match.group(3) or 1)
            out.extend(range(min(lo, hi), max(lo, hi) + 1, step))
        elif text.lstrip("+-").isdigit():
            out.append(int(text))
    return out


# ──────────────────────────────────────────────
# 截面
# ──────────────────────────────────────────────

_SECTION_KEYS = (
    "h", "tt", "tb", "tt1", "tt2", "tw", "tw2",
    "bt_l", "bt_r", "bb_l", "bb_r", "bs", "bm", "bc", "bb", "bj",
    "tc_l", "tc_r", "bc_l", "bc_r",
    "bh", "hh", "x", "yh", "xi1", "yi1", "xi2", "yi2",
)
# 形参名与归一化键不同名的少数几处
_SECTION_ALIASES = {
    "tw1": "tw",
}
_CHAMFER_PAIRS = (
    ("xi1", "tt1"), ("xi2", "tt2"), ("xi3", "yi3"), ("xi4", "tt4"),
    ("xi5", "yi5"), ("xi6", "tt6"), ("xi7", "yi7"),
)


def _parse_section(raw: dict[str, Any]) -> dict[str, Any] | None:
    no = _int(raw.get("no"))
    if no is None:
        return None
    stype = str(raw.get("type") or "").upper()
    out: dict[str, Any] = {"no": no, "name": raw.get("name", ""), "type": stype}
    out["girder_pos"] = raw.get("girder_pos")
    for key in _SECTION_KEYS:
        out[key] = None
    for name, value in raw.items():
        key = _SECTION_ALIASES.get(name, name)
        if key in _SECTION_KEYS:
            out[key] = _num(value) if isinstance(value, (int, float)) else value
    out["h"] = _num(raw.get("h"))

    cells = [_num(raw.get(f"bi{i}")) for i in range(1, 5)]
    cells = [w for w in cells if w and w > 0]
    n_cell = _int(raw.get("cell_num"))
    out["n_cell"] = n_cell
    out["cells"] = cells[:n_cell] if isinstance(n_cell, int) and n_cell > 0 else cells
    # 倒角成对给（宽, 高）；多室箱梁的倒角含义随箱室数变化，只在单室时汇总
    out["box_chamfers"] = []
    if n_cell == 1:
        for w_name, h_name in _CHAMFER_PAIRS:
            w, hh = _num(raw.get(w_name)), _num(raw.get(h_name))
            if w is not None and hh is not None and w > 0 and hh > 0:
                out["box_chamfers"].append((w, hh))
    out["raw"] = raw
    return out


def _crossings(ring: list[tuple[float, float]], z: float) -> list[float]:
    """水平线与轮廓的交点 y，升序。"""
    return sorted(
        y1 + (z - z1) * (y2 - y1) / (z2 - z1)
        for (y1, z1), (y2, z2) in zip(ring, ring[1:] + ring[:1])
        if (z1 > z) != (z2 > z)
    )


def _box_from_contour(matrix: Any) -> dict[str, Any]:
    """CUSTOM 轮廓（每行 环号, y, z；第 1 环是外轮廓）→ 箱梁各板件尺寸；不是带悬臂的箱形返回空。

    shortcut: 只认“一个外轮廓 + 若干箱室”，无孔或顶板不比底板宽的（桥墩等）不认；要支持 T 梁轮廓时再扩。
    """
    rings: dict[Any, list[tuple[float, float]]] = {}
    for row in matrix.as_list() if matrix is not None else []:
        if len(row) != 3 or any(_num(v) is None for v in row):
            return {}
        rings.setdefault(row[0], []).append((float(row[1]), float(row[2])))
    if len(rings) < 2 or any(len(r) < 3 for r in rings.values()):
        return {}
    outer, *holes = rings.values()
    ys, zs = [y for y, _ in outer], [z for _, z in outer]
    top, bottom = max(zs), min(zs)
    foot = [y for y, z in outer if z - bottom < 1e-3]
    if max(ys) - min(ys) <= max(foot) - min(foot) + 1e-3:
        return {}
    webs, cells, faces = [], [], []
    holes.sort(key=lambda r: min(y for y, _ in r))
    for hole in holes:
        hz = [z for _, z in hole]
        z = (max(hz) + min(hz)) / 2 + 1e-6
        inner, skin = _crossings(hole, z), _crossings(outer, z)
        if len(inner) < 2 or len(skin) < 2:
            return {}
        cells.append(inner[-1] - inner[0])
        faces.append((skin[0], inner[0], inner[-1], skin[-1]))
    webs = [faces[0][1] - faces[0][0], faces[-1][3] - faces[-1][2]]
    webs += [b[1] - a[2] for a, b in zip(faces, faces[1:])]
    if min(webs) <= 0:
        return {}

    def area(ring: list[tuple[float, float]]) -> float:
        return abs(sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(ring, ring[1:] + ring[:1]))) / 2

    axis = (max(foot) + min(foot)) / 2
    edges = [[z for y, z in outer if abs(y - e) < 1e-3] for e in (min(ys), max(ys))]
    return {
        "h": top - bottom,
        "tt": min(top - max(z for _, z in r) for r in holes),
        "tb": min(min(z for _, z in r) - bottom for r in holes),
        "tw": min(webs),
        "bt_l": axis - min(ys), "bt_r": max(ys) - axis,
        "bb_l": axis - min(foot), "bb_r": max(foot) - axis,
        "bc_l": faces[0][0] - min(ys), "bc_r": max(ys) - faces[-1][3],
        "tc_l": max(edges[0]) - min(edges[0]), "tc_r": max(edges[1]) - min(edges[1]),
        "n_cell": len(holes), "cells": cells,
        "area": area(outer) - sum(area(r) for r in holes),
    }


# ──────────────────────────────────────────────
# 钢束
# ──────────────────────────────────────────────


def _parse_tendon_prop(raw: dict[str, Any]) -> tuple[str, dict[str, Any]] | None:
    name = raw.get("name")
    if not isinstance(name, str):
        return None
    prop: dict[str, Any] = {
        "type": str(raw.get("s_type") or "").upper(),
        "mat": raw.get("mat"),
    }
    d_mm, n = _num(raw.get("diameter")), _int(raw.get("num"))
    prop["d_mm"] = d_mm
    prop["n"] = n
    area = _num(raw.get("val"))
    if area is not None:
        # 5.2 自定义面积为单根面积（当前长度单位的平方），末列是每束根数。
        if "strands" in raw:
            prop["n"] = _int(raw["strands"], 1)
            area *= prop["n"]
        elif area >= 1e-2:  # 旧导出沿用原先的 mm² 兼容处理
            area *= 1e-6
    if area is None and d_mm and n:
        area = _strand_area_m2(d_mm) * n
    prop["area_m2"] = area
    prop["pipe"] = _num(raw.get("pipe"))
    prop["mu"] = _num(raw.get("friction_coeff"))
    prop["k"] = _num(raw.get("deviation_coeff"))
    prop["anchor"] = (_num(raw.get("starting_deform")), _num(raw.get("end_deform")))
    prop["tension_coeff"] = _num(raw.get("tensioning_coeff"))
    prop["relax"] = _num(raw.get("relaxation_coeff"))
    prop["raw"] = raw
    return name, prop


def _parse_tendon_shape(raw: dict[str, Any]) -> tuple[str, dict[str, Any]] | None:
    name = raw.get("name")
    if not isinstance(name, str):
        return None
    curves = raw.get("param")
    if curves is None:
        single = raw.get("curve_name")
        curves = [single] if isinstance(single, str) and single else []
    return name, {
        "name": name,
        "n_num": _int(raw.get("n_num"), 1) or 1,
        "prop": raw.get("prop"),
        "group": raw.get("element_group"),
        "element_group": raw.get("element_group"),
        "layout": str(raw.get("layout_type") or "").upper(),
        "curves": [c for c in curves if isinstance(c, str)],
        "raw": raw,
    }


def _parse_curve(raw: dict[str, Any]) -> tuple[str, dict[str, Any]] | None:
    name = raw.get("name")
    if not isinstance(name, str):
        return None
    dim_text = str(raw.get("type") or "").upper()
    step = 4 if dim_text.endswith("3D") else 3
    nums = [n for n in (_num(x) for x in raw.get("coordinates") or []) if n is not None]
    pts = [tuple(nums[k : k + step]) for k in range(0, len(nums) - step + 1, step)]
    return name, {
        "dim": 3 if step == 4 else 2,
        "type": dim_text,
        "purpose": raw.get("owner"),
        "pts": pts,
        "raw": raw,
    }


# ──────────────────────────────────────────────
# 组 / 边界指派 / 阶段
# ──────────────────────────────────────────────


def _apply_group(
    groups: dict[str, list[int]],
    raw: dict[str, Any],
    universe: Iterable[int] = (),
) -> None:
    """组定义：c 创建 / a 追加 / s 替换 / r 移除 / aa 全部加入 / ra 全部移除 / m 改名 / d 删除。"""
    name = raw.get("name")
    op = str(raw.get("op") or "").strip().lower()
    if not isinstance(name, str) or not op:
        return
    specs = expand_ids(raw.get("param") or [], universe)
    if op == "c":
        groups[name] = []
    elif op in ("a", "aa"):
        bucket = groups.setdefault(name, [])
        bucket.extend(x for x in specs if x not in bucket)
    elif op == "s":
        groups[name] = list(dict.fromkeys(specs))
    elif op in ("r", "ra"):
        if op == "ra":
            groups[name] = []
        else:
            removed = set(specs)
            groups[name] = [x for x in groups.setdefault(name, []) if x not in removed]
    elif op == "m":
        params = raw.get("param") or []
        new_name = params[0] if params else None
        if isinstance(new_name, str) and new_name:
            groups[new_name] = groups.pop(name, [])
    elif op == "d":
        groups.pop(name, None)


def _apply_assign(
    model: Model, raw: dict[str, Any], universe: Iterable[int]
) -> None:
    """边界指派：AsgnBd, 边界号, op, 节点列表。"""
    no = _int(raw.get("no"))
    if no is None:
        return
    slot = model.boundaries.setdefault(
        no, {"no": no, "type": None, "coor": "", "dofs": None, "nodes": [], "raw": {}}
    )
    op = str(raw.get("op") or "").strip().lower()
    ids = expand_ids(raw.get("param") or [], universe)
    if op in ("a", "aa"):
        slot["nodes"].extend(x for x in ids if x not in slot["nodes"])
    elif op in ("r", "ra"):
        removed = set(ids)
        slot["nodes"] = [] if op == "ra" else [x for x in slot["nodes"] if x not in removed]
    elif op in ("s", "sa"):
        slot["nodes"] = list(dict.fromkeys(ids))


def _stage(model: Model, no: int) -> dict[str, Any]:
    return model.stages.setdefault(
        no,
        {
            "no": no,
            "name": "",
            "duration": 0.0,
            "elements": [],
            "loadcases": [],
            "boundaries": [],
            "analyses": [],
        },
    )


def read_out(text: str | bytes, source: str | None = None) -> Model:
    """从 .out 文本或文件字节读取模型，支持 UTF-8、UTF-8 BOM 和 GBK。"""
    return from_calls(read_calls(text), source)


def from_calls(calls: Iterable[PythonCall], source: str | None = None) -> Model:
    """读取 Python 调用中的命名实参；仅投影分析所需对象，不维护引擎副本。"""
    model = Model(source=source)
    deferred: list[tuple[str, dict[str, Any]]] = []  # 组定义、边界指派，读完全部实体后回放

    matrices: dict[str, Any] = {}

    for call in calls:
        name, raw = call.command, call.arguments
        if name == "Matrix":  # 各截面常重复使用同一个矩阵名，取截面命令之前最近的一份
            matrices[call.args[0]] = call.args[1]
            continue
        if not raw:
            continue
        if name == "Node":
            no = _int(raw.get("no"))
            x, y, z = (_num(raw.get(k)) for k in ("x", "y", "z"))
            if no is not None and None not in (x, y, z):
                model.nodes[no] = (x, y, z)
        elif name == "Element":
            no = _int(raw.get("no"))
            if no is None:
                continue
            model.elements.append(
                {
                    "no": no,
                    "type": str(raw.get("type") or "").upper(),
                    "node1": _int(raw.get("node1")),
                    "node2": _int(raw.get("node2")),
                    "mat": _int(raw.get("mat")),
                    "sec1": _int(raw.get("sec1")),
                    "sec2": _int(raw.get("sec2")),
                    "raw": raw,
                }
            )
        elif name == "Section":
            section = _parse_section(raw)
            if section is not None:
                if section["type"] == "CUSTOM":
                    section.update(_box_from_contour(matrices.get(raw.get("contour_matrix"))))
                model.sections[section["no"]] = section
        elif name == "Material":
            no = _int(raw.get("no"))
            if no is None:
                continue
            model.materials[no] = {
                "no": no,
                "name": raw.get("name", ""),
                "kind": str(raw.get("type") or "").upper(),
                "code": raw.get("code", ""),
                "grade": raw.get("grade", "") or "",
                "crep_shrk": raw.get("crep_shrk", ""),
                "dmp": _num(raw.get("dmp")),
                "unit_weight": _num(raw.get("unit_weight")),
                "raw": raw,
            }
        elif name == "RebarL":
            sec_no = _int(raw.get("no"))
            if sec_no is None:
                continue
            slot = model.rebar.setdefault(sec_no, {"long": [], "stirrup": [], "webv": []})
            kind = str(raw.get("type") or "").upper()
            slot["long"].append(
                {
                    "kind": kind,
                    "mat": _int(raw.get("material_no")),
                    "y_ref": raw.get("y_ref"),
                    "y": _num(raw.get("y_ref_value")),
                    "z_ref": raw.get("z_ref"),
                    "z": _num(raw.get("z_ref_value")),
                    "num": _int(raw.get("num")),
                    "interval": _num(raw.get("interval")),
                    "d_mm": _bar_diameter_mm(raw.get("diameter")),
                    "raw": raw,
                }
            )
        elif name == "RebarS":
            sec_no = _int(raw.get("no"))
            if sec_no is None:
                continue
            kind = str(raw.get("type") or "").upper()
            slot = model.rebar.setdefault(sec_no, {"long": [], "stirrup": [], "webv": []})
            if kind in ("SHEARSTIRRUP", "WEBVERTICALREBAR"):
                key = "stirrup" if kind == "SHEARSTIRRUP" else "webv"
                slot[key].append(
                    {
                        "kind": kind,
                        "mat": _int(raw.get("material_no")),
                        "interval": _num(raw.get("interval")) or None,
                        "area": _num(raw.get("area")),
                        "raw": raw,
                    }
                )
        elif name in ("EleGrp", "BdGrp", "AsgnBd"):
            deferred.append((name, raw))
        elif name == "Boundary":
            no = _int(raw.get("no"))
            if no is None:
                continue
            btype = str(raw.get("type") or "").upper()
            flags = [
                int(_int(raw.get(key), 0) or 0)
                for key in ("x", "y", "z", "rx", "ry", "rz")
            ]
            model.boundaries[no] = {
                "no": no,
                "type": btype,
                "coor": raw.get("coor", ""),
                "dofs": tuple(flags) if btype in ("GENERAL", "ELSTCSPT") else None,
                "nodes": [],
                "raw": raw,
            }
        elif name == "LoadCase":
            model.load_cases[raw["name"]] = {
                "name": raw["name"],
                "type": raw.get("load_case_type", ""),
                "factor": _num(raw.get("scalar")),
                "prompt": raw.get("prompt", ""),
                "raw": raw,
            }
        elif name == "Load":
            ltype = str(raw.get("type") or "").upper()
            lc = raw.get("name")
            model.loads.append({"lc": lc, "type": ltype, "raw": raw})
            if ltype == "PST":
                model.pst.append(
                    {
                        "lc": lc,
                        "shape": raw.get("entity"),
                        "mode": str(raw.get("tension_type") or "").upper(),
                        "force": raw.get("tension_force_type"),
                        "beg": _num(raw.get("beg")),
                        "end": _num(raw.get("end")),
                        "raw": raw,
                    }
                )
        elif name == "Stage":
            no = _int(raw.get("no"))
            if no is not None:
                stage = _stage(model, no)
                stage.update(name=raw.get("name", ""), duration=_num(raw.get("duration"), 0.0))
        elif name == "StgEle":
            no = _int(raw.get("no"))
            if no is None or _int(raw.get("op"), 0) != 1:
                continue
            _stage(model, no)["elements"].append(
                {
                    "group": raw.get("group_name"),
                    "age": _num(raw.get("birth")),
                    "activated": _int(raw.get("type"), 0) == 1,
                    "part": _int(raw.get("part")),
                }
            )
        elif name == "StgBd":
            no = _int(raw.get("no"))
            if no is None or _int(raw.get("op"), 0) != 1:
                continue
            _stage(model, no)["boundaries"].append(
                {"group": raw.get("group_name"), "activated": _int(raw.get("type"), 0) == 1}
            )
        elif name == "StgLc":
            no = _int(raw.get("no"))
            if no is None:
                continue
            record = {"name": raw.get("lc_name"), "activated": _int(raw.get("type"), 0) == 1}
            # 5.2 生效时点；缺省即 FIRST，不写出，旧模型的快照不变
            if raw.get("time") not in (None, "", "FIRST"):
                record["time"] = raw["time"]
            loadcases = _stage(model, no)["loadcases"]
            if str(raw.get("op")).upper() == "EDIT":
                for i, old in enumerate(loadcases):
                    if old["name"] == record["name"]:
                        loadcases[i] = record
            elif _int(raw.get("op"), 0) == 1:
                loadcases.append(record)
        elif name == "StgAnal":
            no = _int(raw.get("no"))
            if no is not None:
                _stage(model, no)["analyses"].append(
                    {
                        "type": str(raw.get("type") or "").upper(),
                        "name": raw.get("lc_name"),
                    }
                )
        elif name == "TdProp":
            parsed = _parse_tendon_prop(raw)
            if parsed:
                model.tendon_props[parsed[0]] = parsed[1]
        elif name == "TdShape":
            parsed = _parse_tendon_shape(raw)
            if parsed:
                model.tendon_shapes[parsed[0]] = parsed[1]
        elif name == "Spline3D":
            parsed = _parse_curve(raw)
            if parsed:
                model.curves[parsed[0]] = parsed[1]
        elif name == "AsgnCompThk":
            thickness = _num(raw.get("thickness"))
            if thickness is None:
                continue
            op = str(raw.get("op") or "a").strip().lower()
            ids = expand_ids(raw.get("elems") or [])
            if op in ("r", "ra"):
                for eno in ids if op == "r" else list(model.component_thickness):
                    model.component_thickness.pop(eno, None)
            else:
                for eno in ids:
                    model.component_thickness[eno] = thickness
        elif name == "LiveAnalFactor":
            coeffs = [n for n in (_num(x) for x in raw.get("factors") or []) if n is not None]
            if coeffs:
                model.trans_reduction.append(coeffs)
        elif name == "LiveAnalOpt":
            lanes = _int(raw.get("max_lanes"))
            if lanes is not None:
                model.live_max_lanes.append(lanes)

    # 组与边界指派放到最后回放：op 里的 * / aa / ra 要对着已建完的单元、边界、节点展开
    element_ids = [e["no"] for e in model.elements]
    boundary_ids = list(model.boundaries)
    node_ids = list(model.nodes)
    for name, raw in deferred:
        if name == "EleGrp":
            _apply_group(model.element_groups, raw, element_ids)
        elif name == "BdGrp":
            _apply_group(model.boundary_groups, raw, boundary_ids)
        else:
            _apply_assign(model, raw, node_ids)
    return model


def read_model(path: str | Path | None = None, *, engine: OSISEngine | None = None) -> Model:
    """读取模型。

    Args:
        path: .out 文件路径。**传了 path 就只读文件，不连 OSIS**；
            不传则导出当前 OSIS 实例的前处理状态（需要已连接的 OSIS）。
        engine: 指定当前引擎（含无头求解器），不能与 path 同时传入。

    Returns:
        :class:`pyosis.model.schema.ModelSnapshot`

    Examples:
        >>> from pyosis import read_model
        >>> model = read_model("D:/models/bridge.out")
        >>> model.nodes[1]
        (0.12, 0.0, 0.0)
    """
    if path is not None:
        if engine is not None:
            raise ValueError("path 和 engine 不能同时传入")
        path = Path(path)
        return read_out(path.read_bytes(), source=str(path))

    if engine is None:
        from ..core.engine import OSISEngine

        engine = OSISEngine()
    with tempfile.TemporaryDirectory(prefix="pyosis_model_") as directory:
        tmp = Path(directory) / "OSIS.out"
        engine.export_apdl(str(tmp))
        return read_out(tmp.read_bytes())
