"""同一批调用用于生成脚本和分析，测试不连接实际 OSIS。"""
from pathlib import Path

import pytest

from pyosis import Model, ModelSnapshot, read_model
from pyosis.model import from_calls, read_out
from pyosis.transfer import coverage, read_calls, render_calls
from pyosis.transfer.out_to_python import write_prep_calls, write_prep_outputs


def test_shared_calls_and_numeric_labels(tmp_path):
    source = '''clear;
//--- SECTION ---
Sec,1,001,CONVENTIONALBOX,3.6;
SecOff,1,Middle,0,Top,0,Centroid;
//--- NODE ---
N,1,0.12,0,0;
//--- LOADCASE ---
LC,002,DL; Load,PST,002,N1,BOTH,ST,1,1,0;
//--- STAGE ---
Stg,1,003,7;
'''
    calls = read_calls(source.encode('gbk'))
    result = from_calls(calls)
    assert type(result) is ModelSnapshot is Model
    assert result.to_dict() == read_out(source).to_dict()
    assert result.sections[1]['name'] == '001'
    assert result.sections[1]['h'] == 3.6
    assert result.nodes[1] == (0.12, 0, 0)
    assert '002' in result.load_cases and result.loads[0]['lc'] == '002'
    assert result.stages[1]['name'] == '003'
    assert calls[2].receiver == ('engine.section.get', 1)
    assert calls[2].arguments['offset_reference'] == 'Centroid'
    lines = render_calls(calls)
    assert '"001"' in lines[1]
    assert lines[2] == 'engine.section.get(1).set_offset("Middle", 0, "Top", 0, "Centroid")'
    assert 'engine.load.get("002")' in lines[5]
    file = tmp_path / 'sample.out'
    file.write_bytes(source.encode('utf-8-sig'))
    left, right = tmp_path / 'a', tmp_path / 'b'
    left.mkdir()
    right.mkdir()
    write_prep_calls(calls, left)
    write_prep_outputs(file, right)
    for path in left.glob('*.py'):
        assert path.read_bytes() == (right / path.name).read_bytes()
        compile(path.read_text(encoding='utf8'), path.name, 'exec')
    assert lines[3] in (left / '_5_node.py').read_text(encoding='utf8')


def test_missing_extra_and_unmapped_arguments_preserve_commands():
    tendon = 'TdProp,T1,IN,2,0,0.002363,0.09,0.17,0.0015,0.006,0.006,1,0.3,1,42'
    calls = read_calls(f'{tendon};N,1,0;Unknown,x;CalcSecProp;Node,2,1,2,3')
    assert coverage(calls) == {
        'total': 5, 'bound': 1, 'skipped': {'CalcSecProp': 1},
        'fallback': {'TdProp': 1, 'Node': 1, 'Unknown': 1},
        'binding_errors': {'TdProp': 1, 'Node': 1},
    }
    assert render_calls(calls)[0] == f'engine.run("{tendon}")'
    result = from_calls(calls)
    assert result.nodes == {2: (1, 2, 3)}
    assert result.tendon_props['T1']['area_m2'] == 0.002363


def test_matrix_is_lazy_and_stays_in_command_order(monkeypatch):
    from pyosis.transfer.matrix import MatrixValues

    calls = read_calls('clear;*dim,A,2;A[0]=1;A[1]=2;N,1,0,0,0')
    assert render_calls(calls)[1] == 'engine.matrix("A", [1, 2])'
    monkeypatch.setattr(MatrixValues, 'as_list', lambda self: pytest.fail('snapshot expanded matrix'))
    assert read_out('*dim,A,5000;A[0]=1;N,1,0,0,0').nodes[1] == (0, 0, 0)


def test_reflection_does_not_change_solver_connection(monkeypatch, tmp_path):
    from pyosis.core import client
    from pyosis.transfer import binding

    monkeypatch.setattr(client, 'DEFAULT_PORT', 43210)
    monkeypatch.setattr(client, 'DEFAULT_URL', 'http://127.0.0.1')
    monkeypatch.setattr(binding, '_ENGINE', None)
    binding._target.cache_clear()
    write_prep_calls(read_calls('//--- NODE ---\nN,1,1,2,3'), tmp_path)
    assert client.DEFAULT_PORT == 43210 and client.DEFAULT_URL == 'http://127.0.0.1'


def test_explicit_engine_exports_once_and_discards_temp_file():
    class Engine:
        paths = []

        def export_apdl(self, path):
            self.paths.append(Path(path))
            Path(path).write_bytes(b'N,1,1,2,3')

    engine = Engine()
    assert read_model(engine=engine).nodes[1] == (1, 2, 3)
    assert len(engine.paths) == 1 and not engine.paths[0].exists()
    with pytest.raises(ValueError):
        read_model('file.out', engine=engine)


def test_control_settings_from_52():
    calls = read_calls('ServeForce,2;GetMidas,1;StageControl,1,1,0;StructType,1,0,1,0,1,0')
    assert render_calls(calls) == [
        'engine.control.set_service_force(2)', 'engine.control.set_midas(1)',
        'engine.control.set_stage_control(1, 1, 0)', 'engine.control.set_structure_dofs(1, 0, 1, 0, 1, 0)',
    ]
    assert coverage(calls)['bound'] == 4


@pytest.mark.parametrize('kind,tail', [('PRE', '10'), ('IN', '0.09,0.17,0.0015,0.006,0.006'),
                                        ('EX', '0.09,0.17,0.006,0.006')])
def test_user_area_strands(kind, tail):
    calls = read_calls(f'TdProp,T1,{kind},2,0,0.00014,{tail},1,0.3,12')
    assert coverage(calls)['bound'] == 1
    prop = from_calls(calls).tendon_props['T1']
    assert prop['n'] == 12
    assert prop['area_m2'] == pytest.approx(0.00168)


def test_bline_and_legacy_line_quantities():
    from pyosis.model import line_load_cases

    values = '0,0,0,0,0,-20000,0,0,0,1,0,0,0,0,-30000,0,0,0'
    result = read_out(f'Load,BLINE,铺装左,1,1,0,0,{values};Load,LINE,铺装右,2,1,0,{values}')
    assert line_load_cases(result.loads, '铺装') == {'铺装左': 25, '铺装右': 25}
