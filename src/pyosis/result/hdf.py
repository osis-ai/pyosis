"""只读 OSIS ResultHdf/osisResult.h5。每次查询结束即关闭文件，允许下一轮重新求解。"""
from __future__ import annotations

import warnings
from collections import Counter
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pandas as pd

from .hdf_checks import check_frame, current_checks

_COMPONENTS = {
    'node_disp': 'ux uy uz rx ry rz rw'.split(),
    'boundary_react': 'fx fy fz mx my mz mb'.split(),
    'elem_force': 'fx fy fz mx my mz mb'.split(),
    'checkpoint_stress': 'sx_fx sx_my sx_mz sx_comp sy_fy sz_fz tp cp'.split(),
}
_PUBLIC = dict(zip(_COMPONENTS['checkpoint_stress'], 'sxFx sxMy sxMz sxComp syFy szFz tp cp'.split()))
_PUBLIC['mb'] = 'mw'


def result_path(project: str | Path) -> Path:
    """从工程目录、.sis 或 .h5 路径定位求解结果文件。"""
    root = Path(project)
    if root.suffix.lower() == '.h5':
        return root
    if root.suffix.lower() == '.sis':
        root = root.with_suffix('')
    return root / 'ResultHdf' / 'osisResult.h5'


@contextmanager
def open_store(path: Path):
    # 延迟加载原生 HDF5 库，避免建模和旧版在线接口依赖 DLL 加载。
    try:
        import h5py
    except ImportError as error:
        raise RuntimeError(f'无法加载 h5py，请检查 osis-python 的安装依赖，{error}') from error
    try:
        with h5py.File(path, 'r') as file:
            meta = file['meta']
            if meta['schema_name'].asstr()[0] != 'YIL_ResultStore':
                raise ValueError('文件不是 OSIS 求解结果库')
            if meta['write_status'].asstr()[0] != 'committed':
                raise ValueError('求解结果未写完')
            yield file
    except (KeyError, IndexError, ValueError, TypeError, OSError) as error:
        raise RuntimeError(f'读取 {path} 失败，{error}') from error


def check_names(path: Path) -> list[str]:
    with open_store(path) as file:
        return list(current_checks(file))


def checks(path, name=None):
    with open_store(path) as file:
        groups = current_checks(file)
        if name is None:
            return {key: check_frame(group) for key, group in groups.items()}
        if name not in groups:
            raise RuntimeError(f'{path} 本轮没有已提交的验算表 {name}')
        return check_frame(groups[name])


def _select(file, kind, requested):
    # 同一条记录在索引中可有原名、阶段::原名、短名等多个条目。
    idx = file['indices/result_lookup']
    stages = file['stages']
    status = dict(zip(stages['stage_id'][:], stages['stage_status'].asstr()[:], strict=True))
    hits = {}
    for sid, cid, key, entry in zip(idx['stage_id'][:], idx['loadcase_id'][:],
                                    idx['logical_name'].asstr()[:], idx['result_kind'].asstr()[:], strict=True):
        if entry == kind and (requested is None or key in requested):
            hits.setdefault((sid, cid), set()).add(key)
    for (sid, cid), aliases in sorted(hits.items()):
        stage = file[f'stage_store/{sid}']
        if status[sid] != 'committed' or stage['meta/write_status'].asstr()[0] != 'committed':
            raise ValueError(f'阶段 {sid} 未写完')
        if kind == 'loadcase':
            group = stage[f'loadcases/{cid}']
            canonical = group['meta'].attrs['loadcase_name']
        elif kind == 'envelope':
            group = stage[f'envelopes/{cid}']
            canonical = group['meta/envelope_name'].asstr()[0]
            if 'combination_run_id' in group:
                if file['meta/combination_run_status'].asstr()[0] != 'committed':
                    raise ValueError('组合未写完')
                if group['combination_run_id'][0] != file['meta/combination_run_id'][0]:
                    continue
        else:
            group = stage['modal']
            if len(group) != 1 or len(aliases) != 1:
                raise ValueError('无法唯一确定模态结果')
            canonical = next(iter(aliases))
        yield stage, group, canonical, aliases


