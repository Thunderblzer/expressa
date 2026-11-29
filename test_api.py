import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from fastapi.testclient import TestClient
from backend import translation
from backend.main import app

client = TestClient(app)


def _post(text='I need help', src='en', dst='te'):
    return client.post('/api/translate', json={
        'text': text, 'source_language': src, 'target_language': dst})


def test_health():
    r = client.get('/api/health')
    assert r.status_code == 200
    assert r.json()['status'] == 'ok'
    assert r.json()['translation_configured'] is True  # MyMemory needs no key


def test_suggestions():
    r = client.post('/api/suggestions', json={
        'text': 'Please repeat the question', 'context': 'Classroom', 'language': 'en'})
    assert r.status_code == 200
    assert len(r.json()['suggestions']) >= 1


def test_same_language_does_not_need_provider():
    r = _post('Hello', 'en', 'en')
    assert r.status_code == 200
    assert r.json()['translated_text'] == 'Hello'


def test_translation_success(monkeypatch):
    async def fake(client, text, source, target):
        return 'నాకు సహాయం కావాలి'
    monkeypatch.setitem(translation._PROVIDERS, 'mymemory', (lambda: True, fake, 'MyMemory'))
    translation.cache._d.clear()
    r = _post()
    assert r.status_code == 200
    assert r.json()['translated_text'] == 'నాకు సహాయం కావాలి'
    assert r.json()['provider'] == 'MyMemory'


def test_falls_back_when_first_provider_fails(monkeypatch):
    async def bad(client, text, source, target):
        raise translation.ProviderError('boom')
    async def good(client, text, source, target):
        return 'ok'
    monkeypatch.setenv('TRANSLATION_PROVIDERS', 'libretranslate,mymemory')
    monkeypatch.setitem(translation._PROVIDERS, 'libretranslate', (lambda: True, bad, 'LibreTranslate'))
    monkeypatch.setitem(translation._PROVIDERS, 'mymemory', (lambda: True, good, 'MyMemory'))
    translation.cache._d.clear()
    r = _post('fallback test')
    assert r.status_code == 200
    assert r.json()['provider'] == 'MyMemory'


def test_all_providers_fail_returns_502(monkeypatch):
    async def bad(client, text, source, target):
        raise translation.ProviderError('boom')
    monkeypatch.setenv('TRANSLATION_PROVIDERS', 'mymemory')
    monkeypatch.setitem(translation._PROVIDERS, 'mymemory', (lambda: True, bad, 'MyMemory'))
    translation.cache._d.clear()
    r = _post('all fail')
    assert r.status_code == 502
    assert 'MyMemory' in r.json()['detail']


def test_chunking_respects_byte_limit():
    text = ('నాకు సహాయం కావాలి. ' * 60).strip()
    chunks = translation.chunk_text(text)
    assert len(chunks) > 1
    assert all(len(c.encode('utf-8')) <= translation.MYMEMORY_MAX_BYTES for c in chunks)
