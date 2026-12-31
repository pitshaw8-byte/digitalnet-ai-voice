"""Exercise a disposable local instance with real speech. Never use a production owner key."""
from pathlib import Path
import json
import os
import time
import urllib.error
import urllib.request
import uuid

HOST = 'http://127.0.0.1:8080'
API = '/api/v1'
ORIGIN = os.environ.get('DN_ORIGIN', 'http://localhost:8080').rstrip('/')
TEXT = 'မင်္ဂလာပါ။ စမ်းသပ်နေပါတယ်။'


def call(path, key=None, data=None, expected=200, method=None, **headers):
    if key:
        headers['Authorization'] = 'Bearer ' + key
    body = None
    if data is not None:
        headers['Content-Type'] = 'application/json'
        body = json.dumps(data).encode()
    req = urllib.request.Request(HOST + path, body, headers, method=method)
    try:
        response = urllib.request.urlopen(req, timeout=120)
    except urllib.error.HTTPError as exc:
        response = exc
    with response:
        raw = response.read()
        if response.status != expected:
            raise RuntimeError(f'{path} expected {expected}, got {response.status}')
        if raw and response.headers.get_content_type() == 'application/json':
            raw = json.loads(raw)
        return raw, response.headers


def main():
    if not __debug__:
        raise RuntimeError('Run without -O')
    owner = os.environ['DN_TEST_OWNER']
    assert call('/healthz')[0]['status'] == 'ok'
    assert b'DigitalNet' in call('/')[0]
    assert call('/api')[0] == call('/api/')[0]
    assert (ORIGIN + API).encode() in call('/api')[0]
    assert call('/api/openapi.json')[0]['servers'][0]['url'] == ORIGIN + API
    call(API + '/voices', expected=401)
    assert call(API + '/jobs', method='OPTIONS', expected=204)[1]['Access-Control-Allow-Origin'] == '*'
    keys = API + '/keys'
    issued = []
    try:
        for name in ('alpha', 'beta'):
            issued.append(call(keys, owner, {'name': 'smoke-' + name}, 201)[0])
        a, b = [k['key'] for k in issued]
        registered = call(keys, owner)[0]['keys']
        assert all(any(k['id'] == row['id'] for row in registered) for k in issued)
        assert all('digest' not in row and 'key' not in row for row in registered)
        call(keys, a, expected=403)
        catalog = call(API + '/voices', a)[0]
        assert {'my-MM-ThihaNeural', 'my-MM-NilarNeural'} <= catalog.keys()
        print('PASS health, routes, OpenAPI, permissions, CORS, voice count', len(catalog))
        speech = API + '/speech'
        for bad in ({}, {'text': ' '}, {'text': TEXT, 'pitch': 51},
                    {'text': TEXT, 'rate': True}, {'text': TEXT, 'voice': 'invalid'}):
            call(speech, a, bad, 400)
        audio, headers = call(speech, a, {'text': TEXT, 'rate': 110, 'pitch': 3})
        assert audio.startswith(bytes.fromhex('fff364'))
        assert len(audio) == 6 * int(headers['X-Duration-Ms'])
        print('PASS validation and synchronous MP3', len(audio))
        jobs = API + '/jobs'
        idem = {'Idempotency-Key': uuid.uuid4().hex}
        body = {'text': TEXT, 'voice': 'my-MM-NilarNeural'}
        job, headers = call(jobs, a, body, 202, **idem)
        path = jobs + '/' + job['id']
        assert job['url'] == headers['Location'] == ORIGIN + path
        assert call(jobs, a, body, **idem)[0]['id'] == job['id']
        call(jobs, a, {'text': 'Different'}, 409, **idem)
        call(path, b, expected=404)
        call(path, b, expected=404, method='DELETE')
        for _ in range(90):
            job = call(path, a)[0]
            if job['status'] in ('completed', 'failed'):
                break
            time.sleep(2)
        assert job['status'] == 'completed'
        for ext in ('mp3', 'srt', 'vtt'):
            url = path + '/' + ext
            assert job['files'][ext] == ORIGIN + url
            call(url, b, expected=404)
            buf = call(url, a)[0]
            if ext == 'mp3':
                assert len(buf) == 6 * job['duration_ms']
                assert call(url, a, expected=206, Range='bytes=0-143')[0] == buf[:144]
            else:
                assert 'မင်္ဂလာပါ' in buf.decode() and b'-->' in buf
        call(path, a, expected=204, method='DELETE')
        call(path, a, expected=404)
        print('PASS idempotency, isolated jobs, URLs, downloads, range and deletion')
    finally:
        for entry in issued:
            call(keys + '/' + entry['id'], owner, expected=204, method='DELETE')
            call(API + '/voices', entry['key'], expected=401)
    print('PASS temporary key revocation')


if __name__ == '__main__':
    main()
