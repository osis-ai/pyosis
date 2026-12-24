"""保存、求解与一般边界的提示（mock 命令发送，无需 OSIS）"""

import os

import pytest

import pyosis.core.command as command
from pyosis.boundary.manager import BoundaryManager
from pyosis.core.engine import OSISEngine
from pyosis.project.manager import ProjectManager


@pytest.fixture
def sent(monkeypatch):
    cmds = []

    def fake_run(cmd, *args, **kwargs):
        cmds.append(cmd)
        return True, ""

    monkeypatch.setattr(command, "osis_run", fake_run)
    monkeypatch.setattr(BoundaryManager, "get", lambda self, no: no)
    return cmds


def test_save_without_path(sent):
    ProjectManager().save()
    assert sent == ["/Save;"]


def test_save_with_path(sent):
    ProjectManager().save("a.sis")
    assert sent == [f"/Save,{os.path.abspath('a.sis')};"]


def test_general_boundary_warns_on_zero_coor(sent):
    with pytest.warns(UserWarning, match="坐标系编号"):
        BoundaryManager().create_general(1, 0, 1, 1)


def test_general_boundary_keywords_do_not_warn(sent, recwarn):
    BoundaryManager().create_general(1, x=1, y=0, z=1, rx=0, ry=0, rz=0, rw=0)
    assert sent == ["Boundary,1,GENERAL,,1,0,1,0,0,0,0;"]
    assert not recwarn.list


def test_general_boundary_error_hint(monkeypatch):
    monkeypatch.setattr(command, "osis_run", lambda *a, **k: (False, "空间坐标系[1]不存在！"))
    with pytest.raises(RuntimeError, match="关键字传参"):
        BoundaryManager().create_general(1, 1, 1, 1)


def _solve_replying(monkeypatch, ok, message):
    monkeypatch.setattr(command, "osis_run", lambda *args, **kwargs: (ok, message))
    OSISEngine.solve(None)


def test_solve_surfaces_osis_notice(monkeypatch):
    with pytest.warns(UserWarning, match="不在截面区域内"):
        _solve_replying(monkeypatch, True, "截面1纵筋点(0.6,0.36)不在截面区域内，已忽略")


def test_solve_tendon_shape_failure_mentions_layout(monkeypatch):
    with pytest.raises(RuntimeError, match="layout"):
        _solve_replying(monkeypatch, False, "钢束形状[N1]: 几何造型失败")


def test_solve_without_notice_is_silent(monkeypatch, recwarn):
    _solve_replying(monkeypatch, True, "")
    assert not recwarn.list