def catalog(path: Path) -> dict[str, list[str]]:
    """只读索引。返回能直接传给结果查询的名称，重名时带阶段前缀。"""
    out = {}
    with open_store(path) as file:
        for kind, key in (("loadcase", "cases"), ("envelope", "envelopes"), ("modal", "modal")):
            items = [(name, aliases) for _, _, name, aliases in _select(file, kind, None)]
            counts = Counter(alias for _, aliases in items for alias in aliases)
            names = []
            for name, aliases in items:
                if name not in aliases or counts[name] != 1:
                    matches = [a for a in aliases if a.endswith(f"::{name}") and counts[a] == 1]
                    if len(matches) != 1:
                        raise ValueError(f"无法唯一定位 {kind} 结果 {name}")
                    name = matches[0]
                names.append(name)
            out[key] = sorted(names)
    return out


def _frame(file, kind, keys, data):
    labels = file[f'dictionaries/result_components/{kind}/component_name'].asstr()[:].tolist()
    if (len(set(labels)) != len(labels) or data.ndim != 2 or data.shape[1] != len(labels)
            or any(len(column) != len(data) for column in keys.values())):
        raise ValueError(f'{kind} 分量字典或行数与数据不匹配')
    for field in _COMPONENTS[kind]:
        keys[_PUBLIC.get(field, field)] = data[:, labels.index(field)]
    return pd.DataFrame(keys)


def _stress_keys(file, stage, elements, positions, points, regions):
    if np.any(regions != 0) or not np.isin(positions, [1, 2]).all() or not np.isin(points, range(1, 15)).all():
        raise ValueError('尚未适配此应力分区、验算位置或应力点')
    sid = stage['meta/stage_id'][0]
    rev = file[f'catalog/stages/{sid}/mesh_rev'][0]
    mesh = file[f'mesh/revisions/{rev}']
    if mesh['write_status'].asstr()[0] != 'committed':
        raise ValueError('网格未写完')
    table = mesh['elements']
    rows = pd.Index(table['id'][:]).get_indexer(elements)
    offsets = table['connectivity_offsets'][:]
    if (len(offsets) != len(table['id']) + 1 or offsets[0] != 0
            or offsets[-1] != len(table['connectivity']) or np.any(np.diff(offsets) < 0)
            or np.any(rows < 0) or np.any(np.diff(offsets)[rows] != 2)):
        raise ValueError('验算位置无法对应两节点单元')
    nodes = table['connectivity'][:][offsets[rows] + positions - 1]
    labels = np.array([''] + [str(i) for i in range(1, 13)] + ['Min', 'Max'])
    return dict(ele=elements, node=nodes, position=[f'{"IJ"[p-1]}({n})' for p, n in zip(positions, nodes)],
                point=labels[points])


def _parts(case):
    import h5py

    frames = []
    parts = case['part_results']
    for path in parts['records'].asstr()[:]:
        group = parts[path]
        part = group['name'].asstr()[0]
        if 'labels' not in group or part.startswith('SignaturePart/') or group['identity'][1] != 20:
            continue
        labels = group['labels']
        if isinstance(labels, h5py.Dataset):
            rows = labels.asstr()[:].reshape(-1, 4)
        else:
            indexes = labels['indices'][:].reshape(-1, 4)
            if np.any(indexes < 0):
                raise ValueError('分块应力标签索引无效')
            rows = labels['dictionary'].asstr()[:][indexes]
        ele, pos, point, _ = rows.T
        nodes = [int(p[2:-1]) for p in pos]
        frame = pd.DataFrame(group['values'][:].reshape(-1, 8), columns=_COMPONENTS['checkpoint_stress'])
        if len(frame) != len(ele):
            raise ValueError('分块应力行数不符')
        keys = pd.DataFrame(dict(part=part, ele=ele.astype(int), node=nodes, position=pos, point=point))
        frames.append(pd.concat([keys, frame.rename(columns=_PUBLIC)], axis=1))
    if not frames:
        raise ValueError('未找到可识别的分块应力')
    return pd.concat(frames, ignore_index=True)


