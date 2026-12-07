"""
pyosis.dynamic.transient 的 Docstring

瞬态（时程）分析底层命令接口
"""

from typing import Any, Literal

from ..core import REGISTRY


# ──────────────────────────────────────────────
# 瞬态分析整体控制选项
# ──────────────────────────────────────────────


@REGISTRY.register("TransientOpt")
def osis_transient_opt(
    inelastic_hinge_output: int = 0,
    fiber_section_output: int = 0,
    energy_result: int = 0,
    viscous_damper: int = 0,
    viscoelastic_damper: int = 0,
):
    """定义或修改瞬态分析整体控制选项。

    命令流：TransientOpt, InelasticHingeOutput, FiberSectionOutput,
    EnergyResult, ViscousDamper, ViscoelasticDamper

    Args:
        inelastic_hinge_output (int): 非弹性铰输出结果，0 = 所有非弹性单元，
            1 = 选中单元，2 = 仅输出最大最小结果
        fiber_section_output (int): 纤维截面输出结果，取值同上
        energy_result (int): 是否输出能量结果，0 = 不输出，1 = 输出
        viscous_damper (int): 粘滞阻尼器结果，0 = 不输出，1 = 输出
        viscoelastic_damper (int): 粘弹性阻尼器结果，0 = 不输出，1 = 输出

    Returns:
        tuple (bool, str): 是否成功，失败原因
    """
    pass


@REGISTRY.register("TransientOptDel")
def osis_transient_opt_del():
    """删除瞬态分析整体控制选项。

    存在瞬态分析工况时引擎会拒绝删除。

    Returns:
        tuple (bool, str): 是否成功，失败原因
    """
    pass


# ──────────────────────────────────────────────
# 时程函数表
# ──────────────────────────────────────────────


@REGISTRY.register("TimeTbl")
def osis_time_tbl(
    index: str,
    data_type: Literal["NACC", "ACC", "FORCE", "MOMENT"],
    is_scalar: int,
    val: float,
    g: float,
    *pairs: float,
):
    """定义或修改时程函数表。

    命令流：TimeTbl, Index, DataType, IsScalar, Val, G, time_i, val_i, ...

    Args:
        index (str): 时程函数表名称
        data_type (str): 时程类型，NACC / ACC / FORCE / MOMENT
        is_scalar (int): 0 = 使用缩放系数，1 = 指定最大加速度值
        val (float): IsScalar = 0 时为缩放系数；IsScalar = 1 时为最大加速度值
        g (float): 重力加速度
        *pairs (float): 时刻、值交替展开，至少一个点

    Returns:
        tuple (bool, str): 是否成功，失败原因
    """
    pass


@REGISTRY.register("TimeTblDel")
def osis_time_tbl_del(index: str):
    """删除时程函数表。

    Args:
        index (str): 时程函数表名称

    Returns:
        tuple (bool, str): 是否成功，失败原因
    """
    pass


@REGISTRY.register("TimeTblMod")
def osis_time_tbl_mod(old_index: str, new_index: str):
    """修改时程函数表名称。

    Args:
        old_index (str): 原名称
        new_index (str): 新名称

    Returns:
        tuple (bool, str): 是否成功，失败原因
    """
    pass


# ──────────────────────────────────────────────
# 隐式时间积分选项
# ──────────────────────────────────────────────


@REGISTRY.register("ImplConfig")
def osis_impl_config(
    index: str,
    is_linear: int,
    anal_type: Literal["MS", "DI"],
    analysed_duration: float,
    analysed_time_step: float,
    steps_output: int,
    damping_model: str,
    integrator_type: Literal["NEWMARK"],
    *integrator_paras: float,
):
    """定义或修改隐式时间积分选项。

    命令流（线性）：
        ImplConfig, Index, IsLinear, AnalType, AnalysedDuration,
        AnalysedTimeStep, StepsOutput, DampingModel, IntegratorType,
        IntegratorPara
    命令流（非线性）：在线性字段后继续给出
        UpdateDamping, AllowNonconvergence, MinStepLength, MaxIterationNums,
        ConvergenceCriteria, ConvergenceThreshold, IsLinearSearch,
        StepsBeginToLinearSearch, RungeKuttaVersion, ODETo1

    Args:
        index (str): 隐式时间积分选项名称
        is_linear (int): 0 = 非线性计算，1 = 线性计算
        anal_type (str): MS = 模态叠加，DI = 直接积分
        analysed_duration (float): 分析时长
        analysed_time_step (float): 分析步长
        steps_output (int): 输出步数
        damping_model (str): 阻尼模型索引
        integrator_type (str): 积分类型，NEWMARK
        *integrator_paras (float): 积分参数。模态叠加给 1 个模态数；
            线性 NEWMARK 给 gamma、beta；非线性 NEWMARK 再跟其余 10 个参数

    Returns:
        tuple (bool, str): 是否成功，失败原因
    """
    pass


