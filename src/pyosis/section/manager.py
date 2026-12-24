"""截面管理器 - 统一管理截面的增删改查

设计理念：
- 隐藏 HTTP 接口细节，提供原生 Python 风格 API
- 返回数据类对象而非 HTTP 元组
- Section 基类与 HTTP 接口字段一一对应
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Any, ClassVar

from . import osis_section_numerical
from ..core import get_references, raise_if_occupied
from ..core.client import osis_client
from ..core.basic_manager import BasicManager
from .composite import (
    osis_section_composite_steel_i,
    osis_section_composite_steel_trough,
    osis_section_composite_steel_box,
    osis_section_composite_custom,
    osis_section_part_polygon,
    osis_section_part_line,
)
from .common import (
    osis_section_Lshape,
    osis_section_circle,
    osis_section_Tshape,
    osis_section_Ishape,
    osis_section_smallbox,
    osis_section_rect,
    osis_section_hollowslab,
    osis_section_rounded_end,
    osis_section_conventionalbox,
    osis_section_streamed_box,
    osis_section_double_side_box,
    osis_section_ribbed_slab,
    osis_section_TGirder,
    osis_section_custom,
)
from .steel import (
    osis_section_steel_i,
    osis_section_steel_box,
    osis_section_steel_box_three_cell,
    osis_section_steel_box_itf,
    osis_section_steel_canti_box,
    osis_section_steel_canti_box_ibf,
    osis_section_steel_custom,
    osis_section_steel_custom_plate,
    osis_steel_plate,
    osis_steel_plate_detail,
    osis_steel_plate_del,
    osis_rib_layout_c,
    osis_rib_layout_c_del,
)
from .shaped_steel import (
    osis_section_shaped_steel_l,
    osis_section_shaped_steel_l_catalog,
    osis_section_shaped_steel_c,
    osis_section_shaped_steel_c_catalog,
    osis_section_shaped_steel_i,
    osis_section_shaped_steel_i_catalog,
    osis_section_shaped_steel_t,
    osis_section_shaped_steel_t_catalog,
    osis_section_shaped_steel_box,
    osis_section_shaped_steel_box_catalog,
    osis_section_shaped_steel_cc,
    osis_section_shaped_steel_cc_catalog,
    osis_section_shaped_steel_circular_hollow,
    osis_section_shaped_steel_circular_hollow_catalog,
    osis_section_shaped_steel_z,
    osis_section_shaped_steel_z_catalog,
    osis_section_shaped_steel_bu_double_angle_1,
    osis_section_shaped_steel_bu_double_angle_1_catalog,
    osis_section_shaped_steel_bu_double_angle_2,
    osis_section_shaped_steel_bu_double_angle_2_catalog,
    osis_section_shaped_steel_bu_double_c,
    osis_section_shaped_steel_bu_double_c_catalog,
    osis_section_shaped_steel_bu_double_h,
    osis_section_shaped_steel_bu_double_h_catalog,
    osis_section_shaped_steel_bu_double_cweb_1,
    osis_section_shaped_steel_bu_double_cweb_1_catalog,
    osis_section_shaped_steel_bu_double_cweb_2,
    osis_section_shaped_steel_bu_double_cweb_2_catalog,
    osis_section_shaped_steel_bu_h_with_plates,
    osis_section_shaped_steel_bu_h_with_plates_catalog,
)
from .param import (
    osis_section_offset,
    osis_section_mesh,
    osis_section_mat,
    osis_section_del,
    osis_section_mod,
    osis_stress_point,
    osis_sec_prop_mod,
    osis_section_prop_factor,
    osis_export_section_pic,
)
from .rebar import (
    osis_rebar_l_point,
    osis_rebar_l_line_a,
    osis_rebar_l_line_b,
    osis_rebar_l_del,
    osis_rebar_s_bent_up,
    osis_rebar_s_shear_stirrup,
    osis_rebar_s_web_vertical,
    osis_rebar_s_torsional_stirrup,
    osis_rebar_s_del, osis_rebar_l_circle,
)
from .rib import (
    osis_rib_flat,
    osis_rib_t,
    osis_rib_u,
    osis_rib_l,
    osis_rib_mod,
    osis_rib_del,
    osis_rib_layout,
    osis_rib_layout_del,
    osis_clear_section_rib,
)
from ..core.enums import (
    SectionType,
    SectionOffsetY,
    SectionOffsetZ,
    FillingType,
    section_type_name,
    filling_type_name,
)
from ..core.normalize import as_no, as_name
from ..core.dispatch import Dispatch, WithType, call as dispatch_call, table as dispatch_table

# 型钢截面类型 → 方法名主干；手动/选型两个方法由 create 按命令流的 UseCatalog
# 字段选择（create_shaped_steel_<主干>_manual / _catalog）。
_SHAPED_STEEL_TYPES = {
    "STEELL": "create_shaped_steel_l",
    "STEELC": "create_shaped_steel_c",
    "STEELI": "create_shaped_steel_i",
    "STEELT": "create_shaped_steel_t",
    "STEELBOX": "create_shaped_steel_box",
    "STEELCC": "create_shaped_steel_cc",
    "STEELCIRCULARHOLLOW": "create_shaped_steel_circular_hollow",
    "STEELZ": "create_shaped_steel_z",
    "BUDOUBLEANGLE1": "create_shaped_steel_bu_double_angle_1",
    "BUDOUBLEANGLE2": "create_shaped_steel_bu_double_angle_2",
    "BUDOUBLEC": "create_shaped_steel_bu_double_c",
    "BUDOUBLEH": "create_shaped_steel_bu_double_h",
    "BUDOUBLECWEB1": "create_shaped_steel_bu_double_cweb_1",
    "BUDOUBLECWEB2": "create_shaped_steel_bu_double_cweb_2",
    "BUHWITHPLATES": "create_shaped_steel_bu_h_with_plates",
}

# 型钢截面的手动/选型字段顺序不再单独维护：create 按命令流的 UseCatalog 字段
# 选 create_shaped_steel_*_manual / _catalog，形参顺序就是命令流顺序。


@dataclass(frozen=False)
class Rebar:
    """钢筋基类"""
    has_bent_up_rebar: bool  # 是否有弯起钢筋
    has_shear_stirrup: bool  # 是否有抗剪箍筋
    has_torsional_stirrup: bool  # 是否有扭转箍筋
    has_web_vertical_rebar: bool  # 是否有腹板竖筋
    longitudinal_rebars: list[dict]  # 纵筋
    longitudinal_rebars_count: int  # 纵筋数量
    section_no: int | None = None  # 所属截面编号
    @staticmethod
    def empty() -> Rebar:
        """无钢筋信息时的占位对象（内部使用）"""
        return Rebar(
            has_bent_up_rebar=False,
            has_shear_stirrup=False,
            has_torsional_stirrup=False,
            has_web_vertical_rebar=False,
            longitudinal_rebars=[],
            longitudinal_rebars_count=0,
        )
    @classmethod
    def _from_dict(cls, d: dict, section_no: int | None = None) -> Rebar:
        """从接口 dict 构造 Rebar 对象（内部使用）

        section_no: 所属截面编号。从截面接口取值时由调用方给出；
        all_longitudinal_rebar() 走轻量接口，取 JSON 自带的 "no"。
        """
        lr = d.get("longitudinalRebars")
        cnt = d.get("longitudinalRebarsCount")
        return cls(
            has_bent_up_rebar=bool(d.get("hasBentUpRebar")),
            has_shear_stirrup=bool(d.get("hasShearStirrup")),
            has_torsional_stirrup=bool(d.get("hasTorsionalStirrup")),
            has_web_vertical_rebar=bool(d.get("hasWebVerticalRebar")),
            longitudinal_rebars=list(lr) if isinstance(lr, list) else [],
            longitudinal_rebars_count=int(cnt) if cnt is not None else 0,
            section_no=section_no if section_no is not None else as_no(d.get("no")),
        )

# Section 基类
# ──────────────────────────────────────────────


@dataclass(frozen=False)
class Section:
    """截面基类

    由 SectionManager 内部创建，用户不应直接实例化。
    字段与 HTTP 接口 GetAllSectionInfo 返回的 JSON 一一对应。
    """

    no: int  # 截面编号
    name: str  # 截面名称
    section_type: SectionType  # 截面类型
    prop: dict  # 截面特性，13 个字段（SI: m / m² / m⁴）：
    #   area, sy, sz, ixx, iyy, izz, iww, centY, centZ, dy, dz, periO, periI
    #   退化截面（几何未生成）全 0。注：无 propFactor——折减系数在求解侧，不随接口返回。
    offset_type_y: SectionOffsetY  # 偏移类型 Y
    offset_value_y: float  # 偏移值 Y
    offset_type_z: SectionOffsetZ  # 偏移类型 Z
    offset_value_z: float  # 偏移值 Z
    stress_points: list[dict]  # 应力点
    boundary: dict  # 边界
    height: float  # 高度
    modeling_point_x: float  # 模型点 X
    modeling_point_y: float  # 模型点 Y
    contour: list[dict]  # 轮廓
    has_concrete_section: bool  # 是否有混凝土截面
    has_steel_section: bool  # 是否有钢截面
    related_elements: list[int]  # 相关单元
    rebar: Rebar  # 钢筋
    # ── 仅圆形截面（PrepEnum::Section::Circle）有值 ──
    filling_type: FillingType | None = None  # 填充类型：Solid=实心, Hollow=空心管
    outer_diameter: float | None = None      # 外径
    inner_diameter: float | None = None      # 内径（非空心时为 0）
    wall_thickness: float | None = None      # 壁厚（非空心时为 0）

    @property
    def type_name(self) -> str:
        """截面类型名（与 OSIS 命令流一致，如 "Rectangle" / "SteelBoxThreeCell"）"""
        return section_type_name(self.section_type.value)

    @property
    def filling_type_name(self) -> str:
        """圆截面填充类型名（如 "Solid" / "Hollow"）；未知编码或非圆截面返回 ""。"""
        return filling_type_name(self.filling_type)

    @classmethod
    def _from_dict(cls, d: dict) -> Section:
        """从接口 dict 构造 Section 对象（内部使用）"""
        raw_type = int(d.get("type", 0))
        sp = d.get("stressPoints")
        ct = d.get("contour")
        rel = d.get("relatedElement")
        sec_no = as_no(d.get("no"))
        raw_rebar = d.get("rebar")
        if isinstance(raw_rebar, dict):
            rebar_obj = Rebar._from_dict(raw_rebar, sec_no)
        else:
            rebar_obj = Rebar.empty()
        return cls(
            no=as_no(d.get("no")),
            name=as_name(d.get("name")),
            section_type=SectionType.of(raw_type),
            prop=d.get("prop"),
            offset_type_y=SectionOffsetY.of(d.get("offsetTypeY")),
            offset_value_y=d.get("offsetValueY"),
            offset_type_z=SectionOffsetZ.of(d.get("offsetTypeZ")),
            offset_value_z=d.get("offsetValueZ"),
            stress_points=list(sp) if isinstance(sp, list) else [],
            boundary=d.get("boundary"),
            height=d.get("height"),
            modeling_point_x=d.get("modelingPointX"),
            modeling_point_y=d.get("modelingPointY"),
            contour=list(ct) if isinstance(ct, list) else [],
            has_concrete_section=d.get("hasConcreteSection"),
            has_steel_section=d.get("hasSteelSection"),
            related_elements=list(rel) if isinstance(rel, list) else [],
            rebar=rebar_obj,
            filling_type=FillingType.of(d.get("fillingType")) if "fillingType" in d else None,
            outer_diameter=d.get("outerDiameter"),
            inner_diameter=d.get("innerDiameter"),
            wall_thickness=d.get("wallThickness"),
        )

    def __repr__(self) -> str:
        return f"Section(no={self.no}, name={self.name!r}, type={self.section_type.name})"

    # ── 实例方法 ──────────────────────────────

    def set_offset(
            self,
            offset_type_y: SectionOffsetY | Literal["Left", "Middle", "Right"] = SectionOffsetY.Middle,
            offset_value_y: float = 0.0,
            offset_type_z: SectionOffsetZ | Literal["Top", "Center", "Bottom"] = SectionOffsetZ.Center,
            offset_value_z: float = 0.0,
            offset_reference: Literal["Centroid", "Geometric"] | None = None,
    ) -> None:
        '''设置截面偏移。

        Args:
            offset_type_y (SectionOffsetY | str): Y方向偏移类型
                * Left: 左对齐
                * Middle: 居中对齐
                * Right: 右对齐
            offset_value_y (float): Y方向偏移值（单位：m）
            offset_type_z (SectionOffsetZ | str): Z方向偏移类型
                * Top: 顶部对齐
                * Center: 居中对齐
                * Bottom: 底部对齐
            offset_value_z (float): Z方向偏移值（单位：m）
            offset_reference: 中心类型（5.2），决定 Middle / Center 对齐到质心 "Centroid"
                还是几何中心 "Geometric"；省略时不发送，保留原值

        Note:
            SectionOffsetY.Manual / SectionOffsetZ.Manual 自 4.9.5 起已被系统淘汰，
            命令流拒收（"第2个参数输入有误"），故不在上列可选值内。

        Raises:
            RuntimeError: 设置失败时抛出
        '''
        ok, err = osis_section_offset(
            self.no, str(offset_type_y), offset_value_y, str(offset_type_z), offset_value_z, offset_reference
        )
        if not ok:
            raise RuntimeError(f"设置截面 {self.no} 偏移失败: {err}")

    def set_mesh(
            self,
            part_id: int = 1,
            mesh_method: Literal[0, 1] = 0,
            mesh_size: float = 0.0,
    ) -> None:
        '''设置截面网格（适用于混凝土截面、模板组合截面与自定义组合截面）。

        形参顺序与命令流 SectionMesh, Index, PartID, MeshMethod, MeshSize 一致。

        Args:
            part_id (int): 分部编号，混凝土截面输入 1，模板组合截面输入 2
            mesh_method (int): 网格划分方式
                * 0 = 自动划分
                * 1 = 手动划分
            mesh_size (float): 网格划分尺寸，在 mesh_method=1 时起作用

        Raises:
            RuntimeError: 设置失败时抛出
        '''
        ok, err = osis_section_mesh(self.no, part_id, mesh_method, mesh_size)
        if not ok:
            raise RuntimeError(f"设置截面 {self.no} 网格失败: {err}")

    def export_pic(self):
        '''生成截面图片，会在 image/section/ 目录下生成一张 {nSec}.jpg

        Raises:
            RuntimeError: 导出失败时抛出
        '''
        ok, err = osis_export_section_pic(self.no)
        if not ok:
            raise RuntimeError(f"导出截面 {self.no} 图片失败: {err}")

    def add_composite_part_polygon(
            self,
            part_index: int,
            part_mat_type: Literal["Concrete", "Steel"],
            part_e: float,
            part_mu: float,
            part_density: float,
            contour_matrix: str,
            contour_width: str,
    ) -> None:
        '''添加自定义组合截面面域分部

        Args:
            part_index (int): Part 编号
            part_mat_type (str): 分部材料类型
                * Concrete = 混凝土，可布置钢筋
                * Steel = 钢，不可布置钢筋
            part_e (float): 分部弹性模量
            part_mu (float): 分部泊松比
            part_density (float): 分部重度
            contour_matrix (str): 轮廓点矩阵，大小为 n*3，n 为点的个数，第一列为点所在的轮廓线编号，第二列为点的 x 坐标，第三列为点的 y 坐标
            contour_width (str): 轮廓线宽度矩阵，大小为 n*1，n 为轮廓线数量

        Raises:
            RuntimeError: 添加失败时抛出
        '''
        ok, err = osis_section_part_polygon(
            self.no, part_index, part_mat_type,
            part_e, part_mu, part_density, "Polygon",
            contour_matrix, contour_width,
        )
        if not ok:
            raise RuntimeError(
                f"截面 {self.no} 添加面域 Part {part_index} 失败: {err}"
            )

    def add_composite_part_line(
            self,
            part_index: int,
            part_mat_type: Literal["Concrete", "Steel"],
            part_e: float,
            part_mu: float,
            part_density: float,
            point_matrix: str,
            line_matrix: str,
            width_matrix: str,
    ) -> None:
        '''添加自定义组合截面线域分部。

        Args:
            part_index (int): Part 编号
            part_mat_type (str): 分部材料类型
                * Concrete = 混凝土，可布置钢筋
                * Steel = 钢，不可布置钢筋
            part_e (float): 分部弹性模量
            part_mu (float): 分部泊松比
            part_density (float): 分部重度
            point_matrix (str): n 行 3 列，几何点矩阵，每行第一个元素为点的编号，第二个元素为点的 x 坐标，第三个元素为点的 y 坐标
            line_matrix (str): n 行 2 列，几何线矩阵，第一列为点所在的轮廓线编号，第二列为点的编号
            width_matrix (str): n 行 1 列，轮廓线宽度矩阵，n 为轮廓线数量

        Raises:
            RuntimeError: 添加失败时抛出
        '''
        ok, err = osis_section_part_line(
            self.no, part_index, part_mat_type,
            part_e, part_mu, part_density, "Line",
            point_matrix, line_matrix, width_matrix,
        )
        if not ok:
            raise RuntimeError(
                f"截面 {self.no} 添加线域 Part {part_index} 失败: {err}"
            )

    def add_part(
        self,
        part_index: int,
        part_mat_type: Literal["Concrete", "Steel"],
        part_e: float,
        part_mu: float,
        part_density: float,
        part_geo_type: Literal["Polygon", "Line"],
        *matrices: str,
    ) -> None:
        """添加或修改组合截面 Part（按几何类型分发）

        形参顺序与命令流
        SectionPart, SecIndex, PartIndex, PartMatType, PartE, PartMu,
        PartDensity, PartGeoType, Matrices... 一致。

        Args:
            part_index: Part 编号
            part_mat_type: 分部材料类型
                * Concrete = 混凝土，可布置钢筋
                * Steel = 钢，不可布置钢筋
            part_e: 分部弹性模量
            part_mu: 分部泊松比
            part_density: 分部重度
            part_geo_type: 分部几何类型（大小写不敏感）
                * Polygon = 面域（后面 2 个矩阵：ContourMatrix, ContourWidth）
                * Line    = 线域（后面 3 个矩阵：PointMatrix, LineMatrix, WidthMatrix）
            matrices: 几何矩阵，数量由 part_geo_type 决定
        """
        key = str(part_geo_type).upper()
        head = (part_index, part_mat_type, part_e, part_mu, part_density)
        if key == "POLYGON":
            self.add_composite_part_polygon(*head, *matrices)
        elif key == "LINE":
            self.add_composite_part_line(*head, *matrices)
        else:
            raise ValueError(f"未知 Part 类型: {part_geo_type!r}，支持 POLYGON/LINE")

    # ── 组合截面材料 ──────────────────────────

    def set_material(self, *mat_nos: int) -> None:
        """设置组合截面的分部材料（仅用于组合截面）

        对应命令: SectionMat, nSec, 材料号...

        弹性模量比、密度比、泊松比由 OSIS 依据材料自动计算。

        Args:
            mat_nos: 各分部的材料编号
                * 模板组合截面（如 COMPOSITESTEELI）给 2 个，顺序为钢材、混凝土
                * 自定义组合截面按分部顺序给 N 个

        Raises:
            ValueError: 一个材料编号都没给时
            RuntimeError: 设置失败时抛出
        """
        if not mat_nos:
            raise ValueError("至少需要一个材料编号")

        ok, err = osis_section_mat(self.no, *mat_nos)
        if not ok:
            raise RuntimeError(f"设置截面 {self.no} 材料失败: {err}")

    # ── 应力点 ────────────────────────────────

    def set_stress_point(self, n_part_id: int, n_point: int, d_coord_x: float, d_coord_y: float) -> None:
        """修改截面应力点

        Args:
            n_part_id: 分部编号，混凝土截面需输入1
            n_point: 应力点编号
            d_coord_x: 应力点 x 坐标
            d_coord_y: 应力点 y 坐标
        """
        ok, err = osis_stress_point(self.no, n_part_id, n_point, d_coord_x, d_coord_y)
        if not ok:
            raise RuntimeError(f"设置截面 {self.no} 应力点 {n_point} 失败: {err}")

    # ── 纵向钢筋 ──────────────────────────────

    def add_rebar_point(
            self,
            rebar_no: int,
            material_no: int,
            coor_y: float,
            coor_z: float,
            diameter: str,
    ) -> None:
        """定义或修改纵向钢筋（点输入）

        Args:
            rebar_no: 钢筋编号
            material_no: 钢筋材料编号
            coor_y: 中心点 Y 坐标
            coor_z: 中心点 Z 坐标
            diameter: 钢筋直径，范围 D4-D50
        Notes:
            基于截面坐标的原点去计算相对于顶底板线的位置
        """
        ok, err = osis_rebar_l_point(self.no, rebar_no, "Point", material_no, coor_y, coor_z, diameter)
        if not ok:
            raise RuntimeError(f"添加截面 {self.no} 纵向钢筋 {rebar_no} 失败: {err}")

    def add_rebar_line_a(
            self,
            rebar_no: int,
            material_no: int,
            y_ref: Literal["Left", "Center"] = "Left",
            y_ref_value: float = 0.0,
            z_ref: Literal["Top", "Bottom"] = "Top",
            z_ref_value: float = 0.0,
            num: int = 1,
            interval: float = 0.1,
            diameter: str = "D16",
    ) -> None:
        """定义或修改纵向钢筋（直线-输入方法 A）

        Args:
            rebar_no: 钢筋编号
            material_no: 钢筋材料编号
            y_ref: Y 方向参考位置，Left=左，Center=质心
            y_ref_value: 与 Y 方向参考位置的距离，Y 轴正方向为正
            z_ref: Z 方向参考位置，Top=顶，Bottom=底
            z_ref_value: 与 Z 方向参考位置的距离，Z 轴正方向为正
            num: 数量
            interval: 间距
            diameter: 钢筋直径，范围 D4-D50
        Notes:
            基于距离顶、底的距离来定位
        """
        ok, err = osis_rebar_l_line_a(
            self.no, rebar_no, "LineA", material_no,
            y_ref, y_ref_value, z_ref, z_ref_value,
            num, interval, diameter,
        )
        if not ok:
            raise RuntimeError(f"添加截面 {self.no} 纵向钢筋(LineA) {rebar_no} 失败: {err}")

    def add_rebar_line_b(
            self,
            rebar_no: int,
            material_no: int,
            start_y: float,
            start_z: float,
            end_y: float,
            end_z: float,
            method: Literal[0, 1] = 1,
            num: int = 1,
            interval: float = 0.1,
            layout_ref: Literal["StartPoint", "MidPoint", "EndPoint"] = "StartPoint",
            has_end_rebar: Literal[0, 1] = 1,
            diameter: str = "D16",
    ) -> None:
        """定义或修改纵向钢筋（直线-输入方法 B）

        Args:
            rebar_no: 钢筋编号
            material_no: 钢筋材料编号
            start_y: 开始点 Y 坐标
            start_z: 开始点 Z 坐标
            end_y: 结束点 Y 坐标
            end_z: 结束点 Z 坐标
            method: 1=输入数量，0=输入间距
            num: 数量
            interval: 间距
            layout_ref: 分布参考，StartPoint=起点，MidPoint=中点，EndPoint=终点
            has_end_rebar: 1=有端筋，0=无端筋
            diameter: 钢筋直径，范围 D4-D50
        Notes:
            基于截面坐标的原点去计算相对于顶底板线的位置
        """
        ok, err = osis_rebar_l_line_b(
            self.no, rebar_no, "LineB", material_no,
            start_y, start_z, end_y, end_z,
            method, num, interval, layout_ref, has_end_rebar, diameter,
        )
        if not ok:
            raise RuntimeError(f"添加截面 {self.no} 纵向钢筋(LineB) {rebar_no} 失败: {err}")
    def add_rebar_circle(
        self,
        rebar_no: int,
        material_no: int,
        center_y: float,
        center_z: float,
        radius: float,
        method: Literal[0, 1],
        num: int,
        interval: float,
        diameter: str,
        ) -> None:
        '''添加纵向钢筋（圆形输入）

        Args:
            rebar_no (int): 钢筋编号
            material_no (int): 钢筋材料编号
            center_y (float): 圆心 Y 坐标
            center_z (float): 圆心 Z 坐标
            radius (float): 圆的半径
            method (int): 1=输入数量，0=输入间距
            num (int): 数量
            interval (float): 间距
            diameter (str): 钢筋直径，范围 D4-D50

        Raises:
            RuntimeError: 添加失败时抛出
        '''
        ok, err = osis_rebar_l_circle(
            self.no, rebar_no, "Circle", material_no,
            center_y, center_z, radius,
            method, num, interval, diameter,
        )
        if not ok:
            raise RuntimeError(
                f"添加截面 {self.no} 纵向钢筋(Circle) {rebar_no} 失败: {err}"
            )

    def add_rebar_s_bent_up(
        self,
        material_no: int,
        interval: float,
        area: float,
        angle: float,
    ) -> None:
        '''添加弯起钢筋

        Args:
            material_no (int): 钢筋材料编号
            interval (float): 间距
            area (float): 面积
            angle (float): 角度

        Raises:
            RuntimeError: 添加失败时抛出
        '''
        ok, err = osis_rebar_s_bent_up(self.no, "BentUpRebar", material_no, interval, area, angle)
        if not ok:
            raise RuntimeError(f"添加截面 {self.no} 弯起钢筋失败: {err}")

    def add_rebar_s_shear_stirrup(
        self,
        material_no: int,
        interval: float,
        area: float,
    ) -> None:
        '''添加抗剪箍筋

        Args:
            material_no (int): 钢筋材料编号
            interval (float): 间距
            area (float): 面积

        Raises:
            RuntimeError: 添加失败时抛出
        '''
        ok, err = osis_rebar_s_shear_stirrup(self.no, "ShearStirrup", material_no, interval, area)
        if not ok:
            raise RuntimeError(f"添加截面 {self.no} 抗剪箍筋失败: {err}")

    def add_rebar_s_web_vertical(
        self,
        material_no: int,
        interval: float,
        area: float,
        angle: float,
        effective_stress: float,
        reduction_factor: float,
    ) -> None:
        '''添加腹板竖筋

        Args:
            material_no (int): 钢筋材料编号
            interval (float): 间距
            area (float): 面积
            angle (float): 角度
            effective_stress (float): 有效应力
            reduction_factor (float): 折减系数

        Raises:
            RuntimeError: 添加失败时抛出
        '''
        ok, err = osis_rebar_s_web_vertical(
            self.no, "WebVerticalRebar", material_no,
            interval, area, angle, effective_stress, reduction_factor,
        )
        if not ok:
            raise RuntimeError(f"添加截面 {self.no} 腹板竖筋失败: {err}")

    def add_rebar_s_torsional_stirrup(
        self,
        material_no: int,
        interval: float,
        longi_area: float,
        stirrup_area: float,
    ) -> None:
        '''添加扭转箍筋

        Args:
            material_no (int): 钢筋材料编号
            interval (float): 间距
            longi_area (float): 纵筋面积
            stirrup_area (float): 箍筋面积

        Raises:
            RuntimeError: 添加失败时抛出
        '''
        ok, err = osis_rebar_s_torsional_stirrup(
            self.no, "TorsionalStirrup", material_no,
            interval, longi_area, stirrup_area,
        )
        if not ok:
            raise RuntimeError(f"添加截面 {self.no} 扭转箍筋失败: {err}")

    #: 纵向钢筋输入方式 → 添加方法
    REBAR_L_CREATORS: ClassVar[dict[str, Any]] = {
        "POINT": "add_rebar_point",
        "LINEA": "add_rebar_line_a",
        "LINEB": "add_rebar_line_b",
        "CIRCLE": "add_rebar_circle",
    }

    @dispatch_table(REBAR_L_CREATORS)
    def add_rebar_l(
        self,
        rebar_no: int,
        type: Literal["Point", "LineA", "LineB", "Circle"],
        *args: float | str,
    ) -> None:
        """添加或修改纵向钢筋（按 :attr:`REBAR_L_CREATORS` 分发）

        Args:
            rebar_no: 钢筋编号
            type: 钢筋输入方式（大小写不敏感，兼容命令流全大写写法 LINEA 等）
                * Point  = 点输入
                * LineA  = 直线-垂直方式 A
                * LineB  = 直线-垂直方式 B
                * Circle = 圆周输入
            args: 类型字段之后的命令流字段，原样透传给对应子方法
        """
        dispatch_call(self, self.REBAR_L_CREATORS, type, *args, ctx=(rebar_no,))

    #: 抗剪钢筋类型 → 添加方法
    REBAR_S_CREATORS: ClassVar[dict[str, Any]] = {
        "BENTUPREBAR": "add_rebar_s_bent_up",
        "SHEARSTIRRUP": "add_rebar_s_shear_stirrup",
        "WEBVERTICALREBAR": "add_rebar_s_web_vertical",
        "TORSIONALSTIRRUP": "add_rebar_s_torsional_stirrup",
    }

    @dispatch_table(REBAR_S_CREATORS)
    def add_rebar_s(
        self,
        type: Literal["BentUpRebar", "ShearStirrup", "WebVerticalRebar", "TorsionalStirrup"],
        *args: float,
    ) -> None:
        """添加或修改抗剪钢筋（按 :attr:`REBAR_S_CREATORS` 分发）

        Args:
            type: 钢筋类型（大小写不敏感，兼容 SHEARSTIRRUP 等命令流写法）
                * BentUpRebar      = 弯起钢筋
                * ShearStirrup     = 抗剪箍筋
                * WebVerticalRebar = 腹板竖筋
                * TorsionalStirrup = 扭转箍筋
            args: 类型字段之后的命令流字段，原样透传给对应子方法
        """
        dispatch_call(self, self.REBAR_S_CREATORS, type, *args)

    #: 加劲肋类型 → 添加方法；LL / LR 共用 add_rib_l，类型字段原样传下去
    RIB_CREATORS: ClassVar[dict[str, Any]] = {
        "FLAT": "add_rib_flat",
        "T": "add_rib_t",
        "U": "add_rib_u",
        "LL": WithType("add_rib_l"),
        "LR": WithType("add_rib_l"),
    }

    @dispatch_table(RIB_CREATORS)
    def add_rib(
        self,
        type: Literal["Flat", "T", "U", "LL", "LR"],
        *args: float | str,
    ) -> None:
        """添加或修改加劲肋（按类型分发）

        Args:
            type: 加劲肋类型（大小写不敏感）
                * Flat = 扁平加劲肋
                * T    = T 形加劲肋
                * U    = U 形加劲肋
                * LL   = 左 L 形加劲肋
                * LR   = 右 L 形加劲肋
            args: 类型字段之后的命令流字段，原样透传给对应子方法
        """
        dispatch_call(self, self.RIB_CREATORS, type, *args)

    def add_rib_flat(
        self,
        str_name: str,
        h: float,
        t: float,
    ) -> None:
        '''添加扁平加劲肋

        Args:
            str_name (str): 加劲肋名称
            h (float): 加劲肋高度
            t (float): 加劲肋厚度

        Raises:
            RuntimeError: 添加失败时抛出
        '''
        ok, err = osis_rib_flat(self.no, "Flat", str_name, h, t)
        if not ok:
            raise RuntimeError(f"添加截面 {self.no} 扁平加劲肋 {str_name} 失败: {err}")

    def add_rib_t(
        self,
        str_name: str,
        h: float,
        b: float,
        t1: float,
        t2: float,
    ) -> None:
        '''添加 T 形加劲肋

        Args:
            str_name (str): 加劲肋名称
            h (float): 加劲肋高度
            b (float): 加劲肋宽度
            t1 (float): 竖肋厚度
            t2 (float): 横肋厚度

        Raises:
            RuntimeError: 添加失败时抛出
        '''
        ok, err = osis_rib_t(self.no, "T", str_name, h, b, t1, t2)
        if not ok:
            raise RuntimeError(f"添加截面 {self.no} T形加劲肋 {str_name} 失败: {err}")

    def add_rib_u(
        self,
        str_name: str,
        h: float,
        b1: float,
        b2: float,
        t: float,
        r: float,
    ) -> None:
        '''添加 U 形加劲肋

        Args:
            str_name (str): 加劲肋名称
            h (float): 加劲肋高度
            b1 (float): 加劲肋上端宽度
            b2 (float): 加劲肋下端宽度
            t (float): 加劲肋厚度
            r (float): 加劲肋转角处圆弧半径

        Raises:
            RuntimeError: 添加失败时抛出
        '''
        ok, err = osis_rib_u(self.no, "U", str_name, h, b1, b2, t, r)
        if not ok:
            raise RuntimeError(f"添加截面 {self.no} U形加劲肋 {str_name} 失败: {err}")

    def add_rib_l(
        self,
        type: Literal["LL", "LR"] = "LL",
        str_name: str = "",
        h: float = 0.1,
        b: float = 0.1,
        t: float = 0.01,
        r: float = 0.01,
    ) -> None:
        '''添加 L 形加劲肋

        形参顺序即命令流 `Rib, Index, Type, Name, H, B, T, R`。

        Args:
            type (str): 加劲肋方向，LL = 左向L形，LR = 右向L形
            str_name (str): 加劲肋名称
            h (float): 加劲肋高度
            b (float): 加劲肋宽度
            t (float): 加劲肋厚度
            r (float): 加劲肋转角处圆弧半径

        Raises:
            RuntimeError: 添加失败时抛出
        '''
        ok, err = osis_rib_l(self.no, type, str_name, h, b, t, r)
        if not ok:
            raise RuntimeError(f"添加截面 {self.no} L形加劲肋 {str_name} 失败: {err}")

    def add_rib_layout(
            self,
            girder_type: Literal[
                "STEELISIDE", "STEELIMIDDLE", "STEELBOX", "STEELTROUGH", "STEEL",
            ],
            plate_type: Literal[
                "TopFlange", "TopFlange1", "TopFlange2", "TopFlange3", "TopFlange4", "TopFlange5",
                "TopFlangeInclined", "TopFlangeInclined1", "TopFlangeInclined2", "TopFlangeInclined3", "TopFlangeInclined4", "TopFlangeInclined5",
                "BottomFlange", "BottomFlange1", "BottomFlange2", "BottomFlange3", "BottomFlange4", "BottomFlange5",
                "BottomFlangeInclined", "BottomFlangeInclined1", "BottomFlangeInclined2", "BottomFlangeInclined3", "BottomFlangeInclined4", "BottomFlangeInclined5",
                "SideWeb", "SideWebL", "SideWebR",
                "MiddleWeb", "MiddleWeb1", "MiddleWeb2", "MiddleWeb3", "MiddleWeb4", "MiddleWeb5",
                "PlateWithoutRib",
            ],
            layout_no: int,
            str_rib_name: str,
            position_distance: float,
            interval: float,
            interval_num: int,
    ) -> None:
        """定义或修改加劲肋布置信息

        Args:
            girder_type: 钢梁类型
                * STEELISIDE = 组合梁的边工字钢梁
                * STEELIMIDDLE = 组合梁的中工字钢梁
                * STEELBOX = 组合梁的钢箱梁
                * STEELTROUGH = 组合梁的槽型钢梁
                * STEEL = 一般钢梁截面
            plate_type: 板件所在位置
                * 顶板：TopFlange、TopFlange1~TopFlange5
                * 斜顶板：TopFlangeInclined、TopFlangeInclined1~TopFlangeInclined5
                * 底板：BottomFlange、BottomFlange1~BottomFlange5
                * 斜底板：BottomFlangeInclined、BottomFlangeInclined1~BottomFlangeInclined5
                * 边腹板：SideWeb、SideWebL、SideWebR
                * 中腹板：MiddleWeb、MiddleWeb1~MiddleWeb5
                * 无加劲肋的板件：PlateWithoutRib
            layout_no: 加劲肋布置信息的编号
            str_rib_name: 加劲肋的名称
            position_distance: 加劲肋与参考点的定位距离
            interval: 加劲肋布置间距
            interval_num: 间距数量
        """
        ok, err = osis_rib_layout(
            self.no, girder_type, plate_type, layout_no,
            str_rib_name, position_distance, interval, interval_num,
        )
        if not ok:
            raise RuntimeError(f"添加截面 {self.no} 加劲肋布置 {layout_no} 失败: {err}")

    def modify_rib(self, str_old_name: str, str_new_name: str) -> None:
        """修改加劲肋名称

        Args:
            str_old_name: 原加劲肋名称
            str_new_name: 新加劲肋名称
        """
        ok, err = osis_rib_mod(self.no, str_old_name, str_new_name)
        if not ok:
            raise RuntimeError(f"修改截面 {self.no} 加劲肋名称 {str_old_name} -> {str_new_name} 失败: {err}")


    def delete_rebar_s(self, rebar_type: Literal["BentUpRebar", "ShearStirrup", "WebVerticalRebar", "TorsionalStirrup"]) -> None:
        '''删除箍筋

        Args:
            rebar_type (str): 钢筋类型（大小写不敏感）
                * BentUpRebar = 弯起钢筋
                * ShearStirrup = 抗剪箍筋
                * WebVerticalRebar = 腹板竖筋
                * TorsionalStirrup = 扭转箍筋

        Raises:
            ValueError: 未知的钢筋类型
            RuntimeError: 删除失败时抛出
        '''
        if str(rebar_type).strip().upper() not in (
            "BENTUPREBAR", "SHEARSTIRRUP", "WEBVERTICALREBAR", "TORSIONALSTIRRUP",
        ):
            raise ValueError(
                f"未知抗剪钢筋类型: {rebar_type!r}，支持 BentUpRebar/ShearStirrup/WebVerticalRebar/TorsionalStirrup"
            )
        ok, err = osis_rebar_s_del(self.no, rebar_type)
        if not ok:
            raise RuntimeError(f"删除截面 {self.no} 箍筋 {rebar_type} 失败: {err}")

    def delete_rebar_l(self, n_rebar_no: int) -> None:
        '''删除纵向钢筋

        Args:
            n_rebar_no (int): 钢筋编号

        Raises:
            RuntimeError: 删除失败时抛出
        '''
        ok, err = osis_rebar_l_del(self.no, n_rebar_no)
        if not ok:
            raise RuntimeError(f"删除截面 {self.no} 纵向钢筋 {n_rebar_no} 失败: {err}")

    def delete_rib(self, str_name: str) -> None:
        '''删除加劲肋

        Args:
            str_name (str): 加劲肋名称

        Raises:
            RuntimeError: 删除失败时抛出
        '''
        ok, err = osis_rib_del(self.no, str_name)
        if not ok:
            raise RuntimeError(f"删除截面 {self.no} 加劲肋 {str_name} 失败: {err}")

    def delete_rib_layout(
            self,
            girder_type: Literal[
                "STEELISIDE", "STEELIMIDDLE", "STEELBOX", "STEELTROUGH", "STEEL",
            ],
            plate_type: Literal[
                "TopFlange", "TopFlange1", "TopFlange2", "TopFlange3", "TopFlange4", "TopFlange5",
                "TopFlangeInclined", "TopFlangeInclined1", "TopFlangeInclined2", "TopFlangeInclined3", "TopFlangeInclined4", "TopFlangeInclined5",
                "BottomFlange", "BottomFlange1", "BottomFlange2", "BottomFlange3", "BottomFlange4", "BottomFlange5",
                "BottomFlangeInclined", "BottomFlangeInclined1", "BottomFlangeInclined2", "BottomFlangeInclined3", "BottomFlangeInclined4", "BottomFlangeInclined5",
                "SideWeb", "SideWebL", "SideWebR",
                "MiddleWeb", "MiddleWeb1", "MiddleWeb2", "MiddleWeb3", "MiddleWeb4", "MiddleWeb5",
                "PlateWithoutRib",
            ],
            layout_no: int,
    ) -> None:
        '''删除加劲肋布置信息

        Args:
            girder_type (str): 钢梁类型
                * STEELISIDE = 组合梁的边工字钢梁
                * STEELIMIDDLE = 组合梁的中工字钢梁
                * STEELBOX = 组合梁的钢箱梁
                * STEELTROUGH = 组合梁的槽型钢梁
                * STEEL = 一般钢梁截面
            plate_type (str): 板件所在位置
                * 顶板：TopFlange、TopFlange1~TopFlange5
                * 斜顶板：TopFlangeInclined、TopFlangeInclined1~TopFlangeInclined5
                * 底板：BottomFlange、BottomFlange1~BottomFlange5
                * 斜底板：BottomFlangeInclined、BottomFlangeInclined1~BottomFlangeInclined5
                * 边腹板：SideWeb、SideWebL、SideWebR
                * 中腹板：MiddleWeb、MiddleWeb1~MiddleWeb5
                * 无加劲肋的板件：PlateWithoutRib
            layout_no (int): 加劲肋布置信息的编号

        Raises:
            RuntimeError: 删除失败时抛出
        '''
        ok, err = osis_rib_layout_del(self.no, girder_type, plate_type, layout_no)
        if not ok:
            raise RuntimeError(f"删除截面 {self.no} 加劲肋布置 {layout_no} 失败: {err}")

    def clear_ribs(self) -> None:
        '''删除截面加劲肋及加劲肋布置信息

        Raises:
            RuntimeError: 清除失败时抛出
        '''
        ok, err = osis_clear_section_rib(self.no)
        if not ok:
            raise RuntimeError(f"清除截面 {self.no} 加劲肋失败: {err}")

    def add_steel_plate(
            self,
            plate_id_or_position: int | str,
            *args: Any,
    ) -> None:
        """定义或修改自定义钢梁截面的母板 / 板件。

        命令流 `SteelPlate` 有两种字段组合，用第一个字段区分：

        * 母板（PlateID 为数字）::

            SteelPlate, Index, PlateID, Type, StartX, StartY, EndX, EndY, Thickness

        * 板件（PlatePosition 为板件位置名）::

            SteelPlate, Index, PlatePosition, StartX, StartY, EndX, EndY,
                       Thickness, IsSymmetric, RibStartPosition,
                       RibStartDistance, RibLocation

        Args:
            plate_id_or_position: 母板形式为板件编号（int）；板件形式为
                板件位置（str，如 "TopFlange" / "SideWeb" / "MiddleWeb1"）。
            *args: 其余字段按命令流原序：
                - 母板: (plate_type, start_x, start_y, end_x, end_y, thickness)
                - 板件: (start_x, start_y, end_x, end_y, thickness,
                  is_symmetric, rib_start_position, rib_start_distance,
                  rib_location)

        Raises:
            ValueError: 字段个数与形式不匹配
            RuntimeError: 添加失败时抛出
        """
        if isinstance(plate_id_or_position, int):
            plate_id = plate_id_or_position
        elif (
            isinstance(plate_id_or_position, str)
            and plate_id_or_position.strip().isdigit()
        ):
            plate_id = int(plate_id_or_position)
        else:
            plate_id = None

        if plate_id is not None:
            if len(args) != 6:
                raise ValueError(
                    "母板形式需要 6 个参数: "
                    "(plate_type, start_x, start_y, end_x, end_y, thickness)"
                )
            plate_type, start_x, start_y, end_x, end_y, thickness = args
            ok, err = osis_steel_plate(
                self.no, plate_id, plate_type,
                start_x, start_y, end_x, end_y, thickness,
            )
            if not ok:
                raise RuntimeError(f"添加截面 {self.no} 母板 {plate_id} 失败: {err}")
            return

        if len(args) != 9:
            raise ValueError(
                "板件形式需要 9 个参数: "
                "(start_x, start_y, end_x, end_y, thickness, is_symmetric, "
                "rib_start_position, rib_start_distance, rib_location)"
            )
        ok, err = osis_steel_plate_detail(
            self.no, str(plate_id_or_position), *args,
        )
        if not ok:
            raise RuntimeError(
                f"添加截面 {self.no} 板件 {plate_id_or_position} 失败: {err}"
            )

    def delete_steel_plate(self, plate_id: int) -> None:
        """删除自定义钢梁截面的母板。

        Args:
            plate_id (int): 母板编号。

        Raises:
            RuntimeError: 删除失败时抛出
        """
        ok, err = osis_steel_plate_del(self.no, plate_id)
        if not ok:
            raise RuntimeError(f"删除截面 {self.no} 母板 {plate_id} 失败: {err}")

    def add_rib_layout_c(
            self,
            plate_id: int,
            layout_id: int,
            rib_name: str,
            rib_start_position: Literal[0, 1],
            rib_location: Literal["Left", "Right", "Both"],
            *layout: Any,
    ) -> None:
        """定义或修改自定义钢梁截面板件上的加劲肋布置。

        命令流：RibLayoutC, Index, PlateID, LayoutID, RibName,
        RibStartPosition, RibLocation, LayoutDis1, LayoutNum1, ..., LayoutDisi, LayoutNumi

        Args:
            plate_id: 母板编号
            layout_id: 加劲肋布置信息编号
            rib_name: 加劲肋名称
            rib_start_position: 布置参考点，1=从起点开始，0=从终点开始
            rib_location: 以起点到终点的线段为基准，Left=左侧，Right=右侧，Both=双侧
            *layout: (布置间距, 布置次数) 序列。可直接展平传
                (d1, n1, d2, n2, ...)，也可传 [(d1, n1), (d2, n2), ...]。

        Raises:
            ValueError: 间距/次数不是成对出现
            RuntimeError: 添加失败时抛出
        """
        flat: list[Any] = []
        stack = list(layout)
        while stack:
            item = stack.pop(0)
            if isinstance(item, (list, tuple)):
                stack[0:0] = list(item)
            else:
                flat.append(item)
        if len(flat) % 2:
            raise ValueError("加劲肋布置需要 (间距, 次数) 成对出现")
        ok, err = osis_rib_layout_c(
            self.no, plate_id, layout_id, rib_name,
            rib_start_position, rib_location, *flat,
        )
        if not ok:
            raise RuntimeError(
                f"添加截面 {self.no} 母板 {plate_id} 加劲肋布置 {layout_id} 失败: {err}"
            )

    def delete_rib_layout_c(self, plate_id: int, layout_id: int) -> None:
        """删除自定义钢梁截面板件上的加劲肋布置。

        Args:
            plate_id (int): 母板编号
            layout_id (int): 加劲肋布置信息编号

        Raises:
            RuntimeError: 删除失败时抛出
        """
        ok, err = osis_rib_layout_c_del(self.no, plate_id, layout_id)
        if not ok:
            raise RuntimeError(
                f"删除截面 {self.no} 母板 {plate_id} 加劲肋布置 {layout_id} 失败: {err}"
            )

    def renumber(self, new_no: int) -> None:
        '''修改截面编号

        Args:
            new_no (int): 新截面编号

        Raises:
            RuntimeError: 修改失败时抛出
        '''
        ok, err = osis_section_mod(self.no, new_no)
        if not ok:
            raise RuntimeError(f"修改截面编号 {self.no} -> {new_no} 失败: {err}")

# ──────────────────────────────────────────────
# 管理类
# ──────────────────────────────────────────────


class SectionManager(BasicManager):
    """截面管理器

    统一管理截面的创建、删除、修改和查询。

    用法:
        >>> from pyosis.section import section_manager
        >>> sec = section_manager.create_circle("圆形截面", d=0.5, tw=0.02)
        >>> sec = section_manager.create_rect("矩形截面", b=6.5, h=3.2)
        >>> sec = section_manager.get(1)
        >>> all_secs = section_manager.all()
        >>> section_manager.delete(1)
        >>> section_manager.renumber(2, 100)
    """
    _entity_class = Section
    _entity_key_attr = "no"

    def __init__(self) -> None:
        ...

    # ── 数据加载 ──────────────────────────────

    def _load(self) -> list[Section]:
        """从服务端加载所有截面信息"""
        resp = osis_client("GetAllSectionInfo", {})
        if not resp["success"]:
            raise RuntimeError(resp["error"])

        data = resp.get("data", [])
        sections = [Section._from_dict(d) for d in data if isinstance(d, dict) and "no" in d]
        return sections

    def all_longitudinal_rebar(self) -> list[Rebar]:
        """获取所有截面的纵向钢筋信息（走 GetAllLongitudinalRebarInfo 端点）

        数据更轻量——只有钢筋标志位与纵筋明细,不含截面几何/属性。
        每一项的 section_no 指出所属截面;服务端尚未在响应里带截面编号时
        该字段为 None,只能按返回顺序对应截面。

        Returns:
            list[Rebar]: 各截面的钢筋信息列表

        Raises:
            RuntimeError: 查询失败时抛出异常
        """
        resp = osis_client("GetAllLongitudinalRebarInfo", {})
        if not resp.get("success"):
            raise RuntimeError(f"{resp.get('error')}")
        return [Rebar._from_dict(d) for d in resp.get("data", []) if isinstance(d, dict) and d]

    def _next_no(self) -> int:
        """分配新截面编号"""
        sections = self._load()
        sec_no = [n.no for n in sections]
        if len(sec_no) == 0:
            return 1
        return max(sec_no) + 1

    def get_dependencies(self, no: int) -> dict[str, list]:
        """查询截面被谁引用"""
        return get_references("Section", no=no)

    # ── 增删改 ────────────────────────────────

    #: 截面类型 → 创建方法。类型字段之后的字段原样作为位置实参传给目标方法。
    CREATORS: dict[str, Any] = {
        "LSHAPE": "create_Lshape",
        "CIRCLE": "create_circle",
        "TSHAPE": "create_Tshape",
        "ISHAPE": "create_Ishape",
        "SMALLBOX": "create_smallbox",
        "RECT": "create_rect",
        "ROUNDEDEND": "create_rounded_end",
        "CONVENTIONALBOX": "create_conventionalbox",
        "STREAMEDBOX": "create_streamed_box",
        "DOUBLESIDEBOX": "create_double_side_box",
        "RIBBEDSLAB": "create_ribbed_slab",
        "TGIRDER": "create_TGirder",
        "HOLLOWSLAB": "create_hollowslab",
        "CUSTOM": "create_custom",
        "STEELBEAMI": "create_steel_i",
        "STEELBEAMBOX": "create_steel_box",
        "STEELBOXTHREECELL": "create_steel_box_three_cell",
        "STEELBOXITF": "create_steel_box_itf",
        "STEELCANTIBOX": "create_steel_canti_box",
        "STEELCANTIBOXIBF": "create_steel_canti_box_ibf",
        "STEELCUSTOM": "create_steel_custom",
        "STEELCUSTOMPLATE": "create_steel_custom_plate",
        "COMPOSITESTEELI": "create_composite_steel_i",
        "COMPOSITESTEELTROUGH": "create_composite_steel_trough",
        "COMPOSITESTEELBOX": "create_composite_steel_box",
        "COMPOSITECUSTOM": "create_composite_custom",
        "NUMERICAL": "create_numerical",
        # 型钢截面再按命令流的 UseCatalog 字段选手动/选型方法
        **{
            key: Dispatch(
                "use_catalog",
                {"0": f"{base}_manual", "1": f"{base}_catalog"},
            )
            for key, base in _SHAPED_STEEL_TYPES.items()
        },
    }

    #: 历史/导出别名（build/command_map 用 FLATBOX，实际无 create_flat_box）
    TYPE_ALIASES = {
        "FLATBOX": "STREAMEDBOX",
        "DOUBLE_SIDEBOX": "DOUBLESIDEBOX",
        "STEELBOX3CELL": "STEELBOXTHREECELL",
    }

    #: 旧 .out 的类型名与新版重名，按字段数区分：
    #: 旧版 STEELI/STEELBOX 指钢梁截面（引擎 UpdatePreviousCommand 更名为
    #: SteelBeamI/SteelBeamBox）；文档把扁平箱梁的 Type 也写成 ConventionalBox，
    #: 但它是 51 字段的 STREAMEDBOX。
    LEGACY_BY_ARITY = {
        ("STEELI", 7): "create_steel_i",
        ("STEELBOX", 9): "create_steel_box",
        ("CONVENTIONALBOX", 51): "create_streamed_box",
    }

    def create(self, no: int | None, name: str, type: str, *args: Any, **kwargs: Any) -> Section:
        """创建截面（便捷入口，内部按 :attr:`CREATORS` 转发到对应 create_* 方法）

        类型字段之后的字段原样作为位置实参传给目标方法，与命令流一一对应；
        型钢截面再按命令流的 UseCatalog 字段选手动/选型方法。

        Args:
            no: 截面编号，None 则自动分配
            name: 截面名称
            type: OSIS 截面类型，如 "CIRCLE" / "RECT" / "STEELBEAMBOX" 等
            *args: 类型字段之后的命令流字段
            **kwargs: 按关键字传给对应 create_* 的参数
        Raises:
            ValueError: 未知的 type
            RuntimeError: 创建失败
        """
        type_key = str(type).strip().upper()
        type_key = self.TYPE_ALIASES.get(type_key, type_key)
        if no is None:
            no = self._next_no()
        legacy = self.LEGACY_BY_ARITY.get((type_key, len(args)))
        if legacy is not None and not kwargs:
            return getattr(self, legacy)(no, name, *args)
        return dispatch_call(
            self, self.CREATORS, type_key, *args, ctx=(no, name), **kwargs
        )

    def create_Lshape(
        self,
        no: int | None,
        name: str,
        dir: Literal[0, 1] = 1,
        h: float = 0.1,
        b: float = 0.1,
        tf1: float = 0.016,
        tf2: float = 0.016,
    ) -> Section:
        """创建L形截面(LShape)。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            dir: L形截面方向，0=左下向，1=左上向
            h: 截面总高度
            b: 截面总宽度
            tf1: 竖肢厚度
            tf2: 横肢厚度
        """
        if no is None:
            no = self._next_no()
        ok, err = osis_section_Lshape(no, name, "LSHAPE", dir, h, b, tf1, tf2)
        if not ok:
            raise RuntimeError(f"创建L形截面 {no} 失败: {err}")
        return self.get(no)

    def create_circle(
        self,
        no: int | None,
        name: str,
        circle_type: Literal["Hollow", "Solid"] = "Solid",
        d: float = 0.5,
        tw: float = 0.02,

    ) -> Section:
        """创建圆形截面(Circle)。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            circle_type: 截面类型，Hollow=空腹，Solid=实腹
            d: 圆形截面直径
            tw: 空腹截面的壁厚（仅当 e_circle_type 为 Hollow 时生效）
        """
        if no is None:
            no = self._next_no()
        ok, err = osis_section_circle(no, name, "CIRCLE", circle_type, d, tw)
        if not ok:
            raise RuntimeError(f"创建圆形截面 {no} 失败: {err}")
        return self.get(no)

    def create_Tshape(
        self,
        no: int | None,
        name: str,
        dir: Literal[0, 1] = 1,
        h: float = 0.3,
        b: float = 0.2,
        tf: float = 0.016,
        tw: float = 0.016,
    ) -> Section:
        """创建T形截面(TShape)。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            dir: 截面方向，0=T形，1=倒T形
            h: 截面总高度
            b: 翼缘宽度
            tf: 翼缘厚度
            tw: 腹板厚度
        """
        if no is None:
            no = self._next_no()
        ok, err = osis_section_Tshape(no, name, "TSHAPE", dir, h, b, tf, tw)
        if not ok:
            raise RuntimeError(f"创建T形截面 {no} 失败: {err}")
        return self.get(no)

    def create_Ishape(
        self,
        no: int | None,
        name: str,
        h: float = 0.3,
        bt: float = 0.13,
        bb: float = 0.13,
        tt: float = 0.016,
        tb: float = 0.016,
        tw: float = 0.016,
    ) -> Section:
        """创建I形截面（工字形截面）(IShape)。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            h: 截面总高度
            bt: 上翼缘宽度
            bb: 下翼缘宽度
            tt: 上翼缘厚度
            tb: 下翼缘厚度
            tw: 腹板厚度
        """
        if no is None:
            no = self._next_no()
        ok, err = osis_section_Ishape(no, name, "ISHAPE", h, bt, bb, tt, tb, tw)
        if not ok:
            raise RuntimeError(f"创建I形截面 {no} 失败: {err}")
        return self.get(no)

    def create_smallbox(
        self,
        no: int | None,
        name: str,
        e_girder_pos: Literal["LEFT", "MIDDLE", "RIGHT"] = "MIDDLE",
        h: float = 1.6,
        bs: float = 1.65,
        bm: float = 1.2,
        bc: float = 0.0,
        bb: float = 1.0,
        tt: float = 0.18,
        tb: float = 0.2,
        tw: float = 0.2,
        i: float = 4.0,
        tc: float = 0.18,
        tc1: float = 0.25,
        x: float = 0.2,
        xi1: float = 0.15,
        tt1: float = 0.25,
        xi2: float = 0.05,
        yi2: float = 0.05,
        slope: bool = False,
        i1: float = 0.0,
        i2: float = 0.0,
        r: float = 0.05,
    ) -> Section:
        """创建小箱梁截面(SMALLBOX)。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            e_girder_pos: 截面位置，LEFT=左边梁，MIDDLE=中梁，RIGHT=右边梁
            h: 箱梁高度
            bs: 边翼板宽
            bm: 中梁半宽
            bc: 现浇湿接缝半宽
            bb: 底板宽
            tt: 顶板厚
            tb: 底板厚
            tw: 腹板厚
            i: 腹板倾斜比
            tc: 边梁悬臂端部厚
            tc1: 边梁悬臂根部厚
            x: 中梁翼板倒角宽
            xi1: 倒角1宽（顶板）
            tt1: 倒角1根部厚
            xi2: 倒角2宽（底板）
            yi2: 倒角2高
            slope: 是否输入横坡
            i1: 顶左坡
            i2: 顶右坡
            r: 底板倒角圆弧半径
        """
        if no is None:
            no = self._next_no()
        ok, err = osis_section_smallbox(
            no, name, "SMALLBOX", e_girder_pos, h, bs, bm, bc, bb,
            tt, tb, tw, i, tc, tc1, x, xi1, tt1, xi2, yi2, slope, i1, i2, r,
        )
        if not ok:
            raise RuntimeError(f"创建小箱梁截面 {no} 失败: {err}")
        return self.get(no)


    def create_rect(
        self,
        no: int | None,
        name: str,
        transition_type: Literal["Chamfer", "Fillet"] = "Fillet",
        sec_type: Literal["Solid", "Hollow"] = "Solid",
        b: float = 6.5,
        h: float = 3.2,
        xo1: float = 1.0,
        yo1: float = 0.5,
        r: float = 0.5,
        t1: float = 1.0,
        t2: float = 1.0,
        xi1: float = 0.5,
        yi1: float = 0.25,
        has_diaphragm: bool = False,
        tw: float = 1.0,
        xi2: float = 0.5,
        yi2: float = 0.25,
        has_groove: bool = False,
        b1: float = 1.2,
        b2: float = 0.8,
        h_groove: float = 0.2,
    ) -> Section:
        """创建矩形截面(RECT)。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            transition_type: 倒角类型，Chamfer=斜倒角，Fillet=圆倒角
            sec_type: 截面类型，Solid=实腹，Hollow=空腹
            b: 截面宽度
            h: 截面高度
            xo1: 斜倒角宽度
            yo1: 斜倒角高度
            r: 圆倒角半径
            t1: 壁厚1
            t2: 壁厚2
            xi1: 内倒角宽度
            yi1: 内倒角高度
            has_diaphragm: 是否有隔板
            tw: 隔板厚度
            xi2: 隔板倒角宽度
            yi2: 隔板倒角高度
            has_groove: 是否有凹槽
            b1: 凹槽上口宽度
            b2: 凹槽下口宽度
            h_groove: 凹槽深度
        """
        if no is None:
            no = self._next_no()
        ok, err = osis_section_rect(
            no, name, "RECT", transition_type, sec_type, b, h,
            xo1, yo1, r, t1, t2, xi1, yi1, has_diaphragm, tw, xi2, yi2,
            has_groove, b1, b2, h_groove,
        )
        if not ok:
            raise RuntimeError(f"创建矩形截面 {no} 失败: {err}")
        return self.get(no)

    def create_rounded_end(
        self,
        no: int | None,
        name: str,
        filling_type: Literal["Solid", "Hollow"] = "Solid",
        b: float = 7.0,
        h: float = 3.0,
        r: float = 2.0,
        has_diaphragm: bool = False,
        inner: float = 4.0,
        t: float = 1.0,
        xi1: float = 0.5,
        yi1: float = 0.25,
        tw: float = 1.0,
        xi2: float = 0.5,
        yi2: float = 0.25,
    ) -> Section:
        """创建圆端形截面(ROUNDEDEND)。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            filling_type: 填充类型，Solid=实腹，Hollow=空腹
            b: 截面宽
            h: 截面高
            r: 圆弧半径
            has_diaphragm: 是否有隔板
            inner: 内宽
            t: 壁厚
            xi1: 内倒角宽
            yi1: 内倒角高
            tw: 隔板厚
            xi2: 隔板倒角宽
            yi2: 隔板倒角高
        """
        if no is None:
            no = self._next_no()
        ok, err = osis_section_rounded_end(
            no, name, "ROUNDEDEND", filling_type, b, h, r,
            has_diaphragm, inner, t, xi1, yi1, tw, xi2, yi2,
        )
        if not ok:
            raise RuntimeError(f"创建圆端形截面 {no} 失败: {err}")
        return self.get(no)

    def create_conventionalbox(
        self,
        no: int | None,
        name: str,
        h: float = 2.7,
        bt_l: float = 6.375,
        bt_r: float = 6.375,
        bb_l: float = 3.5,
        bb_r: float = 3.5,
        bs: float = 0.5,
        tt: float = 0.28,
        tb: float = 0.32,
        tw1: float = 0.5,
        tw2: float = 0.5,
        cell_num: int = 1,
        bi1: float = 5.05,
        bi2: float = 4.5,
        bi3: float = 5.05,
        bi4: float = 5.05,
        xi1: float = 1.5,
        tt1: float = 0.7,
        xi2: float = 0.0,
        tt2: float = 0.0,
        xi3: float = 1.0,
        yi3: float = 0.5,
        xi4: float = 0.5,
        tt4: float = 0.35,
        xi5: float = 0.6,
        yi5: float = 0.3,
        xi6: float = 1.0,
        tt6: float = 0.5,
        xi7: float = 0.6,
        yi7: float = 0.3,
        bc_l: float = 2.875,
        tc_l: float = 0.2,
        bc1_l: float = 1.325,
        tc1_l: float = 0.7,
        tc2_l: float = 0.4,
        symmetry: bool = True,
        bc_r: float = 2.875,
        tc_r: float = 0.2,
        bc1_r: float = 1.325,
        tc1_r: float = 0.7,
        tc2_r: float = 0.4,
        slope_type: Literal["Integral", "CastInPlace"] = "Integral",
        i: float = 0.0,
        i1: float = 0.0,
        i2: float = 0.0,
        i3: float = 0.0,
        i4: float = 0.0,
        r1: float = 0.0,
        r2: float = 0.0,
    ) -> Section:
        """创建常规箱梁截面(CONVENTIONALBOX)。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            h: 截面高度
            bt_l: 设计线左顶板宽
            bt_r: 设计线右顶板宽
            bb_l: 设计线左底板宽
            bb_r: 设计线右底板宽
            bs: 悬臂根部至边腹板顶内侧宽度
            tt: 顶板厚
            tb: 底板厚
            tw1: 边腹板厚
            tw2: 中腹板厚
            cell_num: 箱室个数
            bi1~bi4: 箱室1~4宽度
            xi1~xi7, yi3~yi7, tt1~tt6: 各倒角参数  xi1>=0
            bc_l, tc_l, bc1_l, tc1_l, tc2_l: 左悬臂参数
            symmetry: 右侧是否对称
                * 0=非对称
                * 1=对称
            bc_r, tc_r, bc1_r, tc1_r, tc2_r: 右悬臂参数
            slope_type: 横坡类型
                * Integral=整体旋转找坡
                * CastInPlace=现浇模板找坡
            i~i4: 各坡度参数
            r1, r2: 倒角圆弧半径
        """
        if no is None:
            no = self._next_no()
        ok, err = osis_section_conventionalbox(
            no, name, "CONVENTIONALBOX", h, bt_l, bt_r, bb_l, bb_r, bs,
            tt, tb, tw1, tw2, cell_num, bi1, bi2, bi3, bi4,
            xi1, tt1, xi2, tt2, xi3, yi3, xi4, tt4, xi5, yi5, xi6, tt6, xi7, yi7,
            bc_l, tc_l, bc1_l, tc1_l, tc2_l, symmetry, bc_r, tc_r, bc1_r, tc1_r, tc2_r,
            slope_type, i, i1, i2, i3, i4, r1, r2,
        )
        if not ok:
            raise RuntimeError(f"创建常规箱梁截面 {no} 失败: {err}")
        return self.get(no)

    def create_streamed_box(
        self,
        no: int | None,
        name: str,
        h: float = 4.0,
        bt_l: float = 20.0,
        bt_r: float = 20.0,
        bb_l: float = 10.5,
        bb_r: float = 10.5,
        bs: float = 0.8,
        tt: float = 0.28,
        tb1: float = 0.27,
        tb2: float = 0.27,
        tw: float = 0.25,
        ttj: float = 0.5,
        tbj: float = 0.27,
        twj: float = 0.4,
        cell_num: int = 5,
        bi1: float = 4.7,
        bi2: float = 6.85,
        bi3: float = 6.0,
        bi4: float = 6.85,
        xi1: float = 0.6,
        tt1: float = 0.6,
        xi2: float = 1.0,
        tt2: float = 0.7,
        xi3: float = 0.2,
        yi3: float = 0.2,
        xi4: float = 1.0,
        tt4: float = 0.7,
        xi5: float = 0.6,
        yi5: float = 0.3,
        xi6: float = 0.5,
        tt6: float = 0.7,
        xi7: float = 0.5,
        yi7: float = 0.3,
        bc_l: float = 4.0,
        tc_l: float = 0.2,
        bc1_l: float = 0.5,
        tc1_l: float = 0.7,
        tc2_l: float = 0.4,
        symmetry: bool = True,
        bc_r: float = 4.0,
        tc_r: float = 0.2,
        bc1_r: float = 0.5,
        tc1_r: float = 0.7,
        tc2_r: float = 0.4,
        slope_type: Literal["Integral", "CastInPlace"] = "Integral",
        i: float = 0.0,
        i1: float = 0.0,
        i2: float = 0.0,
        i3: float = 0.0,
        i4: float = 0.0,
        r1: float = 0.5,
        r2: float = 0.2,
    ) -> Section:
        """创建扁平箱梁截面(STREAMEDBOX)。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            h: 截面高度
            bt_l: 设计线左顶板宽
            bt_r: 设计线右顶板宽
            bb_l: 设计线左底板宽
            bb_r: 设计线右底板宽
            bs: 悬臂根部至边腹板顶内侧宽度
            tt: 顶板厚
            tb1: 底板厚
            tb2: 斜底板厚
            tw: 腹板厚
            ttj: 加强室顶板厚
            tbj: 加强室底板厚
            twj: 加强室腹板厚
            cell_num: 箱室个数
            bi1~bi4: 箱室1~4宽度
            xi1~xi7, yi3~yi7, tt1~tt6: 各倒角参数
            bc_l, tc_l, bc1_l, tc1_l, tc2_l: 左悬臂参数
            symmetry: 右侧是否对称
                * 0=非对称
                * 1=对称
            bc_r, tc_r, bc1_r, tc1_r, tc2_r: 右悬臂参数
            slope_type: 横坡类型
                * Integral=整体旋转找坡
                * CastInPlace=现浇模板找坡
            i~i4: 各坡度参数
            r1, r2: 倒角圆弧半径
        """
        if no is None:
            no = self._next_no()
        ok, err = osis_section_streamed_box(
            no, name, "STREAMEDBOX", h, bt_l, bt_r, bb_l, bb_r, bs,
            tt, tb1, tb2, tw, ttj, tbj, twj, cell_num, bi1, bi2, bi3, bi4,
            xi1, tt1, xi2, tt2, xi3, yi3, xi4, tt4, xi5, yi5, xi6, tt6, xi7, yi7,
            bc_l, tc_l, bc1_l, tc1_l, tc2_l, symmetry, bc_r, tc_r, bc1_r, tc1_r, tc2_r,
            slope_type, i, i1, i2, i3, i4, r1, r2,
        )
        if not ok:
            raise RuntimeError(f"创建扁平箱梁截面 {no} 失败: {err}")
        return self.get(no)

    def create_double_side_box(
        self,
        no: int | None,
        name: str,
        h: float = 3.8,
        bt: float = 36.0,
        bt_bottom: float = 14.8,
        bs: float = 2.1,
        bb: float = 4.4,
        tt: float = 0.3,
        tb1: float = 0.3,
        tb2: float = 0.3,
        tw: float = 0.5,
        b: float = 1.0,
        n: float = 1.0,
        bi: float = 8.0,
        xi1: float = 1.0,
        tt1: float = 0.6,
        xi2: float = 1.0,
        tt2: float = 0.7,
        xi3: float = 0.6,
        yi3: float = 0.3,
        xo4: float = 1.0,
        tt4: float = 0.7,
        b1: float = 0.3,
        slope_type: Literal["Integral", "CastInPlace"] = "Integral",
        i: float = 0.0,
        i1: float = 0.0,
        i2: float = 0.0,
    ) -> Section:
        """创建双边箱截面(DOUBLESIDEBOX)。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            h: 梁高
            bt: 顶板顶宽
            bt_bottom: 顶板底宽
            bs: 边箱实心段顶板宽
            bb: 底板宽
            tt: 顶板厚
            tb1: 底板厚
            tb2: 斜底板厚
            tw: 腹板厚
            b: 风嘴上部水平宽度
            n: 风嘴上部竖向高度
            bi: 室内宽
            xi1: 倒角1宽(顶板边)
            tt1: 倒角1根部厚
            xi2: 倒角2宽(顶板中)
            tt2: 倒角2根部厚
            xi3: 倒角3宽(底板中)
            yi3: 倒角3高
            xo4: 倒角4宽(顶板)
            tt4: 倒角4根部厚
            b1: 腹板内侧倒角宽
            slope_type: 横坡类型
                * Integral=整体旋转找坡
                * CastInPlace=现浇模板找坡
            i: 整体转梁横坡
            i1: 顶左坡
            i2: 顶右坡
        """
        if no is None:
            no = self._next_no()
        ok, err = osis_section_double_side_box(
            no, name, "DOUBLESIDEBOX", h, bt, bt_bottom, bs, bb,
            tt, tb1, tb2, tw, b, n, bi, xi1, tt1, xi2, tt2,
            xi3, yi3, xo4, tt4, b1, slope_type, i, i1, i2,
        )
        if not ok:
            raise RuntimeError(f"创建双边箱截面 {no} 失败: {err}")
        return self.get(no)

    def create_ribbed_slab(
        self,
        no: int | None,
        name: str,
        h: float = 2.8,
        bt: float = 21.5,
        bt_bottom: float = 17.7,
        tt: float = 0.3,
        b: float = 0.2,
        h_rib: float = 1.25,
        b1: float = 1.8,
        b2: float = 0.2,
        x: float = 1.5,
        y: float = 0.3,
        e_slope_type: Literal["Integral", "CastInPlace"] = "Integral",
        i: float = 0.0,
        i1: float = "",
        i2: float = "",
    ) -> Section:
        """创建肋板式截面(RIBBEDSLAB)。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            h: 截面高度
            bt: 顶板顶宽
            bt_bottom: 顶板底宽
            tt: 顶板厚
            b: 风嘴上部水平宽度
            h_rib: 风嘴上部竖向宽度
            b1: 边肋底宽
            b2: 边肋内侧倒角宽
            e_slope_type: 横坡类型
                * Integral= 整体旋转找坡
                * CastInPlace = 现浇模板找坡
            i: 整体转梁横坡，e_slope_type=CastInPlace时缺省，设置为 空字符串
            i1: 顶左坡，e_slope_type=Integral时缺省，设置为 空字符串
            i2: 顶右坡，e_slope_type=Integral时缺省，设置为 空字符串
            x: 顶板倒角宽
            y: 顶板倒角高
        """
        if no is None:
            no = self._next_no()
        # ok, err = osis_section_ribbed_slab(
        #     no, name, "RIBBEDSLAB", h, bt, bt_bottom, tt, b, h_rib, b1, b2,e_slope_type, i, i1, i2, x, y
        # )
        ok, err = osis_section_ribbed_slab(
            no, name, "RIBBEDSLAB", h, bt, bt_bottom, tt, b, h_rib, b1, b2,
            x, y, e_slope_type, i, i1, i2
        )
        if not ok:
            raise RuntimeError(f"创建肋板式截面 {no} 失败: {err}")
        return self.get(no)

    def create_TGirder(
        self,
        no: int | None,
        name: str,
        girder_pos: Literal["Left", "Middle", "Right"] = "Middle",
        h: float = 2.5,
        bs: float = 1.125,
        bm: float = 0.85,
        bc: float = 0.0,
        tt1: float = 0.16,
        tt2: float = 0.25,
        x: float = 0.6,
        tw: float = 0.2,
        bh: float = 0.6,
        hh: float = 0.35,
        yh: float = 0.25,
        slope: bool = False,
        i1: float = 0.0,
        i2: float = 0.0,
        r: float = 0.05,
    ) -> Section:
        """创建T梁截面(TGIRDER)。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            girder_pos: 截面位置
                * Left=左边梁
                * Middle=中梁
                * Right=右边梁
            h: 梁高
            bs: 边翼板宽，e_girder_pos=Middle时需设置为空字符串""
            bm: 中梁半宽
            bc: 现浇湿接缝半宽
            tt1: 翼板厚
            tt2: 翼板根部厚
            x: 翼板倒角宽
            tw: 腹板厚度
            bh: 马蹄宽度
            hh: 马蹄高度
            yh: 马蹄倒角高
            slope: 是否输入横坡
            i1: 顶左坡
            i2: 顶右坡
            r: 顶板处倒角半径
        """
        if no is None:
            no = self._next_no()
        ok, err = osis_section_TGirder(
            no, name, "TGIRDER", girder_pos, h, bs, bm, bc,
            tt1, tt2, x, tw, bh, hh, yh, slope, i1, i2, r,
        )
        if not ok:
            raise RuntimeError(f"创建T梁截面 {no} 失败: {err}")
        return self.get(no)

    def create_hollowslab(
        self,
        no: int | None,
        name: str,
        girder_pos: Literal["LEFT", "MIDDLE", "RIGHT"] = "MIDDLE",
        h: float = 0.95,
        bs: float = 1.0,
        bm: float = 0.57,
        bj: float = 0.05,
        tt: float = 0.12,
        tb: float = 0.12,
        tw: float = 0.16,
        tc: float = 0.12,
        tc1: float = 0.16,
        bc: float = 0.38,
        xi1: float = 0.15,
        yi1: float = 0.08,
        xi2: float = 0.12,
        yi2: float = 0.08,
        xo3: float = 0.05,
        yo3: float = 0.05,
        xo4: float = 0.08,
        yo4: float = 0.08,
        h1: float = 0.12,
    ) -> Section:
        """创建空心板截面(HOLLOWSLAB)。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            girder_pos: 截面位置
                * LEFT=左边梁
                * MIDDLE=中梁
                * RIGHT=右边梁
            h: 板高
            bs: 边板宽（girder_pos=MIDDLE 时需要设置为空字符串）
            bm: 中梁半宽
            bj: 铰缝上端缩进宽
            tt: 顶板厚
            tb: 底板厚
            tw: 腹板下端厚
            tc: 边板悬臂端部厚
            tc1: 边板悬臂根部厚
            bc: 边板悬臂厚
            xi1: 倒角1宽（顶板）
            yi1: 倒角1高
            xi2: 倒角2宽（底板）
            yi2: 倒角2高
            xo3: 倒角3宽（上端）
            yo3: 倒角3高
            xo4: 倒角4宽（下端）
            yo4: 倒角4高
            h1: 下端竖直段高
        """
        if no is None:
            no = self._next_no()
        ok, err = osis_section_hollowslab(
            no, name, "HOLLOWSLAB", girder_pos, h, bs, bm, bj,
            tt, tb, tw, tc, tc1, bc, xi1, yi1, xi2, yi2,
            xo3, yo3, xo4, yo4, h1,
        )
        if not ok:
            raise RuntimeError(f"创建空心板截面 {no} 失败: {err}")
        return self.get(no)

    def create_custom(
            self,
            no: int | None,
            name: str,
            contour_matrix: str = "",
    ) -> Section:
        """创建自定义截面(CUSTOM)。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            contour_matrix: 轮廓点矩阵名称（需先用 engine.matrix 定义）
        """
        if no is None:
            no = self._next_no()
        ok, err = osis_section_custom(no, name, "CUSTOM", contour_matrix)
        if not ok:
            raise RuntimeError(f"创建自定义截面 {no} 失败: {err}")
        return self.get(no)

    def create_steel_i(
        self,
        no: int | None,
        name: str,
        # 暂时去掉默认值
        h: float,
        bt: float,
        bb: float,
        tt: float,
        tb: float,
        tw: float,
        web_rib_pos: Literal["Left", "Right", "Both"] = "Both",
    ) -> Section:
        """创建工字钢梁截面(STEELBEAMI)。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            h: 梁高
            bt: 上翼缘宽度
            bb: 下翼缘宽度
            tt: 上翼缘厚度
            tb: 下翼缘厚度
            tw: 腹板厚度
            web_rib_pos: 加劲肋位置，Left=左侧，Right=右侧，Both=两侧
        """
        if no is None:
            no = self._next_no()
        ok, err = osis_section_steel_i(no, name, "STEELBEAMI", h, bt, bb, tt, tb, tw, web_rib_pos)
        if not ok:
            raise RuntimeError(f"创建工字形钢截面 {no} 失败: {err}")
        return self.get(no)

    def create_steel_box(
        self,
        no: int | None,
        name: str,
        h: float,
        bt: float,
        bct: float,
        bb: float,
        bcb: float,
        tt: float,
        tb: float,
        tw: float,
        same_layout: Literal[0, 1] = 1,
    ) -> Section:
        """创建箱型钢梁截面(STEELBEAMBOX)。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            h: 梁高
            bt: 上翼缘宽度
            bct: 上翼缘悬出宽
            bb: 下翼缘宽度
            bcb: 下翼缘悬出宽
            tt: 上翼缘厚度
            tb: 下翼缘厚度
            tw: 腹板厚度
            same_layout: 下翼缘加劲肋是否与上翼缘相同，1=相同，0=不同
        """
        if no is None:
            no = self._next_no()
        ok, err = osis_section_steel_box(no, name, "STEELBEAMBOX", h, bt, bct, bb, bcb, tt, tb, tw, same_layout)
        if not ok:
            raise RuntimeError(f"创建箱型钢截面 {no} 失败: {err}")
        return self.get(no)

    def create_steel_box_three_cell(
        self,
        no: int | None,
        name: str,
        # 暂时去掉默认值
        h: float,
        bt: float,
        bb: float,
        i: float,
        a1: float,
        a2: float,
        dt: float,
        tt1: float,
        tt2: float,
        tb1: float,
        db: float,
        tb2: float,
        tb3: float,
        tw1: float,
        dw: float,
        has_web: Literal[0, 1] = 1,
        tw2: float = 0.0,
        web_rib_pos: Literal["Left", "Right", "Both"] = "Both",
    ) -> Section:
        """创建单箱单/三室钢截面(STEELBOXTHREECELL)。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            h: 梁高
            bt: 上翼缘宽度
            bb: 下翼缘宽度
            i: 顶面横坡
            a1: 边腹板倾角
            a2: 斜底板倾角
            dt: 顶点变厚点至起点距离
            tt1: 顶板厚度1
            tt2: 顶板厚度2
            tb1: 底板厚度
            db: 斜底板变厚点至起点距离
            tb2: 斜底板厚度1
            tb3: 斜底板厚度2
            tw1: 边腹板厚度
            dw: 中腹板至主梁中心线距离
            has_web: 是否有中腹板，1=有，0=无
            tw2: 中腹板厚度
            web_rib_pos: 加劲肋位置，Left=左侧，Right=右侧，Both=两侧
        """
        if no is None:
            no = self._next_no()
        ok, err = osis_section_steel_box_three_cell(
            no, name, "STEELBOXTHREECELL", h, bt, bb, i, a1, a2, dt,
            tt1, tt2, tb1, db, tb2, tb3, tw1, dw, has_web, tw2, web_rib_pos,
        )
        if not ok:
            raise RuntimeError(f"创建三室箱型钢截面 {no} 失败: {err}")
        return self.get(no)

    def create_steel_box_itf(
        self,
        no: int | None,
        name: str,
        # 暂时去掉默认值
        h: float,
        b: float,
        bt: float,
        bb: float,
        i: float,
        a1: float,
        a2: float,
        dt: float,
        tt1: float,
        tt2: float,
        tt3: float,
        tb1: float,
        db: float,
        tb2: float,
        tb3: float,
        tw1: float,
    ) -> Section:
        """创建单箱单室斜顶板钢截面(STEELBOXITF)。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            h: 梁高
            b: 梁宽
            bt: 顶板宽度
            bb: 平底板宽度
            i: 顶面横坡
            a1: 斜顶板倾角
            a2: 斜底板倾角
            dt: 顶板变厚点至起点距离
            tt1: 顶板厚度1
            tt2: 顶板厚度2
            tt3: 斜顶板厚度
            tb1: 底板厚度
            db: 斜底板变厚点至起点距离
            tb2: 斜底板厚度1
            tb3: 斜底板厚度2
            tw1: 边腹板厚
        """
        if no is None:
            no = self._next_no()
        ok, err = osis_section_steel_box_itf(
            no, name, "STEELBOXITF", h, b, bt, bb, i, a1, a2, dt,
            tt1, tt2, tt3, tb1, db, tb2, tb3, tw1,
        )
        if not ok:
            raise RuntimeError(f"创建单箱单室斜顶板截面 {no} 失败: {err}")
        return self.get(no)

    def create_steel_canti_box(
        self,
        no: int | None,
        name: str,
        # 暂时去掉默认值
        h: float,
        bt: float,
        bb: float,
        i: float,
        a: float,
        dt: float,
        tt1: float,
        tt2: float,
        tb1: float,
        tw1: float,
        has_web: Literal[0, 1] = 1,
        tw2: float = 0.0,
        web_rib_pos: Literal["Left", "Right", "Both"] = "Both",
        h_end: float = 0.0,
        t_end: float = 0.0,
    ) -> Section:
        """创建悬臂单箱单/双室钢截面(STEELCANTIBOX)。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            h: 梁高
            bt: 顶板宽度
            bb: 平底板宽度
            i: 顶面横坡
            a: 边腹板倾角
            dt: 顶板变厚点至起点距离
            tt1: 顶板厚度1
            tt2: 顶板厚度2
            tb1: 底板厚度
            tw1: 边腹板厚度
            has_web: 是否有中腹板，1=有，0=无
            tw2: 中腹板厚度
            web_rib_pos: 加劲肋位置，Left=左侧，Right=右侧，Both=两侧
            h_end: 悬臂端封板高
            t_end: 悬臂端封板厚
        """
        if no is None:
            no = self._next_no()
        ok, err = osis_section_steel_canti_box(
            no, name, "STEELCANTIBOX", h, bt, bb, i, a, dt,
            tt1, tt2, tb1, tw1, has_web, tw2, web_rib_pos, h_end, t_end,
        )
        if not ok:
            raise RuntimeError(f"创建悬臂箱型钢截面 {no} 失败: {err}")
        return self.get(no)

    def create_steel_canti_box_ibf(
        self,
        no: int | None,
        name: str,
        # 暂时去掉默认值
        h: float,
        bt: float,
        bb: float,
        bc: float,
        i: float,
        a: float,
        dt: float,
        tt1: float,
        tt2: float,
        tb1: float,
        tb2: float,
        tw1: float,
        has_web: Literal[0, 1] = 1,
        tw2: float = 0.0,
        web_rib_pos: Literal["Left", "Right", "Both"] = "Both",
        h_end: float = 0.0,
        t_end: float = 0.0,
    ) -> Section:
        """创建悬臂单箱单/双室斜底板钢截面(STEELCANTIBOXIBF)。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            h: 梁高
            bt: 顶板宽度
            bb: 平底板宽度
            bc: 悬臂长
            i: 顶面横坡
            a: 边腹板倾角
            dt: 顶板变厚点至起点距离
            tt1: 顶板厚度1
            tt2: 顶板厚度2
            tb1: 底板厚度
            tb2: 斜底板厚度
            tw1: 边腹板厚度
            has_web: 是否有中腹板，1=有，0=无
            tw2: 中腹板厚度
            web_rib_pos: 加劲肋位置，Left=左侧，Right=右侧，Both=两侧
            h_end: 悬臂端封板高
            t_end: 悬臂端封板厚
        """
        if no is None:
            no = self._next_no()
        ok, err = osis_section_steel_canti_box_ibf(
            no, name, "STEELCANTIBOXIBF", h, bt, bb, bc, i, a, dt,
            tt1, tt2, tb1, tb2, tw1, has_web, tw2, web_rib_pos, h_end, t_end,
        )
        if not ok:
            raise RuntimeError(f"创建悬臂箱型钢截面(加劲肋) {no} 失败: {err}")
        return self.get(no)

    def create_steel_custom(
        self,
        no: int | None,
        name: str,
        point_matrix: str = "",
        line_matrix: str = "",
    ) -> Section:
        """创建自定义钢梁截面（通过点线关系输入）(STEELCUSTOM)。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            point_matrix: n行3列，几何点矩阵，每行第一个元素为点的编号，第二个元素为点的x坐标，第三个元素为点的y坐标 engine.matrix创建
            line_matrix: n行3列，几何线矩阵，每行第一个元素为起始点编号，第二个元素为终点编号，第三个元素为线宽 engine.matrix创建
        """
        if no is None:
            no = self._next_no()
        ok, err = osis_section_steel_custom(no, name, "STEELCUSTOM", point_matrix, line_matrix)
        if not ok:
            raise RuntimeError(f"创建自定义钢梁截面 {no} 失败: {err}")
        return self.get(no)

    def create_steel_custom_plate(
        self,
        no: int | None,
        name: str,
        symmetric: Literal[0, 1] = 0,
    ) -> Section:
        """创建自定义钢梁截面（通过参数板输入）(STEELCUSTOMPLATE)。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            symmetric: 截面是否关于 y 轴对称，1=对称，0=不对称

        Notes:
            板件在截面建好后用 add_steel_plate 逐一添加。
            >>> from pyosis import OSISEngine
            >>> engine = OSISEngine()
            >>> sec = engine.section.create_steel_custom_plate("自定义钢梁截面")
            >>> sec.add_steel_plate(1, "Top", 0.0, 0.0, 1.0, 0.0, 0.02)
        """
        if no is None:
            no = self._next_no()
        ok, err = osis_section_steel_custom_plate(no, name, "STEELCUSTOMPLATE", symmetric)
        if not ok:
            raise RuntimeError(f"创建自定义钢梁参数板截面 {no} 失败: {err}")
        return self.get(no)

    def create_composite_steel_i(
        self,
        no: int | None,
        name: str,
        bt: float,
        bc: float,
        tt1: float,
        tt2: float,
        tt3: float,
        tc1: float,
        tc2: float,
        b1: float,
        b2: float,
        x1: float,
        x2: float,
        x3: float,
        girder_num: Literal["SINGLE", "DOUBLE", "TRIPLE"] = "SINGLE",
        h1: float = 2.0,
        bf1: float = 1.0,
        bb1: float = 1.0,
        tf1: float = 0.02,
        tb1: float = 0.02,
        tw1: float = 0.012,
        web_rib_pos1: Literal["LEFT", "RIGHT", "BOTH"] = "BOTH",
        middle_same_with_side: Literal[0, 1] = 1,
        h2: float = 0.0,
        bf2: float = 0.0,
        bb2: float = 0.0,
        tf2: float = 0.0,
        tb2: float = 0.0,
        tw2: float = 0.0,
        web_rib_pos2: Literal["LEFT", "RIGHT", "BOTH"] = "BOTH",
    ) -> Section:
        """创建工字型钢组合截面（COMPOSITESTEELI）。  

        Args:
            no: 截面编号
            name: 截面名
            bt: 板宽
            bc: 悬臂长
            tt1: 标准段板厚
            tt2: 两侧加厚段板厚
            tt3: 中间加厚段板厚
            tc1: 悬臂端板厚
            tc2: 悬臂倒角处板厚
            b1: 两侧加厚段板宽
            b2: 中间加厚段板宽
            x1, x2, x3: 倒角
            girder_num: SINGLE=单梁, DOUBLE=双梁, TRIPLE=三梁
            h1:边梁梁高
            bf1:边梁上翼缘宽
            bb1:边梁下翼缘宽
            tf1:边梁上翼缘厚
            tb1:边梁下翼缘厚
            tw1:边梁腹板厚
            web_rib_pos1:边梁加劲肋布置位置，LEFT=左侧，RIGHT=右侧，BOTH=双侧
            middle_same_with_side:中梁构造同左边梁，1=相同，0=不同
            h2:中梁梁高
            bf2:中梁上翼缘宽
            bb2:中梁下翼缘宽
            tf2:中梁上翼缘厚
            tb2:中梁下翼缘厚
            tw2:中梁腹板厚
            web_rib_pos2:中梁加劲肋布置位置，LEFT=左侧，RIGHT=右侧，BOTH=双侧
        """
        if no is None:
            no = self._next_no()
        ok, err = osis_section_composite_steel_i(
            no, name, "COMPOSITESTEELI",
            bt, bc, tt1, tt2, tt3, tc1, tc2, b1, b2, x1, x2, x3,
            girder_num,
            h1, bf1, bb1, tf1, tb1, tw1, web_rib_pos1,
            middle_same_with_side,
            h2, bf2, bb2, tf2, tb2, tw2, web_rib_pos2,
        )
        if not ok:
            raise RuntimeError(f"创建工字型钢组合截面 {no} 失败: {err}")
        return self.get(no)

    def create_composite_steel_trough(
        self,
        no: int | None,
        name: str,
        bt: float,
        bc: float,
        tt1: float,
        tt2: float,
        tt3: float,
        tc1: float,
        tc2: float,
        b1: float,
        b2: float,
        x1: float,
        x2: float,
        x3: float,
        h1: float,
        bb: float,
        bf1: float,
        tf1: float,
        tb: float,
        tw1: float,
        right_same_with_left: Literal[0, 1] = 1,
        has_steel_i: Literal[0, 1] = 0,
        h2: float = 0.0,
        bf2: float = 0.0,
        bf3: float = 0.0,
        tf2: float = 0.0,
        tf3: float = 0.0,
        tw2: float = 0.0,
    ) -> Section:
        """创建槽型钢组合截面（COMPOSITESTEELTROUGH）。
            Args:
            no: 截面编号
            name: 截面名
            type: 固定为 COMPOSITESTEELTROUGH
            bt: 板宽
            bc: 悬臂长
            tt1: 标准段板厚
            tt2: 两侧加厚段板厚
            tt3: 中间加厚段板厚
            tc1: 悬臂端板厚
            tc2: 悬臂倒角处板厚
            b1: 两侧加厚段板宽
            b2: 中间加厚段板宽
            x1, x2, x3: 倒角
            h1: 主梁梁高
            bb: 主梁底板宽
            bf1: 主梁上翼缘宽
            tf1: 主梁上翼缘厚
            tb: 主梁底板厚
            tw1: 主梁腹板厚
            right_same_with_left: 右腹板加劲肋布置是否与左侧相同，1=相同，0=不同
            has_steel_i: 是否有小纵梁，1=有，0=无
            h2:小纵梁梁高
            bf2:小纵梁上翼缘宽
            bf3:小纵梁下翼缘宽
            tf2:小纵梁上翼缘厚
            tf3:小纵梁下翼缘厚
            tw2:小纵梁腹板厚
        """
        if no is None:
            no = self._next_no()
        ok, err = osis_section_composite_steel_trough(
            no, name, "COMPOSITESTEELTROUGH",
            bt, bc, tt1, tt2, tt3, tc1, tc2, b1, b2, x1, x2, x3,
            h1, bb, bf1, tf1, tb, tw1,
            right_same_with_left, has_steel_i,
            h2, bf2, bf3, tf2, tf3, tw2,
        )
        if not ok:
            raise RuntimeError(f"创建槽型钢组合截面 {no} 失败: {err}")
        return self.get(no)

    def create_composite_steel_box(
        self,
        no: int | None,
        name: str,
        bt: float,
        bc: float,
        tt1: float,
        tt2: float,
        tt3: float,
        tc1: float,
        tc2: float,
        b1: float,
        b2: float,
        x1: float,
        x2: float,
        x3: float,
        girder_num: Literal["SINGLE", "DOUBLE", "TRIPLE"] = "SINGLE",
        h1: float = 2.0,
        bf1: float = 1.0,
        bct: float = 0.0,
        bb: float = 1.0,
        bcb: float = 0.0,
        tf1: float = 0.02,
        tb: float = 0.02,
        tw1: float = 0.012,
        same_layout: Literal[0, 1] = 1,
        h2: float = 0.0,
        bf2: float = 0.0,
        bf3: float = 0.0,
        tf2: float = 0.0,
        tf3: float = 0.0,
        tw2: float = 0.0,
    ) -> Section:
        """创建箱型钢组合截面（COMPOSITESTEELBOX）。
            Args:
            no: 截面编号
            name: 截面名
            type: 固定为 COMPOSITESTEELBOX
            bt: 板宽
            bc: 悬臂长
            tt1: 标准段板厚
            tt2: 两侧加厚段板厚
            tt3: 中间加厚段板厚
            tc1: 悬臂端板厚
            tc2: 悬臂倒角处板厚
            b1: 两侧加厚段板宽
            b2: 中间加厚段板宽
            x1, x2, x3: 倒角
            girder_num: SINGLE=单梁, DOUBLE=双梁, TRIPLE=三梁
            h1: 主梁梁高
            bf1: 主梁上翼缘宽
            bct: 主梁上翼缘悬出宽
            bb: 主梁下翼缘宽
            bcb: 主梁下翼缘悬出宽
            tf1: 主梁上翼缘厚
            tb: 主梁下翼缘厚
            tw1: 主梁腹板厚
            same_layout: 下翼缘加劲肋布置与上翼缘是否相同，1=相同，0=不同
            h2:小纵梁梁高
            bf2:小纵梁上翼缘宽
            bf3:小纵梁下翼缘宽
            tf2:小纵梁上翼缘厚
            tf3:小纵梁下翼缘厚
            tw2:小纵梁腹板厚
        """
        if no is None:
            no = self._next_no()
        ok, err = osis_section_composite_steel_box(
            no, name, "COMPOSITESTEELBOX",
            bt, bc, tt1, tt2, tt3, tc1, tc2, b1, b2, x1, x2, x3,
            girder_num,
            h1, bf1, bct, bb, bcb, tf1, tb, tw1, same_layout,
            h2, bf2, bf3, tf2, tf3, tw2,
        )
        if not ok:
            raise RuntimeError(f"创建箱型钢组合截面 {no} 失败: {err}")
        return self.get(no)

    def create_composite_custom(
        self,
        no: int | None,
        name: str,
        part_num: int,
        base_e: float,
        base_mu: float,
    ) -> Section:
        '''创建自定义组合截面（COMPOSITECUSTOM）。

        Args:
            no (int|None): 截面编号，不填则自动分配
            name (str): 截面名
            part_num (int): 截面分部数量
            base_e (float): 基准材料的弹性模量
            base_mu (float): 基准材料的泊松比

        Returns:
            创建的 Section 对象

        Raises:
            RuntimeError: 暂不支持创建自定义组合截面
        '''
        raise RuntimeError(f"暂不支持创建自定义组合截面")
        if no is None:
            no = self._next_no()
        ok, err = osis_section_composite_custom(
            no, name, "COMPOSITECUSTOM", part_num, base_e, base_mu,
        )
        if not ok:
            raise RuntimeError(f"创建自定义组合截面 {no} 失败: {err}")
        return self.get(no)

    def create_numerical(self, no: int, name: str, area: str, sy: float, sz: float, ixx: float, iyy: float,
                         izz: float, iww: float, cent_y: float, cent_z: float, dy: float, dz: float, peri_O: float,
                         peri_i: float) -> Section:
        """
        定义或修改数值截面
        
        Args:
            no: 截面编号
            name: 截面名称
            area: 截面面积
            sy: 局部坐标系y轴方向的剪切常数
            sz: 局部坐标系z轴方向的剪切常数
            ixx: 绕局部坐标系x轴的惯性矩
            iyy: 绕局部坐标系y轴的惯性矩
            izz: 绕局部坐标系z轴的惯性矩
            iww: 翘曲惯性矩
            cent_y: 质心在局部坐标系y轴方向的坐标值
            cent_z: 质心在局部坐标系z轴方向的坐标值
            dy: 沿局部坐标系y轴方向的截面偏心
            dz: 沿局部坐标系z轴方向的截面偏心
            peri_O: 截面外轮廓周长
            peri_i: 截面内轮廓周长
        """
        ok, err = osis_section_numerical(no, name, "Numerical", area, sy, sz, ixx, iyy, izz, iww, cent_y,
                                         cent_z, dy, dz, peri_O, peri_i)
        if not ok:
            raise RuntimeError(f"创建数值截面 {no} 失败: {err}")
        return self.get(no)

    # ── 型钢截面 ────────────────────────────────

    def _shaped_steel(self, iface, no, name, type_name, **tail) -> Section:
        """型钢截面的公共出口：字段按命令流顺序以关键字交给底层接口。"""
        if no is None:
            no = self._next_no()
        missing = [k for k, v in tail.items() if v is None]
        if missing:
            raise ValueError(f"{type_name} 缺少参数: {', '.join(missing)}")
        ok, err = iface(no, name, type_name, **tail)
        if not ok:
            raise RuntimeError(f"创建型钢截面 {no} 失败: {err}")
        return self.get(no)

    def create_shaped_steel_l_manual(
        self,
        no: int | None,
        name: str,
        h: float,
        b: float,
        tw: float,
        tf: float,
    ) -> Section:
        """创建型钢角钢截面(SteelL)，手动输入尺寸。字段顺序与命令流一致。"""
        return self._shaped_steel(
            osis_section_shaped_steel_l, no, name, "SteelL", H=h, B=b, tw=tw, tf=tf
        )

    def create_shaped_steel_l_catalog(
        self,
        no: int | None,
        name: str,
        code: str,
        designation: str,
    ) -> Section:
        """创建型钢角钢截面(SteelL)，从型钢库选型。字段顺序与命令流一致。"""
        return self._shaped_steel(
            osis_section_shaped_steel_l_catalog, no, name, "SteelL", Code=code, Designation=designation
        )

    def create_shaped_steel_l(
        self,
        no: int | None,
        name: str,
        use_catalog: Literal[0, 1] = 0,
        h: float | None = None,
        b: float | None = None,
        tw: float | None = None,
        tf: float | None = None,
        code: str | None = None,
        designation: str | None = None,
    ) -> Section:
        """创建型钢角钢截面(SteelL)。

        .. deprecated::
            改用 :meth:`create_shaped_steel_l_manual` / :meth:`create_shaped_steel_l_catalog`，
            字段与命令流一一对应。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            use_catalog: 0=手动输入参数，1=从型钢库选型
            h: 截面高度
            b: 截面宽度
            tw: 腹板厚度
            tf: 上翼厚度
            code: 规范名称（GB_YB / GB_YB05 / GB50018_02），use_catalog=1 时使用
            designation: 型钢型号，use_catalog=1 时使用
        """
        if use_catalog:
            return self.create_shaped_steel_l_catalog(no, name, code, designation)
        return self.create_shaped_steel_l_manual(no, name, h, b, tw, tf)

    def create_shaped_steel_c_manual(
        self,
        no: int | None,
        name: str,
        h: float,
        tw: float,
        b1: float,
        tf1: float,
        b2: float,
        tf2: float,
        r1: float,
        r2: float,
    ) -> Section:
        """创建型钢槽钢截面(SteelC)，手动输入尺寸。字段顺序与命令流一致。"""
        return self._shaped_steel(
            osis_section_shaped_steel_c, no, name, "SteelC", H=h, tw=tw, B1=b1, tf1=tf1, B2=b2, tf2=tf2, r1=r1, r2=r2
        )

    def create_shaped_steel_c_catalog(
        self,
        no: int | None,
        name: str,
        code: str,
        designation: str,
    ) -> Section:
        """创建型钢槽钢截面(SteelC)，从型钢库选型。字段顺序与命令流一致。"""
        return self._shaped_steel(
            osis_section_shaped_steel_c_catalog, no, name, "SteelC", Code=code, Designation=designation
        )

    def create_shaped_steel_c(
        self,
        no: int | None,
        name: str,
        use_catalog: Literal[0, 1] = 0,
        h: float | None = None,
        tw: float | None = None,
        b1: float | None = None,
        tf1: float | None = None,
        b2: float | None = None,
        tf2: float | None = None,
        r1: float | None = None,
        r2: float | None = None,
        code: str | None = None,
        designation: str | None = None,
    ) -> Section:
        """创建型钢槽钢截面(SteelC)。

        .. deprecated::
            改用 :meth:`create_shaped_steel_c_manual` / :meth:`create_shaped_steel_c_catalog`，
            字段与命令流一一对应。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            use_catalog: 0=手动输入参数，1=从型钢库选型
            h: 截面高度
            tw: 腹板厚度
            b1: 上翼宽度
            tf1: 上翼厚度
            b2: 下翼宽度
            tf2: 下翼厚度
            r1: 上翼圆倒角半径
            r2: 下翼圆倒角半径
            code: 规范名称（GB_YB / GB_YB05 / GB50018_02），use_catalog=1 时使用
            designation: 型钢型号，use_catalog=1 时使用
        """
        if use_catalog:
            return self.create_shaped_steel_c_catalog(no, name, code, designation)
        return self.create_shaped_steel_c_manual(no, name, h, tw, b1, tf1, b2, tf2, r1, r2)

    def create_shaped_steel_i_manual(
        self,
        no: int | None,
        name: str,
        h: float,
        tw: float,
        b1: float,
        tf1: float,
        b2: float,
        tf2: float,
        r1: float,
        r2: float,
    ) -> Section:
        """创建型钢工字型截面(SteelI)，手动输入尺寸。字段顺序与命令流一致。"""
        return self._shaped_steel(
            osis_section_shaped_steel_i, no, name, "SteelI", H=h, tw=tw, B1=b1, tf1=tf1, B2=b2, tf2=tf2, r1=r1, r2=r2
        )

    def create_shaped_steel_i_catalog(
        self,
        no: int | None,
        name: str,
        code: str,
        designation: str,
    ) -> Section:
        """创建型钢工字型截面(SteelI)，从型钢库选型。字段顺序与命令流一致。"""
        return self._shaped_steel(
            osis_section_shaped_steel_i_catalog, no, name, "SteelI", Code=code, Designation=designation
        )

    def create_shaped_steel_i(
        self,
        no: int | None,
        name: str,
        use_catalog: Literal[0, 1] = 0,
        h: float | None = None,
        tw: float | None = None,
        b1: float | None = None,
        tf1: float | None = None,
        b2: float | None = None,
        tf2: float | None = None,
        r1: float | None = None,
        r2: float | None = None,
        code: str | None = None,
        designation: str | None = None,
    ) -> Section:
        """创建型钢工字型截面(SteelI)。

        .. deprecated::
            改用 :meth:`create_shaped_steel_i_manual` / :meth:`create_shaped_steel_i_catalog`，
            字段与命令流一一对应。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            use_catalog: 0=手动输入参数，1=从型钢库选型
            h: 截面高度
            tw: 腹板厚度
            b1: 上翼宽度
            tf1: 上翼厚度
            b2: 下翼宽度
            tf2: 下翼厚度
            r1: 上翼圆倒角半径
            r2: 下翼圆倒角半径
            code: 规范名称（GB_YB / GB_YB05 / GB50018_02），use_catalog=1 时使用
            designation: 型钢型号，use_catalog=1 时使用
        """
        if use_catalog:
            return self.create_shaped_steel_i_catalog(no, name, code, designation)
        return self.create_shaped_steel_i_manual(no, name, h, tw, b1, tf1, b2, tf2, r1, r2)

    def create_shaped_steel_t_manual(
        self,
        no: int | None,
        name: str,
        h: float,
        b: float,
        tw: float,
        tf: float,
    ) -> Section:
        """创建型钢 T 型截面(SteelT)，手动输入尺寸。字段顺序与命令流一致。"""
        return self._shaped_steel(
            osis_section_shaped_steel_t, no, name, "SteelT", H=h, B=b, tw=tw, tf=tf
        )

    def create_shaped_steel_t_catalog(
        self,
        no: int | None,
        name: str,
        code: str,
        designation: str,
    ) -> Section:
        """创建型钢 T 型截面(SteelT)，从型钢库选型。字段顺序与命令流一致。"""
        return self._shaped_steel(
            osis_section_shaped_steel_t_catalog, no, name, "SteelT", Code=code, Designation=designation
        )

    def create_shaped_steel_t(
        self,
        no: int | None,
        name: str,
        use_catalog: Literal[0, 1] = 0,
        h: float | None = None,
        b: float | None = None,
        tw: float | None = None,
        tf: float | None = None,
        code: str | None = None,
        designation: str | None = None,
    ) -> Section:
        """创建型钢 T 型截面(SteelT)。

        .. deprecated::
            改用 :meth:`create_shaped_steel_t_manual` / :meth:`create_shaped_steel_t_catalog`，
            字段与命令流一一对应。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            use_catalog: 0=手动输入参数，1=从型钢库选型
            h: 截面高度
            b: 翼缘宽度
            tw: 腹板厚度
            tf: 翼缘厚度
            code: 规范名称（GB_YB / GB_YB05 / GB50018_02），use_catalog=1 时使用
            designation: 型钢型号，use_catalog=1 时使用
        """
        if use_catalog:
            return self.create_shaped_steel_t_catalog(no, name, code, designation)
        return self.create_shaped_steel_t_manual(no, name, h, b, tw, tf)

    def create_shaped_steel_box_manual(
        self,
        no: int | None,
        name: str,
        h: float,
        b: float,
        tw: float,
        tf1: float,
        c: float,
        tf2: float,
    ) -> Section:
        """创建型钢箱型截面(SteelBox)，手动输入尺寸。字段顺序与命令流一致。"""
        return self._shaped_steel(
            osis_section_shaped_steel_box, no, name, "SteelBox", H=h, B=b, tw=tw, tf1=tf1, C=c, tf2=tf2
        )

    def create_shaped_steel_box_catalog(
        self,
        no: int | None,
        name: str,
        code: str,
        designation: str,
    ) -> Section:
        """创建型钢箱型截面(SteelBox)，从型钢库选型。字段顺序与命令流一致。"""
        return self._shaped_steel(
            osis_section_shaped_steel_box_catalog, no, name, "SteelBox", Code=code, Designation=designation
        )

    def create_shaped_steel_box(
        self,
        no: int | None,
        name: str,
        use_catalog: Literal[0, 1] = 0,
        h: float | None = None,
        b: float | None = None,
        tw: float | None = None,
        tf1: float | None = None,
        c: float | None = None,
        tf2: float | None = None,
        code: str | None = None,
        designation: str | None = None,
    ) -> Section:
        """创建型钢箱型截面(SteelBox)。

        .. deprecated::
            改用 :meth:`create_shaped_steel_box_manual` / :meth:`create_shaped_steel_box_catalog`，
            字段与命令流一一对应。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            use_catalog: 0=手动输入参数，1=从型钢库选型
            h: 截面高度
            b: 翼缘宽度
            tw: 腹板厚度
            tf1: 上翼缘厚度
            c: 腹板间距
            tf2: 下翼缘厚度
            code: 规范名称（GB_YB / GB_YB05 / GB50018_02），use_catalog=1 时使用
            designation: 型钢型号，use_catalog=1 时使用
        """
        if use_catalog:
            return self.create_shaped_steel_box_catalog(no, name, code, designation)
        return self.create_shaped_steel_box_manual(no, name, h, b, tw, tf1, c, tf2)

    def create_shaped_steel_cc_manual(
        self,
        no: int | None,
        name: str,
        h: float,
        b: float,
        tw: float,
        r: float,
        d: float,
    ) -> Section:
        """创建型钢冷轧槽钢截面(SteelCC)，手动输入尺寸。字段顺序与命令流一致。"""
        return self._shaped_steel(
            osis_section_shaped_steel_cc, no, name, "SteelCC", H=h, B=b, tw=tw, r=r, d=d
        )

    def create_shaped_steel_cc_catalog(
        self,
        no: int | None,
        name: str,
        code: str,
        designation: str,
    ) -> Section:
        """创建型钢冷轧槽钢截面(SteelCC)，从型钢库选型。字段顺序与命令流一致。"""
        return self._shaped_steel(
            osis_section_shaped_steel_cc_catalog, no, name, "SteelCC", Code=code, Designation=designation
        )

    def create_shaped_steel_cc(
        self,
        no: int | None,
        name: str,
        use_catalog: Literal[0, 1] = 0,
        h: float | None = None,
        b: float | None = None,
        tw: float | None = None,
        r: float | None = None,
        d: float | None = None,
        code: str | None = None,
        designation: str | None = None,
    ) -> Section:
        """创建型钢冷轧槽钢截面(SteelCC)。

        .. deprecated::
            改用 :meth:`create_shaped_steel_cc_manual` / :meth:`create_shaped_steel_cc_catalog`，
            字段与命令流一一对应。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            use_catalog: 0=手动输入参数，1=从型钢库选型
            h: 截面高度
            b: 翼缘宽度
            tw: 腹板厚度
            r: 半径
            d: 卷边高度
            code: 规范名称（GB_YB / GB_YB05 / GB50018_02），use_catalog=1 时使用
            designation: 型钢型号，use_catalog=1 时使用
        """
        if use_catalog:
            return self.create_shaped_steel_cc_catalog(no, name, code, designation)
        return self.create_shaped_steel_cc_manual(no, name, h, b, tw, r, d)

    def create_shaped_steel_circular_hollow_manual(
        self,
        no: int | None,
        name: str,
        d: float,
        tw: float,
    ) -> Section:
        """创建型钢管型截面(SteelCircularHollow)，手动输入尺寸。字段顺序与命令流一致。"""
        return self._shaped_steel(
            osis_section_shaped_steel_circular_hollow, no, name, "SteelCircularHollow", D=d, Tw=tw
        )

    def create_shaped_steel_circular_hollow_catalog(
        self,
        no: int | None,
        name: str,
        code: str,
        designation: str,
    ) -> Section:
        """创建型钢管型截面(SteelCircularHollow)，从型钢库选型。字段顺序与命令流一致。"""
        return self._shaped_steel(
            osis_section_shaped_steel_circular_hollow_catalog, no, name, "SteelCircularHollow", Code=code, Designation=designation
        )

    def create_shaped_steel_circular_hollow(
        self,
        no: int | None,
        name: str,
        use_catalog: Literal[0, 1] = 0,
        d: float | None = None,
        tw: float | None = None,
        code: str | None = None,
        designation: str | None = None,
    ) -> Section:
        """创建型钢管型截面(SteelCircularHollow)。

        .. deprecated::
            改用 :meth:`create_shaped_steel_circular_hollow_manual` / :meth:`create_shaped_steel_circular_hollow_catalog`，
            字段与命令流一一对应。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            use_catalog: 0=手动输入参数，1=从型钢库选型
            d: 直径
            tw: 壁厚
            code: 规范名称（GB_YB / GB_YB05 / GB50018_02），use_catalog=1 时使用
            designation: 型钢型号，use_catalog=1 时使用
        """
        if use_catalog:
            return self.create_shaped_steel_circular_hollow_catalog(no, name, code, designation)
        return self.create_shaped_steel_circular_hollow_manual(no, name, d, tw)

    def create_shaped_steel_z_manual(
        self,
        no: int | None,
        name: str,
        h: float,
        b: float,
        tw: float,
        r: float,
        d: float,
        th: float,
    ) -> Section:
        """创建型钢 Z 型截面(SteelZ)，手动输入尺寸。字段顺序与命令流一致。"""
        return self._shaped_steel(
            osis_section_shaped_steel_z, no, name, "SteelZ", H=h, B=b, Tw=tw, R=r, D=d, Th=th
        )

    def create_shaped_steel_z_catalog(
        self,
        no: int | None,
        name: str,
        code: str,
        designation: str,
    ) -> Section:
        """创建型钢 Z 型截面(SteelZ)，从型钢库选型。字段顺序与命令流一致。"""
        return self._shaped_steel(
            osis_section_shaped_steel_z_catalog, no, name, "SteelZ", Code=code, Designation=designation
        )

    def create_shaped_steel_z(
        self,
        no: int | None,
        name: str,
        use_catalog: Literal[0, 1] = 0,
        h: float | None = None,
        b: float | None = None,
        tw: float | None = None,
        r: float | None = None,
        d: float | None = None,
        th: float | None = None,
        code: str | None = None,
        designation: str | None = None,
    ) -> Section:
        """创建型钢 Z 型截面(SteelZ)。

        .. deprecated::
            改用 :meth:`create_shaped_steel_z_manual` / :meth:`create_shaped_steel_z_catalog`，
            字段与命令流一一对应。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            use_catalog: 0=手动输入参数，1=从型钢库选型
            h: 截面高度
            b: 顶部宽度
            tw: 厚度
            r: 内径
            d: 伸出段长度
            th: 伸出段角度
            code: 规范名称（GB_YB / GB_YB05 / GB50018_02），use_catalog=1 时使用
            designation: 型钢型号，use_catalog=1 时使用
        """
        if use_catalog:
            return self.create_shaped_steel_z_catalog(no, name, code, designation)
        return self.create_shaped_steel_z_manual(no, name, h, b, tw, r, d, th)

    def create_shaped_steel_bu_double_angle_1_manual(
        self,
        no: int | None,
        name: str,
        h: float,
        b: float,
        tf1: float,
        tf2: float,
        c: float,
    ) -> Section:
        """创建双角钢截面(BUDoubleAngle1)，手动输入尺寸。字段顺序与命令流一致。"""
        return self._shaped_steel(
            osis_section_shaped_steel_bu_double_angle_1, no, name, "BUDoubleAngle1", H=h, B=b, Tf1=tf1, Tf2=tf2, C=c
        )

    def create_shaped_steel_bu_double_angle_1_catalog(
        self,
        no: int | None,
        name: str,
        code: str,
        designation: str,
    ) -> Section:
        """创建双角钢截面(BUDoubleAngle1)，从型钢库选型。字段顺序与命令流一致。"""
        return self._shaped_steel(
            osis_section_shaped_steel_bu_double_angle_1_catalog, no, name, "BUDoubleAngle1", Code=code, Designation=designation
        )

    def create_shaped_steel_bu_double_angle_1(
        self,
        no: int | None,
        name: str,
        use_catalog: Literal[0, 1] = 0,
        h: float | None = None,
        b: float | None = None,
        tf1: float | None = None,
        tf2: float | None = None,
        c: float | None = None,
        code: str | None = None,
        designation: str | None = None,
    ) -> Section:
        """创建双角钢截面(BUDoubleAngle1)。

        .. deprecated::
            改用 :meth:`create_shaped_steel_bu_double_angle_1_manual` / :meth:`create_shaped_steel_bu_double_angle_1_catalog`，
            字段与命令流一一对应。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            use_catalog: 0=手动输入参数，1=从型钢库选型
            h: 截面高
            b: 截面宽
            tf1: 肢 1 厚度
            tf2: 肢 2 厚度
            c: 间隙
            code: 规范名称（GB_YB / GB_YB05 / GB50018_02），use_catalog=1 时使用
            designation: 型钢型号，use_catalog=1 时使用
        """
        if use_catalog:
            return self.create_shaped_steel_bu_double_angle_1_catalog(no, name, code, designation)
        return self.create_shaped_steel_bu_double_angle_1_manual(no, name, h, b, tf1, tf2, c)

    def create_shaped_steel_bu_double_angle_2_manual(
        self,
        no: int | None,
        name: str,
        h: float,
        b: float,
        tf1: float,
        tf2: float,
        c: float,
    ) -> Section:
        """创建交叉角钢截面(BUDoubleAngle2)，手动输入尺寸。字段顺序与命令流一致。"""
        return self._shaped_steel(
            osis_section_shaped_steel_bu_double_angle_2, no, name, "BUDoubleAngle2", H=h, B=b, Tf1=tf1, Tf2=tf2, C=c
        )

    def create_shaped_steel_bu_double_angle_2_catalog(
        self,
        no: int | None,
        name: str,
        code: str,
        designation: str,
        c: float,
    ) -> Section:
        """创建交叉角钢截面(BUDoubleAngle2)，从型钢库选型。字段顺序与命令流一致。"""
        return self._shaped_steel(
            osis_section_shaped_steel_bu_double_angle_2_catalog, no, name, "BUDoubleAngle2", Code=code, Designation=designation, C=c
        )

    def create_shaped_steel_bu_double_angle_2(
        self,
        no: int | None,
        name: str,
        use_catalog: Literal[0, 1] = 0,
        h: float | None = None,
        b: float | None = None,
        tf1: float | None = None,
        tf2: float | None = None,
        c: float | None = None,
        code: str | None = None,
        designation: str | None = None,
    ) -> Section:
        """创建交叉角钢截面(BUDoubleAngle2)。

        .. deprecated::
            改用 :meth:`create_shaped_steel_bu_double_angle_2_manual` / :meth:`create_shaped_steel_bu_double_angle_2_catalog`，
            字段与命令流一一对应。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            use_catalog: 0=手动输入参数，1=从型钢库选型
            h: 截面高
            b: 截面宽
            tf1: 肢 1 厚度
            tf2: 肢 2 厚度
            c: 间隙
            code: 规范名称（GB_YB / GB_YB05 / GB50018_02），use_catalog=1 时使用
            designation: 型钢型号，use_catalog=1 时使用
        """
        if use_catalog:
            return self.create_shaped_steel_bu_double_angle_2_catalog(no, name, code, designation, c)
        return self.create_shaped_steel_bu_double_angle_2_manual(no, name, h, b, tf1, tf2, c)

    def create_shaped_steel_bu_double_c_manual(
        self,
        no: int | None,
        name: str,
        h: float,
        b: float,
        tw: float,
        tf: float,
        c: float,
    ) -> Section:
        """创建双槽钢截面(BUDoubleC)，手动输入尺寸。字段顺序与命令流一致。"""
        return self._shaped_steel(
            osis_section_shaped_steel_bu_double_c, no, name, "BUDoubleC", H=h, B=b, Tw=tw, Tf=tf, C=c
        )

    def create_shaped_steel_bu_double_c_catalog(
        self,
        no: int | None,
        name: str,
        code: str,
        designation: str,
    ) -> Section:
        """创建双槽钢截面(BUDoubleC)，从型钢库选型。字段顺序与命令流一致。"""
        return self._shaped_steel(
            osis_section_shaped_steel_bu_double_c_catalog, no, name, "BUDoubleC", Code=code, Designation=designation
        )

    def create_shaped_steel_bu_double_c(
        self,
        no: int | None,
        name: str,
        use_catalog: Literal[0, 1] = 0,
        h: float | None = None,
        b: float | None = None,
        tw: float | None = None,
        tf: float | None = None,
        c: float | None = None,
        code: str | None = None,
        designation: str | None = None,
    ) -> Section:
        """创建双槽钢截面(BUDoubleC)。

        .. deprecated::
            改用 :meth:`create_shaped_steel_bu_double_c_manual` / :meth:`create_shaped_steel_bu_double_c_catalog`，
            字段与命令流一一对应。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            use_catalog: 0=手动输入参数，1=从型钢库选型
            h: 截面高
            b: 截面宽
            tw: 腹板厚度
            tf: 翼缘厚度
            c: 间隙
            code: 规范名称（GB_YB / GB_YB05 / GB50018_02），use_catalog=1 时使用
            designation: 型钢型号，use_catalog=1 时使用
        """
        if use_catalog:
            return self.create_shaped_steel_bu_double_c_catalog(no, name, code, designation)
        return self.create_shaped_steel_bu_double_c_manual(no, name, h, b, tw, tf, c)

    def create_shaped_steel_bu_double_h_manual(
        self,
        no: int | None,
        name: str,
        h1: float,
        b1: float,
        tw1: float,
        tf1: float,
        h2: float,
        b2: float,
        tw2: float,
        tf2: float,
    ) -> Section:
        """创建双 H 型钢截面(BUDoubleH)，手动输入尺寸。字段顺序与命令流一致。"""
        return self._shaped_steel(
            osis_section_shaped_steel_bu_double_h, no, name, "BUDoubleH", H1=h1, B1=b1, Tw1=tw1, Tf1=tf1, H2=h2, B2=b2, Tw2=tw2, Tf2=tf2
        )

    def create_shaped_steel_bu_double_h_catalog(
        self,
        no: int | None,
        name: str,
        code1: str,
        designation1: str,
        code2: str,
        designation2: str,
    ) -> Section:
        """创建双 H 型钢截面(BUDoubleH)，从型钢库选型。字段顺序与命令流一致。"""
        return self._shaped_steel(
            osis_section_shaped_steel_bu_double_h_catalog, no, name, "BUDoubleH", Code1=code1, Designation1=designation1, Code2=code2, Designation2=designation2
        )

    def create_shaped_steel_bu_double_h(
        self,
        no: int | None,
        name: str,
        use_catalog: Literal[0, 1] = 0,
        h1: float | None = None,
        b1: float | None = None,
        tw1: float | None = None,
        tf1: float | None = None,
        h2: float | None = None,
        b2: float | None = None,
        tw2: float | None = None,
        tf2: float | None = None,
        code1: str | None = None,
        designation1: str | None = None,
        code2: str | None = None,
        designation2: str | None = None,
    ) -> Section:
        """创建双 H 型钢截面(BUDoubleH)。

        .. deprecated::
            改用 :meth:`create_shaped_steel_bu_double_h_manual` / :meth:`create_shaped_steel_bu_double_h_catalog`，
            字段与命令流一一对应。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            use_catalog: 0=手动输入参数，1=从型钢库选型
            h1: 截面 1 高
            b1: 截面 1 宽
            tw1: 腹板 1 厚度
            tf1: 翼缘 1 厚度
            h2: 截面 2 高
            b2: 截面 2 宽
            tw2: 腹板 2 厚度
            tf2: 翼缘 2 厚度
            code1: 规范 1 名称，use_catalog=1 时使用
            designation1: 型钢型号 1，use_catalog=1 时使用
            code2: 规范 2 名称，use_catalog=1 时使用
            designation2: 型钢型号 2，use_catalog=1 时使用
        """
        if use_catalog:
            return self.create_shaped_steel_bu_double_h_catalog(no, name, code1, designation1, code2, designation2)
        return self.create_shaped_steel_bu_double_h_manual(no, name, h1, b1, tw1, tf1, h2, b2, tw2, tf2)

    def create_shaped_steel_bu_double_cweb_1_manual(
        self,
        no: int | None,
        name: str,
        h: float,
        b: float,
        tw: float,
        tf: float,
        bs: float,
        ts: float,
    ) -> Section:
        """创建双槽钢+腹板截面1(BUDoubleCWeb1)，手动输入尺寸。字段顺序与命令流一致。"""
        return self._shaped_steel(
            osis_section_shaped_steel_bu_double_cweb_1, no, name, "BUDoubleCWeb1", H=h, B=b, Tw=tw, Tf=tf, Bs=bs, Ts=ts
        )

    def create_shaped_steel_bu_double_cweb_1_catalog(
        self,
        no: int | None,
        name: str,
        code: str,
        designation: str,
        bs: float,
        ts: float,
    ) -> Section:
        """创建双槽钢+腹板截面1(BUDoubleCWeb1)，从型钢库选型。字段顺序与命令流一致。"""
        return self._shaped_steel(
            osis_section_shaped_steel_bu_double_cweb_1_catalog, no, name, "BUDoubleCWeb1", Code=code, Designation=designation, Bs=bs, Ts=ts
        )

    def create_shaped_steel_bu_double_cweb_1(
        self,
        no: int | None,
        name: str,
        use_catalog: Literal[0, 1] = 0,
        h: float | None = None,
        b: float | None = None,
        tw: float | None = None,
        tf: float | None = None,
        bs: float | None = None,
        ts: float | None = None,
        code: str | None = None,
        designation: str | None = None,
    ) -> Section:
        """创建双槽钢+腹板截面1(BUDoubleCWeb1)。

        .. deprecated::
            改用 :meth:`create_shaped_steel_bu_double_cweb_1_manual` / :meth:`create_shaped_steel_bu_double_cweb_1_catalog`，
            字段与命令流一一对应。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            use_catalog: 0=手动输入参数，1=从型钢库选型
            h: 截面高
            b: 截面宽
            tw: 腹板厚
            tf: 翼缘厚
            bs: 连接板宽
            ts: 连接板厚
            code: 规范名称（GB_YB / GB_YB05 / GB50018_02），use_catalog=1 时使用
            designation: 型钢型号，use_catalog=1 时使用
        """
        if use_catalog:
            return self.create_shaped_steel_bu_double_cweb_1_catalog(no, name, code, designation, bs, ts)
        return self.create_shaped_steel_bu_double_cweb_1_manual(no, name, h, b, tw, tf, bs, ts)

    def create_shaped_steel_bu_double_cweb_2_manual(
        self,
        no: int | None,
        name: str,
        h: float,
        b: float,
        tw: float,
        tf: float,
        bs: float,
        ts: float,
    ) -> Section:
        """创建双槽钢+腹板截面2(BUDoubleCWeb2)，手动输入尺寸。字段顺序与命令流一致。"""
        return self._shaped_steel(
            osis_section_shaped_steel_bu_double_cweb_2, no, name, "BUDoubleCWeb2", H=h, B=b, Tw=tw, Tf=tf, Bs=bs, Ts=ts
        )

    def create_shaped_steel_bu_double_cweb_2_catalog(
        self,
        no: int | None,
        name: str,
        code: str,
        designation: str,
        bs: float,
        ts: float,
    ) -> Section:
        """创建双槽钢+腹板截面2(BUDoubleCWeb2)，从型钢库选型。字段顺序与命令流一致。"""
        return self._shaped_steel(
            osis_section_shaped_steel_bu_double_cweb_2_catalog, no, name, "BUDoubleCWeb2", Code=code, Designation=designation, Bs=bs, Ts=ts
        )

    def create_shaped_steel_bu_double_cweb_2(
        self,
        no: int | None,
        name: str,
        use_catalog: Literal[0, 1] = 0,
        h: float | None = None,
        b: float | None = None,
        tw: float | None = None,
        tf: float | None = None,
        bs: float | None = None,
        ts: float | None = None,
        code: str | None = None,
        designation: str | None = None,
    ) -> Section:
        """创建双槽钢+腹板截面2(BUDoubleCWeb2)。

        .. deprecated::
            改用 :meth:`create_shaped_steel_bu_double_cweb_2_manual` / :meth:`create_shaped_steel_bu_double_cweb_2_catalog`，
            字段与命令流一一对应。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            use_catalog: 0=手动输入参数，1=从型钢库选型
            h: 截面高
            b: 截面宽
            tw: 腹板厚
            tf: 翼缘厚
            bs: 连接板宽
            ts: 连接板厚
            code: 规范名称（GB_YB / GB_YB05 / GB50018_02），use_catalog=1 时使用
            designation: 型钢型号，use_catalog=1 时使用
        """
        if use_catalog:
            return self.create_shaped_steel_bu_double_cweb_2_catalog(no, name, code, designation, bs, ts)
        return self.create_shaped_steel_bu_double_cweb_2_manual(no, name, h, b, tw, tf, bs, ts)

    def create_shaped_steel_bu_h_with_plates_manual(
        self,
        no: int | None,
        name: str,
        h: float,
        b: float,
        tw: float,
        tf: float,
        c: float,
        ts: float,
    ) -> Section:
        """创建 H 型钢+双板截面(BUHWithPlates)，手动输入尺寸。字段顺序与命令流一致。"""
        return self._shaped_steel(
            osis_section_shaped_steel_bu_h_with_plates, no, name, "BUHWithPlates", H=h, B=b, Tw=tw, Tf=tf, C=c, Ts=ts
        )

    def create_shaped_steel_bu_h_with_plates_catalog(
        self,
        no: int | None,
        name: str,
        code: str,
        designation: str,
        c: float,
        ts: float,
    ) -> Section:
        """创建 H 型钢+双板截面(BUHWithPlates)，从型钢库选型。字段顺序与命令流一致。"""
        return self._shaped_steel(
            osis_section_shaped_steel_bu_h_with_plates_catalog, no, name, "BUHWithPlates", Code=code, Designation=designation, C=c, Ts=ts
        )

    def create_shaped_steel_bu_h_with_plates(
        self,
        no: int | None,
        name: str,
        use_catalog: Literal[0, 1] = 0,
        h: float | None = None,
        b: float | None = None,
        tw: float | None = None,
        tf: float | None = None,
        c: float | None = None,
        ts: float | None = None,
        code: str | None = None,
        designation: str | None = None,
    ) -> Section:
        """创建 H 型钢+双板截面(BUHWithPlates)。

        .. deprecated::
            改用 :meth:`create_shaped_steel_bu_h_with_plates_manual` / :meth:`create_shaped_steel_bu_h_with_plates_catalog`，
            字段与命令流一一对应。

        Args:
            no: 截面编号，不填则自动分配
            name: 截面名称
            use_catalog: 0=手动输入参数，1=从型钢库选型
            h: 截面高
            b: 截面宽
            tw: 腹板厚
            tf: 翼缘厚
            c: 板中心距
            ts: 板厚
            code: 规范名称（GB_YB / GB_YB05 / GB50018_02），use_catalog=1 时使用
            designation: 型钢型号，use_catalog=1 时使用
        """
        if use_catalog:
            return self.create_shaped_steel_bu_h_with_plates_catalog(no, name, code, designation, c, ts)
        return self.create_shaped_steel_bu_h_with_plates_manual(no, name, h, b, tw, tf, c, ts)


    # ── 截面特性 ────────────────────────────────

    def set_prop_mod(
        self,
        sec_index: int,
        type: Literal["Part", "Comp"],
        part_id: int,
        area: float,
        sy: float,
        sz: float,
        ixx: float,
        iyy: float,
        izz: float,
        iww: float,
        cent_y: float,
        cent_z: float,
        dy: float,
        dz: float,
        peri_o: float,
        peri_i: float,
    ) -> None:
        """修改截面特性。

        Args:
            sec_index (int): 截面编号。
            type (str): Part=分部截面特性，Comp=组合截面特性。
            part_id (int): type=Part 时为对应分部的特性；type=Comp 时为从 Part1 到当前 part_id 的组合截面特性。
            area (float): 截面面积。
            sy (float): 局部坐标系 y 轴方向的剪切常数。
            sz (float): 局部坐标系 z 轴方向的剪切常数。
            ixx (float): 绕局部坐标系 x 轴的惯性矩。
            iyy (float): 绕局部坐标系 y 轴的惯性矩。
            izz (float): 绕局部坐标系 z 轴的惯性矩。
            iww (float): 翅曲惯性矩。
            cent_y (float): 质心在局部坐标系 y 轴方向的坐标值。
            cent_z (float): 质心在局部坐标系 z 轴方向的坐标值。
            dy (float): 沿局部坐标系 y 轴方向的截面偏心。
            dz (float): 沿局部坐标系 z 轴方向的截面偏心。
            peri_o (float): 截面外轮廓周长。
            peri_i (float): 截面内轮廓周长。

        Raises:
            RuntimeError: 修改失败时抛出
        """
        ok, err = osis_sec_prop_mod(
            sec_index, type, part_id, area, sy, sz, ixx, iyy, izz, iww,
            cent_y, cent_z, dy, dz, peri_o, peri_i,
        )
        if not ok:
            raise RuntimeError(f"修改截面 {sec_index} 特性失败: {err}")

    def set_prop_factor(
        self,
        n_sec: int,
        area_factor: float,
        sy_factor: float,
        sz_factor: float,
        ixx_factor: float,
        iyy_factor: float,
        izz_factor: float,
    ) -> None:
        """设置截面特性调整系数。

        Args:
            n_sec (int): 截面编号。
            area_factor (float): 面积调整系数。
            sy_factor (float): Y 向剪切常数调整系数。
            sz_factor (float): Z 向剪切常数调整系数。
            ixx_factor (float): X 轴抗扭惯性矩调整系数。
            iyy_factor (float): Y 轴抗弯惯性矩调整系数。
            izz_factor (float): Z 轴抗弯惯性矩调整系数。

        Raises:
            RuntimeError: 设置失败时抛出
        """
        ok, err = osis_section_prop_factor(
            n_sec, area_factor, sy_factor, sz_factor,
            ixx_factor, iyy_factor, izz_factor,
        )
        if not ok:
            raise RuntimeError(f"设置截面 {n_sec} 特性调整系数失败: {err}")

    def delete(self, no: int) -> None:
        '''删除截面

        Args:
            no (int): 截面编号

        Raises:
            DependencyError: 存在依赖项时
            RuntimeError: 删除失败时抛出异常
        '''
        deps = self.get_dependencies(no)
        raise_if_occupied("Section", deps, no=no)
        ok, err = osis_section_del(no)
        if not ok:
            raise RuntimeError(f"删除截面 {no} 失败: {err}")

    def renumber(self, old_no: int, new_no: int) -> None:
        '''修改截面编号

        Args:
            old_no (int): 旧截面编号
            new_no (int): 新截面编号

        Raises:
            RuntimeError: 修改失败时抛出
        '''
        ok, err = osis_section_mod(old_no, new_no)
        if not ok:
            raise RuntimeError(f"修改截面编号 {old_no} -> {new_no} 失败: {err}")

    # ── 查询 ──────────────────────────────────

    def get(self, no: int | list[int], expected_cls: type[Section] = Section) -> None | Section | list[Section | None]:
        '''根据编号获取单个或多个截面 (O(k))

        Args:
            no (int|list): 截面编号或编号列表
            expected_cls (type[Section]): 期望的 Section 子类类型

        Returns:
            单个 Section 对象或对象列表；不存在返回 None

        Raises:
            TypeError: 不支持的编号类型
            RuntimeError: 接口调用失败时抛出
        '''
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
        resp = osis_client("GetSectionInfoByNos", {"no": no})
        if not resp['success']:
            raise RuntimeError(f"{resp['error']}")
        secs = [expected_cls._from_dict(d) if d else None for d in resp.get("data", [])]
        if len(secs) == 0:
            return None
        elif len(secs) == 1:
            return secs[0]
        return secs

    def all(self) -> list[Section]:
        '''获取所有截面

        Returns:
            全部 Section 对象列表
        '''
        return self._load()

    def count(self) -> int:
        '''获取截面总数

        Returns:
            截面数量
        '''
        return len(self._load())

    def clear(self)->None:
        '''清空所有截面'''
        try:
            [self.delete(s.no) for s in self.all()]
        except Exception as e:
            raise Exception(f"清空所有截面失败: {e}，被占用,无法删除")

    def __repr__(self) -> str:
        return f"SectionManager()"


# ──────────────────────────────────────────────
# 全局单例
# ──────────────────────────────────────────────

section_manager = SectionManager()