def _ordinary(file, stage, case, kind, by_part):
    if f'results/{kind}' not in case:
        return None
    group = case[f'results/{kind}']
    if by_part:
        return _parts(case)
    data = group['data'][:]
    if kind in ('node_disp', 'boundary_react'):
        ids = stage['indices/active_node_membership/node_id'][:]
        present = group['present'][:].reshape(-1)
        if not np.isin(present, [0, 1]).all():
            raise ValueError('无效节点存在标志')
        mask = present.astype(bool)
        keys = dict(no=ids[mask])
        if kind == 'boundary_react':
            keys['sys'] = group['support_frame'][:, 0][mask].astype(int)
        data = data[mask]
    elif kind == 'elem_force':
        keys = dict(ele=group['elem_id'][:], node=group['node_pos'][:])
    else:
        ids = stage['indices/active_elem_membership/elem_id'][:]
        rows = group['elem_row_index'][:]
        if np.any(rows < 0):
            raise ValueError('非法单元行号')
        keys = _stress_keys(file, stage, ids[rows], group['check_pos_id'][:], group['stress_point_id'][:],
                            group['region_id'][:])
    return _frame(file, kind, keys, data)

_ENVELOPES = {'force': ('elem_force', 2), 'stress': ('checkpoint_stress', 4),
              'displacement': ('node_disp', 1), 'reaction': ('boundary_react', 3)}


def _envelope(file, stage, group, kind):
    # 原始槽标签来自文件，不能把位移槽名直接改写成内力分量。
    key, width = _ENVELOPES[kind]
    if f'array_core/{key}' not in group:
        return None
    core = group[f'array_core/{key}']
    slots = group['slot_table']
    labels = dict(zip(slots['slot_index'][:], slots['slot_name'].asstr()[:], strict=True))
    offsets = core['offsets'][:]
    ids = core['slot_ids'][:]
    if len(offsets) != len(ids) + 1 or offsets[0] != 0 or np.any(np.diff(offsets) < 0):
        raise ValueError('无效包络槽偏移')
    if not offsets[-1]:
        return None
    raw = core['keys'][:].reshape(offsets[-1], width).T
    data = core['values'][:].reshape(offsets[-1], -1)
    columns = dict(component=np.repeat([labels[i] for i in ids], np.diff(offsets)))
    if kind == 'stress':
        columns.update(_stress_keys(file, stage, *raw))
    elif kind == 'force':
        columns.update(ele=raw[0], node=raw[1])
    elif kind == 'displacement':
        columns.update(no=raw[0])
    else:
        extremes = dict(zip(slots['slot_index'][:], slots['value_type'].asstr()[:], strict=True))
        columns.update(no=raw[0], sys=raw[2], boundary=raw[1],
                       extreme=np.repeat([extremes[i] for i in ids], np.diff(offsets)))
    return _frame(file, key, columns, data)


def _modal(group, name):
    modes = next(iter(group.values()))['modes']
    _, inverse, freq, period = modes['data'][:].T
    omega = 2 * np.pi * freq
    if not (np.allclose(period * freq, 1) and np.allclose(inverse * omega**2, 1)):
        raise ValueError('模态频率、周期与特征值不一致')
    return pd.DataFrame(dict(name=name, kind='modal', mode=modes['mode_id'][:],
                             period=period, freq=freq, omega=omega, eigenvalue=omega**2))


