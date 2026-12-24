"""属性管理器 - 统一管理坐标系、收缩徐变、阻尼、荷载-位移曲线等属性

用法:
    >>> from pyosis.property import property_manager
    >>> property_manager.coord.create_three_point(1, 0, 0, 0, 10, 0, 0, 0, 10, 0)
    >>> property_manager.creep_shrink.create(1, "CS1", "JTG3362_2018", 5.0e7, 70.0, 1.0, 5.0, 3)
    >>> property_manager.damping.create_modal("Damp1", 0.05)
    >>> property_manager.pu_curve.create(1, "PU1", 0, 3, 0.0, 0.01, 0.02, 0.0, 100.0, 150.0)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Optional, Any

from .coordinate import (
    osis_coord_sys_three_point,
    osis_coord_sys_two_point_rotation,
    osis_coord_sys_del,
    osis_coord_sys_mod,
)
from .creep_shrink import (
    osis_creep_shrink,
    osis_creep_shrink_user,
    osis_creep_shrink_del,
    osis_creep_shrink_mod,
)
from .damping import (
    osis_damping_modal,
    osis_damping_rayleigh_custom,
    osis_damping_rayleigh_formula,
    osis_damping_del,
    osis_damping_mod,
)
from .pu_curve import (
    osis_pu_curve,
    osis_pu_curve_del,
    osis_pu_curve_mod,
)
from .strength_prog import StrengthProgManager
from .component_thickness import osis_assign_component_thickness
from ..core.client import osis_client
from ..core import get_references, raise_if_occupied
from ..core.basic_manager import BasicManager
from ..core.enums import PropertyType
from ..core.dispatch import WithType, call as dispatch_call

@dataclass(frozen=False)
class Point3D:
    x: float
    y: float
    z: float

    @classmethod
    def _from_dict(cls, d: dict | None) -> Optional["Point3D"]:
        if not d:
            return None
        return cls(
            x=float(d.get("x", 0.0)),
            y=float(d.get("y", 0.0)),
            z=float(d.get("z", 0.0)),
        )


@dataclass(frozen=False)
class Coordinate:
    """空间坐标系对象"""
    no: int
    name: str
    coor_sys_type: str
    property_type: PropertyType
    p1: Point3D
    p2: Optional[Point3D] = None
    p3: Optional[Point3D] = None
    angle1: Optional[float] = None
    angle2: Optional[float] = None
    related_boundary: list[int] = field(default_factory=list)

    @classmethod
    def _from_dict(cls, d: dict) -> "Coordinate":
        return cls(
            no=d.get("no"),
            name=d.get("name", ""),
            coor_sys_type=d.get("coorSysType", ""),
            property_type=PropertyType.of(d.get("propertyType")),
            p1=Point3D._from_dict(d.get("p1")) or Point3D(0.0, 0.0, 0.0),
            p2=Point3D._from_dict(d.get("p2")),
            p3=Point3D._from_dict(d.get("p3")),
            angle1=d.get("angle1"),
            angle2=d.get("angle2"),
            related_boundary=list(d.get("relatedBoundary", [])),
        )

    def __repr__(self) -> str:
        return f"Coordinate(no={self.no}, name={self.name!r}, type={self.coor_sys_type})"

# ──────────────────────────────────────────────
# 子管理器
# ──────────────────────────────────────────────


class CoordinateManager(BasicManager):
    """坐标系管理器"""
    _entity_class = Coordinate
    _entity_key_attr = "no"

    #: 坐标系类型 → 创建方法
    CREATORS = {
        "TRIPT": "create_three_point",
        "DBPT": "create_two_point_rotation",
    }

    def create(
        self,
        no: int,
        type: str,
        *args: Any,
        **kwargs: Any,
    ) -> None:
        '''创建或修改空间坐标系（便捷入口，内部按 :attr:`CREATORS` 转发）

        Args:
            no (int): 坐标系编号
            type (str): 坐标系类型，TRIPT = 三点坐标系，DBPT = 两点加转角
            *args: 类型字段之后的命令流字段
            **kwargs: 按关键字传给对应 create_* 的参数

        Raises:
            ValueError: 未知 type
            RuntimeError: 创建失败时抛出

        Examples:
            >>> property_manager.coord.create(1, "TRIPT",
            ...     0, 0, 0, 10, 0, 0, 0, 10, 0)
            >>> property_manager.coord.create(2, "DBPT",
            ...     0, 0, 0, 10, 0, 0, angle=90.0)
        '''
        return dispatch_call(self, self.CREATORS, type, *args, ctx=(no,), **kwargs)

    def create_three_point(
        self,
        no: int,
        p1x: float, p1y: float, p1z: float,
        p2x: float, p2y: float, p2z: float,
        p3x: float, p3y: float, p3z: float,
    ) -> None:
        '''创建或修改三点空间坐标系

        Args:
            no (int): 坐标系编号
            p1x, p1y, p1z (float): 第 1 点坐标（原点）
            p2x, p2y, p2z (float): 第 2 点坐标（x 轴正方向上的任意点）
            p3x, p3y, p3z (float): 第 3 点坐标（xoy 平面上的任一点）

        Raises:
            RuntimeError: 创建失败时抛出
        '''
        ok, err = osis_coord_sys_three_point(
            no, "TRIPT",
            p1x, p1y, p1z, p2x, p2y, p2z, p3x, p3y, p3z,
        )
        if not ok:
            raise RuntimeError(f"创建坐标系 {no} 失败: {err}")

    def create_two_point_rotation(
        self,
        no: int,
        p1x: float, p1y: float, p1z: float,
        p2x: float, p2y: float, p2z: float,
        angle: float,
    ) -> None:
        '''创建或修改两点+旋转角空间坐标系

        Args:
            no (int): 坐标系编号
            p1x, p1y, p1z (float): 第 1 点坐标
            p2x, p2y, p2z (float): 第 2 点坐标
            angle (float): x 轴的转角（角度）

        Raises:
            RuntimeError: 创建失败时抛出
        '''
        ok, err = osis_coord_sys_two_point_rotation(
            no, "DBPT",
            p1x, p1y, p1z, p2x, p2y, p2z, angle,
        )
        if not ok:
            raise RuntimeError(f"创建坐标系 {no} 失败: {err}")

    def get_dependencies(self, no: int) -> dict[str, list]:
        '''查询坐标系被谁引用'''
        return get_references("CoorSys", no=no)

    def delete(self, no: int) -> None:
        '''删除坐标系

        Args:
            no (int): 坐标系编号

        Raises:
            DependencyError: 存在依赖项时
            RuntimeError: 删除失败时抛出异常
        '''
        deps = self.get_dependencies(no)
        raise_if_occupied("CoorSys", deps, no=no)
        ok, err = osis_coord_sys_del(no)
        if not ok:
            raise RuntimeError(f"删除坐标系 {no} 失败: {err}")

    def renumber(self, old: str, new: str) -> None:
        '''修改坐标系编号

        Args:
            old (str): 旧编号
            new (str): 新编号

        Raises:
            RuntimeError: 修改失败时抛出异常
        '''
        ok, err = osis_coord_sys_mod(old, new)
        if not ok:
            raise RuntimeError(f"修改坐标系编号 {old} -> {new} 失败: {err}")

    def all(self) -> list[Coordinate]:
        '''获取全部空间坐标系

        Returns:
            全部 Coordinate 对象列表

        Raises:
            RuntimeError: 接口调用失败时抛出
        '''
        resp = osis_client("GetAllCoorSysInfo", {})
        if not resp.get("success"):
            raise RuntimeError(resp.get("error", "GetAllCoorSysInfo 失败"))
        return [
            Coordinate._from_dict(d)
            for d in resp.get("data", [])
            if isinstance(d, dict) and "no" in d
        ]

    def get(self, no: int | list[int]) -> Coordinate | list[Coordinate | None] | None:
        '''根据编号获取空间坐标系

        Args:
            no (int|list): 坐标系编号或编号列表

        Returns:
            单个 Coordinate 对象或对象列表；不存在返回 None

        Raises:
            TypeError: 不支持的编号类型
            RuntimeError: 接口调用失败时抛出
        '''
        if isinstance(no, int):
            nos = [no]
        elif isinstance(no, list):
            nos = no
        else:
            raise TypeError(f"不支持的编号类型: {type(no)}")

        # batch 模式：返回延迟对象（零查询），访问真实属性时才物化
        lazy = self._batch_lazy(nos)
        if lazy is not None:
            return lazy
        resp = osis_client("GetCoorSysInfoByNos", {"no": nos})
        if not resp.get("success"):
            raise RuntimeError(resp.get("error", "GetCoorSysInfoByNos 失败"))

        coords = [
            Coordinate._from_dict(d) if isinstance(d, dict) and d.get("no") is not None else None
            for d in resp.get("data", [])
        ]

        if len(coords) == 0:
            return None
        elif len(coords) == 1:
            return coords[0]
        return coords

    def clear(self) -> None:
        '''清空所有空间坐标系'''
        try:
            [self.delete(c.no) for c in self.all()]
        except Exception as e:
            raise Exception(f"清空所有空间坐标系失败: {e}，被占用,无法删除")

    def __repr__(self) -> str:
        return "CoordinateManager()"

@dataclass(frozen=False)
class CreepShrink:
    """收缩徐变对象"""
    avg_humidity: float
    birth_by_shrinking: int   # 收缩起始龄期(天)，接口字段 birthByShrinking
    birth_time: int           # 只读遗留字段，当前命令流已不再写入
    code: str                 # JTG3362_2018 / JTGD62_2004 / USER（用户曲线）
    component_approximate_size: float  # 构件大致尺寸(m)
    fcuk: float               # 28天龄期混凝土强度，工程当前压力单位
    fly_ash_ratio: float      # 粉煤灰添加量(%)
    name: str
    no: int
    property_type: PropertyType   # 特性列表类型，收缩徐变恒为 CreepShrink
    related_material: list[int]
    shrink_birth: int         # 同 birth_by_shrinking 的旧名，读到的是同一个值
    type_coeff: float
    #: USER 徐变曲线 [{loadingAgeDays, points: [{elapsedDays, phi}]}]
    user_creep_curves: list[dict] = field(default_factory=list)
    #: USER 收缩曲线 [{concreteAgeDays, shorteningStrain}]
    user_shrink_curve: list[dict] = field(default_factory=list)
    @classmethod
    def _from_dict(cls, d: dict) -> CreepShrink:
        """从接口 dict 构造 CreepShrink 对象（内部使用）

        收缩起始龄期的接口字段名是 birthByShrinking；旧的 shrinkBirth 读出来
        恒为 None，因此 birth_by_shrinking 与 shrink_birth 两个属性都取该字段。
        """
        birth = d.get("birthByShrinking")
        if birth is None:
            birth = d.get("shrinkBirth")
        return cls(
            avg_humidity=d.get("avgHumidity"),
            birth_by_shrinking=birth,
            birth_time=d.get("birthTime"),
            code=d.get("code"),
            component_approximate_size=d.get("componentApproximateSize"),
            fcuk=d.get("fcuk"),
            fly_ash_ratio=d.get("flyAshRatio"),
            name=d.get("name"),
            no=d.get("no"),
            property_type=PropertyType.of(d.get("propertyType")),
            related_material=list(d.get("relatedMaterial") or []),
            shrink_birth=birth,
            type_coeff = d.get("typeCoeff"),
            user_creep_curves=d.get("userCreepCurves") or [],
            user_shrink_curve=d.get("userShrinkCurve") or [],
        )

class CreepShrinkManager(BasicManager):
    '''收缩徐变管理器'''
    _entity_class = CreepShrink
    _entity_key_attr = "no"
    def all(self):
        '''获取全部收缩徐变特性

        Returns:
            全部 CreepShrink 对象列表

        Raises:
            RuntimeError: 接口调用失败时抛出
        '''
        resp = osis_client("GetAllCreepShrinkInfo",{})
        if not resp["success"]:
            raise RuntimeError(resp["error"])
        creep_shrinks = [CreepShrink._from_dict(d) for d in resp.get("data", []) if "no" in d]
        return creep_shrinks

    def get(self, no:int | list[int]):
        '''根据编号获取收缩徐变特性

        Args:
            no (int|list): 编号或编号列表

        Returns:
            单个 CreepShrink 对象或对象列表；不存在返回 None

        Raises:
            TypeError: 不支持的编号类型
            RuntimeError: 接口调用失败时抛出
        '''
        if isinstance(no, int):
            no = [no]
        elif not isinstance(no, list):
            raise TypeError(f"不支持的编号类型: {type(no)}")

        # batch 模式：返回延迟对象（零查询），访问真实属性时才物化
        lazy = self._batch_lazy(no)
        if lazy is not None:
            return lazy
        resp = osis_client("GetCreepShrinkInfoByNos", {"no": no})
        if not resp['success']:
            raise RuntimeError(f"{resp['error']}")

        creep_shrinks = [CreepShrink._from_dict(d) if d else None for d in resp.get("data", [])]

        if len(creep_shrinks) == 0:
            return None
        elif len(creep_shrinks) == 1:
            return creep_shrinks[0]
        return creep_shrinks

    #: 规范 → 创建方法
    CREATORS = {"USER": "create_user", "*": WithType("create_code")}

    def create(
        self,
        no: int = 1,
        name: str = "收缩徐变1",
        code: str = "JTG3362_2018",
        *args: Any,
        **kwargs: Any,
    ) -> CreepShrink:
        '''创建或修改收缩徐变特性（内部按 code 转发到 create_code / create_user）

        Args:
            no (int): 收缩徐变特性编号
            name (str): 特性名称
            code (str): JTG3362_2018 / JTGD62_2004 按规范计算，USER 为用户曲线（5.2）
            *args: code 之后的命令流字段
            **kwargs: 按关键字传给对应方法的参数，规范形式为 fcuk、avg_humidity、
                component_approximate_size、type_coeff、birth_by_shrinking、fly_ash_ratio

        Returns:
            创建的 CreepShrink 对象

        Raises:
            RuntimeError: 创建失败时抛出
        '''
        return dispatch_call(self, self.CREATORS, code, *args, ctx=(no, name), field="code", **kwargs)

    def create_user(self, no: int, name: str, *values: float) -> CreepShrink:
        '''创建或修改用户曲线形式的收缩徐变特性（OSIS 5.2 起）

        Args:
            no (int): 收缩徐变特性编号
            name (str): 特性名称
            *values: 按命令流顺序平铺：
                徐变曲线条数, [加载龄期, 点数, (加载历时, 累计徐变系数)...]...,
                收缩点数, (混凝土龄期, 累计缩短应变)...
                时间单位为天且严格递增，每条曲线至少两个点；缩短应变取正值，不用微应变。
                只定义其中一种时另一种的数量填 0，两者不能同时为 0

        Returns:
            创建的 CreepShrink 对象

        Raises:
            RuntimeError: 创建失败时抛出

        Examples:
            >>> # 只定义收缩：0 条徐变曲线，4 个收缩点
            >>> creep_shrink.create_user(1, "干缩", 0, 4, 0, 0, 10, 1e-4, 30, 1.5e-4, 60, 1.8e-4)
        '''
        ok, err = osis_creep_shrink_user(no, name, "USER", *values)
        if not ok:
            raise RuntimeError(f"创建收缩徐变特性 {no} 失败: {err}")
        return self.get(no)

    def create_code(
        self,
        no: int = 1,
        name: str = "收缩徐变1",
        code: str = "JTG3362_2018",
        fcuk: float = 5.0e7,
        avg_humidity: float = 70.0,
        component_approximate_size: float = 1.0,
        type_coeff: float = 5.0,
        birth_by_shrinking: int = 3,
        fly_ash_ratio: float = 0.0,
    ) -> CreepShrink:
        '''创建或修改规范形式的收缩徐变特性

        形参顺序与命令流字段顺序一致：
        CrpShrk, Index, Name, Code, Fcuk, AVG.Humidity,
        ComponentApproximateSize, Type.Coeff, BirthByShrinking, FlyAshRatio

        Args:
            no (int): 收缩徐变特性编号
            name (str): 特性名称
            code (str): 规范，JTG3362_2018 或 JTGD62_2004（5.2，fly_ash_ratio 须为 0）
            fcuk (float): 28天龄期的混凝土强度，按工程当前压力单位填写，
                默认单位 Pa 下 5.0e7 即 50MPa，合法区间 1MPa~200MPa
            avg_humidity (float): 周围环境的相对湿度（百分比），40~99
            component_approximate_size (float): 构件大致尺寸（m），大于 0
            type_coeff (float): 水泥种类系数
            birth_by_shrinking (int): 收缩开始时的混凝土龄期（天数）
            fly_ash_ratio (float): 粉煤灰添加量（百分比），0~50

        Returns:
            创建的 CreepShrink 对象

        Raises:
            RuntimeError: 创建失败时抛出
        '''
        ok, err = osis_creep_shrink(
            nNO=no,
            strName=name,
            strCode=code,
            dFcuk=fcuk,
            dAvgHumidity=avg_humidity,
            dComponentApproximateSize=component_approximate_size,
            dTypeCoeff=type_coeff,
            nBirthByShrinking=birth_by_shrinking,
            dFlyAshRatio=fly_ash_ratio,
        )
        if not ok:
            raise RuntimeError(f"创建收缩徐变特性 {no} 失败: {err}")
        return self.get(no)

    def get_dependencies(self, no: int) -> dict[str, list]:
        """查询收缩徐变特性被谁引用"""
        return get_references("CreepShrink", no=no)

    def delete(self, no: int) -> None:
        '''删除收缩徐变特性

        Args:
            no (int): 收缩徐变特性编号

        Raises:
            DependencyError: 存在依赖项时
            RuntimeError: 删除失败时抛出异常
        '''
        deps = self.get_dependencies(no)
        raise_if_occupied("CreepShrink", deps, no=no)
        ok, err = osis_creep_shrink_del(no)
        if not ok:
            raise RuntimeError(f"删除收缩徐变特性 {no} 失败: {err}")

    def renumber(self, old: int, new: int) -> None:
        '''修改收缩徐变特性编号。收缩徐变特性编号存在时，交换

        Args:
            old (int): 旧编号
            new (int): 新编号

        Raises:
            RuntimeError: 修改失败时抛出异常
        '''
        ok, err = osis_creep_shrink_mod(old, new)
        if not ok:
            raise RuntimeError(f"修改收缩徐变编号 {old} -> {new} 失败: {err}")

    def clear(self) -> None:
        '''清空所有收缩徐变特性'''
        try:
            [self.delete(c.no) for c in self.all()]
        except Exception as e:
            raise Exception(f"清空所有收缩徐变特性失败: {e}，被占用,无法删除")

    def count(self) -> int:
        '''获取收缩徐变特性数量

        Returns:
            收缩徐变特性数量
        '''
        objs = self.all()
        return len(objs)

    def __repr__(self) -> str:
        return "CreepShrinkManager()"


@dataclass(frozen=False)
class Damping:
    """阻尼模型对象

    kind 决定哪些字段有值：
        modal     → ksi
        rayleigh  → alpha/beta，method=False 时另有 ksii/ksij/wi/wj
    """
    analysisType: int
    dampingType: int
    kind: str
    ksi: float
    name: str
    no: int
    relatedAnalysis: list[str]
    relatedStages: list[str]
    method: bool | None = None      # Rayleigh: True=直接给 alpha/beta，False=按频率与阻尼比给
    alpha: float | None = None      # Rayleigh 系数 alpha
    beta: float | None = None       # Rayleigh 系数 beta
    ksii: float | None = None       # Rayleigh（method=False）：起始阻尼比
    ksij: float | None = None       # Rayleigh（method=False）：终止阻尼比
    wi: float | None = None         # Rayleigh（method=False）：起始频率
    wj: float | None = None         # Rayleigh（method=False）：终止频率

    @classmethod
    def _from_dict(cls, d: dict) -> Damping:
        return cls(
            analysisType=d.get("analysisType"),
            dampingType=d.get("dampingType"),
            kind=d.get("kind"), ksi=d.get("ksi"),
            name=d.get("name"), no=d.get("no"),
            relatedAnalysis=d.get("relatedAnalysis"),
            relatedStages=d.get("relatedStages"),
            method=d.get("method"),
            alpha=d.get("alpha"),
            beta=d.get("beta"),
            ksii=d.get("ksii"),
            ksij=d.get("ksij"),
            wi=d.get("wi"),
            wj=d.get("wj"),
        )

class DampingManager(BasicManager):
    '''阻尼管理器'''
    _entity_class = Damping

    def create(
        self,
        name: str,
        type: str,
        *args: Any,
        **kwargs: Any,
    ) -> Damping:
        '''创建或修改阻尼模型（便捷入口，内部转发到对应 create_* 方法）

        type 路由映射：
            * "modal" -> create_modal
            * "ryl"   -> create_rayleigh_custom（当 method=1）
                       或 create_rayleigh_formula（当 method=0）

        Args:
            name (str): 阻尼模型名称
            type (str): 阻尼类型
            *args: 按位置传给对应 create_* 的参数
                - "modal": 下一个位置参数为 ksi
                - "ryl": 下一个位置参数为 method (1=自定义, 0=公式)
            **kwargs: 按关键字传给对应 create_* 的参数

        Raises:
            ValueError: 未知 type
            RuntimeError: 创建失败

        Examples:
            >>> property_manager.damping.create("D1", "modal", 0.05)
            >>> property_manager.damping.create("D2", "ryl", 1, alpha=0.1, beta=0.01)
            >>> property_manager.damping.create("D3", "ryl", 0,
            ...     ksii=0.05, ksij=0.05, wi=1.0, wj=5.0)
        '''
        _supported_types = {"MODAL", "RYL"}
        type_key = type.upper()
        if type_key not in _supported_types:
            raise ValueError(
                f"未知阻尼类型: {type!r}，支持: {', '.join(sorted(_supported_types))}"
            )
        if type_key == "MODAL":
            return self.create_modal(name, *args, **kwargs)
        # type_key == "RYL"
        method = args[0] if args else kwargs.get("method")
        _supported_methods = {0: "根据公式计算因子", 1: "自定义因子"}
        if method not in _supported_methods:
            raise ValueError(
                f"type='ryl' 时必须指定 method: "
                f"{', '.join(f'{k}={v}' for k, v in sorted(_supported_methods.items()))}"
            )
        if args:
            args = args[1:]
        kwargs.pop("method", None)
        if method == 1:
            return self.create_rayleigh_custom(name, *args, **kwargs)
        return self.create_rayleigh_formula(name, *args, **kwargs)

    def create_modal(self, name: str, ksi: float) -> Damping:
        '''创建或修改振型阻尼

        Args:
            name (str): 阻尼模型的名称
            ksi (float): 振型阻尼数值

        Returns:
            创建的 Damping 对象

        Raises:
            RuntimeError: 创建失败时抛出
        '''
        ok, err = osis_damping_modal(name, "modal", ksi)
        if not ok:
            raise RuntimeError(f"创建振型阻尼 {name} 失败: {err}")
        return self.get(name)

    def create_rayleigh_custom(
        self, name: str, alpha: float, beta: float,
    ) -> Damping:
        '''创建或修改Rayleigh阻尼（自定义因子）

        Args:
            name (str): 阻尼模型的名称
            alpha (float): 质量因子
            beta (float): 刚度因子

        Returns:
            创建的 Damping 对象

        Raises:
            RuntimeError: 创建失败时抛出
        '''
        ok, err = osis_damping_rayleigh_custom(name, "ryl", 1, alpha, beta)
        if not ok:
            raise RuntimeError(f"创建Rayleigh阻尼 {name} 失败: {err}")
        return self.get(name)

    def create_rayleigh_formula(
        self,
        name: str,
        ksii: float, ksij: float,
        wi: float, wj: float,
    ) -> Damping:
        '''创建或修改Rayleigh阻尼（根据公式计算因子）

        Args:
            name (str): 阻尼模型的名称
            ksii (float): 阻尼比
            ksij (float): 阻尼比
            wi (float): 圆频率
            wj (float): 圆频率

        Returns:
            创建的 Damping 对象

        Raises:
            RuntimeError: 创建失败时抛出
        '''
        ok, err = osis_damping_rayleigh_formula(name, "ryl", 0, ksii, ksij, wi, wj)
        if not ok:
            raise RuntimeError(f"创建Rayleigh阻尼 {name} 失败: {err}")
        return self.get(name)

    def get_dependencies(self, name: str) -> dict[str, list]:
        '''查询阻尼模型被谁引用'''
        return get_references("Damping", name=name)

    def delete(self, name: str) -> None:
        '''删除阻尼模型

        Args:
            name (str): 阻尼模型的名称

        Raises:
            DependencyError: 存在依赖项时
            RuntimeError: 删除失败时抛出异常
        '''
        deps = self.get_dependencies(name)
        raise_if_occupied("Damping", deps, name=name)
        ok, err = osis_damping_del(name)
        if not ok:
            raise RuntimeError(f"删除阻尼模型 {name} 失败: {err}")

    def rename(self, old: str, new: str) -> None:
        '''修改阻尼模型名称。阻尼模型名称存在时，交换

        Args:
            old (str): 原阻尼名称
            new (str): 新阻尼名称

        Raises:
            RuntimeError: 重命名失败时抛出
        '''
        ok, err = osis_damping_mod(old, new)
        if not ok:
            raise RuntimeError(f"修改阻尼名称 {old} -> {new} 失败: {err}")

    def _load(self) -> list[Damping]:
        '''从服务端加载所有阻尼模型信息'''
        resp = osis_client("GetAllDampingInfo", {})
        if not resp['success']:
            raise RuntimeError(f"{resp['error']}")
        dampings = [Damping._from_dict(d) for d in resp.get("data", []) if "name" in d]
        return dampings

    def get(self, name: str | list[str]) -> Damping | list[Damping | None] | None:
        '''根据名称获取阻尼模型

        Args:
            name (str|list): 阻尼模型名称，支持单个名称或名称列表

        Returns:
            单个 Damping 对象或对象列表；不存在返回 None

        Raises:
            TypeError: 不支持的名称类型
            RuntimeError: 接口调用失败时抛出
        '''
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
        resp = osis_client("GetDampingInfoByNames", {"name": names})
        if not resp['success']:
            raise RuntimeError(f"{resp['error']}")
        dampings = [Damping._from_dict(d) if d else None for d in resp.get("data", [])]
        if len(dampings) == 0:
            return None
        elif len(dampings) == 1:
            return dampings[0]
        return dampings

    def all(self) -> list[Damping]:
        '''获取所有阻尼模型

        Returns:
            全部 Damping 对象列表
        '''
        return self._load()

    def clear(self)->None:
        '''清空所有阻尼模型'''
        try:
            [self.delete(d.name) for d in self.all()]
        except Exception as e:
            raise Exception(f"清空所有阻尼模型失败: {e}，被占用,无法删除")

    def count(self) -> int:
        '''获取阻尼模型数量

        Returns:
            阻尼模型数量
        '''
        objs = self.all()
        return len(objs)

    def __repr__(self) -> str:
        return "DampingManager()"

@dataclass(frozen=False)
class PuCurve:
    """荷载-位移曲线对象"""
    no: int
    name: str
    property_type: PropertyType
    curve_type: int          # 0=力, 1=力矩
    num: int
    displacement: list[float]
    force: list[float]
    related_element: list[int]
    related_boundary: list[int] = field(default_factory=list)  # C++ 侧尚未下发，先按接口契约留位
    @classmethod
    def _from_dict(cls, d: dict) -> "PuCurve":
        return cls(
            no=d.get("no"),
            name=d.get("name", ""),
            property_type=PropertyType.of(d.get("propertyType")),
            curve_type=d.get("curveType", 0),
            num=d.get("num", 0),
            displacement=list(d.get("displacement", [])),
            force=list(d.get("force", [])),
            related_element=list(d.get("relatedElement", [])),
            related_boundary=list(d.get("relatedBoundary") or []),
        )
    def __repr__(self) -> str:
        return f"PuCurve(no={self.no}, name={self.name!r}, type={self.curve_type})"

class PuCurveManager(BasicManager):
    '''荷载-位移曲线管理器'''
    _entity_class = PuCurve
    _entity_key_attr = "no"

    def create(
        self,
        no: int,
        name: str,
        curve_type: Literal[0, 1],
        num: int,
        *values: float,
    ) -> None:
        '''创建或修改荷载-位移曲线，荷载与位移需要唯一对应

        Args:
            no (int): 位移-力（矩）曲线编号
            name (str): 曲线名称
            curve_type (int): 曲线类型
                * 0 = 力
                * 1 = 力矩
            num (int): 曲线点数
            values (float): 按点交错排列，共 2*num 个：第1点的位移、力（矩），
                第2点的位移、力（矩）……即 ``create(1, "PU1", 0, 2, 0.0, 0.0, 0.02, 1000.0)``
                表示两点 ``(位移 0.0, 力 0.0)`` 与 ``(位移 0.02, 力 1000.0)``

        Raises:
            ValueError: 值的个数不等于 2*num 时
            RuntimeError: 创建失败时抛出
        '''
        if len(values) != 2 * num:
            raise ValueError(
                f"荷载-位移曲线 {no} 需要 2*num={2 * num} 个值（位移、力按点交错），"
                f"实际给了 {len(values)} 个"
            )
        ok, err = osis_pu_curve(no, name, curve_type, num, [float(x) for x in values])
        if not ok:
            raise RuntimeError(f"创建荷载-位移曲线 {no} 失败: {err}")

    def get_dependencies(self, no: int) -> dict[str, list]:
        '''查询荷载-位移曲线被谁引用'''
        return get_references("PUCurve", no=no)

    def delete(self, no: int) -> None:
        '''删除位移-内力曲线

        Args:
            no (int): 位移-力（矩）曲线编号

        Raises:
            DependencyError: 存在依赖项时
            RuntimeError: 删除失败时抛出异常
        '''
        deps = self.get_dependencies(no)
        raise_if_occupied("PUCurve", deps, no=no)
        ok, err = osis_pu_curve_del(no)
        if not ok:
            raise RuntimeError(f"删除荷载-位移曲线 {no} 失败: {err}")

    def renumber(self, old: int, new: int) -> None:
        '''修改荷载-位移曲线编号。曲线编号存在时，交换

        Args:
            old (int): 旧编号
            new (int): 新编号

        Raises:
            RuntimeError: 修改失败时抛出
        '''
        ok, err = osis_pu_curve_mod(old, new)
        if not ok:
            raise RuntimeError(f"修改荷载-位移曲线编号 {old} -> {new} 失败: {err}")

    def all(self) -> list[PuCurve]:
        '''获取全部荷载-位移曲线

        Returns:
            全部 PuCurve 对象列表

        Raises:
            RuntimeError: 接口调用失败时抛出
        '''
        resp = osis_client("GetAllPuCurveInfo", {})
        if not resp.get("success"):
            raise RuntimeError(resp.get("error", "GetAllPuCurveInfo 失败"))
        return [
            PuCurve._from_dict(d)
            for d in resp.get("data", [])
            if isinstance(d, dict) and "no" in d
        ]

    def get(self, no: int | list[int]) -> PuCurve | list[PuCurve | None] | None:
        '''根据编号获取荷载-位移曲线

        Args:
            no (int|list): 曲线编号或编号列表

        Returns:
            单个 PuCurve 对象或对象列表；不存在返回 None

        Raises:
            TypeError: 不支持的编号类型
            RuntimeError: 接口调用失败时抛出
        '''
        if isinstance(no, int):
            nos = [no]
        elif isinstance(no, list):
            nos = no
        else:
            raise TypeError(f"不支持的编号类型: {type(no)}")
        # batch 模式：返回延迟对象（零查询），访问真实属性时才物化
        lazy = self._batch_lazy(nos)
        if lazy is not None:
            return lazy
        resp = osis_client("GetPuCurveInfoByNos", {"no": nos})
        if not resp.get("success"):
            raise RuntimeError(resp.get("error", "GetPuCurveInfoByNos 失败"))
        curves = [
            PuCurve._from_dict(d) if isinstance(d, dict) and d.get("no") is not None else None
            for d in resp.get("data", [])
        ]
        if len(curves) == 0:
            return None
        if len(curves) == 1:
            return curves[0]
        return curves

    def clear(self) -> None:
        '''清空所有荷载-位移曲线'''
        try:
            [self.delete(c.no) for c in self.all()]
        except Exception as e:
            raise Exception(f"清空所有荷载-位移曲线失败: {e}，被占用,无法删除")

    def __repr__(self) -> str:
        return "PuCurveManager()"


# ──────────────────────────────────────────────
# 主管理器
# ──────────────────────────────────────────────


class PropertyManager:
    """属性管理器

    统一管理坐标系、收缩徐变、阻尼、荷载-位移曲线等属性。

    各子管理器通过属性访问：
        - coord:        坐标系管理器
        - creep_shrink: 收缩徐变管理器
        - damping:      阻尼管理器
        - pu_curve:     荷载-位移曲线管理器
        - strength_prog: 强度进展特性管理器
    """

    def __init__(self) -> None:
        self._coord = CoordinateManager()
        self._creep_shrink = CreepShrinkManager()
        self._damping = DampingManager()
        self._pu_curve = PuCurveManager()
        self._strength_prog = StrengthProgManager()

    @property
    def coord(self) -> CoordinateManager:
        """坐标系管理器"""
        return self._coord

    @property
    def creep_shrink(self) -> CreepShrinkManager:
        """收缩徐变管理器"""
        return self._creep_shrink

    @property
    def damping(self) -> DampingManager:
        """阻尼管理器"""
        return self._damping

    @property
    def pu_curve(self) -> PuCurveManager:
        """荷载-位移曲线管理器"""
        return self._pu_curve

    @property
    def strength_prog(self) -> StrengthProgManager:
        """强度进展特性管理器"""
        return self._strength_prog

    def assign_component_thickness(
        self,
        thickness: float,
        op: Literal["a", "s", "r"],
        *elems: str | int,
    ) -> None:
        '''分配或重置单个单元的理论厚度，用于定义收缩徐变特性

        Args:
            thickness (float): 构件理论厚度
            op (str): 操作
                * a = 添加，再次调用会覆盖旧参数
                * s = 替换
                * r = 移除
            *elems (str|int): 待分配单元的编号。定义、修改、删除 elem 支持的格式：*to*

        Examples:
            >>> assign_component_thickness(0.2, s, 1, 2, 3)     # 将 1 2 3号单元的厚度修改为 0.2

        Raises:
            RuntimeError: 分配失败时抛出
        '''
        ok, err = osis_assign_component_thickness(thickness, op, *elems)
        if not ok:
            raise RuntimeError(f"分配构件厚度失败: {err}")

    def count(self) -> dict[str, int]:
        '''统计各子管理器的对象数量

        Returns:
            dict: 包含各子管理器对象数量的字典
        '''
        return {
            # "coords": self._coord.count(),
            "creep_shrinks": self._creep_shrink.count(),
            "dampings": self._damping.count(),
            # "pu_curves": self._pu_curve.count(),
        }


    def clear(self)->None:
        '''清空所有属性对象（坐标系、收缩徐变、阻尼、荷载-位移曲线）'''
        self.coord.clear()
        self.creep_shrink.clear()
        self.damping.clear()
        self.pu_curve.clear()

    def __repr__(self) -> str:
        return "PropertyManager()"


# ──────────────────────────────────────────────
# 全局单例
# ──────────────────────────────────────────────

property_manager = PropertyManager()
