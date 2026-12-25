"""OSIS 引擎状态的临时分析投影。不是完整模型，不提供同步、重建或求解能力。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class ModelSnapshot:
    """一份 OSIS 模型的结构化快照（单位与命令流一致）。

    每类对象除了归一化后的常用字段，还带一个 ``raw``：按 pyosis 管理层方法的
    形参名给出的原始字段（见 :mod:`pyosis.transfer.binding`）。
    按只读结果使用；修改本地数据不会修改引擎。
    """

    source: str | None = None
    #: 节点号 → (x, y, z)
    nodes: dict[int, tuple[float, float, float]] = field(default_factory=dict)
    #: 单元列表，每项 {no, type, node1, node2, mat, sec1, sec2, raw}
    elements: list[dict[str, Any]] = field(default_factory=list)
    #: 截面号 → 截面参数字典（type/name/h/各板件尺寸/箱室/倒角 + raw）
    sections: dict[int, dict[str, Any]] = field(default_factory=dict)
    #: 材料号 → {name, kind, code, grade, dmp, unit_weight, raw}
    materials: dict[int, dict[str, Any]] = field(default_factory=dict)
    #: 截面号 → {"long": [...], "stirrup": [...], "webv": [...]}
    rebar: dict[int, dict[str, list[dict[str, Any]]]] = field(default_factory=dict)
    #: 单元组名 → 单元号列表
    element_groups: dict[str, list[int]] = field(default_factory=dict)
    #: 边界组名 → 边界号列表
    boundary_groups: dict[str, list[int]] = field(default_factory=dict)
    #: 边界号 → {type, coor, dofs, nodes, raw}
    boundaries: dict[int, dict[str, Any]] = field(default_factory=dict)
    #: 荷载工况名 → {name, type, factor, prompt, raw}
    load_cases: dict[str, dict[str, Any]] = field(default_factory=dict)
    #: 荷载列表，每项 {lc, type, raw}
    loads: list[dict[str, Any]] = field(default_factory=list)
    #: 钢束特性名 → {type, mat, area_m2, pipe, mu, k, anchor, relax, d_mm, n, raw}
    tendon_props: dict[str, dict[str, Any]] = field(default_factory=dict)
    #: 钢束形状名 → {name, n_num, prop, group, layout, curves, raw}
    tendon_shapes: dict[str, dict[str, Any]] = field(default_factory=dict)
    #: 线形名 → {dim, type, purpose, pts, raw}
    curves: dict[str, dict[str, Any]] = field(default_factory=dict)
    #: 预应力张拉列表，每项 {lc, shape, mode, force, beg, end, raw}
    pst: list[dict[str, Any]] = field(default_factory=list)
    #: 阶段号 → {no, name, duration, elements, loadcases, boundaries, analyses}
    #: ``elements`` / ``loadcases`` / ``boundaries`` 每项带 ``activated``，钝化也保留
    stages: dict[int, dict[str, Any]] = field(default_factory=dict)
    #: 车道横向折减系数组（LiveAnalFactor）
    trans_reduction: list[list[float]] = field(default_factory=list)
    #: 各活载子工况的最多加载车道数（LiveAnalOpt）
    live_max_lanes: list[int] = field(default_factory=list)
    #: 单元号 → 构件理论厚度（AsgnCompThk）
    component_thickness: dict[int, float] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """转成纯 dict（json 可直接序列化；整数键会变成字符串）。"""
        return {
            "source": self.source,
            "nodes": self.nodes,
            "elements": self.elements,
            "sections": self.sections,
            "materials": self.materials,
            "rebar": self.rebar,
            "element_groups": self.element_groups,
            "boundary_groups": self.boundary_groups,
            "boundaries": self.boundaries,
            "load_cases": self.load_cases,
            "loads": self.loads,
            "tendon_props": self.tendon_props,
            "tendon_shapes": self.tendon_shapes,
            "curves": self.curves,
            "pst": self.pst,
            "stages": self.stages,
            "trans_reduction": self.trans_reduction,
            "live_max_lanes": self.live_max_lanes,
            "component_thickness": self.component_thickness,
        }

    def __repr__(self) -> str:
        return (
            f"Model(nodes={len(self.nodes)}, elements={len(self.elements)}, "
            f"sections={len(self.sections)}, materials={len(self.materials)}, "
            f"stages={len(self.stages)})"
        )


# 兼容历史类型名与 isinstance 检查。
Model = ModelSnapshot
