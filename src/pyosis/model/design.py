"""设计参数表：图纸和模型之间的中间层。

识图时把图纸参数写进 ``<项目目录>/py/设计参数.json``，建模只从表里取值。
:func:`check_table` 查表本身（不连 OSIS），:func:`check_model` 把 OSIS 里的模型读回来逐项对照。
两者都返回问题列表，空列表表示通过。

命令行::

    python -m pyosis.model.design --table   # 只查表
    python -m pyosis.model.design           # 查表并对照当前模型

单位固定为 m、m²、kN、MPa、kg；位置都是到梁起点端面的距离，高度从该处梁底量。格式见 :data:`EXAMPLE`。
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .quantities import _active_boundaries, _num_or0
from .reader import read_model
from .schema import ModelSnapshot

if TYPE_CHECKING:
    from ..core.engine import OSISEngine

FILE_NAME = "设计参数.json"
STATES = ("图纸", "推算", "假设", "缺失")
REQUIRED = ("梁长", "支座距梁端", "混凝土强度等级", "普通钢筋")
REQUIRED_PST = ("张拉控制应力", "孔道摩阻系数", "孔道偏差系数")
SECTION_FIELDS = ("距梁端", "梁高", "全宽", "底宽", "面积")
TENDON_FIELDS = ("束数", "每束根数", "单根长", "线形")
LISTS = {"截面": "位置", "钢束": "编号", "恒载": "名称", "图纸结果": "项"}
STRAND_KG_PER_M = 1.101  # 15.2 mm 钢绞线，GB/T 5224

#: 格式示例（数值为虚构）
EXAMPLE: dict[str, Any] = {
    "图纸": "图册名称、图集号",
    "适用": "跨径、梁位、荷载等级、斜度",
    "参数": [
        {"项": "梁长", "值": 29.9, "状态": "图纸", "页": [12]},
        {"项": "支座距梁端", "值": [0.5, 29.4], "状态": "推算", "页": [12], "说明": "由支座中心线尺寸算得"},
        {"项": "混凝土强度等级", "值": "C50", "状态": "图纸", "页": [3]},
        {"项": "普通钢筋", "值": "有", "状态": "图纸", "页": [16]},
        {"项": "张拉控制应力", "值": 1395, "状态": "图纸", "页": [14]},
        {"项": "孔道摩阻系数", "值": 0.2, "状态": "图纸", "页": [14]},
        {"项": "孔道偏差系数", "值": 0.0015, "状态": "假设", "说明": "图纸未给，按规范取值"},
    ],
    "截面": [
        {"位置": "支点", "距梁端": 0.5, "梁高": 1.6, "全宽": 2.4, "底宽": 1.0, "面积": 1.45,
         "状态": "推算", "页": [12], "说明": "面积按轮廓尺寸算得"},
        {"位置": "跨中", "距梁端": 14.95, "梁高": 1.6, "全宽": 2.4, "底宽": 1.0, "面积": 1.1,
         "状态": "推算", "页": [12], "说明": "面积按轮廓尺寸算得"},
    ],
    "钢束": [
        {"编号": "N1", "束数": 2, "每束根数": 6, "单根长": 31.2, "总重": 412.2,
         "线形": [[0.15, 1.2], [9.0, 0.3], [14.95, 0.3]], "状态": "图纸", "页": [14]},
    ],
    "恒载": [
        {"名称": "桥面铺装", "工况": ["二期恒载"], "合计": 350, "状态": "推算", "页": [3], "说明": "厚度×宽度×容重×梁长"},
    ],
    "图纸结果": [
        {"项": "跨中基本组合弯矩", "值": 9000, "状态": "图纸", "页": [5]},
    ],
}


def _number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _params(table: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {r.get("项"): r for r in table.get("参数") or [] if isinstance(r, dict)}


def check_table(table: dict[str, Any]) -> list[str]:
    """检查参数表：必填项、出处、单位量级，以及图纸数据能否互相印证。"""
    out: list[str] = []
    for key in ("图纸", "适用"):
        if not table.get(key):
            out.append(f"没有填“{key}”")
    if not isinstance(table.get("参数"), list):
        return out + ["“参数”应为列表"]

    rows: list[tuple[str, dict[str, Any]]] = [("参数", r) for r in table["参数"]]
    for key in LISTS:
        value = table.get(key)
        if value == "无" and key != "截面":
            continue
        if not isinstance(value, list) or not value:
            out.append(f"“{key}”没有填；图纸确实没有时写“无”" if key != "截面" else "“截面”没有填")
            continue
        rows += [(key, r) for r in value]

    bad_shape = False
    for key, r in rows:
        if not isinstance(r, dict):
            out.append(f"{key}：每一项应为对象，现在是 {r!r}")
            bad_shape = True
            continue
        name = f"{key}“{r.get(LISTS.get(key, '项'), '?')}”"
        state = r.get("状态")
        if state not in STATES:
            out.append(f"{name}：状态应为 {'/'.join(STATES)}")
        elif state == "缺失":
            out.append(f"{name}：缺失。查图纸其他页，仍没有就问用户，或按规范取值改为“假设”")
        elif state in ("图纸", "推算") and not r.get("页"):
            out.append(f"{name}：没有写 PDF 页码")
        if state in ("推算", "假设") and not r.get("说明"):
            out.append(f"{name}：没有说明怎么来的")
    if bad_shape:
        return out

    params = _params(table)
    tendons = table["钢束"] if isinstance(table.get("钢束"), list) else []
    for item in REQUIRED + (REQUIRED_PST if tendons else ()):
        r = params.get(item)
        if r is None:
            out.append(f"参数缺“{item}”")
        elif r.get("值") in (None, "", []) and r.get("状态") != "缺失":
            out.append(f"参数“{item}”没有值")

    length = params.get("梁长", {}).get("值")
    supports = params.get("支座距梁端", {}).get("值")
    if length is not None and not (_number(length) and 0 < length < 5000):
        out.append(f"梁长 {length!r} 不是以 m 为单位的数")
        length = None
    if supports is not None:
        if not isinstance(supports, list) or not all(_number(x) for x in supports):
            out.append("支座距梁端应为数字列表，如 [0.5, 29.4]")
        elif length and any(not 0 <= x <= length for x in supports):
            out.append(f"支座位置 {supports} 超出梁长 {length}")
    if params.get("普通钢筋", {}).get("值") not in (None, "有", "无"):
        out.append("普通钢筋的值应为“有”或“无”")
    stress = params.get("张拉控制应力", {}).get("值")
    if stress is not None and not (_number(stress) and 300 <= stress <= 1700):
        out.append(f"张拉控制应力 {stress!r} 不像以 MPa 为单位的数")
    for item in ("孔道摩阻系数", "孔道偏差系数"):
        value = params.get(item, {}).get("值")
        if value is not None and not _number(value):
            out.append(f"{item} {value!r} 不是数字")

    sections = table["截面"] if isinstance(table.get("截面"), list) else []
    if len(sections) == 1:
        out.append("截面只有一处；至少填支点和跨中，尺寸相同也分别填")
    for s in sections:
        name = f"截面“{s.get('位置', '?')}”"
        missing = [k for k in SECTION_FIELDS if not _number(s.get(k))]
        if missing:
            out.append(f"{name}：{'、'.join(missing)} 不是数字")
            continue
        if not (0.1 <= s["梁高"] <= 20 and 0.1 <= s["底宽"] <= s["全宽"] <= 80):
            out.append(f"{name}：梁高、全宽、底宽量级或大小关系不对，单位应为 m")
        elif not 0 < s["面积"] <= s["梁高"] * s["全宽"] * 1.001:
            out.append(f"{name}：面积 {s['面积']} 大于梁高×全宽")
        if length and not 0 <= s["距梁端"] <= length:
            out.append(f"{name}：距梁端 {s['距梁端']} 超出梁长 {length}")

    for t in tendons:
        name = f"钢束“{t.get('编号', '?')}”"
        missing = [k for k in TENDON_FIELDS[:3] if not (_number(t.get(k)) and t[k] > 0)]
        if missing:
            out.append(f"{name}：{'、'.join(missing)} 应为正数")
            continue
        line = t.get("线形")
        if not (isinstance(line, list) and len(line) >= 2
                and all(isinstance(p, list) and len(p) == 2 and all(_number(v) for v in p) for p in line)):
            out.append(f"{name}：线形应为 [[距梁端, 距梁底], ...]，至少两个点")
        elif length and any(not -0.01 <= p[0] <= length + 0.01 for p in line):
            out.append(f"{name}：线形的位置超出梁长 {length}")
        if _number(t.get("总重")):
            weight = t["束数"] * t["每束根数"] * t["单根长"] * STRAND_KG_PER_M
            if abs(weight - t["总重"]) > 0.03 * t["总重"]:
                out.append(f"{name}：{t['束数']} 束×{t['每束根数']} 根×{t['单根长']} m 合 {weight:.1f} kg，"
                           f"材料表是 {t['总重']} kg，对不上；分清束数和每束根数")
        elif not t.get("说明"):
            out.append(f"{name}：没有填材料表的总重；图纸没有时在说明里写明")

    for r in table["恒载"] if isinstance(table.get("恒载"), list) else []:
        if not (_number(r.get("合计")) and r["合计"] > 0):
            out.append(f"恒载“{r.get('名称', '?')}”：合计应为正数（kN）")
        if not (isinstance(r.get("工况"), list) and r["工况"]):
            out.append(f"恒载“{r.get('名称', '?')}”：工况应为模型里的工况名列表")
    for r in table["图纸结果"] if isinstance(table.get("图纸结果"), list) else []:
        if r.get("值") is None:
            out.append(f"图纸结果“{r.get('项', '?')}”没有值")
    return out


# ──────────────────────────────────────────────
# 模型侧
# ──────────────────────────────────────────────


def _outline(info: Any) -> dict[str, float]:
    """引擎算出的截面轮廓 → 梁高、全宽、底宽、面积；不从建截面的参数推算。"""
    box = info.boundary
    points = [p for ring in info.contour for p in ring]
    low = [p["x"] for p in points if abs(p["y"] - box["minY"]) < 1e-3]
    return {
        "梁高": box["maxY"] - box["minY"],
        "全宽": box["maxX"] - box["minX"],
        "底宽": max(low) - min(low) if low else 0.0,
        "面积": info.prop["area"],
        "底": box["minY"] - info.modeling_point_y,
    }


def _girder(model: ModelSnapshot) -> list[dict[str, Any]]:
    """顺桥向的梁单元，按起点排序；墩柱等竖向单元不算。"""
    out = []
    for e in model.elements:
        a, b = model.nodes.get(e.get("node1")), model.nodes.get(e.get("node2"))
        if e.get("type") != "BEAM3D" or a is None or b is None or abs(b[0] - a[0]) <= abs(b[2] - a[2]):
            continue
        s1, s2 = e["sec1"], e["sec2"]
        if a[0] > b[0]:
            a, b, s1, s2 = b, a, s2, s1
        out.append({"no": e["no"], "a": a, "b": b, "s1": s1, "s2": s2, "mat": e["mat"]})
    return sorted(out, key=lambda e: e["a"][0])


def _at(girder: list[dict[str, Any]], outlines: dict[int, dict[str, float]], x: float) -> list[dict[str, float]]:
    """x 处的截面；正好在单元分界上时两侧各给一个。"""
    out = []
    for e in girder:
        x1, x2 = e["a"][0], e["b"][0]
        if not x1 - 1e-6 <= x <= x2 + 1e-6 or e["s1"] not in outlines or e["s2"] not in outlines:
            continue
        r = min(max((x - x1) / (x2 - x1), 0.0), 1.0)
        i, j = outlines[e["s1"]], outlines[e["s2"]]
        got = {k: i[k] + (j[k] - i[k]) * r for k in i}
        got["底"] += e["a"][2] + (e["b"][2] - e["a"][2]) * r
        out.append(got)
    return out


def _height(points: list[tuple[float, ...]], x: float) -> float | None:
    """竖弯控制点折线在 x 处的高程；x 在钢束外返回 None。"""
    pts = sorted((p[0], p[-2]) for p in points)
    for (x1, z1), (x2, z2) in zip(pts, pts[1:]):
        if x1 - 0.02 <= x <= x2 + 0.02 and x2 > x1:
            return z1 + (z2 - z1) * min(max((x - x1) / (x2 - x1), 0.0), 1.0)
    return None


def _case_total(model: ModelSnapshot, name: str, lengths: dict[int, float]) -> tuple[float, list[str]]:
    """工况的竖向合计（kN，向下为正）和算不了的荷载类型。"""
    total, unknown = 0.0, set()
    for item in model.loads:
        if item["lc"] != name:
            continue
        raw = item["raw"]
        if item["type"] == "NFORCE":
            total -= _num_or0(raw.get("fz"))
        elif item["type"] in ("LINE", "BLINE") and raw.get("entity") in lengths:
            mean = (_num_or0(raw.get("fz_i")) + _num_or0(raw.get("fz_j", raw.get("fz_i")))) / 2
            total -= mean * lengths[raw["entity"]]
        else:
            unknown.add(item["type"])
    factor = (model.load_cases.get(name) or {}).get("factor")
    return total * (1.0 if factor is None else factor) / 1000, sorted(unknown)


def check_model(table: dict[str, Any], engine: OSISEngine) -> list[str]:
    """把 OSIS 里的模型读回来，和参数表逐项对照。

    某项确实要和图纸不同时，在该项写 ``"差异说明"``，这一项就不再对照。
    """
    model = read_model(engine=engine)
    girder = _girder(model)
    if not girder:
        return ["模型里没有顺桥向的梁单元"]
    used = {s for e in girder for s in (e["s1"], e["s2"])}
    outlines = {no: _outline(engine.section.get(no)) for no in used}
    return _compare(table, model, girder, outlines)


def _compare(table: dict[str, Any], model: ModelSnapshot, girder: list[dict[str, Any]],
             outlines: dict[int, dict[str, float]]) -> list[str]:
    out: list[str] = []
    x0, x_end = girder[0]["a"][0], max(e["b"][0] for e in girder)
    params = {k: r for k, r in _params(table).items() if not r.get("差异说明")}

    def rows(key: str) -> list[dict[str, Any]]:
        value = table.get(key)
        return [r for r in value if not r.get("差异说明")] if isinstance(value, list) else []

    # 梁长、支座
    if "梁长" in params and abs(x_end - x0 - params["梁长"]["值"]) > 0.02:
        out.append(f"梁长：图纸 {params['梁长']['值']}，模型 {x_end - x0:.3f}")
    if "支座距梁端" in params:
        got = sorted({round(model.nodes[n][0] - x0, 3) for no in _active_boundaries(model)
                      for b in [model.boundaries.get(no) or {}] if (b.get("dofs") or (0, 0, 0))[2]
                      for n in b.get("nodes") or [] if n in model.nodes})
        want = params["支座距梁端"]["值"]
        if any(all(abs(w - g) > 0.05 for g in got) for w in want) or \
                any(all(abs(w - g) > 0.05 for w in want) for g in got):
            out.append(f"支座距梁端：图纸 {want}，模型 {got}")

    # 材料、普通钢筋
    if "混凝土强度等级" in params:
        grades = {str((model.materials.get(e["mat"]) or {}).get("grade")) for e in girder}
        if params["混凝土强度等级"]["值"] not in grades:
            out.append(f"混凝土强度等级：图纸 {params['混凝土强度等级']['值']}，模型 {'、'.join(sorted(grades))}")
    if params.get("普通钢筋", {}).get("值") == "有":
        bare = [no for no in sorted(outlines) if not (model.rebar.get(no) or {}).get("long")
                or not (model.rebar.get(no) or {}).get("stirrup")]
        if bare:
            out.append(f"普通钢筋：图纸有，模型的截面 {bare} 缺纵筋或箍筋")

    # 截面
    for s in rows("截面"):
        found = _at(girder, outlines, x0 + s["距梁端"])
        if not found:
            out.append(f"截面“{s['位置']}”：距梁端 {s['距梁端']} 处模型里没有梁单元")
            continue
        def off(got: dict[str, float]) -> list[str]:
            limits = {"梁高": 0.01, "全宽": 0.02, "底宽": 0.02, "面积": 0.03 * s["面积"]}
            return [f"{k} 图纸 {s[k]}、模型 {got[k]:.3f}" for k, tol in limits.items() if abs(got[k] - s[k]) > tol]
        best = min((off(g) for g in found), key=len)
        if best:
            out.append(f"截面“{s['位置']}”：" + "；".join(best))

    # 钢束
    listed = table.get("钢束") if isinstance(table.get("钢束"), list) else []
    tensioned: dict[str, list[dict[str, Any]]] = {}
    for p in model.pst:
        tensioned.setdefault(p["shape"], []).append(p)
    matched: set[str] = set()
    for t in listed:
        # N1 对应 N1、N1L、N1-2，不对应 N10
        mine = [n for n in tensioned if re.match(re.escape(str(t["编号"])) + r"(?!\d)", str(n))]
        matched.update(mine)
        if t.get("差异说明"):
            continue
        name = f"钢束“{t['编号']}”"
        if not mine:
            out.append(f"{name}：模型里没有以这个编号命名并已张拉的钢束")
            continue
        count, strands, away = 0, set(), []
        for n in mine:
            shape = model.tendon_shapes.get(n) or {}
            count += shape.get("n_num") or 1
            strands.add((model.tendon_props.get(shape.get("prop")) or {}).get("n"))
            curve = model.curves.get((shape.get("curves") or [None])[0])
            for x, z in t["线形"]:
                here = _at(girder, outlines, x0 + x)
                level = _height(curve["pts"], x0 + x) if curve and here else None
                if level is None:
                    away.append(f"距梁端 {x} 处没有钢束")
                elif min(abs(level - g["底"] - z) for g in here) > 0.03:
                    away.append(f"距梁端 {x} 处距梁底图纸 {z}、模型 {level - here[0]['底']:.3f}")
        if count != t["束数"] or strands != {t["每束根数"]}:
            got = "/".join(str(v) for v in sorted(strands, key=str))
            out.append(f"{name}：图纸 {t['束数']} 束×{t['每束根数']} 根，模型 {count} 束×{got} 根")
        if away:
            out.append(f"{name}线形：" + "；".join(dict.fromkeys(away)))
    extra = sorted(set(tensioned) - matched, key=str)
    if extra:
        out.append(f"模型里的钢束 {extra} 不在参数表里")
    if tensioned:
        for item, got, tol in (
            ("张拉控制应力", {p[k] / 1e6 for ps in tensioned.values() for p in ps if p.get("force") == "ST"
                          for k in (("beg", "end") if p.get("mode") == "BOTH" else
                                    ("end",) if p.get("mode") == "END" else ("beg",))
                          if p.get(k) is not None}, 1.0),
            ("孔道摩阻系数", {p["mu"] for p in model.tendon_props.values() if p.get("mu") is not None}, 1e-6),
            ("孔道偏差系数", {p["k"] for p in model.tendon_props.values() if p.get("k") is not None}, 1e-6),
        ):
            want = params.get(item, {}).get("值")
            if want is not None and any(abs(g - want) > tol for g in got):
                out.append(f"{item}：图纸 {want}，模型 {'、'.join(f'{g:g}' for g in sorted(got))}")

    # 荷载
    loaded = {item["lc"] for item in model.loads}
    active = {c["name"] for st in model.stages.values() for c in st["loadcases"] if c.get("activated")}
    for name in sorted(active - loaded, key=str):
        out.append(f"工况“{name}”在施工阶段里激活了，但里面没有荷载")
    lengths = {e["no"]: e["b"][0] - e["a"][0] for e in girder}
    for r in rows("恒载"):
        gone = [n for n in r["工况"] if n not in model.load_cases]
        if gone:
            out.append(f"恒载“{r['名称']}”：模型里没有工况 {gone}")
            continue
        parts = [_case_total(model, n, lengths) for n in r["工况"]]
        unknown = sorted({k for _, u in parts for k in u})
        total = sum(v for v, _ in parts)
        if unknown:
            out.append(f"恒载“{r['名称']}”：含 {unknown} 类荷载，算不出合计；人工核对后写差异说明")
        elif abs(total - r["合计"]) > 0.05 * r["合计"]:
            out.append(f"恒载“{r['名称']}”：图纸合计 {r['合计']} kN，模型 {total:.1f} kN")
    return out


def check_design(engine: OSISEngine | None = None, path: str | Path | None = None, *,
                 table_only: bool = False) -> list[str]:
    """查参数表，通过后再对照模型；返回问题列表。

    Args:
        engine: 当前引擎，不传则连接当前 OSIS。
        path: 参数表路径，默认 ``<项目目录>/py/设计参数.json``。
        table_only: 只查表，不读模型。
    """
    if engine is None and (path is None or not table_only):
        from ..core.engine import OSISEngine

        engine = OSISEngine()
    path = Path(path) if path else Path(engine.project.get_directory()) / "py" / FILE_NAME
    if not path.exists():
        return [f"没有参数表 {path}"]
    try:
        table = json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as e:
        return [f"{path} 不是合法的 JSON：{e}"]
    if not isinstance(table, dict):
        return [f"{path} 的最外层应为对象"]
    problems = check_table(table)
    return problems if problems or table_only else check_model(table, engine)


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="检查设计参数表，并和 OSIS 里的模型对照")
    parser.add_argument("path", nargs="?", help="默认 <项目目录>/py/设计参数.json")
    parser.add_argument("--table", action="store_true", help="只查表，不读模型")
    parser.add_argument("--example", action="store_true", help="打印格式示例")
    args = parser.parse_args()
    if args.example:
        print(json.dumps(EXAMPLE, ensure_ascii=False, indent=1))
        return 0
    problems = check_design(path=args.path, table_only=args.table)
    print("\n".join(f"- {p}" for p in problems) if problems else "通过")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
