"""YIL_ResultStore 2.1 的已提交验算表。数值按 field_id 解释，不依赖显示顺序。"""
import numpy as np
import pandas as pd


_TEXT = {
    'm_strvMemberName': '单元', 'm_strvStrandName': '单元',
    'm_strvMemberType': '构件类型', 'm_strvCheckPos': '验算位置',
    'm_strvMax': '最大/最小', 'm_strvFreq': '频遇/准永久',
    'm_strvLoadcaseName': '组合名称', 'm_strvCompose': '组成', 'm_strvResult': '结果',
    'm_strvSectionCheck': '截面验算', 'm_strvConstructCheck': '构造验算',
    'm_strvCompressDepth': '相对受压区高度验算',
}
_NUMERIC = {
    'utilization': '安全系数', 'sig_t': 'Sig_T', 'sig_b': 'Sig_B', 'sig_max': 'SigMax',
    **{f'sig_p{i}': f'SigP{i}' for i in range(1, 11)},
    'utilization_control': '安全系数(施工)', 'sigma_dead': 'SigPcs',
    'sigma_dead_allow': 'SigALPcs', 'utilization_max': '安全系数(使用)',
    'sigma_live': 'SigPs', 'sigma_live_allow': 'SigALPs',
    'demand_rmu': 'γMd', 'capacity_mn': 'Mu', 'capacity_mn_env': 'Mu(包)',
    'compress_x': 'x', 'xi_bh0': 'ξbH0', 'demand_rvd': 'γVd', 'capacity_vn': 'Vu',
    'demand_nd': 'γNd', 'capacity_nn': 'Nu', 'ecc': 'e', 'ecc_prime': "e'",
    'demand_my': 'γMyd', 'capacity_my': 'Myu', 'demand_mz': 'γMzd', 'capacity_mz': 'Mzu',
}


def current_checks(file):
    """同一文件可保留多个已提交批次，只枚举本轮。"""
    meta = file['meta']
    if 'check_run_id' not in meta and not len(file.get('stored_checks', {})):
        return {}
    if meta['check_run_status'].asstr()[0] != 'committed':
        raise RuntimeError('本轮验算尚未成功写入')
    run = meta['check_run_id'][0]
    groups = {}
    for group in file.get('stored_checks', {}).values():
        if group['check_run_id'][0] != run:
            continue
        name = group['display_name'].asstr()[0]
        if group['write_status'].asstr()[0] != 'committed' or name in groups:
            raise RuntimeError(f'验算批次 {run} 的表未写完或重名，{name}')
        groups[name] = group
    return groups


def check_frame(group):
    kind = int(group['check_type'][0])
    n, m = int(group['row_count'][0]), int(group['field_count'][0])
    if min(n, m) < 0:
        raise ValueError('无效验算表尺寸')
    fields = group['field_defs/field_id'].asstr()[:]
    if len(set(fields)) != m or len(fields) != m:
        raise ValueError('验算数值列定义重复或缺失')
    data = group['values'][:].reshape(n, m)
    valid = group['valid'][:].reshape(n, m)
    if not np.isin(valid, [0, 1]).all():
        raise ValueError('未知的验算有效标志')
    numeric = dict(_NUMERIC)
    if kind in (6, 7, 8, 9, 10):
        numeric['sig_allow'] = 'SigALW' if kind in (6, 7, 9) else 'SigAP'
    columns = {}
    text = group['text_columns']
    for i, field in enumerate(text['ids'].asstr()[:]):
        key = _TEXT.get(field, field)
        if key in columns:
            raise ValueError(f'验算文字列重名 {key}')
        columns[key] = text[f'c{i}'].asstr()[:]
    status = group['status'][:]
    if status.shape != (n,) or not np.isin(status, [1, 2]).all():
        raise ValueError('未知的验算状态或状态行数不符')
    flags = np.where(status == 1, 'OK', 'NG')
    if '结果' in columns and not np.array_equal(columns['结果'], flags):
        raise ValueError('验算文字结果与状态码不一致')
    columns['结果'] = flags
    for i, field in enumerate(fields):
        key = numeric.get(field, field)
        if key in columns:
            raise ValueError(f'验算数值列重名 {key}')
        columns[key] = np.where(valid[:, i], data[:, i], np.nan)
    df = pd.DataFrame(columns)
    if kind != 16 and '单元' in df:
        df['单元'] = pd.to_numeric(df['单元'])
        if kind == 1:
            df.rename(columns={'单元': '单元编号'}, inplace=True)
    if kind in (1, 2, 5, 6, 7, 8, 9, 10, 16):
        required = {'单元', '安全系数(施工)', '安全系数(使用)'} if kind == 16 else {
            '单元编号' if kind == 1 else '单元', '安全系数', '验算位置'}
        if missing := required.difference(df):
            raise ValueError(f'验算表缺列 {sorted(missing)}')
    order = ['单元', '单元编号', '构件类型', '验算位置', '最大/最小', '频遇/准永久',
             '组合名称', '组成', '结果', '安全系数']
    df = df.reindex(columns=[k for k in order if k in df] + [k for k in df if k not in order])
    df.attrs.update(check_run_id=int(group['check_run_id'][0]), check_type=kind)
    return df
