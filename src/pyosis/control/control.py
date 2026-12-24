from typing import Literal

from ..core import REGISTRY

@REGISTRY.register("Unit")
def osis_unit(eLength: Literal["mm", "cm", "m", "in"], eForce: Literal["N", "kN", "MN", "lbf", "tonf"]):
    '''
    设置单位制

    Args:
        eLength (str): 长度单位，mm / cm / m / in
        eForce (str): 力单位，N / kN / MN / lbf / tonf
    Returns:
        tuple (bool, str): 是否成功，失败原因
    '''
    pass

@REGISTRY.register("ServeForce")
def osis_serve_force(mode: Literal[0, 1, 2, 3]):
    """运营阶段采用成桥初始内力：0 关闭、1 梁和桁架、2 仅梁、3 仅桁架。"""


@REGISTRY.register("CForceMode")
def osis_cable_force_mode(mode: Literal["Add", "Replace"] = "Add"):
    """体外索力（CFORCE 的 Ex 类型）控制方式：Add 增加索力、Replace 调整到输入值。"""


@REGISTRY.register("Midas")
def osis_midas(enabled: bool | int):
    """设置 MIDAS 兼容计算，影响刚臂、梁截面及钢束荷载。"""


@REGISTRY.register("StructType")
def osis_struct_type(dx: int, dy: int, dz: int, rx: int, ry: int, rz: int):
    """设置三个平动和三个转动自由度，1 激活、0 约束。"""


@REGISTRY.register("StageControl")
def osis_stage_control(
    enabled: int, creep: int, shrink: int, iterations: int = 5, tolerance: float = 0.01,
    only_element_coef: int = 0, geometric: int = 1, internal: int = 0, internal_points: int = 2,
    auto: int = 1, n10: int = 2, n100: int = 5, n1000: int = 7, n5000: int = 10,
    n10000: int = 20, tendon_loss: int = 1,
):
    """设置施工阶段收缩徐变控制（OSIS 5.2 起），省略项恢复默认值。"""


@REGISTRY.register("Acel")
def osis_acel(dG: float = 9.8066):
    '''
    定义或修改重力加速度值
    
    Args:
        dG (float): 重力加速度值
    Returns:
        tuple (bool, str): 是否成功，失败原因
    '''
    pass

@REGISTRY.register("CalcTendon")
def osis_calc_tendon(bFlag: int=1):
    '''
    是否计算预应力
    
    Args:
        bFlag (bool): 1=开，0=关

    Returns:
        tuple (bool, str): 是否成功，失败原因
    '''
    pass

@REGISTRY.register("CalcConForce")
def osis_calc_con_force(bFlag: int=1):
    '''
    是否计算并发反力
    
    Args:
        bFlag (bool): 1=开，0=关

    Returns:
        tuple (bool, str): 是否成功，失败原因
    '''
    pass

@REGISTRY.register("CalcShrink")
def osis_calc_shrink(bFlag: int=1):
    '''
    是否计算收缩
    
    Args:
        bFlag (bool): 1=开，0=关

    Returns:
        tuple (bool, str): 是否成功，失败原因
    '''
    pass

@REGISTRY.register("CalcCreep")
def osis_calc_creep(bFlag: int=1):
    '''
    是否计算徐变
    
    Args:
        bFlag (bool): 1=开，0=关

    Returns:
        tuple (bool, str): 是否成功，失败原因
    '''
    pass

@REGISTRY.register("CalcShear")
def osis_calc_shear(bFlag: int=1):
    '''
    是否计算剪切
    
    Args:
        bFlag (bool): 1=开，0=关

    Returns:
        tuple (bool, str): 是否成功，失败原因
    '''
    pass

@REGISTRY.register("CalcRlx")
def osis_calc_rlx(bFlag: int=1):
    '''
    是否计算钢束松弛
    
    Args:
        bFlag (bool): 1=开，0=关

    Returns:
        tuple (bool, str): 是否成功，失败原因
    '''
    pass

@REGISTRY.register("ModLocCoor")
def osis_mod_loc_coor(bFlag: int=1):
    '''
    是否修改变截面单元局部坐标轴来计算内力/应力
    
    Args:
        bFlag (bool): 1=开，0=关

    Returns:
        tuple (bool, str): 是否成功，失败原因
    '''
    pass

@REGISTRY.register("CalcRebarGravity")
def osis_calc_rebar_gravity(bFlag: int=1):
    '''
    是否考虑钢筋钢束自重

    Args:
        bFlag (bool): 1=考虑，0=不考虑

    Returns:
        tuple (bool, str): 是否成功，失败原因
    '''
    pass

@REGISTRY.register("IncRebar")
def osis_inc_rebar(bFlag: int=1):
    '''
    是否考虑钢筋对截面几何特性的影响

    Args:
        bFlag (bool): 1=考虑，0=不考虑

    Returns:
        tuple (bool, str): 是否成功，失败原因
    '''
    pass

@REGISTRY.register("IncTendon")
def osis_inc_tendon(bFlag: int=1):
    '''
    是否考虑钢束自重及钢束对截面几何特性的影响
    
    Args:
        bFlag (bool): 1=开，0=关

    Returns:
        tuple (bool, str): 是否成功，失败原因
    '''
    pass