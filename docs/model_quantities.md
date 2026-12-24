# 读模型与构造量（`pyosis.model`）

pyosis 负责把 OSIS 命令流读成结构化数据并算出构造量；阈值、判定、扣分、报告
不在本仓库，由调用方按自己的规则使用这些量。

## 从同一份导出生成 Python 与分析快照

OSIS 引擎持有实际模型。`.out` 是当前的兼容输入和回滚格式；`read_out` 先转换为 Python API 调用，再读取其中的命名参数。既要脚本又要量算时，复用同一份转换结果：

```python
from pathlib import Path
from pyosis.transfer import read_calls, coverage, render_calls
from pyosis.model import from_calls, quantities

calls = read_calls(Path("bridge.out").read_bytes())
lines = render_calls(calls)     # Python 调用行；不会执行
params = quantities(from_calls(calls))
print(coverage(calls))
```

`write_prep_calls(calls, prep_dir)`（`pyosis.transfer.out_to_python`）可以写入已创建的空目录，勿覆盖工程原有参数化源码。`coverage` 按合并矩阵后的调用计数：`bound` 是已映射的调用，`fallback` 是保留原命令的 `engine.run`，其中 `binding_errors` 单列参数不匹配，`skipped` 单列跳过项。覆盖率不能证明重建或求解等价。只在可信环境执行经过检查的脚本。

## API 一览

| API | 模块 | 说明 |
|---|---|---|
| `read_model(path=None, *, engine=None)` | `pyosis.model.reader`（顶层 `pyosis.read_model`） | 读 .out 成 `Model`；**传了 path 只读文件、不连 OSIS**，不传则导出当前 OSIS 实例 |
| `read_out(text, source=None)` | `pyosis.model.reader` | 直接读命令流文本 |
| `fields.resolve` / `fields.parse` / `fields.method` | `pyosis.model.fields` | 命令名 + 字段 → pyosis 方法的形参名 / 命名 dict / 落到的方法 |
| `quantities(model)` | `pyosis.model.quantities`（顶层 `pyosis.quantities`） | 构造量 dict |
| `snapshot(model)` | `pyosis.model.quantities`（顶层 `pyosis.snapshot`） | 显示用列表 `[{group, name, value, unit}]` |
| `diff_models(a, b)` | `pyosis.model.diff`（顶层 `pyosis.diff_models`） | 两个模型的对象级 + 构造量级差异 |
| `ModelSnapshot`（兼容名 `Model`） | `pyosis.model.schema` | 临时分析结果，按只读使用，不与引擎同步 |
| `section_area(sec)` / `curve_geometry` / `shape_geometry` / `tension_ages` | `pyosis.model.quantities` | 截面面积估算、钢束线形几何、张拉龄期 |
| `metrics(data)` | `pyosis.result.mechanics` | 求解结果 → 关键指标（kN / kN·m / MPa / mm） |
| `collect_results(engine, last, ...)` | `pyosis.result.mechanics` | 从求解后的实例读结果，整理成 `metrics` 的输入 |
| `girder_elements(nodes, elements)` | `pyosis.result.mechanics` | 按几何识别主梁单元 |
| `bridge_stage(stages)` / `bridge_stages(stages)` | `pyosis.result.mechanics` | 成桥阶段识别（跳过长期徐变与带分析工况的阶段） |
| `split_dead_prestress` / `stress_extremes` | `pyosis.result.mechanics` | 恒载与预应力效应拆分、主梁应力极值 |
| `concrete_strength(grade)` / `STRENGTH` | `pyosis.result.mechanics` | JTG 3362-2018 表 3.1.3 的 fck / ftk |
| `estimate_self_weight(model)` | `pyosis.result.mechanics` | 长度 × 截面面积 × 容重 的自重估算（kN） |

一行取量：

