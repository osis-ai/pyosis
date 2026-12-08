"""动力分析管理器 - 统一管理荷载转换质量、模态分析和地震反应谱

设计理念：
- 隐藏 HTTP 接口细节，提供原生 Python 风格 API
- 支持荷载转换质量、自振模态分析、(地震)反应谱分析
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal, Any, Callable
from .load_to_mass import (
    osis_ltm_anal,
    osis_ltm_anal_del,
    osis_ltm_anal_mod,
    osis_ltm_anal_inc,
)
from .modal import osis_mod_opt
from .seismic import (
    osis_seis_rsp_spec_import,
    osis_seis_rsp_spec_code,
    osis_seis_rsp_spec_del,
    osis_seis_rsp_spec_mod,
    osis_rspec_anal,
    osis_rspec_anal_del,
    osis_rspec_anal_mod,
)
from .transient import (
    osis_transient_opt,
    osis_transient_opt_del,
    osis_time_tbl,
    osis_time_tbl_del,
    osis_time_tbl_mod,
    osis_impl_config,
    osis_impl_config_del,
    osis_impl_config_mod,
    osis_trans_anal,
    osis_trans_anal_mod,
    osis_trans_anal_del,
    osis_trans_anal_inc,
    osis_trans_output_node,
    osis_trans_output_beam_force,
    osis_trans_output_beam_stress,
    osis_trans_output_truss,
    osis_trans_output_link,
    osis_trans_output_del,
    osis_trans_output_mod,
)
from ..core.client import osis_client
from ..core.basic_manager import BasicManager
from ..core.dispatch import Dispatch, WithType, call as dispatch_call

@dataclass(frozen=False)
class LoadToMassLcPara:
  """荷载转换质量中的单个荷载工况参数"""
  load_case: str
  mass_factor: float
  g: float
  mass_dir: list[int] = field(default_factory=lambda: [1, 1, 1])  # [X, Y, Z]
  trans_node_force: bool = True   # transNForce
  trans_beam_force: bool = True   # transBForce
  trans_surface_force: bool = False  # transSForce
  @classmethod
  def _from_dict(cls, d: dict) -> LoadToMassLcPara:
      return cls(
          load_case=d.get("loadCase"),
          mass_factor=d.get("massFactor"),
          g=d.get("G"),
          mass_dir=list(d.get("massDir") or [1, 1, 1]),
          trans_node_force=bool(d.get("transNForce")),
          trans_beam_force=bool(d.get("transBForce")),
          trans_surface_force=bool(d.get("transSForce")),
      )
# ──────────────────────────────────────────────
# 管理类
# ──────────────────────────────────────────────
@dataclass(frozen=False)
class LoadToMass:
    name: str
    no: int
    analysis_type: int = 0
    ok: bool = False
    related_stages: list[int] = field(default_factory=list)
    lc_paras_count: int = 0
    lc_paras: list[LoadToMassLcPara] = field(default_factory=list)

    @classmethod
    def _from_dict(cls, d: dict) -> LoadToMass:
        return cls(
            name=d.get("name"),
            no=d.get("no"),
            analysis_type=d.get("analysisType", 0),
            ok=bool(d.get("ok")),
            related_stages=list(d.get("relatedStages") or []),
            lc_paras_count=d.get("lcParasCount", 0),
            lc_paras=[
                LoadToMassLcPara._from_dict(p)
                for p in (d.get("lcParas") or [])
                if isinstance(p, dict)
            ],
        )
    
    def add(
        self,
        lc_name: str,
        mass_factor: float,
        g: float,
        bx: Literal[0, 1] = 1,
        by: Literal[0, 1] = 1,
        bz: Literal[0, 1] = 1,
        bnf: Literal[0, 1] = 1,
        bbf: Literal[0, 1] = 1,
        bsf: Literal[0, 1] = 1,
    ) -> None:
        """添加荷载转换质量项。

        Args:
            lc_name: 荷载工况名称
            mass_factor: 质量系数
            g: 重力加速度值
            bx: 质量方向，0=不考虑X向，1=考虑X向
            by: 质量方向，0=不考虑Y向，1=考虑Y向
            bz: 质量方向，0=不考虑Z向，1=考虑Z向
            bnf: 0=不转换节点荷载，1=转换节点荷载
            bbf: 0=不转换梁荷载，1=转换梁荷载
            bsf: 0=不转换面荷载，1=转换面荷载

        Note:
            - 无论荷载工况是否被激活，均可转化为质量
        """
        ok, err = osis_ltm_anal_inc(
            self.name, "a", lc_name, mass_factor, g, bx, by, bz, bnf, bbf, bsf
        )
        if not ok:
            raise RuntimeError(f"添加荷载转换质量项 {lc_name} 到 {self.name} 失败: {err}")

    def remove(self, lc_name: str) -> None:
        """移除荷载转换质量项。

        Args:
            name: 荷载转换质量标识
            lc_name: 荷载工况名称
        """
        ok, err = osis_ltm_anal_inc(self.name, "r", lc_name, 0.0, 0.0)
        if not ok:
            raise RuntimeError(f"移除荷载转换质量项 {lc_name} 从 {self.name} 失败: {err}")

    def include(
        self,
        op: Literal["a", "r"],
        lc_name: str,
        mass_factor: float | None = None,
        g: float | None = None,
        bx: Literal[0, 1] = 1,
        by: Literal[0, 1] = 1,
        bz: Literal[0, 1] = 1,
        bnf: Literal[0, 1] = 1,
        bbf: Literal[0, 1] = 1,
        bsf: Literal[0, 1] = 1,
    ) -> None:
        """按命令流 OP 添加/移除荷载转换质量项。

        Args:
            op: "a"=添加，"r"=移除
            lc_name: 荷载工况名称
            mass_factor: 质量系数，op="a" 时必填
            g: 重力加速度值，op="a" 时必填
            bx/by/bz/bnf/bbf/bsf: 同 add
        """
        op_key = op.lower()
        if op_key == "a":
            if mass_factor is None or g is None:
                raise ValueError("添加荷载转换质量项须给出质量系数与重力加速度")
            self.add(lc_name, mass_factor, g, bx, by, bz, bnf, bbf, bsf)
            return
        if op_key == "r":
            self.remove(lc_name)
            return
        raise ValueError(f"未知操作: {op!r}，支持 a/r")

    def _sync_from_dict(self, d: dict) -> None:
        """用 dict 同步当前对象（内部使用）"""
        self.name = d.get("name")
        self.no = d.get("no")
        self.analysis_type = d.get("analysisType", 0)
        self.ok = bool(d.get("ok"))
        self.related_stages = list(d.get("relatedStages") or [])
        self.lc_paras_count = d.get("lcParasCount", 0)
        self.lc_paras = [
            LoadToMassLcPara._from_dict(p)
            for p in (d.get("lcParas") or [])
            if isinstance(p, dict)
        ]

    def _load(self) -> LoadToMass:
        """从服务端刷新当前荷载转换质量（含 lc_paras）"""
        resp = osis_client("GetLoadToMassInfoByNames", {"name": [self.name]})
        if not resp["success"]:
            raise RuntimeError(f"刷新荷载转换质量 {self.name} 失败: {resp['error']}")
        data = resp.get("data", [])
        if data and data[0]:
            self._sync_from_dict(data[0])
        else:
            self.lc_paras = []
            self.lc_paras_count = 0
        return self

    def get(self, lc_name: str) -> LoadToMassLcPara | None:
        """按荷载工况名获取单个 lc_para。

        Args:
            lc_name: 荷载工况名称

        Returns:
            对应的 LoadToMassLcPara 对象，找不到则返回 None
        """
        self._load()
        for p in self.lc_paras:
            if p.load_case == lc_name:
                return p
        return None

    def all(self) -> list[LoadToMassLcPara]:
        """获取当前荷载转换质量下的全部 lc_paras。"""
        self._load()
        return list(self.lc_paras)

    def clear(self) -> None:
        """清空当前荷载转换质量下的全部 lc_paras（对每个 lc_para 单独下发 ``r`` 操作）。"""
        self._load()
        for p in list(self.lc_paras):
            ok, err = osis_ltm_anal_inc(self.name, "r", p.load_case, 0.0, 0.0)
            if not ok:
                raise RuntimeError(
                    f"清空 lc_para {p.load_case!r} 从 {self.name} 失败: {err}"
                )
        self._load()

class LoadToMassManager(BasicManager):
    """荷载转换质量管理器
    统一管理荷载转换质量的创建、删除、修改和查询。

    """
    _entity_class = LoadToMass
    def __init__(self) -> None:
        ...
    def _load(self) -> list[LoadToMass]:
        """从服务端加载所有荷载转换质量信息"""
        resp = osis_client("GetAllLoadToMassInfo", {})
        if not resp['success']:
            raise RuntimeError(f"{resp['error']}")
        ltm = [LoadToMass._from_dict(d) for d in resp.get("data", [])]
        return ltm

    def get(self, name: str | list[str]) -> LoadToMass | list[LoadToMass | None] | None:
        """根据名称获取单个或多个荷载转换质量。

        Args:
            name: 荷载转换质量名称，支持单个名称或名称列表

        Returns:
            单个 LoadToMass 对象；如果传入列表则返回对象列表；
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
        resp = osis_client("GetLoadToMassInfoByNames", {"name": names})
        if not resp['success']:
            raise RuntimeError(f"{resp['error']}")
        ltm = [LoadToMass._from_dict(d) if d else None for d in resp.get("data", [])]
        if len(ltm) == 0:
            return None
        elif len(ltm) == 1:
            return ltm[0]
        return ltm

    def all(self) -> list[LoadToMass]:
        """获取所有荷载转换质量。

        Returns:
            全部 LoadToMass 对象列表
        """
        return self._load()

    def create(self, name: str) -> LoadToMass:
        """创建或修改荷载转换质量总体信息。

        对应底层 `osis_ltm_anal(strName: str)`。

        Args:
            name (str): 荷载转换质量标识名称

        Returns:
            tuple (bool, str): 返回一个元组，包含：
                - bool: 操作是否成功
                - str: 失败原因（如果操作失败）

        Raises:
            RuntimeError: 创建失败时抛出异常

        Note:
            - 无论荷载工况是否被激活，均可转化为质量
        """
        ok, err = osis_ltm_anal(name)
        if not ok:
            raise RuntimeError(f"创建荷载转换质量 {name} 失败: {err}")
        return self.get(name)

    def delete(self, name: str) -> None:
        """删除荷载转换质量。

        对应底层 `osis_ltm_anal_del(strName: str)`。

        Args:
            name (str): 荷载转换质量标识名称

        Returns:
            tuple (bool, str): 返回一个元组，包含：
                - bool: 操作是否成功
                - str: 失败原因（如果操作失败）

        Raises:
            RuntimeError: 删除失败时抛出异常
        """
        ok, err = osis_ltm_anal_del(name)
        if not ok:
            raise RuntimeError(f"删除荷载转换质量 {name} 失败: {err}")

    def clear(self)->None:
        """清空当前工程内的全部荷载转换质量，按依赖顺序逐个 ``delete``。"""
        try:
            [self.delete(ltm.name) for ltm in self.all()]
        except Exception as e:
            raise Exception(f"清空所有荷载转换质量失败: {e}，被占用,无法删除")

    def rename(self, old_name: str, new_name: str) -> None:
        """修改荷载转换质量名称。

        对应底层 `osis_ltm_anal_mod(old_name: str, new_name: str)`。

        Args:
            old_name (str): 旧名称
            new_name (str): 新名称

        Returns:
            tuple (bool, str): 返回一个元组，包含：
                - bool: 操作是否成功
                - str: 失败原因（如果操作失败）

        Raises:
            RuntimeError: 修改失败时抛出异常
        """
        ok, err = osis_ltm_anal_mod(old_name, new_name)
        if not ok:
            raise RuntimeError(f"修改荷载转换质量名称 {old_name} -> {new_name} 失败: {err}")

    def count(self) -> int:
        """获取荷载转换质量数量。

        Returns:
            荷载转换质量数量
        """
        return len(self.all())
    
    def __repr__(self):
        return "LoadToMassManager()"

