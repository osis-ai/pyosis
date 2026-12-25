"""读模型 + 构造量离线测试：只用 tests/data 里的 .out，不连 OSIS。

对照 tests/data/cantilever-35+62+35.baseline.json——由 read_model / quantities /
snapshot 对同一份 .out 生成的基线，改了行为要同步更新基线。
"""
from __future__ import annotations

import inspect
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pyosis import Model, diff_models, quantities, read_model, read_out, snapshot  # noqa: E402
from pyosis.model import fields  # noqa: E402
from pyosis.result import (  # noqa: E402
    STRENGTH,
    bridge_stage,
    concrete_strength,
    estimate_self_weight,
    girder_elements,
    metrics,
)

OUT = ROOT / "tests" / "data" / "cantilever-35+62+35.out"
BASELINE = ROOT / "tests" / "data" / "cantilever-35+62+35.baseline.json"


def _baseline() -> dict:
    return json.loads(BASELINE.read_text(encoding="utf-8"))


def _model() -> Model:
    return read_model(OUT)


def _norm(value):
    """tuple → list，字典键转字符串，便于和 JSON 对照。"""
    if isinstance(value, (list, tuple)):
        return [_norm(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _norm(v) for k, v in value.items()}
    return value


def _close(a, b, tol: float = 1e-6) -> bool:
    """数值近似相等（构造量里的浮点比较）。"""
    return isinstance(a, (int, float)) and abs(a - b) <= tol * max(1.0, abs(b))


# ── 读模型 ──────────────────────────────────────────────

def test_model_matches_baseline():
    expected = _baseline()["model"]
    expected["source"] = str(OUT)  # 基线生成机器的工作目录与当前检出位置无关
    assert _norm(_model().to_dict()) == expected


def test_section_sides_follow_command_order():
    """命令流里左悬臂参数在对称标志之前，右悬臂在之后。"""
    s = _model().sections[1]
    assert s["raw"]["bc_l"] == 2.15 and s["bc_l"] == 2.15
    assert s["raw"]["symmetry"] == 1
    assert s["raw"]["bc_r"] == 2.875 and s["bc_r"] == 2.875
    assert s["bs"] == 0.5
    assert s["cells"] == [3.475, 4.5]


def test_stage_keeps_deactivation():
    m = _model()
    stage4 = m.stages[4]
    off = [c["name"] for c in stage4["loadcases"] if not c["activated"]]
    assert off, "施工阶段里的钝化工况应当保留"


# ── 字段名来自 pyosis 方法 ──────────────────────────────

def test_field_names_come_from_pyosis_methods():
    """读模型用的字段名必须就是 pyosis 管理层方法的形参名。"""
    for command, values in (
        ("Node", ["1", "0.12", "0", "0"]),
        ("Section", ["1", "跨中", "CONVENTIONALBOX", "2.6"]),
        ("Element", ["1", "BEAM3D", "1", "2", "1", "3", "3"]),
        ("Load", ["GRAVITY", "自重", "0", "0", "-1.04"]),
        ("Load", ["LINE", "铺装", "1", "1", "0"] + ["0"] * 18),
        ("TdProp", ["p", "IN", "6", "1", "GBT5224_2014", "15.2", "17", "0.09",
                    "0.17", "0.0015", "0.006", "0.006", "1.0", "0.3"]),
        ("Boundary", ["2", "GENERAL", "", "0", "1", "1", "0", "0", "1", "0"]),
        ("StgLc", ["1", "1", "1", "", "自重"]),
    ):
        names = fields.resolve(command, values)
        assert names, command
        assert len(names) == len(values), (command, names)
        route = fields.method(command, values)
        params = set(inspect.signature(getattr(route.cls, route.method)).parameters)
        params |= set(inspect.signature(getattr(route.cls, route.entry)).parameters)
        assert set(names) <= params | {route.key}, (command, route, names)


def test_section_variant_resolution():
    assert fields.resolve("Section", ["1", "x", "CONVENTIONALBOX", "2.6"])[:4] == [
        "no", "name", "type", "h",
    ]
    assert fields.resolve("Section", ["1", "x", "TGIRDER", "Middle", "2.5"])[:5] == [
        "no", "name", "type", "girder_pos", "h",
    ]
    assert fields.resolve("Load", ["PST", "预", "F0-1", "BOTH", "ST", "1", "1", "0"])[-1] == (
        "n_grout_after"
    )
    # 单端张拉没有压浆字段，命令流少一列
    assert fields.resolve("Load", ["PST", "预", "F0-1", "BEG", "ST", "1", "0"])[-1] == "end"
    # 型钢截面按命令流的 UseCatalog 字段选手动 / 选型方法
    assert fields.resolve("Section", ["1", "S", "STEELL", "0", "0.1", "0.1", "0.016", "0.016"]) == [
        "no", "name", "type", "use_catalog", "h", "b", "tw", "tf",
    ]
    assert fields.resolve("Section", ["1", "S", "STEELL", "1", "GB_YB", "L20"]) == [
        "no", "name", "type", "use_catalog", "code", "designation",
    ]


def test_reader_reads_named_fields_not_positions():
    """把命令流里左右悬臂对调，读出来的左右也要跟着对调。"""
    text = (
        "Sec,1,跨中,CONVENTIONALBOX,2.6,6.375,6.375,4.225,4.225,0.5,0.26,0.25,0.5,0.5,"
        "2,3.475,4.5,5.05,5.05,"
        + ",".join(["0"] * 14)
        + ",2.15,0.2,0,0.54,0.54,1,2.875,0.2,1.325,0.7,0.4,Integral,0,0,0,0,0,0,0;\n"
    )
    model = read_out(text)
    sec = model.sections[1]
    assert (sec["bc_l"], sec["tc_l"]) == (2.15, 0.2)
    assert (sec["bc_r"], sec["tc_r"]) == (2.875, 0.2)
    swapped = text.replace(",2.15,0.2,0,0.54,0.54,1,2.875,0.2,", ",2.875,0.2,0,0.54,0.54,1,2.15,0.2,")
    sec2 = read_out(swapped).sections[1]
    assert (sec2["bc_l"], sec2["bc_r"]) == (2.875, 2.15)


def test_group_ops_follow_command_semantics():
    text = "\n".join(
        [
            "N,1,0,0,0;",
            "N,2,1,0,0;",
            "Ele,1,BEAM3D,1,2,1,1,1;",
            "EleGrp,g,c;",
            "EleGrp,g,a,1;",
            "EleGrp,g,a,*;",
            "EleGrp,g,r,1;",
            "EleGrp,g,s,1;",
            "EleGrp,g,aa;",
            "EleGrp,g,ra;",
            "EleGrp,g,a,1;",
            "EleGrp,g,m,新组名;",
            "BdGrp,b,c;",
            "BdGrp,b,a,1;",
        ]
    )
    model = read_out(text)
    assert model.element_groups == {"新组名": [1]}
    assert model.boundary_groups == {"b": [1]}


def test_component_thickness_op_r_removes():
    text = "\n".join(
        ["Ele,1,BEAM3D,1,2,1,1,1;", "AsgnCompThk,0.5,a,1;", "AsgnCompThk,0.6,r,1;"]
    )
    assert read_out(text).component_thickness == {}


# ── 构造量 ──────────────────────────────────────────────

def test_quantities_match_baseline():
    assert _norm(quantities(_model())) == _baseline()["quantities"]


def test_load_targets():
    q = quantities(_model())
    targets = q["load_targets"]
    assert targets["0号块单元自重"] == []  # 自重没有作用对象
    line = [t for t in targets["铺装右"] if t[0] == "LINE"]
    assert line and all(isinstance(no, int) for _, no in line)
    assert [t for t in targets["正温度梯度"] if t[0] == "GTEMP"]


def test_snapshot_matches_baseline():
    assert snapshot(_model()) == _baseline()["snapshot"]


def test_derived_measurements_present():
    q = quantities(_model())
    assert q["deck_width"] == 12.75
    assert q["cantilever_width"] == 2.15
    assert q["plate_clear_span"] == 4.5
    assert _close(q["web_clear_h"], 2.09)
    assert q["n_webs"] == 3
    assert q["support_constraints"]["rank"] == 6
    assert q["self_weight_factor"] == 1.04
    assert _close(q["guardrail_line_kn_m"], 13.0)
    assert _close(q["pavement_load_kn_m2"], 19.0 / 12.75)
    assert q["two_end_tension_ratio"] == 1.0
    assert q["has_vertical_tendon"] is True
    assert q["height_exponent"] is not None
    assert len(q["tw_taper_runs"]) > 0
    assert q["stirrups"] and all("diameter_mm" in row for row in q["stirrups"])
    assert q["tendon_geometry"]
    assert len(q["stage_durations"]) == q["stage_count"]
    assert q["activation_ages"]
    assert q["gradient_temperature"][0]["T1"] == 14.0


# ── 比较 ────────────────────────────────────────────────

def test_diff_models_identical_is_empty():
    m = _model()
    d = diff_models(m, m)
    assert d["quantities"] == []
    assert all(
        not part["added"] and not part["removed"] and not part["modified"]
        for part in d["objects"].values()
    )


def test_diff_models_reports_changes():
    m = _model()
    b = _model()
    b.nodes[1] = (0.5, 0.0, 0.0)
    b.sections[1]["h"] = 2.8
    b.materials.pop(6)
    b.element_groups.pop(next(iter(b.element_groups)))
    d = diff_models(m, b)
    nodes = d["objects"]["nodes"]
    assert [x["key"] for x in nodes["modified"]] == [1]
    assert nodes["modified"][0]["field"] == "[0]"
    assert nodes["modified"][0]["before"] == 0.12
    assert nodes["modified"][0]["after"] == 0.5
    assert [x["key"] for x in d["objects"]["sections"]["modified"]] == [1]
    assert [x["key"] for x in d["objects"]["materials"]["removed"]] == [6]
    assert d["objects"]["element_groups"]["removed"]
    names = {(row["group"], row["name"]) for row in d["quantities"]}
    assert ("用量经济", "平均截面面积") in names
    assert ("截面尺寸", "梁高曲线指数") in names


def test_diff_models_accepts_paths():
    d = diff_models(OUT, OUT)
    assert d["quantities"] == []


# ── 受力结果工具 ────────────────────────────────────────

def test_concrete_strength_table():
    assert concrete_strength(55) == (35.5, 2.74)
    assert concrete_strength("C50") == (32.4, 2.65)
    assert concrete_strength(15) == (None, None)
    assert concrete_strength(None) == (None, None)
    assert STRENGTH[30] == (20.1, 2.01)


def test_concrete_grade_follows_girder_material():
    # 新增一个没给主梁用的高等级混凝土，主梁等级不跟着变
    model = _model()
    conc = next(m for m in model.materials.values() if (m.get("kind") or "").upper() == "CONC")
    model.materials[max(model.materials) + 1] = {**conc, "name": "C80", "grade": "C80"}
    assert quantities(model)["concrete_grade"] == 55
    assert {"group": "材料配筋", "name": "主梁混凝土等级", "value": "C55", "unit": ""} in snapshot(model)


def test_girder_elements_by_geometry():
    nodes = [[1, 0, 0, 0], [2, 10, 0, 0], [3, 10, 0, -8]]
    elements = [[1, 1, 2], [2, 2, 3]]
    girder, nodes_of_girder = girder_elements(nodes, elements)
    assert girder == {1}
    assert nodes_of_girder == {1, 2}


def test_bridge_stage_skips_long_term_and_analysis_stages():
    stages = [
        {"no": 1, "name": "CS1", "duration": 28.0, "analyses": []},
        {"no": 2, "name": "CS2", "duration": 8.0, "analyses": []},
        {"no": 3, "name": "CS3_运营", "duration": 3650.0, "analyses": []},
        {"no": 4, "name": "CS4", "duration": 0.0, "analyses": [{"type": "LIVE"}]},
    ]
    assert bridge_stage(stages)["name"] == "CS2"


def test_metrics_from_result_rows():
    data = {
        "last": "CS2",
        "nodes": [[1, 0, 0, 0], [2, 20, 0, 0], [3, 40, 0, 0]],
        "elements": [[1, 1, 2], [2, 2, 3]],
        "support_reaction": [
            {"loadCase": "_合计_CS2", "no": 1, "fz": 5.0e6},
            {"loadCase": "_合计_CS2", "no": 3, "fz": 5.0e6},
        ],
        "element_force": [
            {"loadCase": "_恒载_CS2", "ele": 1, "node": 2, "my": -4.0e6},
            {"loadCase": "_合计_CS2", "ele": 1, "node": 2, "my": -1.0e6},
        ],
        "displacement": [{"loadCase": "_恒载_CS2", "no": 2, "uz": -0.02}],
        "element_stress": [
            {"loadCase": "_合计_CS2", "ele": 1, "point": "Max", "sxComp": -2.0e6},
            {"loadCase": "_合计_CS2", "ele": 1, "point": "Min", "sxComp": -9.0e6},
        ],
        "long_stress": [],
        "weight": 9.0e6,
    }
    m = metrics(data)
    assert math.isclose(m["reaction_sum"], 10000.0)
    assert m["span"] == 40.0
    assert math.isclose(m["deflection"], 20.0)
    assert math.isclose(m["weight_ratio"], m["reaction_sum"] / 9000.0)
    assert m["balance_ele"] == 1
    assert math.isclose(m["m_dead"], -4000.0)
    assert math.isclose(m["m_ps"], 3000.0)
    assert math.isclose(m["balance"], 0.75)
    assert math.isclose(m["final_max"], -2.0)
    assert math.isclose(m["final_min"], -9.0)


def test_estimate_self_weight():
    m = _model()
    q = quantities(m)
    weight = estimate_self_weight(m)
    assert weight > 0
    expected = q["section_area_avg"] * q["total_length"] * 26.0
    assert math.isclose(weight, expected, rel_tol=0.05), (weight, expected)


def test_read_out_bytes_and_sloping_rigid_frame():
    for elevation, slope in [(0, 0), (166.5, -0.01), (0, 0.01)]:
        commands = ["Section,1,梁,CONVENTIONALBOX,4;", "Section,2,墩,RECT,3;"]
        for i, x in enumerate([0.24, 95, 185, 275, 369.76], 1):
            commands.append(f"Node,{i},{x},0,{elevation + slope*x};")
            if i > 1:
                commands.append(f"Element,{i},BEAM3D,{i-1},{i},1,1,1;")
        for i, x in enumerate([90.25, 99.75, 270.25, 279.75], 1):
            top = elevation + slope * (95 if x < 185 else 275) - 10
            commands.extend([f"Node,{10*i},{x},0,{top};", f"Node,{10*i+1},{x},0,{top-60};",
                             f"Element,{10*i},BEAM3D,{10*i},{10*i+1},1,2,2;"])
        for encoding in ("utf-8-sig", "gbk"):
            model = read_out("\n".join(commands).encode(encoding))
            assert model.sections[1]["name"] == "梁"
            q = quantities(model, fallback_span=999)
            assert q["L"] == 180
            assert q["span_lengths"] == [95, 180, 95]
            assert [round(h, 6) for h in q["pier_heights"]] == [60, 60]
            assert 185 not in q["support_xs"]


def test_numeric_section_name_is_not_height():
    model = read_out("Sec,1,001,CONVENTIONALBOX,1.8;\nSec,2,33.6,CONVENTIONALBOX,3.6;")
    assert model.sections[1]["name"] == "001"
    assert model.sections[2]["name"] == "33.6"
    assert quantities(model)["H_root"] == 3.6


def _custom(rows: list, no: int = 1) -> str:
    text = f"*dim,M,{len(rows)},3;\n"
    text += "".join(f"M[{i},{j}] = {v};\n" for i, r in enumerate(rows) for j, v in enumerate(r))
    return text + f"Sec,{no},梁,CUSTOM,M;\n"


_OUTER = [(1, -6, 0), (1, -6, -0.2), (1, -3, -0.5), (1, -3, -4), (1, 3, -4), (1, 3, -0.5), (1, 6, -0.2), (1, 6, 0)]
_HOLE = [(2, -2.5, -0.3), (2, 2.5, -0.3), (2, 2.5, -3.6), (2, -2.5, -3.6)]


def test_custom_box_contour_dimensions():
    # 两个截面重复用同一个矩阵名：各取自己之前的那份
    deep = [(r, y, -5 if z == -4 else z) for r, y, z in _OUTER] + _HOLE
    m = read_out(_custom(_OUTER + _HOLE) + _custom(deep, 2))
    s = m.sections[1]
    expected = {"h": 4, "tt": 0.3, "tb": 0.4, "tw": 0.5, "bt_l": 6, "bb_r": 3, "bc_l": 3, "tc_l": 0.2, "n_cell": 1}
    assert all(abs(s[k] - v) < 1e-9 for k, v in expected.items())
    assert abs(s["area"] - (6 * 4 + 2 * 3 * (0.2 + 0.5) / 2 - 5 * 3.3)) < 1e-9
    assert m.sections[2]["h"] == 5


def test_custom_contour_without_flange_is_not_girder():
    pier = [(1, -3, 0), (1, -3, -3), (1, 3, -3), (1, 3, 0), (2, -2, -1), (2, 2, -1), (2, 2, -2), (2, -2, -2)]
    assert read_out(_custom(pier)).sections[1]["h"] is None
    assert read_out(_custom(_OUTER)).sections[1]["h"] is None


def test_tendon_length_follows_curve():
    from pyosis.model.quantities import _tendon_length
    curves = {"v": {"type": "ARC2D", "pts": [(0, 0, 0), (3, 4, 0)]}, "h": {"type": "ARC2D", "pts": [(0, 0, 0), (3, 0, 0)]},
              "s": {"type": "GENERAL3D", "pts": [(0, 0, 0, 0), (9, 0, 0, 0)]}}
    assert _tendon_length({"curves": ["v", "h"]}, curves) == 5
    assert _tendon_length({"curves": ["s"]}, curves) is None