```python
from pyosis import read_model, quantities, snapshot, diff_models

model = read_model("bridge.out")          # 只有 .out 也能用，不连 OSIS
q = quantities(model)                     # 跨径、梁高、板厚、用量、阶段……
rows = snapshot(model)                     # [{group, name, value, unit}]
delta = diff_models("old.out", "new.out") # {"objects": {...}, "quantities": [...]}
```

## `Model` 字段

`nodes`、`elements`（全部单元，梁单元用 `type == "BEAM3D"` 过滤）、`sections`、
`materials`、`rebar`、`element_groups`、`boundary_groups`、`boundaries`、
`load_cases`、`loads`、`tendon_props`、`tendon_shapes`、`curves`、`pst`、
`stages`、`trans_reduction`、`component_thickness`。单位与命令流一致，数值已归一化
（转 float / int、编号范围 `1to10by2` 已展开）。

除节点、组、厚度外，每类对象都带一个 `raw`：按 pyosis 管理层方法的形参名给出的
原始字段。字段名不是手写的，而是跟着 pyosis 自己的代码走——transfer 的
`ROUTES` 决定一条命令落到哪个方法，管理层类上的分发表（`CREATORS`）决定类型
字段落到哪个 `create_*`，方法的形参顺序就是命令流的字段顺序：

```python
from pyosis.model import fields

fields.resolve("Section", ["1", "跨中", "CONVENTIONALBOX", "2.6"])[:5]
# ['no', 'name', 'type', 'h', 'bt_l']
fields.parse("Node", ["1", "0.12", "0", "0"])
# {'no': 1, 'x': 0.12, 'y': 0, 'z': 0}
fields.method("Section", ["1", "跨中", "CONVENTIONALBOX", "2.6"])
# Route(cls=SectionManager, entry='create', method='create_conventionalbox', key=None)
```

管理层改了形参名或顺序，这里跟着变；`tests/test_dispatch_binding.py` 会检查
样例命令流里每条命令的字段都能一一对到形参上。

`stages[no]` 的形状：

```python
{
  "no": 1, "name": "CS1_0号段施工", "duration": 28.0,
  "elements":   [{"group": "0号块单元", "age": 28.0, "activated": True, "part": 0}],
  "loadcases":  [{"name": "0号块单元自重", "activated": True}],
  "boundaries": [{"group": "桥墩1临时支架", "activated": True}],
  "analyses":   [{"type": "LIVE", "name": "中载工况"}],
}
```

## `quantities()` 的键

`bridge_type` / `is_continuous` / `is_prestressed` 三个键由调用方注入，pyosis 不推断
桥型，给 `None`。

测量项：

| 键 | 含义 | 单位 |
|---|---|---|
| `height_exponent` | 梁底变高曲线指数（理论曲线匹配） | — |
| `deck_width` | 桥面宽 | m |
| `cantilever_width` | 悬臂宽（取小的一侧） | m |
| `plate_clear_span` | 板净跨 | m |
| `web_clear_h` | 承托间净高 | m |
| `n_webs` / `tw_total` | 腹板块数 / 腹板总厚 | — / m |
| `mid_section` / `root_section` | 跨中、支点截面名 | — |
| `support_tw` / `support_top` | 支点截面腹板厚、顶板厚 | m |
| `end_diaphragm` | 梁端横隔板证据 `{present, sections, loadcases}` | — |
| `tw_taper_runs` | 腹板变宽过渡段 `{start_element, length, delta, widening}` | — |
| `support_constraints` | 成桥约束矩阵秩与支承节点 `{rank, support_nodes, fixed_dofs}` | — |
| `element_length` | 最长梁单元 `{no, length}` | m |
| `stirrups` | 箍筋布置 `{section, support_zone, interval, area, n_webs, diameter_mm, ...}` | — |
| `tendon_geometry` | 各钢束 `{straight, min_radius, anchor_straight}` | — |
| `anchor_deformation` | 锚具变形（按钢束特性） | m |
| `relaxation_factors` | 松弛系数（按钢束特性） | — |
| `two_end_tension_ratio` | 两端张拉力比（最不利一束） | — |
| `self_weight_factor` | 自重系数 | — |
| `pavement_load_kn_m2` | 桥面铺装集度 | kN/m² |
| `guardrail_line_kn_m` | 护栏线荷载（每侧最小值） | kN/m |
| `gradient_temperature` | 各梯度温度工况 `{lc, T1, T2, sign, ...}` | °C |
| `trans_reduction` | 车道横向折减系数组 | — |
| `stage_durations` | 各阶段 `{no, name, duration}` | 天 |
| `activation_ages` | 各次激活 `{stage, group, age}` | 天 |
| `tension_ages` | 各张拉阶段的梁体龄期 | 天 |

