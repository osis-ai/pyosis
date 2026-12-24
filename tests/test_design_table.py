"""设计参数表：查表、与模型对照。离线，不连 OSIS。"""
from __future__ import annotations

import copy
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pyosis.model import ModelSnapshot, check_design, check_table  # noqa: E402
from pyosis.model.design import EXAMPLE, _compare, _girder  # noqa: E402


@pytest.fixture
def table():
    return copy.deepcopy(EXAMPLE)


def _model() -> tuple[ModelSnapshot, dict]:
    """与 EXAMPLE 一致的简支梁，全局 x 从 100 起，两根 N1 分开建。"""
    xs = [100.0, 100.5, 114.95, 129.4, 129.9]
    line = [(100.15, -0.4, 0.0), (109.0, -1.3, 10.0), (120.9, -1.3, 10.0), (129.75, -0.4, 0.0)]
    m = ModelSnapshot(
        nodes={i: (x, 0.0, 0.0) for i, x in enumerate(xs, 1)},
        elements=[{"no": i, "type": "BEAM3D", "node1": i, "node2": i + 1, "mat": 1, "sec1": a, "sec2": b}
                  for i, (a, b) in enumerate([(1, 1), (1, 2), (2, 1), (1, 1)], 1)],
        materials={1: {"grade": "C50"}},
        rebar={1: {"long": [{}], "stirrup": [{}]}, 2: {"long": [{}], "stirrup": [{}]}},
        boundaries={1: {"dofs": (1, 1, 1, 0, 0, 0), "nodes": [2]}, 2: {"dofs": (0, 1, 1, 0, 0, 0), "nodes": [4]}},
        load_cases={"二期恒载": {"factor": 1.0}, "预应力": {"factor": 1.0}},
        loads=[{"lc": "二期恒载", "type": "LINE", "raw": {"entity": i, "fz_i": -350e3 / 29.9, "fz_j": -350e3 / 29.9}}
               for i in range(1, 5)] + [{"lc": "预应力", "type": "PST", "raw": {}}],
        tendon_props={"15-6": {"n": 6, "mu": 0.2, "k": 0.0015}},
        tendon_shapes={n: {"n_num": 1, "prop": "15-6", "curves": ["c"]} for n in ("N1L", "N1R")},
        curves={"c": {"pts": line}},
        pst=[{"shape": n, "mode": "BOTH", "force": "ST", "beg": 1395e6, "end": 1395e6} for n in ("N1L", "N1R")],
        stages={1: {"loadcases": [{"name": n, "activated": True} for n in ("二期恒载", "预应力")]}},
    )
    shape = {"梁高": 1.6, "全宽": 2.4, "底宽": 1.0, "底": -1.6}
    return m, {1: {**shape, "面积": 1.45}, 2: {**shape, "面积": 1.1}}


def _problems(table, model, outlines):
    return _compare(table, model, _girder(model), outlines)


def test_example_table_and_matching_model_pass(table):
    assert check_table(table) == []
    assert _problems(table, *_model()) == []


@pytest.mark.parametrize("edit, word", [
    (lambda t: t["参数"].pop(0), "缺“梁长”"),
    (lambda t: t["参数"][0].pop("页"), "页码"),
    (lambda t: t["参数"][6].pop("说明"), "怎么来的"),
    (lambda t: t["参数"][3].update(状态="缺失", 值=None), "缺失"),
    (lambda t: t["钢束"][0].update(每束根数=2), "对不上"),
    (lambda t: t["钢束"][0].update(线形=[0.1, 0.2]), "线形应为"),
    (lambda t: t["截面"][1].update(梁高=1600), "单位应为 m"),
    (lambda t: t["截面"].pop(), "至少填支点和跨中"),
    (lambda t: t["恒载"][0].update(合计=0), "应为正数"),
    (lambda t: t.pop("图纸结果"), "图纸结果"),
    (lambda t: t.update(钢束=["N1"]), "应为对象"),
])
def test_bad_table(table, edit, word):
    edit(table)
    assert any(word in p for p in check_table(table)), check_table(table)


def test_reinforced_concrete_needs_no_tendon(table):
    table["钢束"] = "无"
    table["参数"] = table["参数"][:4]
    assert check_table(table) == []


@pytest.mark.parametrize("edit, word", [
    (lambda m, o: m.tendon_props["15-6"].update(n=2), "2 束×2 根"),
    (lambda m, o: m.pst.pop(), "模型 1 束"),
    (lambda m, o: m.curves["c"]["pts"].__setitem__(0, (100.15, -0.9, 0.0)), "线形"),
    (lambda m, o: m.tendon_props["15-6"].update(mu=0.17), "摩阻"),
    (lambda m, o: o[2].update(全宽=1.2), "全宽"),
    (lambda m, o: m.boundaries[1].update(nodes=[1]), "支座"),
    (lambda m, o: m.rebar.pop(2), "普通钢筋"),
    (lambda m, o: m.materials[1].update(grade="C40"), "混凝土"),
    (lambda m, o: m.loads.__delitem__(slice(0, 4)), "没有荷载"),
    (lambda m, o: m.loads.__delitem__(slice(0, 2)), "图纸合计"),
])
def test_model_differs(table, edit, word):
    model, outlines = _model()
    edit(model, outlines)
    assert any(word in p for p in _problems(table, model, outlines)), _problems(table, model, outlines)


def test_explained_difference_and_tendon_name_prefix(table):
    model, outlines = _model()
    model.tendon_props["15-6"]["n"] = 5
    table["钢束"][0]["差异说明"] = "业主变更为 5 根"
    assert _problems(table, model, outlines) == []
    model.tendon_shapes["N10"] = model.tendon_shapes["N1L"]
    model.pst.append({**model.pst[0], "shape": "N10"})
    assert any("N10" in p for p in _problems(table, model, outlines))


def test_unreadable_file(tmp_path):
    path = tmp_path / "t.json"
    assert "没有参数表" in check_design(path=path, table_only=True)[0]
    path.write_text("{", encoding="utf-8")
    assert "JSON" in check_design(path=path, table_only=True)[0]
