"""
Interfaces of OSIS functions

========

钢束相关

"""

from typing import Literal
from ..core import REGISTRY

@REGISTRY.register("TdProp")
def osis_tendon_prop_pre_area0(strName: str, eType: Literal["PRE"]="PRE", nMat: int=1, 
                               bArea: Literal[0]=0, dVal: float=10,  
                               dDeltaT: float=10, dTensioningCoeff: float=1.0, dRelaxationCoeff: float=1.0,
                               strands: int | None = None):
    '''
    钢束特性-先张法-用户输入面积
    
    Args:
        strName (str): 钢束特性名称 
        eType (str): 钢束特性类型，固定为PRE
        nMat (int): 材料编号
        bArea (int): 0 = 用户输入，固定为0
        dVal (float): 单根面积（当前长度单位的平方）
        dDeltaT (float): 与台座温差
        dTensioningCoeff (float): 张拉系数
        dRelaxationCoeff (float): 松弛系数
        strands (int): 每束根数，5.2 可选，缺省为 1

    Returns:
        tuple (bool, str): 是否成功，失败原因
    '''
    pass

@REGISTRY.register("TdProp")
def osis_tendon_prop_pre_area1(strName: str, eType: Literal["PRE"]="PRE", nMat: int=1, 
                               bArea: Literal[1]=1, eCode: Literal["GBT5224_2014", "GBT20065_2016"]="GBT5224_2014", dDiameter: float=1, nNum: int=10, 
                               dDeltaT: float=10, dTensioningCoeff: float=1.0, dRelaxationCoeff: float=1.0):
    '''
    钢束特性-先张法-按规范输入面积
    
    Args:
        strName (str): 钢束特性名称 
        eType (str): 钢束特性类型，固定为PRE
        nMat (int): 材料编号
        bArea (int): 1 = 按规范输入，固定为1
        eCode (str): 规范名
            * GBT5224_2014
            * GBT20065_2016
        dDiameter (float): 公称直径
        nNum (int)：每束钢束根数
        dDeltaT (float): 与台座温差
        dTensioningCoeff (float): 张拉系数
        dTelaxationCoeff (float): 松弛系数

    Returns:
        tuple (bool, str): 是否成功，失败原因
    '''
    pass

@REGISTRY.register("TdProp")
def osis_tendon_prop_in_area0(strName: str, eType: Literal["IN"]="IN", nMat: int=1, 
                               bArea: int=0, dVal: float=10, 
                               dPipe: float=10, dFrictionCoeff: float=1.0, dDeviationCoeff: float=1.0, dStartingDefor: float=0.0, dEndDefor: float=0.0, dTensioningCoeff: float=1, dRelaxationCoeff: float=1.0,
                               strands: int | None = None):
    '''
    钢束特性-后张法-体内-用户输入
    
    Args:
        strName (str): 钢束特性名称 
        eType (str): 钢束特性类型，固定为IN
        nMat (int): 材料编号
        bArea (int): 0 = 用户输入，固定为0
        dVal (float): 单根面积（当前长度单位的平方）
        dPipe (float): 管道直径
        dFrictionCoeff (float): 摩擦系数
        dDeviationCoeff (float): 偏差系数
        dStartingDefor (float): 起点变形
        dEndDefor (float): 终点变形
        dTensioningCoeff (float): 张拉系数
        dRelaxationCoeff (float): 松弛系数
        strands (int): 每束根数，5.2 可选，缺省为 1

    Returns:
        tuple (bool, str): 是否成功，失败原因
    '''
    pass

@REGISTRY.register("TdProp")
def osis_tendon_prop_in_area1(strName: str, eType: Literal["IN"]="IN", nMat: int=1, 
                              bArea: Literal[1]=1, eCode: Literal["GBT5224_2014", "GBT20065_2016"]="GBT5224_2014", dDiameter: float=1, nNum: int=10, 
                              dPipe: float=10, dFrictionCoeff: float=1.0, dDeviationCoeff: float=1.0, dStartingDefor: float=0.0, dEndDefor: float=0.0, dTensioningCoeff: float=1, dRelaxationCoeff: float=1.0):
    '''
    钢束特性-后张法-体内-按规范输入面积
    
    Args:
        strName (str): 钢束特性名称 
        eType (str): 钢束特性类型，固定为IN
        nMat (int): 材料编号
        bArea (int): 1 = 按规范输入，固定为1
        eCode (str): 规范名
            * GBT5224_2014
            * GBT20065_2016
        dDiameter (float): 公称直径
        nNum (int)：每束钢束根数
        dPipe (float): 管道直径
        frictionCoeff (float): 摩擦系数
        deviationCoeff (float): 偏差系数
        startingDefor (float): 起点变形
        endDefor (float): 终点变形
        dTensioningCoeff (float): 张拉系数
        dTelaxationCoeff (float): 松弛系数

    Returns:
        tuple (bool, str): 是否成功，失败原因
    '''
    pass