@REGISTRY.register("ImplConfigDel")
def osis_impl_config_del(index: str):
    """删除隐式时间积分选项。

    Args:
        index (str): 选项名称

    Returns:
        tuple (bool, str): 是否成功，失败原因
    """
    pass


@REGISTRY.register("ImplConfigMod")
def osis_impl_config_mod(old_index: str, new_index: str):
    """修改隐式时间积分选项名称。

    Args:
        old_index (str): 原名称
        new_index (str): 新名称

    Returns:
        tuple (bool, str): 是否成功，失败原因
    """
    pass


# ──────────────────────────────────────────────
# 瞬态分析工况
# ──────────────────────────────────────────────


@REGISTRY.register("TransAnal")
def osis_trans_anal(
    index: str,
    transient_anal_config: str,
    factor: float | None = None,
    prompt: str | None = None,
):
    """定义或修改瞬态分析工况。

    命令流：TransAnal, Index, TransientAnalConfig, Factor, Prompt

    Args:
        index (str): 工况名称
        transient_anal_config (str): 瞬态分析选项名称（ImplConfig 定义）
        factor (float): 激励缩放系数，可缺省，引擎缺省为 1.0
        prompt (str): 工况描述，可缺省

    Returns:
        tuple (bool, str): 是否成功，失败原因
    """
    pass


@REGISTRY.register("TransAnalMod")
def osis_trans_anal_mod(old_index: str, new_index: str):
    """修改瞬态分析工况名称。

    Args:
        old_index (str): 原名称
        new_index (str): 新名称

    Returns:
        tuple (bool, str): 是否成功，失败原因
    """
    pass


@REGISTRY.register("TransAnalDel")
def osis_trans_anal_del(index: str):
    """删除瞬态分析工况。

    Args:
        index (str): 工况名称

    Returns:
        tuple (bool, str): 是否成功，失败原因
    """
    pass


@REGISTRY.register("TransAnalInc")
def osis_trans_anal_inc(
    index: str,
    op: Literal["a", "r", "s"],
    node_i: int,
    *fields: Any,
):
    """添加、移除或替换瞬态分析工况中节点上的激励。

    命令流（添加/替换）：
        TransAnalInc, Index, OP, Node_i, bX_i, XTimeTbl_i, XArrivingTime_i,
        XScalar_i, bY_i, YTimeTbl_i, YArrivingTime_i, YScalar_i,
        bZ_i, ZTimeTbl_i, ZArrivingTime_i, ZScalar_i, Angle_i
    未启用的方向只给标志 0，其后不跟时程表、到达时间与缩放系数。
    命令流（移除）：TransAnalInc, Index, OP, Node_i

    Args:
        index (str): 工况名称
        op (str): a = 添加，r = 移除，s = 替换
        node_i (int): 节点编号
        *fields: 与命令流一致的剩余字段

    Returns:
        tuple (bool, str): 是否成功，失败原因
    """
    pass


# ──────────────────────────────────────────────
# 时程输出配置
# ──────────────────────────────────────────────


@REGISTRY.register("TransOutput")
def osis_trans_output_node(
    index: str,
    e_type: int,
    result_type: Literal["U", "V", "A"],
    entity: int,
    ref_pt: Literal["REL", "ABS"] | int,
    comp: Literal["DX", "DY", "DZ", "RX", "RY", "RZ"],
    anal_lc: str,
):
    """输出时程分析的节点位移/速度/加速度。

    命令流：TransOutput, Index, Type, ResultType, Entity, RefPt, Comp, AnalLC

    Args:
        index (str): 结果名称
        e_type (int): 0 = 图形函数，1 = 步骤函数；当前仅允许 0
        result_type (str): U = 位移，V = 速度，A = 加速度
        entity (int): 节点编号
        ref_pt (str | int): REL = 地面，ABS = 添加地面运动，正整数 = 参考节点号
        comp (str): DX / DY / DZ / RX / RY / RZ
        anal_lc (str): 时程分析工况名称

    Returns:
        tuple (bool, str): 是否成功，失败原因
    """
    pass


