"""控制管理器 - 统一管理全局参数、分析设置和项目控制

设计理念：
- 隐藏底层命令接口细节，提供原生 Python 风格 API
- 集中管理所有全局开关和参数设置
- 提供项目级操作（运行、保存、导出等）

用法:
    >>> from pyosis.control import control_manager
    >>> control_manager.set_unit("m", "kN", "C")
    >>> control_manager.set_calc_creep(True)
    >>> control_manager.set_nonlinear(geom=True)
    >>> control_manager.run()
"""

from __future__ import annotations

from typing import Literal

from ..core import osis_run
from ..core.client import osis_client
from .control import (
    osis_serve_force,
    osis_midas,
    osis_struct_type,
    osis_stage_control,
    osis_cable_force_mode,
    osis_unit,
    osis_acel,
    osis_calc_tendon,
    osis_calc_con_force,
    osis_calc_shrink,
    osis_calc_creep,
    osis_calc_shear,
    osis_calc_rlx,
    osis_mod_loc_coor,
    osis_calc_rebar_gravity,
    osis_inc_rebar,
    osis_inc_tendon,
)
from .io import osis_apdl
from .nonlinear import (
    osis_nl,
    osis_cnv_config,
    osis_ln_srch,
    osis_auto_ts,
    osis_NSUBST,
)
from ..dynamic.modal import osis_mod_opt



