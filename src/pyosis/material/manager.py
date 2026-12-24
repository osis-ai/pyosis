"""材料管理器 - 统一管理材料的增删改查

设计理念：
- 隐藏 HTTP 接口细节，提供原生 Python 风格 API
- 返回数据类对象而非 HTTP 元组
- 内部维护材料列表，通过 get 等方法查询，不暴露 HTTP 接口细节

支持的材料类型：CONC（混凝土）、STEEL（钢材）、PRESTRESSED（预应力）、REBAR（钢筋）、CUSTOM（自定义）
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Any
from ..core.client import osis_client
from ..core.enums import MaterialType, material_type_name, material_code_name
from ..core.normalize import as_no, as_name
from .interface import (
    osis_material_conc,
    osis_material_steel,
    osis_material_prestressed,
    osis_material_rebar,
    osis_material_custom,
    osis_material_modify_para,
    osis_material_del,
    osis_material_mod,
)
from ..core import get_references, raise_if_occupied
from ..core.basic_manager import BasicManager
from ..core.dispatch import call as dispatch_call

# ──────────────────────────────────────────────
# 数据类
# ──────────────────────────────────────────────

@dataclass(frozen=True)
class Material:
    """材料对象

    由 MaterialManager 内部创建，用户不应直接实例化。
    """

    no: int
    name: str
    material_type: MaterialType # "CONC", "STEEL", "PRESTRESSED", "REBAR", "CUSTOM"
    code: int                   # 规范编码（PrepEnum::Code，值非连续；取名用 code_name）
    grade: int                  # 材料等级编码（PrepEnum::Conc/Steel/Prestressed/Rebar）
    e: float                    # 弹性模量(Pa)
    g: float                    # 剪切模量(Pa)
    mu: float                   # 泊松比
    exp_coeff: float            # 线膨胀系数(1 / ℃)
    unit_weight: float          # 容重(N / m ^ 3)
    density: float              # 质量密度(kg / m ^ 3)
    damping: float              # 阻尼比
    creep_shrink_no: int        # 收缩徐变编号
    # ── 强度值（按材料类型给，其余类型为 None）──
    fck: float | None = None        # 混凝土：抗压强度标准值
    fcd: float | None = None        # 混凝土：抗压强度设计值
    ftk: float | None = None        # 混凝土：抗拉强度标准值
    ftd: float | None = None        # 混凝土：抗拉强度设计值
    fy: float | None = None         # 钢材：屈服强度
    fd: float | None = None         # 钢材：抗拉抗压强度设计值
    fvd: float | None = None        # 钢材：抗剪强度设计值
    steel_fcd: float | None = None  # 钢材：端面承压强度设计值
    fpk: float | None = None        # 预应力：抗拉强度标准值
    fpd: float | None = None        # 预应力：抗拉强度设计值
    fppd: float | None = None       # 预应力：抗压强度设计值
    fsk: float | None = None        # 钢筋：抗拉强度标准值
    fsd: float | None = None        # 钢筋：抗拉强度设计值
    fssd: float | None = None       # 钢筋：抗压强度设计值
    strength_prog: str = ""         # 引用的强度进展特性名（StrengthPrg 定义），v5.0 起 Mat 命令末位可带

    @property
    def type_name(self) -> str:
        """材料类型名（OSIS 命令流写法，如 "CONC" / "PRESTRESSED"）"""
        return material_type_name(self.material_type.value)

    @property
    def code_name(self) -> str:
        """材料规范名（如 "JTG3362_2018" / "GBT5224_2014"）；未知编码返回 ""。"""
        return material_code_name(self.code)

    @classmethod
    def _from_dict(cls, d: dict) -> Material:
        """从接口 dict 构造 Material 对象（内部使用）"""
        raw_type = int(d.get("materialType"))
        return cls(
            no=as_no(d.get("no")),
            name=as_name(d.get("name")),
            material_type=MaterialType.of(raw_type),
            code=d.get("code"),
            grade=d.get("grade"),
            e=d.get("e"),
            g=d.get("g"),
            mu=d.get("mu"),
            exp_coeff=d.get("expCoeff"),
            unit_weight=d.get("unitWeight"),
            density=d.get("density"),
            damping=d.get("damping"),
            creep_shrink_no=d.get("creepShrinkNo"),
            fck=d.get("fck"),
            fcd=d.get("fcd"),
            ftk=d.get("ftk"),
            ftd=d.get("ftd"),
            fy=d.get("fy"),
            fd=d.get("fd"),
            fvd=d.get("fvd"),
            steel_fcd=d.get("steelFcd"),
            fpk=d.get("fpk"),
            fpd=d.get("fpd"),
            fppd=d.get("fppd"),
            fsk=d.get("fsk"),
            fsd=d.get("fsd"),
            fssd=d.get("fssd"),
            strength_prog=d.get("strengthPrg") or "",
        )

    def __repr__(self) -> str:
        return f"Material(no={self.no}, name={self.name!r}, type={self.material_type.name})"

# ──────────────────────────────────────────────
# 管理类
# ──────────────────────────────────────────────


class MaterialManager(BasicManager):
    """材料管理器

    统一管理材料的创建、删除、修改和查询。

    用法:
        >>> from pyosis.material import material_manager
        >>> mat = material_manager.create_conc("C30混凝土", eCode="JTG3362_2018", eGrade="C30")  # 创建混凝土（自动编号）
        >>> mat.no                                                               # 访问编号
        >>> all_mats = material_manager.all()                                      # 获取全部材料
        >>> material_manager.delete(mat.no)                                        # 删除材料
        >>> material_manager.renumber(mat.no, 100)                                 # 修改编号
    """
    _entity_class = Material
    _entity_key_attr = "no"

    def __init__(self) -> None:
        ...

    # ── 数据加载 ──────────────────────────────

    def _load(self) -> list[Material]:
        """从服务端加载所有材料信息"""
        resp = osis_client("GetAllMaterialInfo", {})
        if not resp['success']:
            raise RuntimeError(f"{resp['error']}")
        materials = [
            Material._from_dict(d) for d in resp.get("data", []) if isinstance(d, dict) and "no" in d
        ]

        return materials

    def all_prestressed(self) -> list[Material]:
        """获取所有预应力材料（走 GetAllPrestressedMaterialInfo 端点）

        与 all() 的区别:只返回材料类型为预应力(PRESTRESSED)的材料,
        服务端按类型过滤,不需要客户端再筛。

        Returns:
            list[Material]: 预应力材料列表

        Raises:
            RuntimeError: 查询失败时抛出异常
        """
        resp = osis_client("GetAllPrestressedMaterialInfo", {})
        if not resp.get("success"):
            raise RuntimeError(f"{resp.get('error')}")
        return [
            Material._from_dict(d) for d in resp.get("data", [])
            if isinstance(d, dict) and "no" in d
        ]

    def get_dependencies(self, no: int) -> dict[str, list]:
        """查询材料被谁引用"""
        return get_references("Material", no=no)

    def _next_no(self) -> int:
        """生成下一个可用材料编号

        取已有材料编号的最大值+1，如果没有材料则从1开始。
        """
        materials = self._load()
        mat_no = [mat.no for mat in materials]
        if len(mat_no) == 0:
            return 1
        return max(mat_no) + 1

    # ── 增删改 ────────────────────────────────

    #: 材料类型 → 创建方法
    CREATORS = {
        "CONC": "create_conc",
        "STEEL": "create_steel",
        "PRESTRESSED": "create_prestressed",
        "REBAR": "create_rebar",
        "CUSTOM": "create_custom",
    }

    def create(self, no: int | None, name: str, type: str, *args: Any, **kwargs: Any) -> Material:
        """创建材料（便捷入口，内部按 :attr:`CREATORS` 转发到对应 create_* 方法）

        Args:
            no: 材料编号，None 则自动生成
            name: 材料名称
            type: 材料类型，"conc"/"steel"/"prestressed"/"rebar"/"custom"
            *args: 类型字段之后的命令流字段
            **kwargs: 按关键字传给对应 create_* 的参数

        Raises:
            ValueError: 未知的 type
            RuntimeError: 创建失败
        """
        return dispatch_call(self, self.CREATORS, type, *args, ctx=(no, name), **kwargs)

    def create_conc(
        self,
        no: int | None,
        name: str,
        code: Literal["JTG3362_2018", "JTGD62_2004", "GB50010_2002", "GB50010_2010", "TB10092_2017", "Unassigned"],
        grade: Literal["C15", "C20", "C25", "C30", "C35", "C40", "C45", "C50", "C55", "C60", "C65", "C70", "C75", "C80"] | str = "",
        crep_shrk: int | str = "",
        dmp: float = 0.05,
        strength_prog: str = None,
    ) -> Material:
        """创建混凝土材料

        Args:
            no: 编号
            name: 材料名称
            code: 材料标准代码，可选值：
                - JTG3362_2018
                - JTGD62_2004
                - GB50010_2002
                - GB50010_2010
                - TB10092_2017（5.2，铁路，仅 C25～C60；只用于材料定义和弹性分析，无设计强度）
                - Unassigned（无规范）
            grade: 材料等级牌号，可选值：
                C15, C20, C25, C30, C35, C40, C45, C50, C55, C60, C65, C70, C75, C80；
                选择 Unassigned（无规范）时缺省
            crep_shrk: 收缩徐变特性编号，可缺省
            dmp: 材料阻尼比
            strength_prog: 强度进展特性名称（StrengthPrg 定义），None 时不带该列

        Returns:
            创建的材料对象

        Raises:
            RuntimeError: 创建失败时抛出异常
        """
        if no is None:
            no = self._next_no()
        ok, err = osis_material_conc(no, name, "CONC", code, grade, crep_shrk, dmp, strength_prog)
        if not ok:
            raise RuntimeError(f"创建混凝土材料 {no} 失败: {err}")
        return self.get(no)

    def create_steel(
        self,
        no: int | None,
        name: str,
        code: Literal["JTGD64_2015", "GB50017_2017", "GB50018_2002", "GBT50018_2025",
                      "GB50017_2003", "GBJ17_1988", "JGJ99_2015", "JGJ99_1998",
                      "JTJ025_86", "Unassigned"],
        grade: Literal["Q235", "Q345", "Q345GJ", "Q355", "Q390", "Q420", "Q460", "Q550",
                       "S280", "S350", "S550", "Grade3", "16Mn", "16Mnq", "15MnV",
                       "15MnVq", "A3"] | str = "",
        dmp: float = 0.0,

    ) -> Material:
        """创建钢材。

        Args:
            no: 材料编号，不指定时自动生成（取最大编号+1）
            name: 材料名称
            code: 材料标准代码，可选值：
                - JTGD64_2015
                - GB50017_2017
                - GB50018_2002
                - GBT50018_2025
                - GB50017_2003
                - GBJ17_1988
                - JGJ99_2015
                - JGJ99_1998
                - JTJ025_86
                - Unassigned（无规范）
            grade: 材料等级牌号，根据材料类型可选：
                - Q235, Q345, Q345GJ, Q355, Q390, Q420, Q460, Q550
                - S280, S350, S550, Grade3, 16Mn, 16Mnq, 15MnV, 15MnVq, A3
                - 选择 Unassigned（无规范）时缺省
            dmp: 材料阻尼比

        Returns:
            创建的材料对象

        Raises:
            RuntimeError: 创建失败时抛出异常

        Examples:
            >>> material_manager.create_steel(None, "Q345钢材", "JTGD64_2015", "Q345", 0.02)
        """
        if no is None:
            no = self._next_no()
        ok, err = osis_material_steel(no, name, "STEEL", code, grade, dmp)
        if not ok:
            raise RuntimeError(f"创建钢材 {no} 失败: {err}")
        return self.get(no)

    def create_prestressed(
        self,
        no: int | None,
        name: str,
        code: Literal["JTG3362_2018", "JTGD62_2004", "TB10092_2017", "Unassigned"],
        grade: str = "",
        dmp: float = 0.0,

    ) -> Material:
        """创建预应力材料。

        Args:
            no: 材料编号，不指定时自动生成（取最大编号+1）
            name: 材料名称
            code: 材料标准代码，可选值：
                - JTG3362_2018
                - JTGD62_2004
                - TB10092_2017（5.2，铁路）
                - Unassigned（无规范）
            grade: 材料等级牌号，根据材料标准可选：
                - JTG3362_2018: Strand1720, Strand1860, Strand1960, Wire1470, Wire1570,
                  Wire1770, Wire1860, Rebar785, Rebar930, Rebar1080
                - JTGD62_2004: Strand1860, Wire1670, Wire1770, Rebar785, Rebar930
                - TB10092_2017: PSB830, PSB980, Strand1470, Strand1570, Strand1670, Strand1720, Strand1770,
                      Strand1820, Strand1860, Strand1960, Wire1470, Wire1570, Wire1670, Wire1770, Wire1860
                - 选择 Unassigned（无规范）时缺省
            dmp: 材料阻尼比

        Returns:
            创建的材料对象

        Raises:
            RuntimeError: 创建失败时抛出异常

        Examples:
            >>> material_manager.create_prestressed(None, "Strand1860", "JTG3362_2018", "Strand1860", 0.0)
        """
        if no is None:
            no = self._next_no()
        ok, err = osis_material_prestressed(no, name, "PRESTRESSED", code, grade, dmp)
        if not ok:
            raise RuntimeError(f"创建预应力材料 {no} 失败: {err}")
        return self.get(no)

    def create_rebar(
        self,
        no: int | None,
        name: str,
        code: Literal["JTG3362_2018", "JTGD62_2004", "TB10092_2017", "Unassigned"],
        grade: Literal["HPB300", "HRB400", "HRBF400", "RRB400", "HRB500"]
                | Literal["R235", "HRB335", "HRB400", "KL400"] | str = "",
        dmp: float = 0.0,
    ) -> Material:
        """创建钢筋材料。

        Args:
            no: 材料编号，不指定时自动生成（取最大编号+1）
            name: 材料名称
            code: 材料标准代码，可选值：
                - JTG3362_2018
                - JTGD62_2004
                - TB10092_2017（5.2，铁路）
                - Unassigned（无规范）
            grade: 材料等级牌号，根据材料类型可选（不按照规定填写可能会有错误）：
                - JTG3362_2018: HPB300, HRB400, HRBF400, RRB400, HRB500
                - JTGD62_2004: R235, HRB335, HRB400, KL400
                - TB10092_2017: HPB300, HRB400, HRB500
                - 选择 Unassigned（无规范）时缺省
            dmp: 材料阻尼比

        Returns:
            创建的材料对象

        Raises:
            RuntimeError: 创建失败时抛出异常

        Examples:
            >>> material_manager.create_rebar(None, "HRB400", "JTG3362_2018", "HRB400", 0.0)
        """
        if no is None:
            no = self._next_no()
        ok, err = osis_material_rebar(no, name, "REBAR", code, grade, dmp)
        if not ok:
            raise RuntimeError(f"创建钢筋材料 {no} 失败: {err}")
        return self.get(no)

    def create_custom(
        self,
        no: int | None,
        name: str,
        e: float = 1,
        g: float = 0,
        mu: float = 0,
        exp_coeff: float = 0,
        unit_weight: float = 0,
        density: float = 0,
        dmp: float = 0,

    ) -> Material:
        """创建自定义材料。

        Args:
            no: 材料编号，不指定时自动生成（取最大编号+1）
            name: 材料名称
            e: 弹性模量(Pa)
            g: 剪切模量(Pa)
            mu: 泊松比
            exp_coeff: 线膨胀系数(1/摄氏度)
            unit_weight: 容重(N/m^3)
            density: 质量密度(kg/m^3)
            dmp: 材料阻尼比

        Returns:
            创建的材料对象

        Raises:
            RuntimeError: 创建失败时抛出异常

        Examples:
            >>> material_manager.create_custom(None, "自定义材料",
            ...     e=3.45e10, g=1.5e10, mu=0.2,
            ...     exp_coeff=1.0e-5, unit_weight=25000.0,
            ...     density=2550.0, dmp=0.05,
            ... )
        """
        if no is None:
            no = self._next_no()
        ok, err = osis_material_custom(
            no, name, "CUSTOM", e, g, mu, exp_coeff, unit_weight, density, dmp
        )
        if not ok:
            raise RuntimeError(f"创建自定义材料 {no} 失败: {err}")
        return self.get(no)

    def modify_para(
        self,
        no: int | None,
        op: str,
        type: Literal["CONC", "STEEL", "PRESTRESSED", "REBAR"],
        e: float,
        g: float,
        mu: float,
        exp_coeff: float,
        unit_weight: float,
        density: float,
        f_type1: float = 0.0,
        f_type2: float = 0.0,
        f_type3: float = 0.0,
        f_type4: float = 0.0,
    ) -> Material:
        """修改已有材料数据（对应命令流 MaterialMP）。

        用于在选定 Unassigned（无规范）后修改上一规范材料的弹性和设计数据。
        形参顺序与命令流一致：
        MaterialMP, Index, OP, Type, E, G, Mu, ExpCoeff, UnitWeight, Density,
        fType1, fType2, fType3, fType4

        Args:
            no: 已有材料编号
            op: 操作，m = 修改
            type: 材料类型
                - CONC = 混凝土
                - STEEL = 钢材
                - PRESTRESSED = 预应力材料
                - REBAR = 普通钢筋
            e: 弹性模量(Pa)
            g: 剪切模量(Pa)
            mu: 泊松比
            exp_coeff: 线膨胀系数(1/摄氏度)
            unit_weight: 容重(N/m3)
            density: 质量密度(kg/m3)
            f_type1: 第一个强度值
            f_type2: 第二个强度值
            f_type3: 第三个强度值
            f_type4: 第四个强度值

                混凝土 fck,fcd,ftk,ftd；钢材暂无(填0)；
                预应力 fpk,fpd,fppd；钢筋 fsk,fsd,fssd

        Returns:
            修改后的材料对象

        Raises:
            RuntimeError: 修改失败时抛出异常
        """
        ok, err = osis_material_modify_para(
            no, op, str(type).upper(),
            e, g, mu, exp_coeff, unit_weight, density,
            f_type1, f_type2, f_type3, f_type4,
        )
        if not ok:
            raise RuntimeError(f"修改材料 {no} 参数失败: {err}")
        return self.get(no)

    def delete(self, no: int) -> None:
        """删除材料

        Args:
            no: 材料编号

        Raises:
            DependencyError: 存在依赖项时（force=False 才会抛）
            RuntimeError: 删除失败时抛出异常
        """
        deps = self.get_dependencies(no)
        raise_if_occupied("Material", deps, no=no)
        ok, err = osis_material_del(no)
        if not ok:
            raise RuntimeError(f"删除材料 {no} 失败: {err}")

    def renumber(self, old_no: int, new_no: int) -> Material | list[Material | None]:
        """修改材料编号

        Args:
            old_no: 旧编号
            new_no: 新编号

        Raises:
            RuntimeError: 修改失败时抛出异常
        """
        ok, err = osis_material_mod(old_no, new_no)
        if not ok:
            raise RuntimeError(f"修改材料编号 {old_no} -> {new_no} 失败: {err}")
        return self.get(new_no)

    # ── 查询 ──────────────────────────────────

    def get(self, no: int | list[int], expected_cls: type[Material]=Material) -> Material | list[Material | None]:     # todo: rewrite
        """根据编号获取单个或多个材料 (O(k))

        Args:
            no: 材料编号

        Returns:
            Material 对象或数组；材料不存在返回 None
        """
        if isinstance(no, int):
            no = [no]
        elif isinstance(no, list):
            ...
        else:
            raise TypeError(f"不支持的编号类型: {type(no)}")
        # batch 模式：返回延迟对象（零查询），访问真实属性时才物化
        lazy = self._batch_lazy(no)
        if lazy is not None:
            return lazy
        resp = osis_client("GetMaterialInfoByNos", {"no": no})
        if not resp['success']:
            raise RuntimeError(f"{resp['error']}")
        mats = [expected_cls._from_dict(d) if d else None for d in resp.get("data", [])]
        if len(mats) == 0:     # 有问题
            return None
        elif len(mats) == 1:   # 只查了一个
            return mats[0]
        return mats

    def all(self) -> list[Material]:
        """获取所有材料

        Returns:
            全部材料列表
        """
        materials = self._load()
        return materials

    def count(self) -> int:
        """获取材料总数

        Returns:
            材料数量
        """
        materials = self._load()
        return len(materials)

    def clear(self)->None:
        """清空所有材料"""
        try:
            [self.delete(m.no) for m in self.all()]
        except Exception as e:
            raise Exception(f"清空所有材料失败: {e},被占用,无法删除")


    def __repr__(self) -> str:
        return f"MaterialManager()"


# ──────────────────────────────────────────────
# 全局单例
# ──────────────────────────────────────────────

material_manager = MaterialManager()
