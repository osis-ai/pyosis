"""读取 OSIS 结果。在线使用 engine.result，离线使用 ResultManager(工程目录)。"""

from .manager import ResultManager, result_manager
from .mechanics import (
    STRENGTH,
    bridge_stage,
    bridge_stages,
    collect_results,
    concrete_strength,
    estimate_self_weight,
    girder_elements,
    metrics,
    split_dead_prestress,
    stress_extremes,
)

__all__ = [
    "ResultManager",
    "result_manager",
    "STRENGTH",
    "bridge_stage",
    "bridge_stages",
    "collect_results",
    "concrete_strength",
    "estimate_self_weight",
    "girder_elements",
    "metrics",
    "split_dead_prestress",
    "stress_extremes",
]
