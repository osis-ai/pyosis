"""模型读取与构造量计算。

- :func:`read_model` / :func:`read_out`：OSIS 命令流 → :class:`Model`
- :func:`quantities`：模型 → 构造量 dict
- :func:`snapshot`：模型 → 界面/AI 直接显示的 ``[{group, name, value, unit}]``
- :func:`diff_models`：两个模型的对象级与构造量级差异
"""

from .schema import Model, ModelSnapshot
from . import fields
from .reader import from_calls, read_model, read_out, expand_ids
from .quantities import quantities, snapshot, curve_geometry, shape_geometry, tension_ages, section_area
from .quantities import (
    main_sections, girder_segments, concrete_grades, web_count, web_total_width,
    plate_clear_span, web_clear_height, is_diaphragm, line_load_cases,
)
from .diff import diff_models
from .design import check_design, check_model, check_table

__all__ = [
    "Model",
    "ModelSnapshot",
    "from_calls",
    "fields",
    "read_model",
    "read_out",
    "expand_ids",
    "quantities",
    "snapshot",
    "main_sections",
    "girder_segments",
    "concrete_grades",
    "web_count",
    "web_total_width",
    "plate_clear_span",
    "web_clear_height",
    "is_diaphragm",
    "line_load_cases",
    "diff_models",
    "check_design",
    "check_model",
    "check_table",
    "curve_geometry",
    "shape_geometry",
    "tension_ages",
    "section_area",
]