@REGISTRY.register("TdProp")
def osis_tendon_prop_ex_area0(strName: str, eType: Literal["EX"]="EX", nMat: int=1, 
                              bArea: Literal[0]=0, dVal: float=1, 
                              dPipe: float=10, dFrictionCoeff: float=1.0, dStartingDefor: float=0.0, dEndDefor: float=0.0, dTensioningCoeff: float=1, dRelaxationCoeff: float=1.0,
                               strands: int | None = None):
    '''
    钢束特性-后张法-体外-用户输入
    
    Args:
        strName (str): 钢束特性名称 
        eType (str): 钢束特性类型，固定为EX
        nMat (int): 材料编号
        bArea (int): 0 = 用户输入，固定为0
        dVal (float): 单根面积（当前长度单位的平方）
        dPipe (float): 管道直径
        dFrictionCoeff (float): 摩擦系数
        dStartingDefor (float): 起点变形
        dEndDefor (float): 终点变形
        dTensioningCoeff (float): 张拉系数
        dRelaxationCoeff (float): 松弛系数
        strands (int): 每束根数，5.2 可选，缺省为 1

    Returns:
        tuple (bool, str): 是否成功，失败原因
    '''
    pass

@REGISTRY.register("TdProp")
def osis_tendon_prop_ex_area1(strName: str, eType: Literal["EX"]="EX", nMat: int=1, 
                              bArea: Literal[1]=1, eCode: Literal["GBT5224_2014", "GBT20065_2016"]="GBT5224_2014", dDiameter: float=1, nNum: int=10,
                              dPipe: float=10, dFrictionCoeff: float=1.0, dStartingDefor: float=0.0, dEndDefor: float=0.0, dTensioningCoeff: float=1, dRelaxationCoeff: float=1.0):
    '''
    钢束特性-后张法-体外-按规范输入面积
    
    Args:
        strName (str): 钢束特性名称 
        eType (str): 钢束特性类型，固定为EX
        nMat (int): 材料编号
        bArea (int): 1 = 按规范输入，固定为1
        eCode (str): 规范名
            * GBT5224_2014
            * GBT20065_2016
        dDiameter (float): 公称直径
        nNum (int)：每束钢束根数
        dPipe (float): 管道直径
        dFrictionCoeff (float): 摩擦系数
        dStartingDefor (float): 起点变形
        dEndDefor (float): 终点变形
        dTensioningCoeff (float): 张拉系数
        dTelaxationCoeff (float): 松弛系数

    Returns:
        tuple (bool, str): 是否成功，失败原因
    '''
    pass

@REGISTRY.register("TdPropDel")
def osis_tendon_prop_del(strName: str):
    '''
    删除钢束特性
    
    Args:
        strName (str): 钢束特性名称

    Returns:
        tuple (bool, str): 是否成功，失败原因
    '''
    pass

@REGISTRY.register("TdPropMod")
def osis_tendon_prop_mod(strOldName: str, strNewName: str):
    '''
    修改钢束特性

    Args:
        strOldName (str): 旧名称
        strNewName (str): 新名称
       
    Returns:
        tuple (bool, str): 是否成功，失败原因
    '''
    pass

@REGISTRY.register("TdShape")
def osis_tendon_shape_spl3d(strName: str, nNum: int, strProp: str, strElementGroup: str, strLayoutType: Literal["SPL3D"], strCurveName: str):
    '''
    定义钢束形状-3D样条

    Args:
        strName (str): 名称
        nNum (int): 钢束数量
        strProp (str): 钢束特性
        strElementGroup (str): 作用的单元组
        strLayoutType (str): 形状类型，固定为SPL3D
        strCurveName (str): 样条曲线名称

    Returns:
        tuple (bool, str): 是否成功，失败原因
    '''
    pass