@REGISTRY.register("TransOutput")
def osis_trans_output_beam_force(
    index: str,
    e_type: int,
    result_type: Literal["BEAM"],
    sub_type: int,
    entity: int,
    node: Literal[0, 1],
    comp: Literal["FX", "FY", "FZ", "MX", "MY", "MZ"],
    anal_lc: str,
):
    """输出时程分析的梁单元内力。

    命令流：TransOutput, Index, Type, BEAM, SubType, Entity, Node, Comp, AnalLC
    SubType = 0（内力）。

    Args:
        index (str): 结果名称
        e_type (int): 0 = 图形函数；当前仅允许 0
        result_type (str): 固定为 BEAM
        sub_type (int): 固定为 0 = 内力
        entity (int): 梁单元编号
        node (int): 0 = I 端，1 = J 端
        comp (str): FX / FY / FZ / MX / MY / MZ
        anal_lc (str): 时程分析工况名称

    Returns:
        tuple (bool, str): 是否成功，失败原因
    """
    pass


@REGISTRY.register("TransOutput")
def osis_trans_output_beam_stress(
    index: str,
    e_type: int,
    result_type: Literal["BEAM"],
    sub_type: int,
    entity: int,
    node: Literal[0, 1],
    stress_pt: int | Literal["Min", "Max"],
    comp: Literal["SxFx", "SxMy", "SxMz", "SxComp", "SyFy", "SzFz", "Tp", "Cp"],
    anal_lc: str,
):
    """输出时程分析的梁单元应力。

    命令流：TransOutput, Index, Type, BEAM, SubType, Entity, Node,
    StressPt, Comp, AnalLC
    SubType = 1（应力）。

    Args:
        index (str): 结果名称
        e_type (int): 0 = 图形函数；当前仅允许 0
        result_type (str): 固定为 BEAM
        sub_type (int): 固定为 1 = 应力
        entity (int): 梁单元编号
        node (int): 0 = I 端，1 = J 端
        stress_pt (int | str): 应力点号 1..N，或 Min / Max
        comp (str): SxFx / SxMy / SxMz / SxComp / SyFy / SzFz / Tp / Cp
        anal_lc (str): 时程分析工况名称

    Returns:
        tuple (bool, str): 是否成功，失败原因
    """
    pass


@REGISTRY.register("TransOutput")
def osis_trans_output_truss(
    index: str,
    e_type: int,
    result_type: Literal["TRUSS"],
    sub_type: int,
    entity: int,
    anal_lc: str,
):
    """输出时程分析的桁架单元内力/应力。

    命令流：TransOutput, Index, Type, TRUSS, SubType, Entity, AnalLC

    Args:
        index (str): 结果名称
        e_type (int): 0 = 图形函数；当前仅允许 0
        result_type (str): 固定为 TRUSS
        sub_type (int): 0 = 内力，1 = 应力
        entity (int): 桁架单元编号
        anal_lc (str): 时程分析工况名称

    Returns:
        tuple (bool, str): 是否成功，失败原因
    """
    pass


@REGISTRY.register("TransOutput")
def osis_trans_output_link(
    index: str,
    e_type: int,
    result_type: Literal["LINK"],
    link_type: Literal["D", "FI", "FJ"],
    entity: int,
    comp: Literal["DX", "DY", "DZ", "RX", "RY", "RZ"],
    anal_lc: str,
):
    """输出时程分析的一般连接变形 / I 节点内力 / J 节点内力。

    命令流：TransOutput, Index, Type, LINK, LinkType, Entity, Comp, AnalLC

    Args:
        index (str): 结果名称
        e_type (int): 0 = 图形函数；当前仅允许 0
        result_type (str): 固定为 LINK
        link_type (str): D = 变形，FI = I 节点内力，FJ = J 节点内力
        entity (int): 一般连接编号
        comp (str): DX / DY / DZ / RX / RY / RZ
        anal_lc (str): 时程分析工况名称

    Returns:
        tuple (bool, str): 是否成功，失败原因
    """
    pass


@REGISTRY.register("TransOutputDel")
def osis_trans_output_del(index: str):
    """删除时程输出配置。

    Args:
        index (str): 结果名称

    Returns:
        tuple (bool, str): 是否成功，失败原因
    """
    pass


@REGISTRY.register("TransOutputMod")
def osis_trans_output_mod(old_index: str, new_index: str):
    """修改时程输出配置名称。

    Args:
        old_index (str): 原名称
        new_index (str): 新名称

    Returns:
        tuple (bool, str): 是否成功，失败原因
    """
    pass
