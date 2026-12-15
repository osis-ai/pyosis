# OSIS 5.2 HDF5 结果读取

适用范围为本次实测的 `YIL_ResultStore 2.1.0`。直接读取已落盘的 `ResultHdf/project.h5`。`engine.result` 通过 `GetProjectDirectory` 定位当前工程。指定路径的 `ResultManager` 完全离线，接受工程目录、同名 `.sis` 或单个 `.h5`。无需 `.lcc`、TXT 或已运行的 OSIS。

```python
from pyosis.result import ResultManager

r = ResultManager(r'D:\bridge')
for name in r.check_names():  # 仅查表名，适合挑选单表
    if '抗裂' in name:
        print(r.check(name).head())
reaction = r.support_reaction('_合计_QUICK', strict=True)
print(reaction.fz.sum() / 1000)  # kN
for name, df in r.check_all().items():
    print(name, df.attrs['check_run_id'], len(df), (df['结果'] == 'NG').sum())
```

读取接口只返回表名或 pandas 数据，不暴露 HDF5 句柄。格式适配在 `result/hdf.py` 和 `result/hdf_checks.py` 中完成。未验证的格式版本会明确报错。

每次查询以只读方式打开文件，返回前释放句柄。多工况传名称列表，验算批量用 `check_all()`。未提交、缺文件、格式不匹配或数据损坏时报错。只有自动定位到带 5.01 标志且无 HDF5 的在线工程才沿用旧接口。升级时同步安装依赖 `h5py`。读端不能单凭 HDF5 判断外部模型输入在求解后是否又被修改。

## 定位和数值

| 位置 | 用途与校验 |
| --- | --- |
| `meta`、`stages` | 先看 schema 和 write_status，阶段按 stage_id 关联，索引和阶段自己的状态都须 committed。保留内部累积阶段，不能用施工序号作为目录键。 |
| `indices/result_lookup` | 按 result_kind、logical_name 查 stage_id、loadcase_id。同一记录可能有多个别名，按实体去重。重名时指定 `自重::MinMax`。全量查询附 stage 列。 |
| `stage_store/{sid}/loadcases/{cid}/results` | 普通结果数组。按 `dictionaries/result_components` 中的分量名定位，保持 N、N·m、m、Pa。`mb` 输出为 `mw`。 |
| `node_disp`、`boundary_react` | 用阶段 `indices/active_node_membership/node_id` 对齐，以 present 过滤。支座号可不连续。样本的 support_frame 首列为 0，非零坐标系仍需验证。 |
| `elem_force` | elem_id 和 node_pos 分别给出单元号、节点号。兼容表未输出附加的 tend 分量。 |
| `checkpoint_stress` | elem_row_index 为阶段活动单元表零基下标。按 mesh/revisions 的单元号和 connectivity_offsets 查两节点梁的 I、J 端。样本 region_id 为 0，点 1～12 是应力点，13、14 为逐分量 Min、Max，极值行各分量可能来自不同点。 |
| `part_results` | 解析含应力标签的记录，排除 SignaturePart 快照。labels 有直接字符串数组和 dictionary/indices 两种编码。样本仅覆盖单分块。 |
| `envelopes/{id}` | 按 slot_ids、offsets 展开 array_core，偏移以行为单位。位移、反力、内力、应力的键宽分别为 1、3、2、4。component 返回 slot_table 的原始槽名，包含有效的 PT 等附加槽。未验证与旧界面展示行一一对应。 |
| `tendon_loss_samples` | 用 project_tendon_id 与 sample_id 关联 tendon_station_samples，公共端展开多行，额外采样点保留空单元。束名来自本轮钢束验算表，缺表时留空。已核对总损失与六项之和、T 梁 14 束单元范围。各损失项顺序仍待写端确认。 |
| `modal/{scope}/modes` | 实测单 scope，10 阶。第 3、4 列为频率 f、周期 T。验证 fT=1 和第 2 列乘 (2πf)²=1。omega 和 eigenvalue 输出推导值 2πf 和 (2πf)²，旧接口的特征值约定仍待确认。 |

## 验算及失效判断

`stored_checks/check_*` 按完整 display_name 选表，组合名可含下划线。按 row_count、field_count 将 values 和 valid 重塑为矩阵。valid 为 0 的单元格取 NaN。数值列用 field_defs/field_id，文字列用 text_columns/ids 对应 c0、c1 等。status 为 1 和 2 对应 OK 和 NG，与文字结果交叉检查。无法识别的状态报错。未知字段保留内部名。

实测表型包含 1 抗弯、2 抗剪、5 抗拉压、6 短期抗裂、7 长期抗裂、8 腹板抗裂、9 正截面压应力、10 主压应力、16 钢束拉应力。`utilization` 按旧表对应安全系数，保留原始精度与 9999 哨兵值。施工应力、裂缝宽度等未取得有效样本的表型仍需验证。

同一个文件可能保留历史批次的验算表，且每张表都标记为 `committed`。`check_names()`、`check(完整表名)`、`check_all()` 只读取与文件当前 `check_run_id` 一致的已提交表。组合包络按当前组合批次筛选，未标批次的阶段包络独立读取。增量计算中保留的早期批次不会出现在本轮列表里。空字典表示本轮没有可读表，调用方需要按请求清单核对缺失项。

## 验证

用 `uv run --extra test python -m pytest tests/test_hdf_results.py` 运行离线回归。测试创建小型结果文件，无需打开工程。
