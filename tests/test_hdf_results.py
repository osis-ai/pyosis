"""离线创建微型结果库，不需要 OSIS 或真实工程。"""
import h5py
import numpy as np
import pytest

from pyosis.result import ResultManager


@pytest.fixture
def store(tmp_path):
    path = tmp_path / 'ResultHdf' / 'osisResult.h5'
    path.parent.mkdir()
    with h5py.File(path, 'w') as f:
        f['meta/schema_name'] = ['YIL_ResultStore']
        f['meta/schema_version'] = ['5.2.0']
        f['meta/write_status'] = ['committed']
        f['meta/check_run_id'] = [7]
        f['meta/check_run_status'] = ['committed']
        f['stages/stage_id'] = [8]
        f['stages/stage_status'] = [b'committed']
        idx = f.create_group('indices/result_lookup')
        idx['stage_id'] = [8, 8, 8, 8]
        idx['loadcase_id'] = [11, 11, 1, 0]
        idx['logical_name'] = ['合计', '阶段::合计', 'MinMax', '_自振模态_阶段']
        idx['result_kind'] = ['loadcase', 'loadcase', 'envelope', 'modal']
        stage = f.create_group('stage_store/8')
        stage['stage_name'] = ['阶段']
        stage['meta/stage_id'] = [8]
        f['catalog/stages/8/mesh_rev'] = [2]
        f.create_group('mesh/revisions/1')
        stage['meta/write_status'] = ['committed']
        stage['indices/active_node_membership/node_id'] = [11, 48, 109]
        stage['indices/active_elem_membership/elem_id'] = [88, 33]
        case = stage.create_group('loadcases/11')
        case.create_group('meta').attrs.update(loadcase_name='合计', mesh_rev=0)
        res = case.create_group('results')
        for kind, columns in {
            'node_disp': 'uz uy ux rx ry rz rw', 'boundary_react': 'fx fy fz mx my mz mb',
            'elem_force': 'fx fy fz mx my mz mb tend',
            'checkpoint_stress': 'sx_fx sx_my sx_mz sx_comp sy_fy sz_fz tp cp',
        }.items():
            f[f'dictionaries/result_components/{kind}/component_name'] = columns.split()
        for kind in ('node_disp', 'boundary_react'):
            res[kind + '/present'] = [[0], [1], [1]]
            res[kind + '/data'] = np.arange(21).reshape(3, 7)
        res['boundary_react/support_frame'] = np.zeros((3, 10))
        res['elem_force/elem_id'] = [33, 33]
        res['elem_force/node_pos'] = [48, 109]
        res['elem_force/data'] = np.arange(16).reshape(2, 8)
        res['checkpoint_stress/elem_row_index'] = [1, 1]
        res['checkpoint_stress/check_pos_id'] = [1, 2]
        res['checkpoint_stress/region_id'] = [0, 0]
        res['checkpoint_stress/stress_point_id'] = [13, 14]
        res['checkpoint_stress/data'] = np.arange(16).reshape(2, 8)
        mesh = f.create_group('mesh/revisions/2')
        mesh['write_status'] = ['committed']
        mesh['elements/id'] = [33, 88]
        mesh['elements/connectivity_offsets'] = [0, 2, 4]
        mesh['elements/connectivity'] = [48, 109, 11, 48]
        env = stage.create_group('envelopes/1')
        env['meta/envelope_name'] = ['MinMax']
        env['slot_table/slot_index'] = [1, 8, 4]
        env['slot_table/slot_name'] = ['A', 'B', 'C']
        env['array_core/elem_force/slot_ids'] = [8, 1, 4]
        env['array_core/elem_force/offsets'] = [0, 1, 1, 2]
        env['array_core/elem_force/keys'] = [33, 48, 33, 109]
        env['array_core/elem_force/values'] = np.arange(16)
        stage['modal/one/modes/mode_id'] = [1]
        stage['modal/one/modes/data'] = [[0, 1 / (4 * np.pi)**2, 2, 0.5]]
        for run in (5, 7):
            g = f.create_group(f'stored_checks/check_{run}')
            g['write_status'] = ['committed']
            g['check_run_id'] = [run]
            g['check_type'] = [7]
            g['display_name'] = [f'混凝土_抗裂_组合_{run}']
            g['field_count'] = g['row_count'] = [2]
            g['field_defs/field_id'] = ['sig_allow', 'utilization']
            g['values'] = [12., 1.2, 34., 0.6]
            g['valid'] = [0, 1, 1, 1]
            g['status'] = [1, 2]
            g['text_columns/ids'] = ['m_strvMemberName', 'm_strvResult', 'm_strvCheckPos']
            g['text_columns/c0'] = ['33', '33']
            g['text_columns/c1'] = ['OK', 'NG']
            g['text_columns/c2'] = ['I(48)', 'J(109)']
    return path


def test_catalog(store):
    from pyosis.result import hdf
    assert hdf.result_path(store.parent.parent) == store
    assert hdf.catalog(store) == {'cases': ['合计'], 'envelopes': ['MinMax'], 'modal': ['_自振模态_阶段']}


def test_offline_ordinary(store, monkeypatch):
    from pyosis.project import interface
    monkeypatch.setattr(interface, 'get_project_directory', lambda: pytest.fail('意外访问 OSIS'))
    r = ResultManager(store.parent.parent)
    assert r.node_displacement(['阶段::合计', '合计']).uz.tolist() == [7, 14]
    assert r.support_reaction('合计').no.tolist() == [48, 109]
    assert r.element_force('合计').mw.tolist() == [6, 14]
    stress = r.element_stress('合计')
    assert stress.ele.tolist() == [33, 33]
    assert stress.position.tolist() == ['I(48)', 'J(109)']
    assert stress.point.tolist() == ['Min', 'Max']
    assert stress.sxComp.tolist() == [3, 11]
    with pytest.raises(RuntimeError, match='缺失'):
        r.element_force(['合计', '缺失'], strict=True)
    with pytest.warns(UserWarning):
        assert r.element_stress('缺失').point.empty