class ModOptManager:
    """模态分析管理器"""
    def set_modal_opt(self, num: int = 1) -> None:
        """定义模态分析所需的特征值最大数目。

        Args:
            num: 需要计算的特征值最大数目，缺省值：1
        """
        ok, err = osis_mod_opt(num)
        if not ok:
            raise RuntimeError(f"设置模态分析选项失败: {err}")

@dataclass(frozen=False)
class SeisRspSpec:
    A: float #水平地震动峰值加速度系数
    Cd: float #阻尼调整系数
    Ci: float #重要性系数
    Cs: float #场地系数
    Smax: float #谱值上限
    Tg: float #特征周期
    Tmax: float #曲线计算最长周期
    analysisType: int #分析类型枚举
    bridgeType: int #桥梁类别枚举
    characPeriod: int #分区特征周期相关
    co: list[float] #规范系数向量
    code: int #采用的抗震规范类型
    curve: list[dict] #反应谱离散点
    dataType: int #谱数据类型枚举
    dataTypeName: str #数据类型名称
    deltaT: float #周期间隔
    directionHorizontal: bool #水平/竖向谱方向
    fortificationIntensity:int #设防烈度
    fortificationLevel: bool #设防水准
    g: float #重力加速度
    inputType: bool #输入类型开关
    isLongSpan: bool #是否大跨/特殊桥分类
    kind: str #规范生成谱
    ksi: float #阻尼比
    name: str #反应谱函数名称
    no: int #特性编号
    relatedAnalysis: list[str] #关联的分析工况名称列表
    relatedStages: list #关联的施工阶段编号列表
    site: int #场地类别

    @classmethod
    def _from_dict(cls, d: dict) -> SeisRspSpec:
        return cls(
            A=d.get("A"),
            Cd=d.get("Cd"),
            Ci=d.get("Ci"),
            Cs=d.get("Cs"),
            Smax=d.get("Smax"),
            Tg=d.get("Tg"),
            Tmax=d.get("Tmax"),
            analysisType=d.get("analysisType"),
            bridgeType=d.get("bridgeType"),
            characPeriod=d.get("characPeriod"),
            co=d.get("co"),
            code=d.get("code"),
            curve=d.get("curve"),
            dataType=d.get("dataType"),
            dataTypeName=d.get("dataTypeName"),
            deltaT=d.get("deltaT"),
            directionHorizontal=d.get("directionHorizontal"),
            fortificationIntensity=d.get("fortificationIntensity"),
            fortificationLevel=d.get("fortificationLevel"),
            g=d.get("g"),
            inputType=d.get("inputType"),
            isLongSpan=d.get("isLongSpan"),
            kind=d.get("kind"),
            ksi=d.get("ksi"),
            name=d.get("name"),
            no=d.get("no"),
            relatedAnalysis=d.get("relatedAnalysis"),
            relatedStages=d.get("relatedStages"),
            site=d.get("site"),
        )

