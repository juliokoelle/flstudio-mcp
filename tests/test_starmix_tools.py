"""Send level and multi-track meter peaks (added for StarMix)."""

import pytest
from fastmcp import Client

from fl_studio_mcp import connection, safety
from fl_studio_mcp.server import build_server


class Bridge:
    def __init__(self, refuse=False):
        self.level, self.refuse, self.calls = 0.5, refuse, []

    def call(self, command, params=None):
        params = dict(params or {})
        self.calls.append((command, params))
        if command == 'get_project_state':
            return {'project_token': 'unit-test', 'project_loading': False}
        if command == 'mixer_route_level':
            if params.get('level') is not None and (not self.refuse or params['level'] == 0.5):
                self.level = params['level']
            return {'src': params['src'], 'dst': params['dst'], 'level': self.level}
        if command == 'mixer_peaks_many':
            return {'peaks': {str(t): 0.25 for t in params['tracks']}}
        raise AssertionError(command)


@pytest.fixture
def isolated(monkeypatch, tmp_path):
    monkeypatch.setattr(safety, '_DIR', tmp_path)
    monkeypatch.setattr(safety, '_PATH', tmp_path / 'log.jsonl')
    monkeypatch.setattr(safety, '_log', safety.ChangeLog())
    monkeypatch.setattr(safety.time, 'sleep', lambda *_: None)
    safety.set_dry_run(False)


@pytest.mark.asyncio
@pytest.mark.parametrize('refuse', [False, True])
async def test_set_route_level_verifies_and_rolls_back(monkeypatch, isolated, refuse):
    bridge = Bridge(refuse)
    monkeypatch.setattr(connection, '_bridge', bridge)
    async with Client(build_server()) as client:
        result = await client.call_tool('fl_set_route_level', {'src': 2, 'dst': 5, 'level': 0.8})
    assert result.data['verified'] is not refuse
    assert any(c == 'mixer_route_level' and p.get('level') == 0.8 and p['src'] == 2 and p['dst'] == 5 for c, p in bridge.calls)
    safety.rollback_last_change(bridge)
    assert bridge.level == 0.5


@pytest.mark.asyncio
async def test_get_route_level_and_peaks(monkeypatch, isolated):
    bridge = Bridge()
    monkeypatch.setattr(connection, '_bridge', bridge)
    async with Client(build_server()) as client:
        level = await client.call_tool('fl_get_route_level', {'src': 2, 'dst': 6})
        peaks = await client.call_tool('fl_get_meter_peaks', {'tracks': [0, 1, 2]})
    assert level.data == {'src': 2, 'dst': 6, 'level': 0.5}
    assert peaks.data == {'peaks': {'0': 0.25, '1': 0.25, '2': 0.25}}
    assert ('mixer_route_level', {'src': 2, 'dst': 6}) in bridge.calls


@pytest.mark.asyncio
async def test_song_mode(monkeypatch, isolated):
    calls = []

    class ModeBridge:
        def call(self, command, params=None):
            calls.append((command, dict(params or {})))
            return {'song': True}
    monkeypatch.setattr(connection, '_bridge', ModeBridge())
    async with Client(build_server()) as client:
        r = await client.call_tool('fl_set_song_mode', {'song': True})
    assert r.data == {'song': True}
    assert calls == [('song_mode', {'song': True})]