def _tendon(case):
    if 'results/tendon_loss_samples' not in case:
        return None
    losses = case['results/tendon_loss_samples']
    df = pd.DataFrame(losses['data'][:], columns=['coord', 'effP', 'lostFriction', 'lostAnchorage',
                      'lostThermal', 'lostElastic', 'lostRelax', 'lostCreepShrink', 'lostTotal'])
    df['tendon'] = losses['project_tendon_id'][:]
    df['sample'] = losses['sample_id'][:]
    # loss_samples.elem_id 在实测文件全为 0。一个测点可能是相邻两个单元的公共端。
    station = case['results/tendon_station_samples']
    ends = pd.DataFrame(dict(tendon=station['project_tendon_id'][:], sample=station['sample_id'][:],
                             ele=station['elem_id'][:], position=station['local_pos'][:]))
    df = df.merge(ends, on=['tendon', 'sample'], how='outer', validate='one_to_many', indicator=True)
    if (df['_merge'] == 'right_only').any():
        raise ValueError('钢束测点缺少损失数据')
    return df


def _tendon_names(file):
    names = {}
    if 'stored_checks' in file and file['meta/check_run_status'].asstr()[0] == 'committed':
        for group in current_checks(file).values():
            if group['check_type'][0] == 16:
                ids = group['text_columns/ids'].asstr()[:].tolist()
                labels = group[f'text_columns/c{ids.index("m_strvStrandName")}'].asstr()[:]
                for no, label in zip(group['row_keys/entity_id'][:], labels, strict=True):
                    if names.setdefault(no, label) != label:
                        raise ValueError('钢束编号与名称不唯一')
    return names


def _tendon_frame(case, names):
    df = _tendon(case)
    if df is None:
        return None
    df['tendonName'] = df['tendon'].map(names)
    if not df['position'].dropna().isin([0, 1]).all():
        raise ValueError('未适配钢束测点位置')
    df['position'] = df['position'].map({0: 'I', 1: 'J'})
    df['ele'] = df['ele'].astype('Int64')
    return df[['tendon', 'tendonName', 'ele', 'position', *df.columns[:9], 'sample']]


def query(path, kind, name, strict, *, by_part=False, envelope=None):
    if envelope is not None and envelope not in _ENVELOPES:
        raise ValueError(f'未知包络类型 {envelope}')
    requested = None if name is None else set([name] if isinstance(name, str) else name)
    category = 'envelope' if envelope is not None else 'modal' if kind == 'modal' else 'loadcase'
    frames, found = [], set()
    with open_store(path) as file:
        if kind == 'tendon_loss':
            names = _tendon_names(file)
        for stage, group, canonical, aliases in _select(file, category, requested):
            if category == 'envelope':
                frame = _envelope(file, stage, group, envelope)
            elif kind == 'modal':
                frame = _modal(group, canonical)
            elif kind == 'tendon_loss':
                frame = _tendon_frame(group, names)
            else:
                frame = _ordinary(file, stage, group, kind, by_part)
            if frame is None or frame.empty:
                continue
            if requested and found.intersection(aliases):
                raise ValueError(f'{canonical} 跨阶段重名，请使用 阶段::名称')
            found.update(aliases)
            if category != 'modal':
                frame.insert(0, 'source', 'hdf5')
                frame.insert(0, 'loadCase', canonical)
                if requested is None:
                    frame.insert(2, 'stage', stage['stage_name'].asstr()[0])
            frames.append(frame)
    if requested and (missing := requested - found):
        msg = f'{path} 未找到 {kind} 结果 {sorted(missing)}'
        if strict:
            raise RuntimeError(msg)
        warnings.warn(msg, UserWarning, stacklevel=3)
    if frames:
        return pd.concat(frames, ignore_index=True)
    if kind in _COMPONENTS:
        keys = {'node_disp': ['no'], 'boundary_react': ['no', 'sys'], 'elem_force': ['ele', 'node'],
                'checkpoint_stress': ['ele', 'node', 'position', 'point']}[kind]
        return pd.DataFrame(columns=['loadCase', 'source', *(['part'] if by_part else []), *keys,
                                     *[_PUBLIC.get(k, k) for k in _COMPONENTS[kind]]])
    return pd.DataFrame()
