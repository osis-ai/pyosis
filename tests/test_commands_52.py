"""OSIS 5.2 新增、改动的命令流：管理层下发的命令，以及 .out 转回 Python 调用（离线）。"""
import pytest

import pyosis.core.command as command
from pyosis.control.manager import ControlManager
from pyosis.live.manager import LiveGradeManager
from pyosis.load.environmental import SeastAnalManager
from pyosis.load.manager import LoadCase
from pyosis.model import read_out
from pyosis.post.manager import PostManager
from pyosis.property.manager import CreepShrinkManager
from pyosis.stage.manager import Stage
from pyosis.transfer import coverage, read_calls, render_calls


@pytest.fixture
def sent(monkeypatch):
    cmds = []
    monkeypatch.setattr(command, "osis_run", lambda cmd, *a, **k: (cmds.append(cmd), (True, ""))[1])
    for cls in (LiveGradeManager, CreepShrinkManager):
        monkeypatch.setattr(cls, "get", lambda self, key: key)
    monkeypatch.setattr(LoadCase, "refresh", lambda self: self)
    return cmds


def _stage():
    return Stage(no=1, name="s", duration=30, accumulation=30, pre_stage_no=-1)


def test_stage_commands(sent):
    stage = _stage()
    stage.define_steps(1, 3, 7)
    stage.define_steps("CLEAR")
    stage.define_loadcase(1, 1, "", "A")
    stage.define_loadcase(1, 1, "A", "B", "LAST")
    stage.define_loadcase("EDIT", 0, "", "A", 7)
    stage.define_creep_coef(22, 0)
    stage.define_creep_coef(22, "REMOVE")
    stage.define_element(1, 1, "梁", 7.5)
    stage.define_element(1, 0, "梁")
    stage.define_element(0, 0, "梁")
    assert sent == [
        "StgSteps,1,1,3,7;", "StgSteps,1,CLEAR;",
        "StgLc,1,1,1,,A;", "StgLc,1,1,1,A,B,LAST;", "StgLc,1,EDIT,0,,A,7;",
        "StgCreepCoef,1,22,0;", "StgCreepCoef,1,22,REMOVE;",
        "StgEle,1,1,1,梁,7.5,0;", "StgEle,1,1,0,梁,0,0;", "StgEle,1,0,0,梁;",
    ]
    with pytest.raises(ValueError, match="龄期"):
        stage.define_element(1, 1, "梁")


def test_creep_shrink_dispatch(sent):
    prop = CreepShrinkManager()
    prop.create()
    prop.create(2, "旧", "JTGD62_2004", fcuk=4e7)
    prop.create(3, "干缩", "USER", 0, 2, 0, 0, 10, 0.0001)
    assert sent == [
        "CrpShrk,1,收缩徐变1,JTG3362_2018,50000000.0,70.0,1.0,5.0,3,0.0;",
        "CrpShrk,2,旧,JTGD62_2004,40000000.0,70.0,1.0,5.0,3,0.0;",
        "CrpShrk,3,干缩,USER,0,2,0,0,10,0.0001;",
    ]


def test_live_grades(sent):
    grade = LiveGradeManager()
    grade.create("飞机", "MHT5063_2023", "AIRCRAFT_VI")
    grade.create("任意", "CUSTOM", "X", 2, 2, 10, -0.9, 10, 0.9, 3, 1, 20, 0, 0)
    assert sent == [
        "LiveGrade,飞机,MHT5063_2023,AIRCRAFT_VI;",
        "LiveGrade,任意,CUSTOM,X,2,2,10,-0.9,10,0.9,3,1,20,0,0;",
    ]


def test_system_temperature(sent):
    lc = LoadCase._from_dict({"name": "温"})
    lc.create("STEMP", "X", 20)
    lc.create("SYSTEMTEMP", "Z", 5, 1.2)
    lc.delete("SYSTEMTEMP")
    assert sent == ["Load,SYSTEMTEMP,温,X,20;", "Load,SYSTEMTEMP,温,Z,5,1.2;", "LoadDel,SYSTEMTEMP,温;"]


def test_control_post_and_sea(sent):
    ControlManager().set_cable_force_mode("Replace")
    SeastAnalManager().sea_state_opt_del()
    post = PostManager()
    post.set_beam_span(1, "主梁", 1, 2, 1, 1, "I", 2, "J", 20)
    post.delete_beam_span("All")
    post.set_effective_width()
    post.export_effective_width()
    post.delete_effective_width()
    post.set_overturn(1, "联1")
    post.set_overturn_pier(1, 1, "墩1")
    post.set_overturn_pier(1, 1, "墩1", 1.0, 1.5)
    post.set_overturn_support(1, 1, 1, 2, 3)
    post.select_nodes("S", "2to4")
    assert sent == [
        "CForceMode,Replace;", "SeastateOptDel;",
        "CdSpan,1,主梁,1,2,1,1,I,2,J,20;", "CdSpanDel,All;",
        "CdEffWidth,JTG,1,1.0;", "CdEffWidthOut;", "CdEffWidthDel;",
        "CdOverturn,1,联1,2.5,0,0;", "CdOverturnPier,1,1,墩1;", "CdOverturnPier,1,1,墩1,1.0,1.5;", "CdOverturnSpt,1,1,1,2,3;",
        "CdNodeSel,S,2to4;",
    ]


def test_52_out_converts_without_fallback():
    calls = read_calls("""CForceMode,Add;
CrpShrk,1,新,JTGD62_2004,5e7,70,1,5,3,0;
CrpShrk,2,干缩,USER,0,2,0,0,10,0.0001;
Load,SYSTEMTEMP,温,X,20;
LiveGrade,任意,CUSTOM,X,2,
\t\t\t2,10,-0.9,10,0.9,3,
\t\t\t1,20,0,0;
LiveGrade,消防,MHT5063_2023,FIRE_TRUCK;
LiveAnalInc,活,a,子,消防,1,1,DIRECTMU,0.3,车道1;
StgSteps,1,1,3,7;
StgCreepCoef,1,22,0.5;
StgLc,1,1,1,,温,LAST;
CdSpan,1,主梁,0,2,0,1,I,2,J;
CdOverturnPier,1,1,墩1,1,1.5;
""")
    assert coverage(calls)["bound"] == len(calls) == 12
    lines = render_calls(calls)
    assert 'engine.prop.creep_shrink.create(2, "干缩", "USER", 0, 2, 0, 0, 10, 0.0001)' in lines
    assert 'engine.live.grade.create("任意", "CUSTOM", "X", 2, 2, 10, -0.9, 10, 0.9, 3, 1, 20, 0, 0)' in lines
    assert 'engine.stage.get(1).define_loadcase(1, 1, "", "温", "LAST")' in lines


def test_snapshot_keeps_load_time_and_edit():
    stage = read_out("""Stg,1,s,30;
StgLc,1,1,1,,A;
StgLc,1,1,1,,B,FIRST;
StgLc,1,1,1,,C,7;
StgLc,1,EDIT,0,,A,LAST;
""").stages[1]
    assert stage["loadcases"] == [
        {"name": "A", "activated": False, "time": "LAST"},
        {"name": "B", "activated": True},
        {"name": "C", "activated": True, "time": 7},
    ]
