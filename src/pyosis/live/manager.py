"""活载管理器 - 统一管理活载等级、车道和活载工况的增删改查

设计理念：
- 隐藏 HTTP 接口细节，提供原生 Python 风格 API
- 返回数据类对象而非 HTTP 元组
- 无状态设计，每次从服务端加载（与 element/boundary manager 一致）

子管理器：
- grade: LiveGradeManager - 活载等级
- lane: LaneManager - 车道
- case: LiveCaseManager - 活载工况
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Any

from ..core.client import osis_client
from ..core import get_references, raise_if_occupied
from ..core.basic_manager import BasicManager
from ..core.batch import batch_state
from ..core.dispatch import call as dispatch_call
from .grade import (
    osis_livegrade_highway,
    osis_livegrade_vehicle,
    osis_livegrade_crowd,
    osis_livegrade_fatigue,
    osis_livegrade_del,
    osis_livegrade_mod, osis_livegrade_custom,
    osis_livegrade_custom_vehicle,
    osis_livegrade_custom_nhwcd,
    osis_livegrade_custom_nhwrq,
    osis_livegrade_custom_ohwrq,
    osis_livegrade_airport,
    osis_livegrade_custom_axles,
)
from .analysis import (
    osis_live_analysis,
    osis_live_analysis_del,
    osis_live_analysis_mod,
    osis_live_analysis_inc,
    osis_live_analysis_inc_mod,
    osis_live_analysis_factor,
    osis_live_analysis_option,
)
from .lane import (
    osis_lane_ve,
    osis_lane_tcb,
    osis_lane_del,
    osis_lane_mod,
)
from ..core.normalize import as_no, as_name
from ..core.enums import (
    LiveGradeType,
    AnalysisType,
    live_grade_name,
    live_type_for_custom_name,
)


# ──────────────────────────────────────────────
# 活载等级编码（别名，取值见 core.enums）
# ──────────────────────────────────────────────

LIVE_GRADE_UNASSIGNED = int(LiveGradeType.Unassigned)
LIVE_GRADE_HIGHWAY_I = int(LiveGradeType.HIGHWAY_I)
LIVE_GRADE_HIGHWAY_II = int(LiveGradeType.HIGHWAY_II)
LIVE_GRADE_VEHICLE = int(LiveGradeType.VEHICLE)
LIVE_GRADE_CROWD = int(LiveGradeType.CROWD)
LIVE_GRADE_FATIGUE_I = int(LiveGradeType.FATIGUE_I)
LIVE_GRADE_FATIGUE_II = int(LiveGradeType.FATIGUE_II)
LIVE_GRADE_FATIGUE_III = int(LiveGradeType.FATIGUE_III)

# 桥型输入别名 → 引擎实际接受的拼写（StrToBridgeType 只认 CUSTOM / CABLE_STAYED_AUX）
_BRIDGE_TYPE_ALIASES = {
    "CABLE_STAYED_AUS": "CABLE_STAYED_AUX",
    "BRIDGE_TYPE_CUSTOM": "CUSTOM",
}


def _norm_bridge_type(value) -> str:
    t = str(value or "").strip().upper()
    return _BRIDGE_TYPE_ALIASES.get(t, t)


def _flatten_veh_layout(layout) -> list[float]:
    """把（轴距, 轴载）序列统一展平成 [轴距1, 轴载1, ...]。

    既接受 [[d1, p1], [d2, p2]]，也接受已经平铺的 [d1, p1, d2, p2]。
    """
    if layout is None:
        return []
    items = list(layout)
    if not items:
        return []
    if all(isinstance(x, (int, float)) for x in items):
        if len(items) % 2:
            raise ValueError(f"轴载参数须成对 (轴距, 轴载)，当前 {len(items)} 个: {items!r}")
        return [float(x) for x in items]
    flat: list[float] = []
    for pair in items:
        if len(pair) != 2:
            raise ValueError(f"轴载参数须成对 (轴距, 轴载)，当前: {pair!r}")
        flat.extend((float(pair[0]), float(pair[1])))
    return flat


# ──────────────────────────────────────────────
# 数据类
# ──────────────────────────────────────────────


@dataclass(frozen=True)
class LiveGrade:
    """活载等级对象

    对应接口 GetAllLiveGradeInfo / GetGradeInfoByNames 返回的数据。
    活载等级定义了车辆荷载、人群荷载、疲劳荷载等的规范参数。
    车辆只是其中一种等级（grade == LiveGradeType.VEHICLE），没有独立的车辆实体。
    """
    no: int                              # 编号
    name: str                            # 名称
    analysis_type: AnalysisType          # 分析特性类型，等级恒为 LiveGrade
    code: int                            # 规范代码
    grade: int                           # 等级代码（如 HIGHWAY_I=1, HIGHWAY_II=2, VEHICLE=3），取名用 grade_name
    crowd_bridge_type: int               # 人群荷载桥型
    crowd_width: float                   # 人群横向宽度（m）
    fatigue_ii_veichle_center_dis: float # 疲劳II模型车辆中心间距（m）
    related_live_anal: list[str] = field(default_factory=list)  # 关联的活载分析名称列表
    related_stages: list[int] = field(default_factory=list)     # 关联的施工阶段编号列表
    custom_layout: list[list[float]] = field(default_factory=list)  # 自定义布载矩阵
    live_type_for_custom: int = 0        # 自定义活载类型（LiveTypeForCustom），非自定义等级为 0
    code_data_qk_pk5_pk50: dict = field(default_factory=dict)       # 公路荷载规范数据 {qk, pk_5, pk_50}
    code_data_vehicle_5x2: list[list[float]] = field(default_factory=list)  # 车辆荷载 5x2 矩阵
    code_data_crowd_w50_w150: dict = field(default_factory=dict)    # 人群荷载规范数据 {w_50, w_150}
    code_data_fatigueII_6x2: list[list[float]] = field(default_factory=list)  # 疲劳II模型 6x2 矩阵
    code_data_fatigueIII_4x2: list[list[float]] = field(default_factory=list)  # 疲劳III模型 4x2 矩阵

    @property
    def grade_name(self) -> str:
        """活载等级名（OSIS 写法，如 "HIGHWAY_I" / "VEHICLE"）；未知编码返回 ""。"""
        return live_grade_name(self.grade)

    @property
    def custom_type_name(self) -> str:
        """自定义活载类型名（如 "VEHICLE" / "TRAIN"）；未分配返回 ""。"""
        return live_type_for_custom_name(self.live_type_for_custom)

    @classmethod
    def _from_dict(cls, d: dict) -> LiveGrade:
        """从接口 dict 构造 LiveGrade 对象（内部使用）"""
        return cls(
            no=as_no(d.get("no")),
            name=as_name(d.get("name")),
            analysis_type=AnalysisType.of(d.get("analysisType")),
            code=d.get("code"),
            grade=d.get("grade"),
            crowd_bridge_type=d.get("crowdBridgeType"),
            crowd_width=d.get("crowdWidth"),
            fatigue_ii_veichle_center_dis=d.get("fatigueIIVeichleCenterDis"),
            related_live_anal=d.get("relatedLiveAnal") or [],
            related_stages=d.get("relatedStages") or [],
            custom_layout=d.get("customLayout") or [],
            live_type_for_custom=d.get("liveTypeForCustom") or 0,
            code_data_qk_pk5_pk50=d.get("codeData_qk_pk5_pk50") or {},
            code_data_vehicle_5x2=d.get("codeData_vehicle_5x2") or [],
            code_data_crowd_w50_w150=d.get("codeData_crowd_w50_w150") or {},
            code_data_fatigueII_6x2=d.get("codeData_fatigueII_6x2") or [],
            code_data_fatigueIII_4x2=d.get("codeData_fatigueIII_4x2") or [],
        )

    def __repr__(self) -> str:
        return f"LiveGrade(name={self.name!r}, code={self.code}, grade={self.grade})"


@dataclass(frozen=True)
class Lane:
    """车道对象
    
    对应接口 GetAllLaneInfo / GetLaneInfoByNames 返回的数据。
    车道定义了车辆移动的路径和影响线计算方法。
    """
    no: int                              # 编号
    name: str                            # 名称
    analysis_type: AnalysisType          # 分析特性类型，车道恒为 Lane
    length: float                        # 桥梁跨度（m）
    wheel_width: float                   # 轮距（m）
    veh_ori: int                         # 车辆移动方向：-1=向后, 0=往返, 1=向前
    infl_algo_type: int                  # 影响线算法类型
    lane_def_method: bool                # 车道定义方法：True=样条曲线, False=单元组
    ref_long_ele_grp: str                # 参照纵梁单元组名称（lane_def_method=False 时）
    spline_3d_name: str                  # 3D样条曲线名称（lane_def_method=True 时）
    offset: list[float] = field(default_factory=list)     # 偏移量 [X, Y, Z]（m）
    related_anal: list[str] = field(default_factory=list) # 关联的分析名称列表
    related_stages: list[int] = field(default_factory=list)  # 关联的施工阶段编号列表

    @classmethod
    def _from_dict(cls, d: dict) -> Lane:
        """从接口 dict 构造 Lane 对象（内部使用）"""
        return cls(
            no=as_no(d.get("no")),
            name=d.get("name"),
            analysis_type=AnalysisType.of(d.get("analysisType")),
            length=d.get("length"),
            wheel_width=d.get("wheelWidth"),
            veh_ori=d.get("vehOri"),
            infl_algo_type=d.get("inflAlgoType"),
            lane_def_method=d.get("laneDefMethod"),
            ref_long_ele_grp=d.get("refLongEleGrp"),
            spline_3d_name=d.get("spline3DName"),
            offset=d.get("offset") or [],
            related_anal=d.get("relatedAnal") or [],
            related_stages=d.get("relatedStages") or [],
        )

    def __repr__(self) -> str:
        return f"Lane(name={self.name!r}, length={self.length})"


@dataclass(frozen=True)
class SubLoadCase:
    """活载子工况
    
    属于 LiveCase 的组成部分，定义了具体的加载方案。
    包含活载等级、车道分配、冲击系数等参数。
    """
    name: str                            # 子工况名称
    live_grade: str                      # 活载等级名称
    live_grade_enum: int                 # 活载等级枚举值
    min_lanes: int                       # 最少加载车道数
    max_lanes: int                       # 最多加载车道数
    master_live_anal: str                # 主活载分析名称
    freq: float                          # 频率（Hz）
    lane_vkt: list[str] = field(default_factory=list)  # 车道名称列表
    scalar: float = 1.0                  # 缩放系数
    is_calc_mu: bool = False             # 是否计算冲击系数
    mu_bridge_type: int = 0              # 冲击系数桥型
    mu_paras: list[float] = field(default_factory=list)  # 冲击系数计算参数

    @classmethod
    def _from_dict(cls, d: dict) -> SubLoadCase:
        """从接口 dict 构造 SubLoadCase 对象（内部使用）"""
        return cls(
            name=d.get("name"),
            live_grade=d.get("liveGrade"),
            live_grade_enum=d.get("liveGradeEnum"),
            min_lanes=d.get("minLanes"),
            max_lanes=d.get("maxLanes"),
            master_live_anal=d.get("masterLiveAnal"),
            freq=d.get("freq"),
            lane_vkt=d.get("laneVkt"),
            scalar=d.get("scalar"),
            is_calc_mu=d.get("isCalcMu"),
            mu_bridge_type=d.get("muBridgeType"),
            mu_paras=d.get("muParas"),
        )


@dataclass(frozen=False)
class LiveCase:
    """活载工况对象
    
    对应接口 GetAllLiveInfo / GetLiveInfoByNames 返回的数据。
    活载工况由多个子工况组成，可设置横向折减系数和加载车道范围。
    
    属性:
        no: 工况编号
        name: 工况名称
        code: 规范代码
        cmb_type: 子工况组合类型，True=单独（包络），False=组合（相加）
        max_lanes_allowed: 允许的最大车道数
        trans_reduction_factors: 横向布载折减系数列表，最多10个
        sub_load_cases: 子工况列表
        related_stages: 关联的施工阶段编号列表
    """
    no: int                              # 编号
    name: str                            # 名称
    analysis_type: AnalysisType          # 分析特性类型，活载工况恒为 Live
    code: int                            # 规范代码
    cmb_type: bool                       # 组合类型：True=包络, False=相加
    max_lanes_allowed: int               # 允许的最大车道数
    trans_reduction_factors: list[float] = field(default_factory=list)  # 横向折减系数
    sub_load_cases: list[SubLoadCase] = field(default_factory=list)     # 子工况列表
    related_stages: list[int] = field(default_factory=list)             # 关联的施工阶段

    @classmethod
    def _from_dict(cls, d: dict) -> LiveCase:
        """从接口 dict 构造 LiveCase 对象（内部使用）"""
        return cls(
            no=as_no(d.get("no")),
            name=d.get("name"),
            analysis_type=AnalysisType.of(d.get("analysisType")),
            code=d.get("code"),
            cmb_type=d.get("cmbType"),
            max_lanes_allowed=d.get("maxLanesAllowed"),
            trans_reduction_factors=d.get("transReductionFactors"),
            sub_load_cases=[SubLoadCase._from_dict(s) for s in d.get("subLoadCases", []) if isinstance(s, dict)],
            related_stages=d.get("relatedStages"),
        )

    def _sync_from_dict(self, d: dict) -> None:
        """用 dict 同步当前对象属性（内部使用）"""
        self.no = as_no(d.get("no"))
        self.name = d.get("name")
        self.analysis_type = AnalysisType.of(d.get("analysisType"))
        self.code = d.get("code")
        self.cmb_type = d.get("cmbType")
        self.max_lanes_allowed = d.get("maxLanesAllowed")
        self.trans_reduction_factors = d.get("transReductionFactors") or []
        self.sub_load_cases = [SubLoadCase._from_dict(s) for s in d.get("subLoadCases", []) if isinstance(s, dict)]
        self.related_stages = d.get("relatedStages") or []

    def refresh(self) -> LiveCase:
        """从服务端刷新当前活载工况数据并同步到对象属性
        
        Returns:
            刷新后的 LiveCase 对象
        """
        if batch_state.active:
            return self
        resp = osis_client("GetLiveInfoByNames", {"name": [self.name]})
        if not resp['success']:
            raise RuntimeError(f"刷新活载工况 {self.name} 失败: {resp['error']}")
        data = resp.get("data", [])
        if data and data[0]:
            self._sync_from_dict(data[0])
        return self

    def include(
        self,
        op: Literal["a", "m", "d", "mn"],
        sub_name: str,
        *args: str,
    ) -> LiveCase | None:
        """活载子工况增删改（对应 OSIS 命令 LiveAnalInc）。

        Args:
            op: 操作类型
                * "a"/"m": args = (grade, scalar, mu_flag, bridge_type, mu_params..., lane1, lane2, ...)
                * "d":      无
                * "mn":     args = (new_name,)
            sub_name: 子工况名称
            args: 命令流平铺的剩余字段

        Returns:
            更新后的 LiveCase 对象
        """
        op = str(op).lower()
        if op in ("a", "m"):
            _MU_PARAM_COUNT = {
                "SIMPLE": 4,
                "CONTINUOUS": 6,
                "ARCH": 5,
                "CABLE_STAYED": 2,
                "CABLE_STAYED_AUX": 2,
                "SUSPENSION": 5,
                "CUSTOM": 1,
                "DIRECTMU": 1,
            }
            grade_name, scalar, mu_flag = args[0], float(args[1]), int(args[2])
            if mu_flag == 1:
                bridge_type = _norm_bridge_type(args[3]) or "SIMPLE"
                mu_count = _MU_PARAM_COUNT.get(bridge_type, 1)
                mu_params: list[float] = [float(x) for x in args[4:4 + mu_count]]
                lane_names: list[str] = list(args[4 + mu_count:])
            else:
                # muFlag=0 时命令流没有 bridgeType 列，车道名紧跟 muFlag
                mu_params, lane_names = [], list(args[3:])
                bridge_type = None
            if op == "a":
                return self.create_sub(
                    sub_name, grade_name, scalar, bool(mu_flag), bridge_type,
                    mu_params, lane_names,
                )
            return self.modify_sub(
                sub_name, grade_name, scalar, bool(mu_flag), bridge_type,
                mu_params, lane_names,
            )
        elif op == "mn":
            return self.rename_sub(sub_name, args[0] if args else "")
        elif op == "d":
            return self.delete_sub(sub_name)
        return None

    def create_sub(
        self,
        sub_name: str,
        grade_name: str,
        scalar: int | float = 1,
        calc_mu: bool = 1,
        bridge_type: Literal["SIMPLE", "CONTINUOUS", "ARCH", "CABLE_STAYED", "CABLE_STAYED_AUX", "SUSPENSION", "CUSTOM", "BRIDGE_TYPE_CUSTOM", "DIRECTMU"] = "CUSTOM",
        mu_params: list[float] | None = None,
        lane_names: list[str] | None = None,
    ) -> LiveCase:
        """添加活载子工况

        Args:
            sub_name: 子工况名称
            grade_name: 活载等级名称
            scalar: 缩放系数，默认 1.0
            calc_mu: 是否计算冲击系数，默认 1
            bridge_type: 桥型（用于计算冲击系数）
                - SIMPLE: 简支梁桥
                - CONTINUOUS: 连续梁桥
                - ARCH: 拱桥
                - CABLE_STAYED: 斜拉桥（无辅助墩）
                - CABLE_STAYED_AUX: 斜拉桥（有辅助墩）
                - SUSPENSION: 悬索桥
                - CUSTOM: 自定义，直接输入基频（文档写作 BRIDGE_TYPE_CUSTOM，亦可传）
                - DIRECTMU: 直接输入冲击系数 μ（5.2）
                旧拼写 CABLE_STAYED_AUS 入口自动归一化
            mu_params: 冲击系数计算参数列表（根据桥型不同参数不同）
                * SIMPLE	            = 桥长、弹模、惯性矩、质量
                * CONTINUOUS	        = 基频计算常数a、基频计算常数b、桥长、弹模、惯性矩、质量
                * ARCH	                = 拱厚变化系数、拱桥矢跨比、桥长、弹模、惯性矩，质量
                * CABLE_STAYED	        = 计算常数、主跨跨径
                * CABLE_STAYED_AUX	    = 计算常数、主跨跨径
                * SUSPENSION	        = 主跨跨径、弹模、惯性矩、主缆水平拉力、质量
                * CUSTOM	            = 用户直接输入基频
                * DIRECTMU	            = 冲击系数 μ
            lane_names: 车道名称列表

        Returns:
            更新后的 LiveCase 对象

        Raises:
            RuntimeError: 添加失败时抛出异常
        """
        bridge_type = _norm_bridge_type(bridge_type)
        if calc_mu:
            ok, err = osis_live_analysis_inc(
                self.name, "a", sub_name, grade_name,
                scalar, 1, bridge_type, mu_params, lane_names
            )
        else:
            ok, err = osis_live_analysis_inc(
                self.name, "a", sub_name, grade_name,
                scalar, 0, None, None, lane_names
            )
            
        if not ok:
            raise RuntimeError(f"添加子工况 {sub_name} 到活载工况 {self.name} 失败: {err}")
        return self.refresh()
    
    def modify_sub(
        self,
        sub_name: str,
        grade_name: str,
        scalar: float = 1.0,
        calc_mu: bool = 1,
        bridge_type: Literal["SIMPLE", "CONTINUOUS", "ARCH", "CABLE_STAYED", "CABLE_STAYED_AUX", "SUSPENSION", "CUSTOM", "BRIDGE_TYPE_CUSTOM", "DIRECTMU"] = "SIMPLE",
        mu_params: list[float] | None = None,
        lane_names: list[str] | None = None,
    ) -> LiveCase:
        """修改活载子工况。

        对应底层 ``osis_live_analysis_inc(name, "m", ...)``。

        Args:
            sub_name: 子工况名称
            grade_name: 活载等级名称
            scalar: 缩放系数，默认 1.0
            calc_mu: 是否计算冲击系数，默认 1
            bridge_type: 桥型（用于计算冲击系数），拼写同 create_sub，
                旧拼写 CABLE_STAYED_AUS 与文档写法 BRIDGE_TYPE_CUSTOM 入口自动归一化
            mu_params: 冲击系数计算参数列表（根据桥型不同参数不同）
                * SIMPLE	            = 桥长、弹模、惯性矩、质量
                * CONTINUOUS	        = 基频计算常数a、基频计算常数b、桥长、弹模、惯性矩、质量
                * ARCH	                = 拱厚变化系数、拱桥矢跨比、桥长、弹模、惯性矩，质量
                * CABLE_STAYED	        = 计算常数、主跨跨径
                * CABLE_STAYED_AUX	    = 计算常数、主跨跨径
                * SUSPENSION	        = 主跨跨径、弹模、惯性矩、主缆水平拉力、质量
                * CUSTOM	            = 用户直接输入基频
                * DIRECTMU	            = 冲击系数 μ
            lane_names: 车道名称列表

        Returns:
            更新后的 LiveCase 对象

        Raises:
            RuntimeError: 修改失败时抛出异常
        """
        bridge_type = _norm_bridge_type(bridge_type)
        if calc_mu:
            ok, err = osis_live_analysis_inc(
                self.name, "m", sub_name, grade_name,
                scalar, 1, bridge_type, mu_params, lane_names
            )
        else:
            ok, err = osis_live_analysis_inc(
                self.name, "m", sub_name, grade_name,
                scalar, 0, None, None, lane_names
            )
            
        if not ok:
            raise RuntimeError(f"添加子工况 {sub_name} 到活载工况 {self.name} 失败: {err}")
        return self.refresh()

    def delete_sub(self, sub_name: str) -> None:
        """删除活载子工况。

        对应底层 ``osis_live_analysis_inc_mod(strName, "d", strLiveSubName)``。

        Args:
            sub_name: 要删除的子工况名称

        Raises:
            RuntimeError: 删除失败时抛出异常
        """
        ok, err = osis_live_analysis_inc_mod(self.name, "d", sub_name)
        if not ok:
            raise RuntimeError(f"从活载工况 {self.name} 删除子工况 {sub_name} 失败: {err}")
        self.refresh()

    def rename_sub(self, old_sub_name: str, new_sub_name: str) -> None:
        """重命名活载子工况。

        对应底层 ``osis_live_analysis_inc_mod(strName, "mn", old, new)``。

        Args:
            old_sub_name: 旧子工况名称
            new_sub_name: 新子工况名称

        Raises:
            RuntimeError: 重命名失败时抛出异常
        """
        ok, err = osis_live_analysis_inc_mod(self.name, "mn", old_sub_name, new_sub_name)
        if not ok:
            raise RuntimeError(f"重命名子工况 {old_sub_name} -> {new_sub_name} 失败: {err}")
        self.refresh()

    def set_trans_reduction_factors(self, *factors: float) -> None:
        """设置活载工况的横向布载折减系数。

        对应底层 ``osis_live_analysis_factor(strName, *factors)``，最少 1 个、最多 10 个，
        不足 10 个时按最后一个系数补齐。

        Args:
            factors: 折减系数列表（变长），最多 10 个

        Raises:
            RuntimeError: 设置失败时抛出异常
        """
        ok, err = osis_live_analysis_factor(self.name, *factors)
        if not ok:
            raise RuntimeError(f"设置横向折减系数失败: {err}")
        self.refresh()

    def set_lane_count(self, sub_name: str, min_lanes: int, max_lanes: int) -> None:
        """设置活载子工况的加载车道数范围

        Args:
            sub_name: 子工况名称
            min_lanes: 最少加载车道数
            max_lanes: 最多加载车道数

        Note:
            不调用此方法则默认 min=0, max=最多车道数

        Raises:
            RuntimeError: 设置失败时抛出异常
        """
        ok, err = osis_live_analysis_option(self.name, sub_name, min_lanes, max_lanes)
        if not ok:
            raise RuntimeError(f"设置加载车道数失败: {err}")
        self.refresh()

    def __repr__(self) -> str:
        return f"LiveCase(name={self.name!r}, sub_cases={len(self.sub_load_cases)})"


# ──────────────────────────────────────────────
# 子管理器
# ──────────────────────────────────────────────


class LiveGradeManager(BasicManager):
    """活载等级管理器
    
    统一管理活载等级的创建、删除、修改和查询。
    活载等级包括：公路活载、车辆荷载、人群荷载、疲劳荷载等。
    """
    _entity_class = LiveGrade

    def _load(self) -> list[LiveGrade]:
        """从服务端加载所有活载等级信息（内部使用）
        
        Returns:
            LiveGrade 对象列表
        """
        resp = osis_client("GetAllGradeInfo", {})
        if not resp['success']:
            raise RuntimeError(f"{resp['error']}")
        grades = [
            LiveGrade._from_dict(d) for d in resp.get("data", []) if isinstance(d, dict) and "name" in d
        ]
        return grades

    def get_dependencies(self, name: str) -> dict[str, list]:
        """查询活载等级被谁引用"""
        return get_references("LiveGrade", name=name)

    def create(
            self,
            name: str,
            code: str,
            type: str,
            *args: Any,
            **kwargs: Any,
    ) -> LiveGrade:
        """创建活载等级（便捷入口，内部转发到对应 create_* 方法）

        位置参顺序: name, code, type, *create_* 剩余位置参

        type 路由映射：
            * "HIGHWAY_I"   → create_highway
            * "HIGHWAY_II"  → create_highway
            * "VEHICLE"     → create_vehicle
            * "CROWD"       → create_crowd
            * "FATIGUE_I"   → create_fatigue
            * "FATIGUE_II"  → create_fatigue
            * "FATIGUE_III" → create_fatigue
            * "V"           → create_custom_vehicle
            * "VG"          → create_custom（OSIS 平铺: grp_num, 轴距, 轴载, ...）
            * "NHWCD"       → create_custom_nhwcd
            * "NHWRQ"       → create_custom_nhwrq
            * "OHWRQ"       → create_custom_ohwrq
            * "X"           → create_custom_axles
            * "FIRE_TRUCK" / "TRACTOR" / "TANKER" / "AIRCRAFT_I"～"AIRCRAFT_VI" → create_airport
        """
        type_key = type.upper()

        # OSIS: LiveGrade, name, CUSTOM, VG, grp_num, (轴距, 轴载) × N
        if type_key == "VG":
            if kwargs.get("veh_grp_layout") is not None:
                return self.create_custom(name, code, type_key, *args, **kwargs)
            if not args:
                return self.create_custom(name, code, "VG")
            grp_num = int(args[0])
            rest = list(args[1:])
            if len(rest) == 1 and isinstance(rest[0], (list, tuple)):
                rest = list(rest[0])
            return self.create_custom(name, code, "VG", grp_num, rest)

        # OSIS: LiveGrade, name, CUSTOM, V, (轴距, 轴载) × N
        if type_key == "V":
            if kwargs.get("veh_layout") is not None:
                return self.create_custom_vehicle(name, code, type_key, *args, **kwargs)
            layout = args[0] if len(args) == 1 and isinstance(args[0], (list, tuple)) else args
            return self.create_custom_vehicle(name, code, "V", layout)

        # OSIS: LiveGrade, name, CUSTOM, NHWCD/NHWRQ/OHWRQ, 规范参数...
        if type_key in ("NHWCD", "NHWRQ", "OHWRQ"):
            creator = {
                "NHWCD": self.create_custom_nhwcd,
                "NHWRQ": self.create_custom_nhwrq,
                "OHWRQ": self.create_custom_ohwrq,
            }[type_key]
            if len(args) == 1 and isinstance(args[0], (list, tuple)):
                args = tuple(args[0])
            return creator(name, code, type_key, *args, **kwargs)

        _creator = {
            "HIGHWAY_I": self.create_highway,
            "HIGHWAY_II": self.create_highway,
            "VEHICLE": self.create_vehicle,
            "CROWD": self.create_crowd,
            "FATIGUE_I": self.create_fatigue,
            "FATIGUE_II": self.create_fatigue,
            "FATIGUE_III": self.create_fatigue,
            "VG": self.create_custom,
            "V": self.create_custom_vehicle,
            "X": self.create_custom_axles,
            **dict.fromkeys(
                ("FIRE_TRUCK", "TRACTOR", "TANKER", "AIRCRAFT_I", "AIRCRAFT_II",
                 "AIRCRAFT_III", "AIRCRAFT_IV", "AIRCRAFT_V", "AIRCRAFT_VI"),
                self.create_airport,
            ),
        }
        if type_key not in _creator:
            raise ValueError(
                f"未知活载类型: {type!r}，"
                f"支持: {', '.join(_creator)}"
            )
        return _creator[type_key](name, code, type_key, *args, **kwargs)

    def create_highway(
        self,
        name: str,
        code: Literal["JTGD60_2015"] = "JTGD60_2015",
        live_load_type: Literal["HIGHWAY_I", "HIGHWAY_II"] = "HIGHWAY_I",
    ) -> LiveGrade:
        """创建公路活载等级

        Args:
            name: 活载等级名称（对应 strName）
            code: 规范类型（对应 eCode），默认 JTGD60_2015
            live_load_type: 活载类型（对应 eLiveLoadType）
                - HIGHWAY_I: 公路I级
                - HIGHWAY_II: 公路II级

        Returns:
            创建的 LiveGrade 对象

        Raises:
            RuntimeError: 创建失败时抛出异常
        """
        ok, err = osis_livegrade_highway(name, code, live_load_type)
        if not ok:
            raise RuntimeError(f"创建公路活载等级 {name} 失败: {err}")
        return self.get(name)

    def create_vehicle(
        self,
        name: str,
        code: Literal["JTGD60_2015"] = "JTGD60_2015",
        live_load_type: Literal["VEHICLE"] = "VEHICLE",
    ) -> LiveGrade:
        """创建车辆荷载等级

        Args:
            name: 活载等级名称（对应 strName）
            code: 规范类型（对应 eCode），默认 JTGD60_2015
            live_load_type: 活载类型（对应 eLiveLoadType），固定为 VEHICLE

        Returns:
            创建的 LiveGrade 对象

        Raises:
            RuntimeError: 创建失败时抛出异常
        """
        ok, err = osis_livegrade_vehicle(name, code, live_load_type)
        if not ok:
            raise RuntimeError(f"创建车辆荷载等级 {name} 失败: {err}")
        return self.get(name)

    def create_crowd(
        self,
        name: str,
        code: Literal["JTGD60_2015"] = "JTGD60_2015",
        live_load_type: Literal["CROWD"] = "CROWD",
        bridge_type: Literal["BRIDGE_COMMON", "BRIDGE_CROWD_WITH", "BRIDGE_CROWD_ONLY"] = "BRIDGE_COMMON",
        para: float = 10.0,
    ) -> LiveGrade:
        """创建人群荷载等级

        Args:
            name: 活载等级名称（对应 strName）
            code: 规范类型（对应 eCode），默认 JTGD60_2015
            live_load_type: 活载类型（对应 eLiveLoadType），固定为 CROWD
            bridge_type: 桥类型（对应 eBridgeType）
                - BRIDGE_COMMON: 一般桥
                - BRIDGE_CROWD_WITH: 行人密集桥
                - BRIDGE_CROWD_ONLY: 专用行人桥
            para: 人群横向宽度（m）（对应 dPara），默认 10.0

        Returns:
            创建的 LiveGrade 对象

        Raises:
            RuntimeError: 创建失败时抛出异常
        """
        ok, err = osis_livegrade_crowd(name, code, live_load_type, bridge_type, para)
        if not ok:
            raise RuntimeError(f"创建人群荷载等级 {name} 失败: {err}")
        return self.get(name)

    def create_fatigue(
        self,
        name: str,
        code: Literal["JTGD60_2015"] = "JTGD60_2015",
        live_load_type: Literal["FATIGUE_I", "FATIGUE_II", "FATIGUE_III"] = "FATIGUE_I",
        para: float | None = None,
    ) -> LiveGrade:
        """创建疲劳荷载等级

        Args:
            name: 活载等级名称（对应 strName）
            code: 规范类型（对应 eCode），默认 JTGD60_2015
            live_load_type: 疲劳模型类型（对应 eLiveLoadType）
                - FATIGUE_I: 疲劳模型I
                - FATIGUE_II: 疲劳模型II（需要 para）
                - FATIGUE_III: 疲劳模型III
            para: 车辆中心间距（m）（对应 dPara），仅 FATIGUE_II 时需要

        Returns:
            创建的 LiveGrade 对象

        Raises:
            RuntimeError: 创建失败时抛出异常
        """
        ok, err = osis_livegrade_fatigue(name, code, live_load_type, para)
        if not ok:
            raise RuntimeError(f"创建疲劳荷载等级 {name} 失败: {err}")
        return self.get(name)

    def create_airport(
        self,
        name: str,
        code: Literal["MHT5063_2023"] = "MHT5063_2023",
        live_load_type: Literal["FIRE_TRUCK", "TRACTOR", "TANKER", "AIRCRAFT_I", "AIRCRAFT_II",
                                "AIRCRAFT_III", "AIRCRAFT_IV", "AIRCRAFT_V", "AIRCRAFT_VI"] = "FIRE_TRUCK",
    ) -> LiveGrade:
        """创建机场地面车辆或飞机荷载等级（OSIS 5.2 起，MH/T 5063-2023）

        Args:
            name: 活载等级名称
            code: 规范类型，固定为 MHT5063_2023
            live_load_type: FIRE_TRUCK 消防车、TRACTOR 牵引车、TANKER 油罐车、
                AIRCRAFT_I～AIRCRAFT_VI 飞机荷载模型

        Returns:
            创建的 LiveGrade 对象

        Raises:
            RuntimeError: 创建失败时抛出异常
        """
        ok, err = osis_livegrade_airport(name, code, live_load_type)
        if not ok:
            raise RuntimeError(f"创建机场荷载等级 {name} 失败: {err}")
        return self.get(name)

    def create_custom_axles(
        self,
        name: str,
        code: Literal["CUSTOM"] = "CUSTOM",
        live_load_type: Literal["X"] = "X",
        max_wheels: int = 2,
        *axles: float,
    ) -> LiveGrade:
        """创建自定义任意活载等级（OSIS 5.2 起），逐轴输入轮载和横向位置

        Args:
            name: 活载等级名称
            code: 规范类型，固定为 CUSTOM
            live_load_type: 活载类型，固定为 X
            max_wheels: 单条轴线最大轮数，1～10
            *axles: 各轴依次平铺：轮数 k，k 组（轮载, 相对车道中心线的横向位置），到下一轴的间距；
                最后一轴的间距为 0，轴数 1～50

        Returns:
            创建的 LiveGrade 对象

        Raises:
            RuntimeError: 创建失败时抛出异常

        Examples:
            >>> # 前轴两轮各 10，后轴单轮 20，轴距 3
            >>> grade.create_custom_axles("任意", "CUSTOM", "X", 2, 2, 10, -0.9, 10, 0.9, 3, 1, 20, 0, 0)
        """
        ok, err = osis_livegrade_custom_axles(name, code, live_load_type, max_wheels, *axles)
        if not ok:
            raise RuntimeError(f"创建自定义任意活载等级 {name} 失败: {err}")
        return self.get(name)

    def create_custom(self,
        name: str,
        code: Literal["CUSTOM"] = "CUSTOM",
        live_load_type: Literal["VG"] = "VG",
        grp_num: int = 1,
        veh_grp_layout: list[tuple[float, float]] = (),
    ) -> LiveGrade:
        """创建自定义活载等级

        Args:
            name: 活载等级名称（对应 strName）
            code: 规范类型（对应 eCode），固定为 CUSTOM
            live_load_type: 活载类型（对应 eLiveLoadType），轴载组为 VG
            grp_num: 轴载组数（对应 nGrpNum）
            veh_grp_layout: 距左侧轴的轴距, 轴载

        Returns:
            创建的 LiveGrade 对象

        Raises:
            RuntimeError: 创建失败时抛出异常
        """
        layout_flat = _flatten_veh_layout(veh_grp_layout)
        ok, err = osis_livegrade_custom(
            name, code, live_load_type, grp_num, layout_flat
        )
        if not ok:
            raise RuntimeError(f"创建自定义活载等级 {name} 失败: {err}")
        return self.get(name)

    def create_custom_vehicle(
        self,
        name: str,
        code: Literal["CUSTOM"] = "CUSTOM",
        live_load_type: Literal["V"] = "V",
        veh_layout: list = (),
    ) -> LiveGrade:
        """创建自定义车辆活载等级

        Args:
            name: 活载等级名称（对应 strName）
            code: 规范类型（对应 eCode），固定为 CUSTOM
            live_load_type: 活载类型（对应 eLiveLoadType），固定为 V
            veh_layout: 各轴的（轴距, 轴载），支持成对列表或平铺列表

        Returns:
            创建的 LiveGrade 对象

        Raises:
            RuntimeError: 创建失败时抛出异常
        """
        ok, err = osis_livegrade_custom_vehicle(
            name, code, live_load_type, _flatten_veh_layout(veh_layout)
        )
        if not ok:
            raise RuntimeError(f"创建自定义车辆活载等级 {name} 失败: {err}")
        return self.get(name)

    def create_custom_nhwcd(
        self,
        name: str,
        code: Literal["CUSTOM"] = "CUSTOM",
        live_load_type: Literal["NHWCD"] = "NHWCD",
        qk: float = 0.0,
        L1: float = 0.0,
        Pk1: float = 0.0,
        L2: float = 0.0,
        Pk2: float = 0.0,
    ) -> LiveGrade:
        """创建新公路车道荷载等级

        Args:
            name: 活载等级名称（对应 strName）
            code: 规范类型（对应 eCode），固定为 CUSTOM
            live_load_type: 活载类型（对应 eLiveLoadType），固定为 NHWCD
            qk: 均布荷载
            L1: 跨径1
            Pk1: 小于等于 L1 时的集中荷载值
            L2: 跨径2
            Pk2: 大于等于 L2 时的集中荷载值

        Returns:
            创建的 LiveGrade 对象

        Raises:
            RuntimeError: 创建失败时抛出异常
        """
        ok, err = osis_livegrade_custom_nhwcd(
            name, code, live_load_type, qk, L1, Pk1, L2, Pk2
        )
        if not ok:
            raise RuntimeError(f"创建新公路车道荷载等级 {name} 失败: {err}")
        return self.get(name)

    def create_custom_nhwrq(
        self,
        name: str,
        code: Literal["CUSTOM"] = "CUSTOM",
        live_load_type: Literal["NHWRQ"] = "NHWRQ",
        B: float = 0.0,
        L1: float = 0.0,
        P1: float = 0.0,
        L2: float = 0.0,
        P2: float = 0.0,
    ) -> LiveGrade:
        """创建新公路人群荷载等级

        Args:
            name: 活载等级名称（对应 strName）
            code: 规范类型（对应 eCode），固定为 CUSTOM
            live_load_type: 活载类型（对应 eLiveLoadType），固定为 NHWRQ
            B: 人群横向宽度
            L1: 跨径1
            P1: 小于等于 L1 时的人群压强值
            L2: 跨径2
            P2: 大于等于 L2 时的人群压强值

        Returns:
            创建的 LiveGrade 对象

        Raises:
            RuntimeError: 创建失败时抛出异常
        """
        ok, err = osis_livegrade_custom_nhwrq(
            name, code, live_load_type, B, L1, P1, L2, P2
        )
        if not ok:
            raise RuntimeError(f"创建新公路人群荷载等级 {name} 失败: {err}")
        return self.get(name)

    def create_custom_ohwrq(
        self,
        name: str,
        code: Literal["CUSTOM"] = "CUSTOM",
        live_load_type: Literal["OHWRQ"] = "OHWRQ",
        P: float = 0.0,
    ) -> LiveGrade:
        """创建旧公路人群荷载等级

        Args:
            name: 活载等级名称（对应 strName）
            code: 规范类型（对应 eCode），固定为 CUSTOM
            live_load_type: 活载类型（对应 eLiveLoadType），固定为 OHWRQ
            P: 人群荷载值

        Returns:
            创建的 LiveGrade 对象

        Raises:
            RuntimeError: 创建失败时抛出异常
        """
        ok, err = osis_livegrade_custom_ohwrq(
            name, code, live_load_type, P
        )
        if not ok:
            raise RuntimeError(f"创建旧公路人群荷载等级 {name} 失败: {err}")
        return self.get(name)

    def delete(self, name: str) -> None:
        """删除活载等级。

        对应底层 ``osis_livegrade_del(strName: str)``。

        Args:
            name: 活载等级名称

        Raises:
            DependencyError: 存在依赖项时
            RuntimeError: 删除失败时抛出异常
        """
        deps = self.get_dependencies(name)
        raise_if_occupied("LiveGrade", deps, name=name)
        ok, err = osis_livegrade_del(name)
        if not ok:
            raise RuntimeError(f"删除活载等级 {name} 失败: {err}")

    def rename(self, old_name: str, new_name: str) -> None:
        """重命名活载等级。

        对应底层 ``osis_livegrade_mod(strOldName: str, strNewName: str)``。

        Args:
            old_name: 旧名称
            new_name: 新名称

        Raises:
            RuntimeError: 重命名失败时抛出异常
        """
        ok, err = osis_livegrade_mod(old_name, new_name)
        if not ok:
            raise RuntimeError(f"重命名活载等级 {old_name} -> {new_name} 失败: {err}")

    def get(self, name: str | list[str]) -> LiveGrade | list[LiveGrade | None] | None:
        """根据名称获取活载等级

        Args:
            name: 活载等级名称，支持单个名称或名称列表

        Returns:
            单个 LiveGrade 对象；如果传入列表则返回对象列表；
            不存在返回 None

        Raises:
            TypeError: 名称类型不支持时抛出
            RuntimeError: 接口调用失败时抛出
        """

        if isinstance(name, list):
            names = [str(x) for x in name]
        else:
            names = [str(name)]
        if not isinstance(names, list):
            raise TypeError(f"不支持的名称类型: {type(name)}")
        
        # batch 模式：返回延迟对象（零查询），访问真实属性时才物化
        lazy = self._batch_lazy(names)
        if lazy is not None:
            return lazy
        resp = osis_client("GetGradeInfoByNames", {"name": names})
        if not resp['success']:
            raise RuntimeError(f"{resp['error']}")
        
        grades = [LiveGrade._from_dict(d) if d else None for d in resp.get("data", [])]
        
        if len(grades) == 0:
            return None
        elif len(grades) == 1:
            return grades[0]
        return grades

    def all(self) -> list[LiveGrade]:
        """获取所有活载等级

        Returns:
            全部 LiveGrade 对象列表
        """
        return self._load()

    def count(self) -> int:
        """获取活载等级数量。

        Returns:
            活载等级数量
        """
        return len(self._load())

    def clear(self)->None:
        """清空所有活载等级。"""
        try:
            [self.delete(lg.name) for lg in self.all()]
        except Exception as e:
            raise Exception(f"清空所有活载等级失败: {e}，被占用,无法删除")

    def __repr__(self) -> str:
        return f"LiveGradeManager()"


class LaneManager(BasicManager):
    """车道管理器
    
    统一管理车道的创建、删除、修改和查询。
    支持两种影响线算法：车道单元法（VE）和横向联系梁法（TCB）。
    """
    _entity_class = Lane

    def _load(self) -> list[Lane]:
        """从服务端加载所有车道信息（内部使用）
        
        Returns:
            Lane 对象列表
        """
        resp = osis_client("GetAllLaneInfo", {})
        if not resp['success']:
            raise RuntimeError(f"{resp['error']}")
        lanes = [
            Lane._from_dict(d) for d in resp.get("data", []) if isinstance(d, dict) and "name" in d
        ]
        return lanes

    def get_dependencies(self, name: str) -> dict[str, list]:
        """查询车道被谁引用"""
        return get_references("LiveLane", name=name)

    #: 影响线算法 → 创建方法
    CREATORS = {
        "VE": "create_ve",
        "TCB": "create_tcb",
    }

    def create(
        self,
        name: str,
        type: str,
        *args: Any,
        **kwargs: Any,
    ) -> Lane:
        """创建车道（便捷入口，内部按 :attr:`CREATORS` 转发到对应 create_* 方法）

        Args:
            name: 车道名称
            type: 影响线算法，VE / TCB
            *args: 类型字段之后的命令流字段
            **kwargs: 按关键字传给对应 create_* 的参数

        Raises:
            ValueError: 未知 type
            RuntimeError: 创建失败

        Examples:
            >>> live_manager.lane.create("车道1", "VE", 30.0, 1.8, 1, 0, "主梁", 2.5, 0.0)
            >>> live_manager.lane.create("重车道", "TCB", "横梁", 30.0, 1.8, 0, 0, "主梁", 0.0, 0.0)
        """
        return dispatch_call(self, self.CREATORS, type, *args, ctx=(name,), **kwargs)

    def create_ve(
        self,
        name: str,
        length: float = None,
        wheel: float = 0,
        orientation: Literal[-1, 0, 1] = 0,
        ref: Literal[0, 1] = 0,
        *params: Any,
    ) -> Lane:
        """创建车道（车道单元法 VE）

        适用于主梁为梁单元的桥梁结构，车辆沿纵向路径移动。
        位置参数与命令流严格对应：
        InflAlgo, Name, type, length, wheel, vehOri, ref, par1, par2, par3

        Args:
            name: 车道名称
            length: 桥梁跨度（m）
            wheel: 轮距
            orientation: 车辆移动方向
                - -1: 向后
                - 0: 往返（默认）
                - 1: 向前
            ref: 车道参照方式
                - 0: 参照单元组（默认）
                - 1: 参照样条曲线
            *params: 与命令流 par1..par3 一一对应的尾部字段
                - ref=0: (ref_elems, offset_y, offset_z)
                  ref_elems 为参照纵梁单元组名称，offset_y/offset_z 为局部
                  坐标系下的 Y/Z 偏移量（m）
                - ref=1: (ref_elems, spline_name)
                  ref_elems 为参照纵梁单元组名称，spline_name 为样条曲线名称

        Returns:
            创建的 Lane 对象

        Raises:
            RuntimeError: 参数校验失败或创建失败时抛出
        """
        if ref == 0:
            if len(params) != 3:
                raise RuntimeError(
                    "ref=0 时尾部参数应为 (ref_elems, offset_y, offset_z)"
                )
            ref_elems, offset_y, offset_z = params
            if not ref_elems:
                raise RuntimeError(f"参照单元组名称 ref_elems 不能为空")
            param = [ref_elems, offset_y, offset_z]
        else:
            # 命令流 eRef=1：ESel, SplineName
            if len(params) != 2:
                raise RuntimeError("ref=1 时尾部参数应为 (ref_elems, spline_name)")
            ref_elems, spline_name = params
            if not ref_elems:
                raise RuntimeError(f"参照纵梁单元组名称 ref_elems 不能为空")
            if not spline_name:
                raise RuntimeError(f"样条曲线名称 spline_name 不能为空")
            param = [ref_elems, spline_name]

        ok, err = osis_lane_ve(name, "VE", length, wheel, orientation, ref, param)
        if not ok:
            raise RuntimeError(f"创建车道 {name} 失败: {err}")
        return self.get(name)

    def create_tcb(
        self,
        name: str,
        crossbeam_elems: str,
        length: float = None,
        wheel: float = 0,
        orientation: Literal[-1, 0, 1] = 0,
        ref: Literal[0, 1] = 0,
        *params: Any,
    ) -> Lane:
        """创建车道（横向联系梁法 TCB）

        适用于由主梁+横梁组成的空间传力结构，荷载先分配给横梁再传递至主梁。
        位置参数与命令流严格对应：
        InflAlgo, Name, type, ESel, length, wheel, vehOri, ref, par1, par2, par3, par4

        Args:
            name: 车道名称
            crossbeam_elems: 横梁单元组名称
            length: 桥梁跨度（m）
            wheel: 轮距
            orientation: 车辆移动方向
                - -1: 向后
                - 0: 往返（默认）
                - 1: 向前
            ref: 车道参照方式
                - 0: 参照单元组（默认）
                - 1: 参照样条曲线
            *params: 与命令流 par1..par4 一一对应的尾部字段
                - ref=0: (ref_elems, offset_y, offset_z)
                - ref=1: (ref_elems, spline_name)

        Returns:
            创建的 Lane 对象

        Raises:
            RuntimeError: 参数校验失败或创建失败时抛出
        """
        if ref == 0:
            if len(params) != 3:
                raise RuntimeError(
                    "ref=0 时尾部参数应为 (ref_elems, offset_y, offset_z)"
                )
            ref_elems, offset_y, offset_z = params
            if not ref_elems:
                raise RuntimeError(f"参照单元组名称 ref_elems 不能为空")
            param = [ref_elems, offset_y, offset_z]
        else:
            # 命令流 eRef=1：RefESel, SplineName
            if len(params) != 2:
                raise RuntimeError("ref=1 时尾部参数应为 (ref_elems, spline_name)")
            ref_elems, spline_name = params
            if not ref_elems:
                raise RuntimeError(f"参照纵梁单元组名称 ref_elems 不能为空")
            if not spline_name:
                raise RuntimeError(f"样条曲线名称 spline_name 不能为空")
            param = [ref_elems, spline_name]

        ok, err = osis_lane_tcb(name, "TCB", crossbeam_elems, length, wheel, orientation, ref, param)
        if not ok:
            raise RuntimeError(f"创建车道 {name} 失败: {err}")
        return self.get(name)

    def delete(self, name: str) -> None:
        """删除车道。

        对应底层 ``osis_lane_del(strName: str)``。

        Args:
            name: 车道名称

        Raises:
            DependencyError: 存在依赖项时
            RuntimeError: 删除失败时抛出异常
        """
        deps = self.get_dependencies(name)
        raise_if_occupied("LiveLane", deps, name=name)
        ok, err = osis_lane_del(name)
        if not ok:
            raise RuntimeError(f"删除车道 {name} 失败: {err}")

    def rename(self, old_name: str, new_name: str) -> None:
        """重命名车道。

        对应底层 ``osis_lane_mod(strOldName: str, strNewName: str)``。

        Args:
            old_name: 旧名称
            new_name: 新名称

        Raises:
            RuntimeError: 重命名失败时抛出异常
        """
        ok, err = osis_lane_mod(old_name, new_name)
        if not ok:
            raise RuntimeError(f"重命名车道 {old_name} -> {new_name} 失败: {err}")

    def get(self, name: str | list[str]) -> Lane | list[Lane | None] | None:
        """根据名称获取车道

        Args:
            name: 车道名称，支持单个名称或名称列表

        Returns:
            单个 Lane 对象；如果传入列表则返回对象列表；
            不存在返回 None

        Raises:
            TypeError: 名称类型不支持时抛出
            RuntimeError: 接口调用失败时抛出
        """

        if isinstance(name, list):
            names = [str(x) for x in name]
        else:
            names = [str(name)]
        if not isinstance(names, list):
            raise TypeError(f"不支持的名称类型: {type(name)}")
        
        # batch 模式：返回延迟对象（零查询），访问真实属性时才物化
        lazy = self._batch_lazy(names)
        if lazy is not None:
            return lazy
        resp = osis_client("GetLaneInfoByNames", {"name": names})
        if not resp['success']:
            raise RuntimeError(f"{resp['error']}")
        
        lanes = [Lane._from_dict(d) if d else None for d in resp.get("data", [])]
        
        if len(lanes) == 0:
            return None
        elif len(lanes) == 1:
            return lanes[0]
        return lanes

    def all(self) -> list[Lane]:
        """获取所有车道

        Returns:
            全部 Lane 对象列表
        """
        return self._load()

    def count(self) -> int:
        """获取车道数量。

        Returns:
            车道数量
        """
        return len(self._load())

    def clear(self)->None:
        """清空所有车道。"""
        try:
            [self.delete(l.name) for l in self.all()]
        except Exception as e:
            raise Exception(f"清空所有车道失败: {e}，被占用,无法删除")

    def __repr__(self) -> str:
        return f"LaneManager()"


class LiveCaseManager(BasicManager):
    """活载工况管理器
    
    统一管理活载工况的创建、删除、修改和查询。
    活载工况包含多个子工况，每个子工况对应一种加载方案。
    """
    _entity_class = LiveCase

    def _load(self) -> list[LiveCase]:
        """从服务端加载所有活载工况信息（内部使用）
        
        Returns:
            LiveCase 对象列表
        """
        resp = osis_client("GetAllLiveInfo", {})
        if not resp['success']:
            raise RuntimeError(f"{resp['error']}")
        lives = [
            LiveCase._from_dict(d) for d in resp.get("data", []) if isinstance(d, dict) and "name" in d
        ]
        return lives

    def create(
        self,
        name: str,
        code: Literal["JTGD60_2015"] = "JTGD60_2015",
        sub_cmb_type: Literal[0, 1] = 1,
    ) -> LiveCase:
        """创建活载工况

        Args:
            name: 活载工况名称
            code: 规范名，默认 JTGD60_2015
            sub_cmb_type: 子工况组合类型
                - 1: 单独（包络，默认）
                - 0: 组合（相加）

        Returns:
            创建的 LiveCase 对象

        Raises:
            RuntimeError: 创建失败时抛出异常
        """
        ok, err = osis_live_analysis(name, code, sub_cmb_type)
        if not ok:
            raise RuntimeError(f"创建活载工况 {name} 失败: {err}")
        return self.get(name)

    def delete(self, name: str) -> None:
        """删除活载工况。

        对应底层 ``osis_live_analysis_del(strName: str)``。

        Args:
            name: 活载工况名称

        Raises:
            RuntimeError: 删除失败时抛出异常
        """
        ok, err = osis_live_analysis_del(name)
        if not ok:
            raise RuntimeError(f"删除活载工况 {name} 失败: {err}")

    def rename(self, old_name: str, new_name: str) -> None:
        """重命名活载工况。

        对应底层 ``osis_live_analysis_mod(strOldName: str, strNewName: str)``。

        Args:
            old_name: 旧名称
            new_name: 新名称

        Raises:
            RuntimeError: 重命名失败时抛出异常
        """
        ok, err = osis_live_analysis_mod(old_name, new_name)
        if not ok:
            raise RuntimeError(f"重命名活载工况 {old_name} -> {new_name} 失败: {err}")

    def get(self, name: str | list[str]) -> LiveCase | list[LiveCase | None] | None:
        """根据名称获取活载工况

        Args:
            name: 活载工况名称，支持单个名称或名称列表

        Returns:
            单个 LiveCase 对象；如果传入列表则返回对象列表；
            不存在返回 None

        Raises:
            TypeError: 名称类型不支持时抛出
            RuntimeError: 接口调用失败时抛出
        """

        if isinstance(name, list):
            names = [str(x) for x in name]
        else:
            names = [str(name)]
        if not isinstance(names, list):
            raise TypeError(f"不支持的名称类型: {type(name)}")
        
        # batch 模式：返回延迟对象（零查询），访问真实属性时才物化
        lazy = self._batch_lazy(names)
        if lazy is not None:
            return lazy
        resp = osis_client("GetLiveInfoByNames", {"name": names})
        if not resp['success']:
            raise RuntimeError(f"{resp['error']}")
        
        lives = [LiveCase._from_dict(d) if d else None for d in resp.get("data", [])]
        
        if len(lives) == 0:
            return None
        elif len(lives) == 1:
            return lives[0]
        return lives

    def all(self) -> list[LiveCase]:
        """获取所有活载工况

        Returns:
            全部 LiveCase 对象列表
        """
        return self._load()

    def count(self) -> int:
        """获取活载工况数量。

        Returns:
            活载工况数量
        """
        return len(self._load())

    def clear(self)->None:
        """清空所有活载工况。"""
        try:
            [self.delete(lc.name) for lc in self.all()]
        except Exception as e:
            raise Exception(f"清空所有荷载工况失败: {e}")

    def __repr__(self) -> str:
        return f"LiveCaseManager()"


# ──────────────────────────────────────────────
# 主管理器
# ──────────────────────────────────────────────


class LiveManager:
    """活载管理器

    统一管理活载等级、车道和活载工况。通过子管理器属性访问具体功能：

    - ``grade``: 活载等级管理器（LiveGradeManager）
    - ``lane``: 车道管理器（LaneManager）
    - ``case``: 活载工况管理器（LiveCaseManager）

        用法示例::

        >>> from pyosis.live import live_manager
        >>>
        >>> # 创建活载等级
        >>> grade = live_manager.grade.create_highway("简支空心板移动荷载",code="JTGD60_2015",live_load_type="HIGHWAY_I")
        >>>
        >>> # 创建车道（VE 车道单元法）
        >>> lane = live_manager.lane.create_ve("车道1", 30.0, 1.80, 1, 0, "主梁单元", 2.5, 0.0)
        >>>
        >>> # 创建活载工况并添加子工况
        >>> live_case = live_manager.case.create("活载工况1", "JTGD60_2015", 1)
        >>> live_case.create_sub(sub_name="子工况1",grade_name="简支空心板移动荷载",scalar=1,calc_mu=True,bridge_type="SIMPLE",mu_params=[30.0, 3.45e10, 0.5, 2500.0],lane_names=["车道1"])
    """

    def __init__(self) -> None:
        self._grade_manager = LiveGradeManager()
        self._lane_manager = LaneManager()
        self._case_manager = LiveCaseManager()

    @property
    def grade(self) -> LiveGradeManager:
        """活载等级管理器
        
        提供活载等级的增删改查功能。
        
        用法::
            
            >>> live_manager.grade.create_highway("公路I级")
            >>> live_manager.grade.all()
            >>> live_manager.grade.get("公路I级")
        """
        return self._grade_manager

    @property
    def lane(self) -> LaneManager:
        """车道管理器
        
        提供车道的增删改查功能。
        
        用法::
            
            >>> live_manager.lane.create_ve("车道1", 30.0, 0, 0, 0, "主梁", 0.0, 0.0)
            >>> live_manager.lane.all()
            >>> live_manager.lane.get("车道1")
        """
        return self._lane_manager

    @property
    def case(self) -> LiveCaseManager:
        """活载工况管理器
        
        提供活载工况的增删改查功能。
        
        用法::
            
            >>> live_manager.case.create("活载工况1")
            >>> live_manager.case.all()
            >>> live_manager.case.get("活载工况1")
        """
        return self._case_manager

    def count(self) -> dict[str, int]:
        """获取活载各组件数量
        
        Returns:
            活载等级、车道、活载工况数量的字典
        """
        return {
            "grades": self._grade_manager.count(),
            "lanes": self._lane_manager.count(),
            "cases": self._case_manager.count(),
        }

    def clear(self) -> None:
        """清空所有活载相关对象。

        按依赖顺序执行：先清空活载工况（case），再清空车道（lane），最后清空活载等级（grade）。
        """
        try:
            self.case.clear()  # 先删工况
            self.lane.clear()  # 再删车道
            self.grade.clear()  # 最后删等级
        except Exception as e:
            raise Exception(f"清空所有活载管理器失败: {e}")

    def __repr__(self) -> str:
        return f"LiveManager()"


# ──────────────────────────────────────────────
# 全局单例
# ──────────────────────────────────────────────

live_manager = LiveManager()
