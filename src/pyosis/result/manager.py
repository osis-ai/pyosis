"""OSIS 5.2 读取本地 HDF5，保留已识别的 5.1 在线工程兼容路径。"""
from __future__ import annotations

from pathlib import Path
from typing import Literal

import pandas as pd

from . import hdf, routes
from .check import osis_check_result


class ResultManager:
    """指定工程目录、.sis 或 .h5 可完全离线读取。不指定时仅向 OSIS 查询当前工程目录。"""

    def __init__(self, project_dir: str | Path | None = None):
        self._project_dir = project_dir

    def _path(self, project_dir=None):
        project = self._project_dir if project_dir is None else project_dir
        if project is None:
            from ..project import interface
            project = interface.get_project_directory()
            if not project:
                raise RuntimeError("获取项目目录失败，请检查 OSIS 是否已登录")
        root = Path(project)
        if root.suffix.lower() == '.h5':
            return root
        if root.suffix.lower() == '.sis':
            root = root.with_suffix('')
        path = root / 'ResultHdf' / 'project.h5'
        # 只对明确的旧版在线工程保留原路径。新版缺文件、损坏或未提交都不回退。
        if project_dir is None and self._project_dir is None and not path.exists() and (root / 'OSIS.out').is_file():
            with (root / 'OSIS.out').open('rb') as stream:
                if b'VERSION: 5.01' in stream.read(128):
                    return None
        return path

    def node_displacement(
        self,
        name: str | list[str] | None = None,
        strict: bool = False,
    ) -> pd.DataFrame:
        """查询求解后节点位移

        Args:
            name: 工况名（str 或 list[str]）；None 时返回全部工况。
            strict: 显式指定 name 却一行都没查到时报错（默认只告警）。

        Returns:
            结果 DataFrame（列: loadCase, source, no, ux, uy, uz, rx, ry, rz, rw）

        Raises:
            RuntimeError: 查询失败，或 strict=True 时名字查不到
        """
        if (path := self._path()) is not None:
            return hdf.query(path, 'node_disp', name, strict)
        return routes.node_displacement_df(name, strict)

    def element_force(
        self,
        name: str | list[str] | None = None,
        strict: bool = False,
    ) -> pd.DataFrame:
        """查询求解后单元内力

        Args:
            name: 工况名（str 或 list[str]）；None 时返回全部工况。
            strict: 显式指定 name 却一行都没查到时报错（默认只告警）

        Returns:
            结果 DataFrame（列: loadCase, source, ele, node, fx, fy, fz, mx, my, mz, mw）

        Raises:
            RuntimeError: 查询失败，或 strict=True 时名字查不到
        """
        if (path := self._path()) is not None:
            return hdf.query(path, 'elem_force', name, strict)
        return routes.element_force_df(name, strict)

    def element_stress(
        self,
        name: str | list[str] | None = None,
        by_part: bool = False,
        strict: bool = False,
    ) -> pd.DataFrame:
        """查询求解后单元应力

        Args:
            name: 工况名（str 或 list[str]）；None 时返回全部工况。
            by_part: False（默认）展平全截面 points；True 展平按截面分块的
                parts 并额外带 part 列
            strict: 显式指定 name 却一行都没查到时报错（默认只告警）

        Returns:
            结果 DataFrame（列: loadCase, source, [part,] ele, node, position,
            point, sxFx, sxMy, sxMz, sxComp, syFy, szFz, tp, cp）

        Raises:
            RuntimeError: 查询失败，或 strict=True 时名字查不到
        """
        if (path := self._path()) is not None:
            return hdf.query(path, 'checkpoint_stress', name, strict, by_part=by_part)
        return routes.element_stress_df(name, by_part=by_part, strict=strict)

    def support_reaction(
        self,
        name: str | list[str] | None = None,
        strict: bool = False,
    ) -> pd.DataFrame:
        """查询求解后支座反力

        Args:
            name: 工况名（str 或 list[str]）；None 时返回全部工况。
            strict: 显式指定 name 却一行都没查到时报错（默认只告警）

        Returns:
            结果 DataFrame（列: loadCase, source, no, sys, fx, fy, fz, mx, my, mz, mw）

        Raises:
            RuntimeError: 查询失败，或 strict=True 时名字查不到
        """
        if (path := self._path()) is not None:
            return hdf.query(path, 'boundary_react', name, strict)
        return routes.support_reaction_df(name, strict)

    def tendon_loss(
        self,
        name: str | list[str] | None = None,
        strict: bool = False,
    ) -> pd.DataFrame:
        """查询求解后钢束（预应力）损失

        Args:
            name: 工况名（str 或 list[str]）；None 时返回全部工况
            strict: 显式指定 name 却一行都没查到时报错（默认只告警）

        Returns:
            结果 DataFrame（列: loadCase, source, tendon, tendonName, ele,
            position, coord, effP, lostFriction, lostAnchorage, lostThermal,
            lostElastic, lostRelax, lostCreepShrink, lostTotal, sample）。
            HDF5 无对应钢束验算表时束名为空。非单元端部测点的单元和位置为空。

        Raises:
            RuntimeError: 查询失败，或 strict=True 时名字查不到
        """
        if (path := self._path()) is not None:
            return hdf.query(path, 'tendon_loss', name, strict)
        return routes.tendon_loss_df(name, strict)

    def modal(
        self,
        name: str | list[str] | None = None,
        strict: bool = False,
    ) -> pd.DataFrame:
        """查询模态结果（特征值、周期、频率）

        Args:
            name: 模态结果名（str 或 list[str]）；None 时返回全部
            strict: 显式指定 name 却一行都没查到时报错（默认只告警）

        Returns:
            结果 DataFrame（列: name, kind, mode, period, freq, omega, eigenvalue）
            首列是模态结果名 ``name``,不是 ``loadCase``。

        Raises:
            RuntimeError: 查询失败，或 strict=True 时名字查不到
        """
        if (path := self._path()) is not None:
            return hdf.query(path, 'modal', name, strict)
        return routes.modal_df(name, strict)

    def envelope(
        self,
        name: str | list[str] | None = None,
        kind: Literal["displacement", "force", "stress", "reaction"] = "force",
        strict: bool = False,
    ) -> pd.DataFrame:
        """查询包络结果

        HDF5 按实际存储槽展开，component 保留原始 slot_name。跨阶段同名时用 阶段::名称。

        Args:
            name: 包络名（str 或 list[str]）；None 时返回全部包络
            kind: 结果类型
                * displacement — 节点位移
                * force        — 单元内力
                * stress       — 单元应力
                * reaction     — 边界反力（额外带 extreme/no/sys 列）
            strict: 显式指定 name 却一行都没查到时报错（默认只告警）

        Returns:
            结果 DataFrame（列: loadCase, source, component, ...）

        Raises:
            RuntimeError: 查询失败，或 strict=True 时名字查不到
            ValueError: kind 不是上面四种
        """
        if (path := self._path()) is not None:
            return hdf.query(path, 'envelope', name, strict, envelope=kind)
        return routes.envelope_df(name, kind, strict)

    # ═══════════════════════════════════════════
    # 规范验算结果
    # ═══════════════════════════════════════════

    def check_names(self) -> list[str]:
        """列出当前批次已提交的验算表名，不读取表内数值。"""
        if (path := self._path()) is not None:
            return hdf.check_names(path)
        return self._legacy_check_names()

    def check(
        self,
        sheet_type: str,
        check_item: str | None = None,
        check_name: str | None = None,
    ) -> pd.DataFrame:
        """按完整表名读取一张验算表，也支持原来的三个参数。

        Args:
            sheet_type: check_names() 中的完整表名，或三参数调用中的表格类别。
            check_item: 三参数调用中的验算项目，如「正截面抗弯验算」。
            check_name: 三参数调用中的组合名称，可以包含下划线。

        Raises:
            RuntimeError: 本轮没有该表或读取失败。
        """
        if (check_item is None) != (check_name is None):
            raise TypeError('check() 需要完整表名，或表格类别、验算项目、组合名称三个参数')
        name = sheet_type if check_item is None else f'{sheet_type}_{check_item}_{check_name}'
        if (path := self._path()) is not None:
            return hdf.checks(path, name)
        if check_item is None:
            sheet_type, check_item, check_name = name.split('_', 2)
        ok, err, df = osis_check_result(sheet_type, check_item, check_name)
        if not ok:
            raise RuntimeError(
                f"导出验算结果 {sheet_type}/{check_item}/{check_name} 失败: {err}"
            )
        return df

    def check_all(
        self,
        project_dir: str | Path | None = None,
    ) -> dict[str, pd.DataFrame]:
        """全量导出验算结果

        一次打开 HDF5，按表名返回本轮已提交的验算表。

        Args:
            project_dir: 项目目录路径，不指定时自动从 OSIS 获取

        Returns:
            字典，键为验算表名，值为对应的验算结果 DataFrame

        Raises:
            RuntimeError: 获取项目目录失败时抛出异常

        Example:
            >>> results = engine.result.check_all()
            >>> for name, df in results.items():
            ...     print(f"{name}: {len(df)} rows")
        """
        if (path := self._path(project_dir)) is not None:
            return hdf.checks(path)
        results = {}
        for name in self._legacy_check_names():
            try:
                results[name] = self.check(name)
            except RuntimeError:
                # 保持 5.1 跳过导出失败表的行为。
                continue
        return results

    @staticmethod
    def _legacy_check_names() -> list[str]:
        from ..project import interface
        directory = interface.get_project_directory()
        if not directory:
            raise RuntimeError("获取项目目录失败，请检查 OSIS 是否已登录")
        check_path = Path(directory) / 'Check'
        if not check_path.is_dir():
            raise RuntimeError(f'Check 目录不存在: {check_path}')
        return [p.stem for p in check_path.glob('*.lcc') if p.stem.count('_') >= 2]

    def __repr__(self) -> str:
        return "ResultManager()"


# ═════════════════════════════════════════════
# 全局单例
# ═════════════════════════════════════════════

result_manager = ResultManager()