@REGISTRY.register("TdShape")
def osis_tendon_shape_arc3d(strName: str, nNum: int, strProp: str, strElementGroup: str, strLayoutType: Literal["ARC3D"], strCurveName: str):
    '''
    定义钢束形状-3D圆弧

    Args:
        strName (str): 名称
        nNum (int): 钢束数量
        strProp (str): 钢束特性
        strElementGroup (str): 作用的单元组
        strLayoutType (str): 形状类型，固定为ARC3D
        strCurveName (str): 样条曲线名称

    Returns:
        tuple (bool, str): 是否成功，失败原因
    '''
    pass

@REGISTRY.register("TdShape")
def osis_tendon_shape_arc2d(strName: str, nNum: int, strProp: str, strElementGroup: str, strLayoutType: Literal["ARC2D"], eType: Literal[0, 1], param: list):
    '''
    定义钢束形状-2D圆弧

    Args:
        strName (str): 名称
        nNum (int): 钢束数量
        strProp (str): 钢束特性
        strElementGroup (str): 作用的单元组
        strLayoutType (str): 形状类型，固定为ARC2D
        eType (int): 参考类型
            * 0 = 距离
            * 1 = 坐标
        param (list): 
            - eType = 0 时需要填入：
                竖弯参考位置-梁顶缘线，
                竖弯样条曲线名称，
                平弯参考位置-梁中心线，
                平弯样条曲线名称
            - eType = 1 时需要填入：
                竖弯样条曲线名称，
                平弯样条曲线名称

    Returns:
        tuple (bool, str): 是否成功，失败原因
    '''
    pass

@REGISTRY.register("TdShapeDel")
def osis_tendon_shape_del(strName: str):
    '''
    删除钢束形状

    Args:
        strName (str): 名称

    Returns:
        tuple (bool, str): 是否成功，失败原因
    '''
    pass

@REGISTRY.register("TdShapeMod")
def osis_tendon_shape_mod(strOldName: str, strNewName: str):
    '''
    修改钢束形状

    Args:
        strOldName (str): 钢束形状名称
        strNewName (str): 新名称
       
    Returns:
        tuple (bool, str): 是否成功，失败原因
    '''
    pass

@REGISTRY.register("LayoutTS")
def osis_layout_tendons(strShapeName: str, eLayoutType: Literal["GLOBAL", "ELEMENT"], nEle: int=None, nBeg: Literal[0, 1]=None, nDir: Literal[0, 1]=None, dOffsetX: float=None, dOffsetY: float=None, dOffsetZ: float=None):
    '''
    修改钢束形状

    Args:
        strShapeName (str): 钢束形状名称
        eLayoutType (str): 分配钢束形状的方法
            * GLOBAL= 参考整体坐标系原点
            * ELEMENT = 参考单元分配
        
        < 下面的参数仅当 eLayoutType = "ELEMENT" 时要填 >
        nEle (int): 参考单元编号
        nBeg (int): 起点
            * 0 = i
            * 1 = j
        nDir (int): 方向
            * 0 = i->j
            * 1 = j->i
        dOffsetX (float): x方向起点偏移
        dOffsetY (float): y方向起点偏移
        dOffsetZ (float): z方向起点偏移
       
    Returns:
        tuple (bool, str): 是否成功，失败原因
    '''
    pass


@REGISTRY.register("WipeTS")
def osis_wipe_tendons(strShapeName: str):
    '''
    擦除已布置钢束形状

    Args:
        strShapeName (str): 钢束形状名称
       
    Returns:
        tuple (bool, str): 是否成功，失败原因
    '''
    pass

@REGISTRY.register("BottomTS")
def osis_bottom_tendons(TdShapeName: str, bBot: int, *Bot: int):
    '''
    定义是否沿梁单元底板布置钢束形状

    Args:
        TdShapeName (str): 钢束形状名称
        bBot (int): 是否沿底板布置
            * 0 = 不沿底板布置
            * 1 = 沿底板布置
        *Bot (int): 底板布置钢束对应的样条曲线行号，数量不限
            （如 Bot_i, Bot_j, Bot_k, ...）

    Returns:
        tuple (bool, str): 是否成功，失败原因
    '''
    pass