## `diff_models` 输出

```python
{
  "objects": {
    "nodes": {"removed": [...], "added": [...], "modified": [{"key", "field", "before", "after"}]},
    "elements": {...}, "sections": {...}, "materials": {...}, "rebar": {...},
    "element_groups": {...}, "boundary_groups": {...}, "boundaries": {...},
    "load_cases": {...}, "loads": {...}, "tendon_props": {...}, "tendon_shapes": {...},
    "curves": {...}, "pst": {...}, "stages": {...}, "trans_reduction": {...},
    "component_thickness": {...},
  },
  "quantities": [{"group": "总体布置", "name": "主跨", "before": 62.0, "after": 65.0, "unit": "m"}],
}
```

编号类按编号、名字类按名字；`loads` / `pst` / `trans_reduction` 按整条记录比对。
字段名按路径展开，节点坐标这类元组用下标（`[0]` / `[1]` / `[2]`）。

## 管理层分发表（命令流与 pyosis 的唯一接口）

带类型字段的命令（截面、材料、荷载、边界、钢筋……）在管理层都由一张表分发，
表放在类上，transfer、读模型、通用测试共用同一份定义：

| 位置 | 内容 |
|---|---|
| `pyosis.core.dispatch` | `Dispatch`（按下一个字段再分一层）、`WithType`（目标方法自己也接收类型字段）、`call` / `bind` / `table` / `table_of` |
| 类属性 `CREATORS` | 类型 → `create_*` 方法名；类型字段之后的字段原样作为位置实参传下去 |
| 类属性 `TYPE_ALIASES` | 历史类型名 → 现行类型名 |
| 方法上的 `@dispatch_table(...)` | 一个类里多个分发方法各管一张表时用（加劲肋、纵筋、箍筋） |

管理层 `create` 只按类型选方法，不再重排、补位或聚合字段；原来做了这些事的
方法拆成与命令流 1:1 的新方法，旧方法保留成转发封装：

| 旧方法（仍可用） | 1:1 方法 |
|---|---|
| `LoadCase.create_concentrated_force` | `create_point_force` / `create_point_moment` |
| `LoadCase.create_surface_load` | `create_esrfc_load` / `create_fp_load` |
| `LoadCase.create_plane_load` | `create_plane` |
| `SectionManager.create_shaped_steel_*` | `..._manual` / `..._catalog` |
| `BoundaryManager.create_unilnk` | `create_unilnk_tn` / `create_unilnk_ml` |
| `TransOutputManager.create` | `create_node_output` / `create_beam_force_output` / `create_beam_stress_output` / `create_truss_output` / `create_link_output` |

## 兼容性

服务器会固定 osis-python 版本，上述接口发版后保持稳定；`Model` 与
`quantities()` 只增键不改语义。

## 设计参数表

`check_design()` 检查 `<项目目录>/py/设计参数.json`，再从引擎读回模型逐项对照，返回问题列表，空列表为通过；`table_only=True` 只查表。格式见 `pyosis.model.design.EXAMPLE`。

对照梁长、支座位置、混凝土等级、截面外形和面积、钢束束数/根数/竖弯/张拉应力/孔道系数、恒载合计、空工况，以及截面有没有普通钢筋。按直线桥、x 为顺桥向处理；沿梁底自动布置的钢束按控制点坐标对照。