class SeisRspSpecManager(BasicManager):
    """地震反应谱管理器
    统一管理地震反应谱的创建、删除、修改和查询。
    """
    _entity_class = SeisRspSpec
    def __init__(self):
        pass

    def _load(self) -> list[SeisRspSpec]:
        """从服务端加载所有地震反应谱信息"""
        resp = osis_client("GetAllSeisRspSpecInfo", {})
        if not resp['success']:
            raise RuntimeError(f"{resp['error']}")
        rsp = [SeisRspSpec._from_dict(d) for d in resp.get("data", [])]
        return rsp

    def get(self, name: str | list[str]) -> SeisRspSpec | list[SeisRspSpec | None] | None:
        """根据名称获取单个或多个地震反应谱。

        Args:
            name: 反应谱名称，支持单个名称或名称列表

        Returns:
            单个 SeisRspSpec 对象；如果传入列表则返回对象列表；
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
        resp = osis_client("GetSeisRspSpecByNames", {"name": names})
        if not resp['success']:
            raise RuntimeError(f"{resp['error']}")
        rsp = [SeisRspSpec._from_dict(d) if d else None for d in resp.get("data", [])]
        if len(rsp) == 0:
            return None
        elif len(rsp) == 1:
            return rsp[0]
        return rsp

    def all(self) -> list[SeisRspSpec]:
        """获取所有地震反应谱。

        Returns:
            全部 SeisRspSpec 对象列表
        """
        return self._load()

    def create(
        self,
        name: str,
        spec_type: Literal["N", "A", "V", "D"],
        g: float,
        input_type: int | str,
        *args: Any,
        **kwargs: Any,
    ) -> SeisRspSpec:
        """创建地震反应谱（便捷入口，内部转发到对应 create_* 方法）

        位置参顺序: name, spec_type, g, input_type, *create_* 剩余位置参
        路由基于底层 inputType 能接受的值：

            * 0 → create_import
            * 1 → create_code

        Args:
            name: 反应谱名称
            spec_type: 谱类型
            g: 输入g值
            input_type: 输入类型
            *args: input_type=0 时按命令流字段序传 num, T_i, S_i, ...（也接受直接传
                [(T, S), ...] 数据列表）；input_type=1 时按位置传给 create_code
            **kwargs: 按关键字传给对应 create_* 的参数

        Raises:
            ValueError: 未知 input_type
            RuntimeError: 创建失败

        Examples:
            >>> data = [(0.1, 0.5), (0.2, 0.8)]
            >>> dynamic_manager.seismic.create("RS1", "A", 9.806, 0, 2, 0.1, 0.5, 0.2, 0.8)
            >>> dynamic_manager.seismic.create("RS1", "A", 9.806, 0, data)
            >>> dynamic_manager.seismic.create("RS2", "N", 9.806, 1,
            ...     code="JTGT_2231_01_2020", bridge_type="A", site=2)
        """
        _creator: dict[Literal[0, 1], Callable[..., SeisRspSpec]] = {
            0: self.create_import,
            1: self.create_code,
        }
        if isinstance(input_type, str):
            it = int(input_type)
        else:
            it = input_type
        if it not in (0, 1):
            raise ValueError(
                f"未知 input_type: {input_type!r}，支持: 0=导入, 1=按规范生成"
            )
        if it == 0:
            # 命令流：Name, type, g, inputType, num, T_i, S_i, ...
            # create_import：Name, type, g, spectrum_data, n_num
            if not args:
                return self.create_import(name, spec_type, g)
            if isinstance(args[0], (list, tuple)):
                # 直接调用：create(..., 0, [(T, S), ...])
                return self.create_import(name, spec_type, g, args[0], *args[1:])
            num, spectrum = args[0], list(args[1:])
            if len(spectrum) == 1 and isinstance(spectrum[0], (list, tuple)):
                spectrum = spectrum[0]
            return self.create_import(name, spec_type, g, spectrum, num)
        return _creator[it](name, spec_type, g, *args, **kwargs)

    def create_import(
        self,
        name: str,
        spec_type: Literal["N", "A", "V", "D"] = "A",
        g: float = 9.806,
        spectrum_data: list[tuple[float, float]] | list[float] = (),
        n_num: int | None = None,
    ) -> SeisRspSpec:
        """创建导入类型地震反应谱

        对应底层 osis_seis_rsp_spec_import(strName, strType, dG, inputType, nNum, spectrum_data)，
        其中 inputType 固定为 0。

        Args:
            name: 反应谱名称
            spec_type: 谱类型，N=无量纲加速度谱，A=加速度谱，V=速度谱，D=位移谱
            g: 输入g值
            spectrum_data: 反应谱数据，可为 (周期, 谱值) 元组列表或扁平列表
            n_num: 点数，为 None 时自动从 spectrum_data 推断
        """
        if spectrum_data and isinstance(spectrum_data[0], tuple):
            if n_num is None:
                n_num = len(spectrum_data)
            flat = [v for pair in spectrum_data for v in pair]
        else:
            flat = list(spectrum_data)
            if n_num is None:
                n_num = len(flat) // 2
        ok, err = osis_seis_rsp_spec_import(
            name, spec_type, g, 0, n_num, flat
        )
        if not ok:
            raise RuntimeError(f"创建地震反应谱 {name} 失败: {err}")
        return self.get(name)

    def create_code(
        self,
        name: str,
        spec_type: Literal["N", "A", "V", "D"] = "A",
        g: float = 9.806,
        code: str = "JTGT_2231_01_2020",
        bridge_type: Literal["A", "B", "C", "D"] = "A",
        is_long_span: Literal[0, 1] = 0,
        level: Literal[0, 1] = 0,
        intensity: float = 0.2,
        site: Literal[0, 1, 2, 3, 4] = 2,
        direction: Literal[0, 1] = 0,
        period: float = 0.35,
        ksi: float = 0.05,
        t: float = 6.0,
        delta_t: float = 0.01,
    ) -> SeisRspSpec:
        """创建按规范生成类型地震反应谱

        Args:
            name: 反应谱名称
            spec_type: 谱类型，N=无量纲加速度谱，A=加速度谱，V=速度谱，D=位移谱
            g: 输入g值
            code: 规范名称，如 "JTGT_2231_01_2020"
            bridge_type: 桥梁类别，A/B/C/D
            is_long_span: 0=非高速公路和一级公路上的B类大桥特大桥，1=高速公路和一级公路上的B类大桥特大桥
            level: 设防水准，0=E1，1=E2
            intensity: 设防烈度
            site: 场地类型，0=I0, 1=I1, 2=Ⅱ, 3=Ⅲ, 4=Ⅳ
            direction: 方向，0=水平，1=竖直
            period: 分区特征周期
            ksi: 阻尼比
            t: 最长周期
            delta_t: 周期间隔
        """
        ok, err = osis_seis_rsp_spec_code(
            name, spec_type, g, 1,
            code, bridge_type, is_long_span, level, intensity,
            site, direction, period, ksi, t, delta_t
        )
        if not ok:
            raise RuntimeError(f"创建规范地震反应谱 {name} 失败: {err}")
        return self.get(name)

    def delete(self, name: str) -> None:
        """删除地震反应谱。

        Args:
            name: 反应谱名称
        """
        ok, err = osis_seis_rsp_spec_del(name)
        if not ok:
            raise RuntimeError(f"删除地震反应谱 {name} 失败: {err}")

    def rename(self, old_name: str, new_name: str) -> None:
        """修改地震反应谱名称。

        对应底层 `osis_seis_rsp_spec_mod(old_name: str, new_name: str)`。

        Args:
            old_name (str): 旧名称
            new_name (str): 新名称

        Returns:
            tuple (bool, str): 返回一个元组，包含：
                - bool: 操作是否成功
                - str: 失败原因（如果操作失败）

        Raises:
            RuntimeError: 修改失败时抛出异常
        """
        ok, err = osis_seis_rsp_spec_mod(old_name, new_name)
        if not ok:
            raise RuntimeError(f"修改地震反应谱名称 {old_name} -> {new_name} 失败: {err}")

    def clear(self) -> None:
        """清空所有地震反应谱。"""
        try:
            [self.delete(srs.name) for srs in self.all()]
        except Exception as e:
            raise Exception(f"清空所有地震反应谱失败: {e}，被占用,无法删除")

    def count(self) -> int:
        """获取地震反应谱数量。

        Returns:
            地震反应谱数量
        """
        return len(self.all())
    
    def __repr__(self):
        return "SeisRspSpecManager()"
    
@dataclass(frozen=False)
class RspecAnal:
    analysisType: int #分析类型枚举
    angle: float #水平地震动的入射角度，单位为度（°）
    cmb: int #振型组合方法枚举值
    cmbName: str #组合方法名称
    damping: str #阻尼模型名称
    directionHorizontal: bool #水平/竖向谱方向开关
    interpolateLinear: bool #谱荷载插值方法开关
    modalNum: int #组合的模态数量
    name: str #工况名称
    no: int #特性编号
    relatedStages: list[int] #关联的施工阶段编号列表
    scalar: float #工况缩放系数
    seisSpec: str #反应谱荷载名称，关联的地震反应谱
    
    @classmethod
    def _from_dict(cls, d: dict) -> RspecAnal:
        return cls(
            analysisType=d.get("analysisType"),
            angle=d.get("angle"),
            cmb=d.get("cmb"),
            cmbName=d.get("cmbName"),
            damping=d.get("damping"),
            directionHorizontal=d.get("directionHorizontal"),
            interpolateLinear=d.get("interpolateLinear"),
            modalNum=d.get("modalNum"),
            name=d.get("name"),
            no=d.get("no"),
            relatedStages=d.get("relatedStages"),
            scalar=d.get("scalar"),
            seisSpec=d.get("seisSpec"),
        )

class RspecAnalManager(BasicManager):
    """反应谱工况管理器
    统一管理反应谱工况的创建、删除、修改和查询。
    """
    _entity_class = RspecAnal
    def __init__(self):
        ...

    def _load(self) -> list[RspecAnal]:
        """从服务端加载所有反应谱工况信息"""
        resp = osis_client("GetAllRespSpecInfo", {})
        if not resp['success']:
            raise RuntimeError(f"{resp['error']}")
        rsp = [RspecAnal._from_dict(d) for d in resp.get("data", [])]
        return rsp

    def get(self, name: str | list[str]) -> RspecAnal | list[RspecAnal | None] | None:
        """根据名称获取反应谱工况"""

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
        resp = osis_client("GetRespSpecInfoByNames", {"name": names})
        if not resp['success']:
            raise RuntimeError(f"{resp['error']}")
        rsp = [RspecAnal._from_dict(d) if d else None for d in resp.get("data", [])]
        if len(rsp) == 0:
            return None
        elif len(rsp) == 1:
            return rsp[0]
        return rsp

    def all(self) -> list[RspecAnal]:
        """获取所有反应谱工况"""
        return self._load()

    def create(
        self,
        name: str,
        direction: Literal[1, 0] = 1,
        angle: float = 0.0,
        scalar: float = 1.0,
        spectrum: str = "",
        interpolated: Literal[1, 0] = 1,
        cmb: Literal["SRSS", "CQC"] = "CQC",
        damping_name: str = "",
        num: int = 1,
    ) -> RspecAnal:
        """定义或修改反应谱工况。

        Args:
            name: 工况名称
            spectrum: 反应谱荷载名称
            direction: 方向，1=水平，0=竖向
            angle: 水平地震动的入射角度，单位为度（°）
            scalar: 工况缩放系数
            interpolated: 谱荷载插值方法，1=线性，0=对数
            cmb: 结构振型响应的组合方法，SRSS/CQC
            damping_name: 阻尼模型名称
            num: 组合的模态数量
        """
        ok, err = osis_rspec_anal(
            name, direction, angle, scalar, spectrum,
            interpolated, cmb, damping_name, num
        )
        if not ok:
            raise RuntimeError(f"创建反应谱工况 {name} 失败: {err}")
        return self.get(name)

    def delete(self, name: str) -> None:
        """删除反应谱工况。

        Args:
            name: 工况名称
        """
        ok, err = osis_rspec_anal_del(name)
        if not ok:
            raise RuntimeError(f"删除反应谱工况 {name} 失败: {err}")

    def rename(self, old_name: str, new_name: str) -> None:
        """修改反应谱工况名称。

        对应底层 `osis_rspec_anal_mod(old_name: str, new_name: str)`。

        Args:
            old_name (str): 旧名称
            new_name (str): 新名称

        Returns:
            tuple (bool, str): 返回一个元组，包含：
                - bool: 操作是否成功
                - str: 失败原因（如果操作失败）

        Raises:
            RuntimeError: 修改失败时抛出异常
        """
        ok, err = osis_rspec_anal_mod(old_name, new_name)
        if not ok:
            raise RuntimeError(f"修改反应谱工况名称 {old_name} -> {new_name} 失败: {err}")

    def clear(self)->None:
        """清空所有反应谱。

        注：基础实现仅删除当前 Response Spectrum 工况集合。
        """
        try:
            [self.delete(rspec.name) for rspec in self.all()]
        except Exception as e:
            raise Exception(f"清空所有反应谱失败: {e}，被占用,无法删除")

    def count(self) -> int:
        """获取反应谱工况数量。

        Returns:
            反应谱工况数量
        """
        return len(self.all())
    
    def __repr__(self):
        return "RspecAnalManager()"

class TransientOptManager:
    """瞬态分析整体控制选项管理器（TransientOpt 命令族）"""

    def create(
        self,
        inelastic_hinge_output: int = 0,
        fiber_section_output: int = 0,
        energy_result: int = 0,
        viscous_damper: int = 0,
        viscoelastic_damper: int = 0,
    ) -> None:
        '''定义或修改瞬态分析整体控制选项

        Args:
            inelastic_hinge_output: 非弹性铰输出，0/1/2
            fiber_section_output: 纤维截面输出，0/1/2
            energy_result: 是否输出能量结果，0 = 不输出，1 = 输出
            viscous_damper: 粘滞阻尼器结果，0 = 不输出，1 = 输出
            viscoelastic_damper: 粘弹性阻尼器结果，0 = 不输出，1 = 输出

        Raises:
            RuntimeError: 创建失败时抛出
        '''
        ok, err = osis_transient_opt(
            inelastic_hinge_output, fiber_section_output, energy_result,
            viscous_damper, viscoelastic_damper,
        )
        if not ok:
            raise RuntimeError(f"设置瞬态分析控制选项失败: {err}")

    def delete(self) -> None:
        '''删除瞬态分析整体控制选项'''
        ok, err = osis_transient_opt_del()
        if not ok:
            raise RuntimeError(f"删除瞬态分析控制选项失败: {err}")

    def __repr__(self) -> str:
        return "TransientOptManager()"


class TimeTableManager:
    """时程函数表管理器（TimeTbl 命令族）"""

    def create(
        self,
        index: str,
        data_type: Literal["NACC", "ACC", "FORCE", "MOMENT"],
        is_scalar: int,
        val: float,
        g: float,
        *pairs: float,
    ) -> None:
        '''定义或修改时程函数表

        Args:
            index: 时程函数表名称
            data_type: NACC / ACC / FORCE / MOMENT
            is_scalar: 0 = 使用缩放系数，1 = 指定最大加速度值
            val: IsScalar = 0 时为缩放系数；IsScalar = 1 时为最大加速度值
            g: 重力加速度
            *pairs: 时刻、值交替展开

        Raises:
            RuntimeError: 创建失败时抛出
        '''
        ok, err = osis_time_tbl(index, data_type, is_scalar, val, g, *pairs)
        if not ok:
            raise RuntimeError(f"创建时程函数表 {index} 失败: {err}")

    def delete(self, index: str) -> None:
        '''删除时程函数表'''
        ok, err = osis_time_tbl_del(index)
        if not ok:
            raise RuntimeError(f"删除时程函数表 {index} 失败: {err}")

    def rename(self, old_index: str, new_index: str) -> None:
        '''修改时程函数表名称'''
        ok, err = osis_time_tbl_mod(old_index, new_index)
        if not ok:
            raise RuntimeError(
                f"修改时程函数表名称 {old_index} -> {new_index} 失败: {err}"
            )

    def __repr__(self) -> str:
        return "TimeTableManager()"


class ImplConfigManager:
    """隐式时间积分选项管理器（ImplConfig 命令族）"""

    def create(
        self,
        index: str,
        is_linear: int,
        anal_type: Literal["MS", "DI"],
        analysed_duration: float,
        analysed_time_step: float,
        steps_output: int,
        damping_model: str,
        integrator_type: Literal["NEWMARK"],
        *integrator_paras: float,
    ) -> None:
        '''定义或修改隐式时间积分选项

        Args:
            index: 选项名称
            is_linear: 0 = 非线性计算，1 = 线性计算
            anal_type: MS = 模态叠加，DI = 直接积分
            analysed_duration: 分析时长
            analysed_time_step: 分析步长
            steps_output: 输出步数
            damping_model: 阻尼模型索引
            integrator_type: 积分类型，NEWMARK
            *integrator_paras: 模态叠加给 1 个模态数；线性给 gamma、beta；
                非线性再跟其余 10 个参数

        Raises:
            RuntimeError: 创建失败时抛出
        '''
        ok, err = osis_impl_config(
            index, is_linear, anal_type, analysed_duration, analysed_time_step,
            steps_output, damping_model, integrator_type, *integrator_paras,
        )
        if not ok:
            raise RuntimeError(f"创建隐式时间积分选项 {index} 失败: {err}")

    def delete(self, index: str) -> None:
        '''删除隐式时间积分选项'''
        ok, err = osis_impl_config_del(index)
        if not ok:
            raise RuntimeError(f"删除隐式时间积分选项 {index} 失败: {err}")

    def rename(self, old_index: str, new_index: str) -> None:
        '''修改隐式时间积分选项名称'''
        ok, err = osis_impl_config_mod(old_index, new_index)
        if not ok:
            raise RuntimeError(
                f"修改隐式时间积分选项名称 {old_index} -> {new_index} 失败: {err}"
            )

    def __repr__(self) -> str:
        return "ImplConfigManager()"


class TransientManager:
    """瞬态分析工况管理器（TransAnal 命令族）"""

    def create(
        self,
        index: str,
        transient_anal_config: str,
        factor: float | None = None,
        prompt: str | None = None,
    ) -> None:
        '''定义或修改瞬态分析工况

        Args:
            index: 工况名称
            transient_anal_config: 瞬态分析选项名称（ImplConfig 定义）
            factor: 激励缩放系数，可缺省，引擎缺省为 1.0
            prompt: 工况描述，可缺省

        Raises:
            RuntimeError: 创建失败时抛出
        '''
        ok, err = osis_trans_anal(index, transient_anal_config, factor, prompt)
        if not ok:
            raise RuntimeError(f"创建瞬态分析工况 {index} 失败: {err}")

    def delete(self, index: str) -> None:
        '''删除瞬态分析工况'''
        ok, err = osis_trans_anal_del(index)
        if not ok:
            raise RuntimeError(f"删除瞬态分析工况 {index} 失败: {err}")

    def rename(self, old_index: str, new_index: str) -> None:
        '''修改瞬态分析工况名称'''
        ok, err = osis_trans_anal_mod(old_index, new_index)
        if not ok:
            raise RuntimeError(
                f"修改瞬态分析工况名称 {old_index} -> {new_index} 失败: {err}"
            )

    def include(self, index: str, op: Literal["a", "r", "s"], node_i: int,
                *fields: Any) -> None:
        '''添加、移除或替换工况中节点上的激励

        Args:
            index: 工况名称
            op: a = 添加，r = 移除，s = 替换
            node_i: 节点编号
            *fields: 与命令流一致的剩余字段；op = r 时为空

        Raises:
            RuntimeError: 操作失败时抛出
        '''
        ok, err = osis_trans_anal_inc(index, op, node_i, *fields)
        if not ok:
            raise RuntimeError(
                f"瞬态分析工况 {index} 的节点 {node_i} 激励操作失败: {err}"
            )

    def __repr__(self) -> str:
        return "TransientManager()"


class TransOutputManager:
    """时程输出配置管理器（TransOutput 命令族）

    命令流的字段随 ResultType 变化，create 按 :attr:`CREATORS` 分发到五种形式；
    BEAM 再按 SubType 分内力 / 应力两种字段形态。
    """

    #: ResultType → 创建方法；BEAM 再按命令流的 SubType 字段分两种形态
    CREATORS: dict[str, Any] = {
        "U": WithType("create_node_output"),
        "V": WithType("create_node_output"),
        "A": WithType("create_node_output"),
        "BEAM": Dispatch(
            "sub_type",
            {
                "1": WithType("create_beam_stress_output"),
                "*": WithType("create_beam_force_output"),
            },
        ),
        "TRUSS": WithType("create_truss_output"),
        "LINK": WithType("create_link_output"),
    }

    def create(
        self,
        index: str,
        e_type: int,
        result_type: str,
        *fields: Any,
    ) -> None:
        '''创建或修改时程输出配置

        Args:
            index: 结果名称
            e_type: 0 = 图形函数；当前仅允许 0
            result_type: U/V/A、BEAM、TRUSS、LINK
            *fields: 其余字段，与命令流一一对应

        Raises:
            ValueError: 未知 ResultType
            RuntimeError: 创建失败时抛出
        '''
        dispatch_call(
            self, self.CREATORS, result_type, *fields,
            ctx=(index, e_type), field="result_type",
        )

    def create_node_output(
        self,
        index: str,
        e_type: int,
        result_type: Literal["U", "V", "A"],
        entity: str,
        ref_pt: str,
        comp: str,
        anal_lc: str,
    ) -> None:
        '''节点位移 / 速度 / 加速度时程输出（ResultType = U / V / A）'''
        ok, err = osis_trans_output_node(
            index, e_type, result_type, entity, ref_pt, comp, anal_lc
        )
        if not ok:
            raise RuntimeError(f"创建时程输出配置 {index} ({result_type}) 失败: {err}")

    def create_beam_force_output(
        self,
        index: str,
        e_type: int,
        sub_type: int = 0,
        entity: str = "",
        node: str = "",
        comp: str = "",
        anal_lc: str = "",
    ) -> None:
        '''梁单元内力时程输出（ResultType = BEAM，SubType ≠ 1）'''
        ok, err = osis_trans_output_beam_force(
            index, e_type, "BEAM", sub_type, entity, node, comp, anal_lc
        )
        if not ok:
            raise RuntimeError(f"创建时程输出配置 {index} (BEAM) 失败: {err}")

    def create_beam_stress_output(
        self,
        index: str,
        e_type: int,
        sub_type: int = 1,
        entity: str = "",
        node: str = "",
        stress_pt: str = "",
        comp: str = "",
        anal_lc: str = "",
    ) -> None:
        '''梁单元应力时程输出（ResultType = BEAM，SubType = 1）'''
        ok, err = osis_trans_output_beam_stress(
            index, e_type, "BEAM", sub_type, entity, node,
            stress_pt, comp, anal_lc,
        )
        if not ok:
            raise RuntimeError(f"创建时程输出配置 {index} (BEAM) 失败: {err}")

    def create_truss_output(
        self,
        index: str,
        e_type: int,
        result_type: Literal["TRUSS"] = "TRUSS",
        sub_type: int = 0,
        entity: str = "",
        anal_lc: str = "",
    ) -> None:
        '''桁架单元时程输出（ResultType = TRUSS）'''
        ok, err = osis_trans_output_truss(
            index, e_type, result_type, sub_type, entity, anal_lc
        )
        if not ok:
            raise RuntimeError(f"创建时程输出配置 {index} ({result_type}) 失败: {err}")

    def create_link_output(
        self,
        index: str,
        e_type: int,
        result_type: Literal["LINK"] = "LINK",
        link_type: str = "",
        entity: str = "",
        comp: str = "",
        anal_lc: str = "",
    ) -> None:
        '''连接单元时程输出（ResultType = LINK）'''
        ok, err = osis_trans_output_link(
            index, e_type, result_type, link_type, entity, comp, anal_lc
        )
        if not ok:
            raise RuntimeError(f"创建时程输出配置 {index} ({result_type}) 失败: {err}")

    def delete(self, index: str) -> None:
        '''删除时程输出配置'''
        ok, err = osis_trans_output_del(index)
        if not ok:
            raise RuntimeError(f"删除时程输出配置 {index} 失败: {err}")

    def rename(self, old_index: str, new_index: str) -> None:
        '''修改时程输出配置名称'''
        ok, err = osis_trans_output_mod(old_index, new_index)
        if not ok:
            raise RuntimeError(
                f"修改时程输出配置名称 {old_index} -> {new_index} 失败: {err}"
            )

    def __repr__(self) -> str:
        return "TransOutputManager()"


class DynamicManager:
    """动力分析管理器

    统一管理荷载转换质量、自振模态分析和地震反应谱分析。

    用法:
    >>> from pyosis.dynamic import dynamic_manager
    >>> # 荷载转换质量
    >>> ltm = dynamic_manager.load_to_mass.create("LTM1")
    >>> ltm.add("D", 1.0, 9.806)
    >>> # 模态分析
    >>> dynamic_manager.modal.set_modal_opt(10)
    >>> # 地震反应谱（导入型）
    >>> data = [(0.1, 0.5), (0.2, 0.8)]
    >>> dynamic_manager.seismic.create("RS1", "A", 9.806, 0, data)
    >>> # 反应谱工况
    >>> dynamic_manager.response_spectrum.create("RA1", "RS1", num=10)
    """

    def __init__(self) -> None:
        self._load_to_mass = LoadToMassManager()
        self._modal = ModOptManager()
        self._seismic = SeisRspSpecManager()
        self._response_spectrum = RspecAnalManager()
        self._transient_opt = TransientOptManager()
        self._time_table = TimeTableManager()
        self._impl_config = ImplConfigManager()
        self._transient = TransientManager()
        self._trans_output = TransOutputManager()

    @property
    def load_to_mass(self)-> LoadToMassManager:
        return self._load_to_mass

    @property
    def modal(self) -> ModOptManager:
        return self._modal

    @property
    def seismic(self) -> SeisRspSpecManager:
        return self._seismic

    @property
    def response_spectrum(self) -> RspecAnalManager:
        return self._response_spectrum

    @property
    def transient_opt(self) -> TransientOptManager:
        """瞬态分析整体控制选项（TransientOpt 命令族）"""
        return self._transient_opt

    @property
    def time_table(self) -> TimeTableManager:
        """时程函数表（TimeTbl 命令族）"""
        return self._time_table

    @property
    def impl_config(self) -> ImplConfigManager:
        """隐式时间积分选项（ImplConfig 命令族）"""
        return self._impl_config

    @property
    def transient(self) -> TransientManager:
        """瞬态分析工况（TransAnal 命令族）"""
        return self._transient

    @property
    def trans_output(self) -> TransOutputManager:
        """时程输出配置（TransOutput 命令族）"""
        return self._trans_output
    
    def count(self) -> dict:
        """统计当前工程中荷载转换质量、地震反应谱、反应谱工况的数量。

        Returns:
            dict: 包含 load_to_masses、seismic、response_spectrum 三项计数的字典
        """
        return {
            "load_to_masses": self._load_to_mass.count(),
            # "modal": self._modal.count(),
            "seismic": self._seismic.count(),
            "response_spectrum": self.response_spectrum.count(),
        }

    def __repr__(self):
        return "DynamicManager()"

    def clear(self)->None:
        """清空当前工程内的全部动力分析相关对象（荷载转换质量、地震反应谱、反应谱工况）。

        按依赖顺序调用各子管理器的 ``clear`` 实现。
        """
        self.load_to_mass.clear()
        self._seismic.clear()
        self.response_spectrum.clear()

# ──────────────────────────────────────────────
# 全局单例
# ──────────────────────────────────────────────

dynamic_manager = DynamicManager()