class ControlManager:
    """控制管理器

    统一管理全局参数、分析设置和项目级操作。
    """

    # ── 单位与项目 ──────────────────────────────

    def set_unit(
        self,
        length: Literal["mm", "cm", "m", "in"] = "m",
        force: Literal["N", "kN", "MN", "lbf", "tonf"] = "kN",
    ) -> None:
        """设置单位制

        Args:
            length: 长度单位，mm / cm / m / in
            force: 力单位，N / kN / MN / lbf / tonf

        Raises:
            RuntimeError: 设置失败时抛出异常
        """
        ok, err = osis_unit(length, force)
        if not ok:
            raise RuntimeError(f"设置单位制失败: {err}")


    def set_service_force(self, mode: Literal[0, 1, 2, 3]) -> None:
        """运营阶段采用成桥初始内力：0 关闭、1 梁和桁架、2 仅梁、3 仅桁架。

        几何非线性运营阶段不启用。
        """
        ok, err = osis_serve_force(mode)
        if not ok:
            raise RuntimeError(f"ServeForce 设置失败: {err}")

    def set_cable_force_mode(self, mode: Literal["Add", "Replace"] = "Add") -> None:
        """设置施工阶段激活体外索力（CFORCE 的 Ex 类型）时的控制方式，全模型有效，不影响 In 类型。

        Add 按输入值增加索力（默认）；Replace 把本次张拉后的累计轴力调整到输入值，
        计入自重和此前各工况的轴力。同一次张拉的多根索应放在同一个工况里。
        """
        ok, err = osis_cable_force_mode(mode)
        if not ok:
            raise RuntimeError(f"CForceMode 设置失败: {err}")

    def set_midas(self, enabled: bool | int) -> None:
        """设置 MIDAS 兼容计算，影响刚臂、梁截面及钢束荷载。"""
        ok, err = osis_midas(enabled)
        if not ok:
            raise RuntimeError(f"Midas 设置失败: {err}")

    def set_structure_dofs(self, dx: int, dy: int, dz: int, rx: int, ry: int, rz: int) -> None:
        """设置三个平动和三个转动自由度，1 激活、0 约束。

        支持三维、XZ/YZ/XY 平面和约束 RZ，例如 XZ 平面为 (1, 0, 1, 0, 1, 0)。
        """
        ok, err = osis_struct_type(dx, dy, dz, rx, ry, rz)
        if not ok:
            raise RuntimeError(f"StructType 设置失败: {err}")

    def set_stage_control(
        self, enabled: int, creep: int, shrink: int, iterations: int = 5, tolerance: float = 0.01,
        only_element_coef: int = 0, geometric: int = 1, internal: int = 0, internal_points: int = 2,
        auto: int = 1, n10: int = 2, n100: int = 5, n1000: int = 7, n5000: int = 10,
        n10000: int = 20, tendon_loss: int = 1,
    ) -> None:
        """设置施工阶段收缩徐变控制（OSIS 5.2 起），省略项恢复默认值。

        enabled、creep、shrink 为总开关、徐变、收缩。iterations、tolerance 为迭代次数和误差。
        only_element_coef 限用单元徐变系数，geometric 为等比划分，internal、internal_points
        控制内部划分和步数。auto 按阶段天数自动选择 n10 至 n10000 各档步数；
        tendon_loss 只控制收缩徐变导致的钢束损失。
        """
        ok, err = osis_stage_control(
            enabled, creep, shrink, iterations, tolerance, only_element_coef, geometric,
            internal, internal_points, auto, n10, n100, n1000, n5000, n10000, tendon_loss,
        )
        if not ok:
            raise RuntimeError(f"StageControl 设置失败: {err}")

    def set_gravity_acceleration(self, g: float = 9.8066) -> None:
        '''设置整体坐标系下三个方向的重力加速度分量

        Args:
            g (float): 重力加速度值，默认 9.8066 m/s²

        Returns:
            None

        Raises:
            RuntimeError: 设置失败时抛出异常
        '''
        ok, err = osis_acel(g)
        if not ok:
            raise RuntimeError(f"设置重力加速度失败: {err}")

    def export_apdl(self, path: str | None = None, *, timeout: float | None = None) -> None:
        '''导出当前前处理状态到 APDL .out 文件

        Args:
            path (str | None): 输出文件完整路径，可缺省；不传则使用程序当前路径
            timeout (float): HTTP 超时秒数；不传则用 set_timeout() 的全局设置，
                未设置时用 APDL 命令的缺省值 3600

        Returns:
            None

        Raises:
            RuntimeError: 导出失败时抛出异常
        '''
        ok, err = osis_apdl(path, timeout=timeout)
        if not ok:
            raise RuntimeError(f"导出 APDL 文件失败: {err}")
        
    def import_apdl(self, path: str | None = None) -> None:
        '''读取 APDL .out / .sml 文件

        Args:
            path (str): 完整文件名，可缺省。path 中如果不输入绝对路径的话，
                默认使用程序执行文件所在的路径，例如 "D:\\\\Rbin\\\\X.sml"。

        Returns:
            None

        Raises:
            RuntimeError: 导入失败时抛出异常
        '''
        ok, err = osis_run(f"/input,{path}")
        if not ok:
            raise RuntimeError(f"导入 APDL 文件失败: {err}")


    # ── 材料效应开关 ────────────────────────────

    def set_calc_tendon(self, enabled: Literal[0,1] = 1) -> None:
        '''设置是否计算预应力效应

        Args:
            enabled (int): 1=开，0=关

        Returns:
            None

        Raises:
            RuntimeError: 设置失败时抛出异常
        '''
        ok, err = osis_calc_tendon(enabled)
        if not ok:
            raise RuntimeError(f"设置预应力计算失败: {err}")

    def set_calc_concurrent_force(self, enabled: Literal[0,1] = 1) -> None:
        '''设置是否计算并发反力

        Args:
            enabled (int): 1=开，0=关

        Returns:
            None

        Raises:
            RuntimeError: 设置失败时抛出异常
        '''
        ok, err = osis_calc_con_force(enabled)
        if not ok:
            raise RuntimeError(f"设置并发反力计算失败: {err}")

    def set_calc_shrink(self, enabled: Literal[0,1] = 1) -> None:
        '''设置是否计算收缩

        Args:
            enabled (int): 1=开，0=关

        Returns:
            None

        Raises:
            RuntimeError: 设置失败时抛出异常
        '''
        ok, err = osis_calc_shrink(enabled)
        if not ok:
            raise RuntimeError(f"设置收缩计算失败: {err}")

    def set_calc_creep(self, enabled: Literal[0,1] = 1) -> None:
        '''设置是否计算徐变

        Args:
            enabled (int): 1=开，0=关

        Returns:
            None

        Raises:
            RuntimeError: 设置失败时抛出异常
        '''
        ok, err = osis_calc_creep(enabled)
        if not ok:
            raise RuntimeError(f"设置徐变计算失败: {err}")

    def set_calc_shear(self, enabled: Literal[0,1] = 1) -> None:
        '''设置是否计算剪切变形

        Args:
            enabled (int): 1=开，0=关

        Returns:
            None

        Raises:
            RuntimeError: 设置失败时抛出异常
        '''
        ok, err = osis_calc_shear(enabled)
        if not ok:
            raise RuntimeError(f"设置剪切计算失败: {err}")

    def set_calc_relaxation(self, enabled: Literal[0,1] = 1) -> None:
        '''设置是否计算钢束松弛

        Args:
            enabled (int): 1=开，0=关

        Returns:
            None

        Raises:
            RuntimeError: 设置失败时抛出异常
        '''
        ok, err = osis_calc_rlx(enabled)
        if not ok:
            raise RuntimeError(f"设置钢束松弛计算失败: {err}")

    def set_mod_loc_coor(self, enabled: Literal[0,1] = 1) -> None:
        '''设置是否修改变截面单元局部坐标轴以计算内力/应力

        Args:
            enabled (int): 1=开，0=关

        Returns:
            None

        Raises:
            RuntimeError: 设置失败时抛出异常
        '''
        ok, err = osis_mod_loc_coor(enabled)
        if not ok:
            raise RuntimeError(f"设置局部坐标轴修正失败: {err}")

    def set_calc_rebar_gravity(self, enabled: Literal[0,1] = 1) -> None:
        '''设置是否考虑钢筋钢束自重

        Args:
            enabled (int): 1=考虑，0=不考虑

        Returns:
            None

        Raises:
            RuntimeError: 设置失败时抛出异常
        '''
        ok, err = osis_calc_rebar_gravity(enabled)
        if not ok:
            raise RuntimeError(f"设置钢筋钢束自重考虑失败: {err}")

    def set_inc_rebar(self, enabled: Literal[0,1] = 1) -> None:
        '''设置是否考虑钢筋对截面几何特性的影响

        Args:
            enabled (int): 1=考虑，0=不考虑

        Returns:
            None

        Raises:
            RuntimeError: 设置失败时抛出异常
        '''
        ok, err = osis_inc_rebar(enabled)
        if not ok:
            raise RuntimeError(f"设置钢筋截面特性影响失败: {err}")

    def set_inc_tendon(self, enabled: Literal[0,1] = 1) -> None:
        '''设置是否考虑钢束自重及钢束对截面几何特性的影响

        Args:
            enabled (int): 1=开，0=关

        Returns:
            None

        Raises:
            RuntimeError: 设置失败时抛出异常
        '''
        ok, err = osis_inc_tendon(enabled)
        if not ok:
            raise RuntimeError(f"设置钢束自重影响失败: {err}")

    # ── 非线性分析 ──────────────────────────────

    def set_nonlinear(self, geom: Literal[0,1] = 0) -> None:
        '''设置非线性分析控制开关

        非线性连接单元由软件在转换时强制考虑。

        Args:
            geom (int): 是否打开几何非线性（大位移大转角），1=开，0=关

        Returns:
            None

        Raises:
            RuntimeError: 设置失败时抛出异常
        '''
        ok, err = osis_nl(1 if geom else 0)
        if not ok:
            raise RuntimeError(f"设置非线性控制失败: {err}")

    def set_convergence_tolerance(
        self,
        criteria: str = "F",
        norm: str = "L2",
        val: float = 1e-4,
    ) -> None:
        '''设置非线性收敛准则

        Args:
            criteria (str): 收敛准则，F = 力收敛
            norm (str): 范数，L2 = 二范数
            val (float): 收敛阈值

        Returns:
            None

        Raises:
            RuntimeError: 设置失败时抛出异常
        '''
        ok, err = osis_cnv_config(criteria, norm, val)
        if not ok:
            raise RuntimeError(f"设置收敛准则失败: {err}")

    def set_line_search(self, enabled: Literal[0,1] = 0) -> None:
        '''设置求解阶段的线性搜索开关

        Args:
            enabled (int): 0=非线性搜索（软件默认），1=线性搜索

        Returns:
            None

        Raises:
            RuntimeError: 设置失败时抛出异常
        '''
        ok, err = osis_ln_srch(enabled)
        if not ok:
            raise RuntimeError(f"设置线性搜索失败: {err}")

    def set_auto_time_step(self, enabled: Literal[0,1] = 0) -> None:
        '''设置是否启用自动计算时间荷载步

        Args:
            enabled (int): 0=不自动计算（软件默认），1=自动计算

        Returns:
            None

        Raises:
            RuntimeError: 设置失败时抛出异常
        '''
        ok, err = osis_auto_ts(enabled)
        if not ok:
            raise RuntimeError(f"设置自动时间步长失败: {err}")

    def set_substitution_steps(self, ls: int, sbmx: int) -> None:
        '''指定荷载步数与最大荷载子步数

        Args:
            ls (int): 荷载步数
            sbmx (int): 最大荷载子步数

        Returns:
            None

        Raises:
            RuntimeError: 设置失败时抛出异常
        '''
        ok, err = osis_NSUBST(ls, sbmx)
        if not ok:
            raise RuntimeError(f"设置荷载步数失败: {err}")

    # ── 模态分析 ────────────────────────────────

    def set_modal_opt(self, num: int = 1) -> None:
        '''定义模态分析所需计算的特征值最大数目

        Args:
            num (int): 需要计算的特征值最大数目，缺省值：1

        Returns:
            None

        Raises:
            RuntimeError: 设置失败时抛出异常

        Examples:
            >>> control_manager.set_modal_opt(5)  # 设置计算前 5 阶模态
        '''
        ok, err = osis_mod_opt(num)
        if not ok:
            raise RuntimeError(f"设置模态分析参数失败: {err}")

    # ── 查询 ────────────────────────────────────

    def summary(self) -> list[dict]:
        '''获取分析控制摘要（走 GetAnalysisControlSummary 端点）

        汇总当前模型将要执行的分析类型（特征值分析、施工阶段分析等），
        每项含 name/type/summary/count。

        Returns:
            list[dict]: 分析控制摘要列表，未定义分析时为空列表

        Raises:
            RuntimeError: 查询失败时抛出异常
        '''
        resp = osis_client("GetAnalysisControlSummary", {})
        if not resp.get("success"):
            raise RuntimeError(f"{resp.get('error')}")
        return list(resp.get("data") or [])

    def __repr__(self) -> str:
        return "ControlManager()"


# ──────────────────────────────────────────────
# 全局单例
# ──────────────────────────────────────────────

control_manager = ControlManager()