def test_engine_uses_file_and_reopens_after_new_run(store, monkeypatch):
    from pyosis.project import interface
    from pyosis.result import manager
    monkeypatch.setattr(interface, 'get_project_directory', lambda: str(store.parent.parent))
    monkeypatch.setattr(manager, 'osis_check_result', lambda *args: pytest.fail('调用 /output'))
    monkeypatch.setattr(manager.routes, 'osis_client', lambda *args: pytest.fail('调用结果路由'))
    r = ResultManager()
    assert r.element_force('合计').source.unique().tolist() == ['hdf5']
    assert list(r.check_all()) == ['混凝土_抗裂_组合_7']
    df = r.check('混凝土', '抗裂', '组合_7')
    assert np.isnan(df['SigALW'][0])
    assert df['安全系数'].tolist() == [1.2, 0.6]
    assert df['结果'].tolist() == ['OK', 'NG']
    with pytest.raises(RuntimeError, match='本轮'):
        r.check('混凝土', '抗裂', '组合_5')
    with h5py.File(store, 'r+') as f:
        f['meta/check_run_id'][0] = 8
    assert r.check_all() == {}


def test_envelope_uses_stage_mesh(store):
    with h5py.File(store, 'r+') as f:
        g = f.create_group('stage_store/8/envelopes/1/array_core/checkpoint_stress')
        g['slot_ids'] = [8]
        g['offsets'] = [0, 2]
        g['keys'] = [33, 1, 13, 0, 33, 2, 14, 0]
        g['values'] = np.arange(16)
    assert ResultManager(store).envelope('MinMax', kind='stress').node.tolist() == [48, 109]


def test_minmax_is_not_a_check(store):
    r = ResultManager(store.parent.parent.with_suffix('.sis'))
    env = r.envelope('MinMax')
    assert env.component.tolist() == ['B', 'C']
    assert env.node.tolist() == [48, 109]
    assert r.modal().omega[0] == pytest.approx(4 * np.pi)
    for item in ('PC施工阶段正截面拉应力验算', 'PC施工阶段正截面压应力验算'):
        with pytest.raises(RuntimeError, match=item):
            r.check('施工阶段荷载包络', item, 'MinMax')


@pytest.mark.parametrize('key,value', [
    ('meta/write_status', 'writing'), ('meta/schema_name', 'other'),
    ('meta/check_run_status', 'failed'), ('stored_checks/check_7/write_status', 'pending'),
    ('stored_checks/check_7/status', 2), ('stored_checks/check_7/status', 99),
    ('stored_checks/check_7/row_count', 3), ('stored_checks/check_7/valid', 4),
])
def test_reject_inconsistent_store(store, key, value):
    with h5py.File(store, 'r+') as f:
        f[key][0] = value
    with pytest.raises(RuntimeError):
        ResultManager(store).check_all()


def test_missing_file_no_fallback(tmp_path, monkeypatch):
    from pyosis.project import interface
    from pyosis.result import manager
    monkeypatch.setattr(interface, 'get_project_directory', lambda: str(tmp_path))
    monkeypatch.setattr(manager.routes, 'node_displacement_df', lambda *args: 'legacy')
    marker = tmp_path / 'OSIS.out'
    marker.write_bytes(b'VERSION: 5.02')
    with pytest.raises(RuntimeError, match='osisResult.h5'):
        ResultManager().node_displacement()
    marker.write_bytes(b'VERSION: 5.01')
    assert ResultManager().node_displacement() == 'legacy'
    with pytest.raises(RuntimeError, match='osisResult.h5'):
        ResultManager(tmp_path).node_displacement()


def test_check_names_and_single_table(store):
    r = ResultManager(store)
    name, = r.check_names()
    assert name == '混凝土_抗裂_组合_7'
    assert r.check(name).equals(r.check(sheet_type='混凝土', check_item='抗裂', check_name='组合_7'))
    with pytest.raises(TypeError):
        r.check('混凝土', '抗裂')
    with h5py.File(store, 'r+') as f:
        del f['stored_checks/check_7/values']
    assert r.check_names() == [name]  # 枚举不访问数值
    with pytest.raises(RuntimeError, match='values'):
        r.check(name)


def test_no_check_run(store):
    with h5py.File(store, 'r+') as f:
        del f['stored_checks'], f['meta/check_run_id'], f['meta/check_run_status']
    r = ResultManager(store)
    assert r.check_names() == [] and r.check_all() == {}
    with pytest.raises(RuntimeError, match='本轮'):
        r.check('缺失')


def test_legacy_check_names(tmp_path, monkeypatch):
    from pyosis.project import interface
    from pyosis.result import manager
    monkeypatch.setattr(interface, 'get_project_directory', lambda: str(tmp_path))
    monkeypatch.setattr(manager, 'osis_check_result', lambda *args: (True, '', args))
    (tmp_path / 'OSIS.out').write_bytes(b'VERSION: 5.01')
    (tmp_path / 'Check').mkdir()
    name = '混凝土_抗裂_组合_7'
    (tmp_path / 'Check' / (name + '.lcc')).touch()
    r = ResultManager()
    assert r.check_names() == [name]
    assert r.check_all() == {name: ('混凝土', '抗裂', '组合_7')}
