'''
pyosis.stage.define 的 Docstring
'''

from typing import Literal
from ..core import REGISTRY

@REGISTRY.register("StgEle")
def osis_stage_element(nIndex: int, eOP: Literal[1, 0], eType: Literal[1, 0], strGroupName: str, nBirth: float = None, ePart: Literal[0, 1, 2]=None):
    """通过单元组激活单元

    Args:
        nIndex (int): 施工阶段编号
        eOP (int): 操作
            * 1 = 添加
            * 0 = 移除
        eType (int): 
            * 1 = 激活
            * 0 = 钝化
        strGroupName (str): 待操作的单元组名称
        nBirth (float): 龄期（天），可为 0 或小数。eOP = 1 时激活、钝化都必填；eOP = 0 时设置为 None
        ePart (int): 组合结构的分部。eOP = 1 时必填；eOP = 0 时设置为 None
            * 0 = 全部激活
            * 1 = 仅钢材部分
            * 2 = 仅混凝土部分
        
    Returns:
        tuple (bool, str): 返回一个元组，包含：
            - bool: 操作是否成功
            - str: 失败原因（如果操作失败）

    Notes:
        施工阶段将按照编号顺序升序排列
    """
    pass

@REGISTRY.register("StgBd")
def osis_stage_boundary(nIndex: int, eOP: Literal[1, 0], eType: Literal[1, 0], strGroupName: str, nPos: int = None):
    """通过边界组激活/钝化边界

    Args:
        nIndex (int): 施工阶段编号
        eOP (int): 操作
            * 1 = 添加
            * 0 = 移除
        eType (int):
            * 1 = 激活
            * 0 = 钝化
        strGroupName (str): 待操作的边界组名称
        nPos (int): 变形位置，可缺省（None）
            * 1 = 变形前（默认）
            * 0 = 变形后

    Returns:
        tuple (bool, str): 返回一个元组，包含：
            - bool: 操作是否成功
            - str: 失败原因（如果操作失败）

    Notes:
        施工阶段将按照编号顺序升序排列
    """
    pass

@REGISTRY.register("StgSteps")
def osis_stage_steps(nIndex: int, *days: float | str):
    """设置施工阶段的全部子步骤（OSIS 5.2 起）

    命令流：StgSteps, Index, day1[, day2, ...] 或 StgSteps, Index, CLEAR

    Args:
        nIndex (int): 施工阶段编号
        *days (float): 从本阶段开始累计的天数，严格递增、大于 0 且小于阶段持续时间；
            只传 "CLEAR" 时清空

    Returns:
        tuple (bool, str): 是否成功，失败原因
    """
    pass

@REGISTRY.register("StgCreepCoef")
def osis_stage_creep_coef(nIndex: int, nElement: int, value: float | str):
    """设置单元在施工阶段内的徐变系数增量（OSIS 5.2 起）

    命令流：StgCreepCoef, StageNo, ElementNo, Value 或 REMOVE

    Args:
        nIndex (int): 施工阶段编号
        nElement (int): 单元编号
        value (float): 无量纲徐变系数增量，非负；0 保存一条显式零记录，"REMOVE" 删除记录

    Returns:
        tuple (bool, str): 是否成功，失败原因
    """
    pass

@REGISTRY.register("StgLc")
def osis_stage_loadcase(nIndex: int, eOP: Literal[1, 0, "EDIT"], eType: Literal[1, 0], strRefLCName: str, strLCName: str, time: float | str = None):
    """激活/钝化荷载工况

    Args:
        nIndex (int): 施工阶段编号
        eOP (int): 操作
            * 1 = 添加
            * 0 = 移除
            * EDIT = 原位修改已有记录的状态和时点（5.2），strRefLCName 留空
        eType (int): 
            * 1 = 激活
            * 0 = 钝化
        strRefLCName (str): 参考当前施工阶段内的工况名称
        strLCName (str): 待操作的荷载工况名称
        time (str|float): 生效时点（5.2），可缺省（None，即 FIRST）
            * FIRST = 阶段开始
            * 天数 = StgSteps 已定义的累计天数
            * LAST = 阶段结束
        
    Returns:
        tuple (bool, str): 返回一个元组，包含：
            - bool: 操作是否成功
            - str: 失败原因（如果操作失败）
    
    Example:
        >>> osis_stage(1,"阶段1",3.0)
        >>> osis_stage_element(1,1,1,"墩",5.0,0)
        >>> osis_stage_boundary(1,1,1,"固结")
        >>> osis_stage_loadcase(1,1,1,"","自定义工况1")
        >>> result = osis_stage_loadcase(1,1,1,"自定义工况1","自定义工况2")  # 在 自定义工况1 之后插入一个激活的 自定义工况2
        >>> (True, "")
    """
    pass

@REGISTRY.register("StgAnal")
def osis_stage_analysis(nIndex: int, eOP: Literal[1, 0], eType: Literal["MODAL", "SETL", "RSPEC", "LIVE", "BUCKLE", "LTM", "TRANS", "SEAST"], strLCName: str = None):
    """激活分析工况,分析工况默认在每个施工阶段的静力工况之后，不同分析工况无先后顺序

    Args:
        nIndex (int): 施工阶段编号
        eOP (int): 操作
            * 1 = 添加
            * 0 = 移除
        eType (int): 类型
            * MODAL = 模态
            * SETL = 沉降
            * RSPEC = 反应谱
            * LIVE = 活载
            * BUCKLE = 屈曲
            * LTM = 荷载转质量
            * TRANS = 瞬态
            * SEAST = 海况
        strLCName (str): 待操作的荷载工况名称。除 MODAL 外均为必填
        
    Returns:
        tuple (bool, str): 返回一个元组，包含：
            - bool: 操作是否成功
            - str: 失败原因（如果操作失败）
    
    Example:
        >>> osis_stage(1,"阶段1",3.0)
        >>> osis_stage_element(1,1,1,"墩",5.0,0)
        >>> osis_stage_boundary(1,1,1,"固结")
        >>> osis_stage_analysis(1,1,"MODAL")
        >>> osis_stage_analysis(1,1,"RSPEC","反应谱1")
        >>> osis_stage_analysis(1,1,"SETL","沉降分析")
        >>> result = osis_stage_analysis(1,1,"LIVE","活载分析")
        >>> (True, "")
    """
    pass
