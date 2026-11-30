"""Offline contract tests exercise real Rasterio rendering behind the import API."""
import io
import hashlib
import threading
import time
from urllib.error import HTTPError, URLError

import numpy as np
import pytest
import rasterio
from fastapi.testclient import TestClient
from rasterio.transform import from_origin
from app import main, organizers, raster

DEM = '/elevation/111.tif'
IMAGE = '/image/multu_chanels/Sequoia_Sample_GEOTIFF_01.tif'


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setattr(main, 'DATA', tmp_path / 'registry')
    main.DATA.mkdir()
    monkeypatch.setattr(organizers, '_catalog', None)
    monkeypatch.setattr(organizers, '_jobs', {})
    payloads = {}
    entries = []
    for path, count, dtype, nodata in [(DEM, 1, 'float32', -9999), (IMAGE, 4, 'uint16', 65535)]:
        source = tmp_path / path.rsplit('/', 1)[1]
        data = np.arange(64*64, dtype=dtype).reshape(64, 64) + 100
        data[0:4, 0:4] = nodata
        with rasterio.open(source, 'w', driver='GTiff', width=64, height=64,
                           count=count, dtype=dtype, crs='EPSG:4326',
                           transform=from_origin(30, 60, .001, .001), nodata=nodata) as ds:
            for band in range(1, count+1):
                ds.write(data, band)
        payloads[path] = source.read_bytes()
        entries.append(dict(type='file', path=path, name=source.name, size=len(payloads[path]), md5=hashlib.md5(payloads[path]).hexdigest()))
    auxpath = IMAGE + '.aux.xml'
    payloads[auxpath] = b'<PAMDataset><PAMRasterBand band="1"><Description>Green</Description></PAMRasterBand></PAMDataset>'
    entries.append(dict(type='file', path=auxpath, name='sample.tif.aux.xml', size=len(payloads[auxpath])))
    requests = []
    def api(suffix='', **params):
        assert suffix == ''
        return next(e for e in entries if e['path'] == params['path'])
    def response(path):
        requests.append(path)
        return io.BytesIO(payloads[path])
    monkeypatch.setattr(organizers.yandex, 'items', lambda: iter(entries))
    monkeypatch.setattr(organizers.yandex, 'api', api)
    monkeypatch.setattr(organizers.yandex, 'file_response', response)
    monkeypatch.setattr(organizers.yandex, 'find_sidecar', lambda p: next((e for e in entries if e['path'] == p+'.aux.xml'), None))
    raster.tile.cache_clear(); raster.terrain.cache_clear()
    with TestClient(main.app) as client:
        yield client, entries, payloads, requests


def finish(client, job):
    for _ in range(300):
        result = client.get('/api/organizer/imports/' + job['id']).json()
        if result['status'] in ('complete', 'error'):
            return result
        time.sleep(.01)
    pytest.fail('Import did not complete')


def start(client, selection):
    response = client.post('/api/organizer/imports', json={'selection': selection})
    assert response.status_code == 202, response.text
    return response.json()


def test_catalog_import_render_reuse_and_manual_upload(service):
    client, entries, payloads, requests = service
    catalog = client.get('/api/organizer/catalog').json()['entries']
    assert [e['group'] for e in catalog] == ['elevation', 'image']
    assert catalog[1]['has_sidecar']
    assert requests == []  # Listing never downloads TIFFs.
    dem = finish(client, start(client, catalog[0]['id']))
    assert dem['status'] == 'complete', dem
    meta = dem['dataset']
    assert meta['suggested_kind'] == 'elevation'
    assert meta['bands'][0]['dtype'] == 'float32'
    assert meta['bands'][0]['nodata'] == '-9999.0'
    assert meta['crs'] == 'EPSG:4326'
    assert requests == [DEM]
    terrain = client.get(f"/api/datasets/{meta['id']}/terrain/12/4779/682.bin")
    assert terrain.status_code == 200
    assert len(terrain.content) == 33*33*4
    # A grid covering the actual fixture contains real, nonzero heights.
    assert np.frombuffer(terrain.content, dtype='<f4').max() > 0
    repeated = finish(client, start(client, DEM))
    assert repeated['reused'] and repeated['dataset']['id'] == meta['id']
    assert requests == [DEM]
    image = finish(client, start(client, IMAGE))
    assert image['status'] == 'complete', image
    assert image['dataset']['suggested_kind'] == 'image'
    assert image['dataset']['default_bands'] == [1]
    assert 'no RGB' in image['dataset']['display_reason']
    assert image['dataset']['bands'][0]['description'] == 'Green'
    imageid = image['dataset']['id']
    assert requests == [DEM, IMAGE, IMAGE+'.aux.xml']
    assert (main.DATA/imageid/'source.tif').read_bytes() == payloads[IMAGE]
    tile = client.get(f'/api/datasets/{imageid}/tiles/12/2389/1189.png')
    assert tile.status_code == 200 and tile.content.startswith(b'\x89PNG')
    assert len(client.get('/api/datasets').json()) == 2
    upload = client.post('/api/datasets', files={'file': ('manual.tif', payloads[DEM], 'image/tiff')})
    assert upload.status_code == 201 and 'organizer' not in upload.json()


@pytest.mark.parametrize('selection', ['https://evil.test/a.tif', '/image/../elevation/111.tif',
    '/image//a.tif', '/image/%2e%2e/a.tif', '/elsewhere/a.tif', '/image/a.tif?url=evil', '/image/a.tif#evil'])
def test_rejects_untrusted_selections(service, selection):
    client, _, _, requests = service
    assert client.post('/api/organizer/imports', json={'selection': selection}).status_code == 400
    assert not requests


def test_duplicate_active_import_and_incomplete_cleanup(service, monkeypatch):
    client, _, payloads, requests = service
    entered, release = threading.Event(), threading.Event()
    def response(path):
        requests.append(path)
        entered.set()
        assert release.wait(3)
        return io.BytesIO(payloads[path][:-16])
    monkeypatch.setattr(organizers.yandex, 'file_response', response)
    job = start(client, DEM)
    assert entered.wait(3)
    assert start(client, DEM)['id'] == job['id']
    release.set()
    result = finish(client, job)
    assert result['status'] == 'error' and 'size differs' in result['error']
    assert client.get('/api/datasets').json() == []
    assert list(main.DATA.glob('*/source.tif')) == []
    assert requests == [DEM]


def test_provider_failure_sanitized_and_retry(service, monkeypatch):
    client, _, _, _ = service
    original = organizers.yandex.file_response
    def fail(path):
        raise HTTPError('https://secret.test/?signed=token', 403, 'secret', None, None)
    monkeypatch.setattr(organizers.yandex, 'file_response', fail)
    failed = finish(client, start(client, DEM))
    assert failed['status'] == 'error' and '403' in failed['error']
    assert 'secret' not in str(failed) and 'token' not in str(failed)
    monkeypatch.setattr(organizers.yandex, 'file_response', original)
    assert finish(client, start(client, DEM))['status'] == 'complete'
    monkeypatch.setattr(organizers, '_catalog', None)
    def offline(): raise URLError('https://secret.test/?signed=token')
    monkeypatch.setattr(organizers.yandex, 'items', offline)
    result = client.get('/api/organizer/catalog')
    assert result.status_code == 502 and 'Check server network' in result.json()['detail']


def test_size_limit_rejects_before_download(service, monkeypatch):
    client, _, _, requests = service
    monkeypatch.setattr(main, 'MAX_BYTES', 1)
    result = finish(client, start(client, DEM))
    assert result['status'] == 'error' and 'GEOSTREAM_MAX_BYTES' in result['error']
    assert requests == []


def test_adopts_verified_legacy_import(service):
    client, _, payloads, requests = service
    old = main.save_dataset(io.BytesIO(payloads[DEM]), '111.tif')
    assert 'organizer' not in old
    imported = finish(client, start(client, DEM))
    assert imported['reused'] and imported['dataset']['id'] == old['id']
    assert imported['dataset']['suggested_kind'] == 'elevation'
    assert requests == []
    assert len(main.datasets()) == 1


def test_reuse_refreshes_old_defaults_without_provider_request(service, monkeypatch):
    client, entries, payloads, requests = service
    old = main.save_dataset(io.BytesIO(payloads[IMAGE]), entries[1]['name'],
                            organizer=organizers.public_entry(entries[1]))
    old.pop('display_reason')
    old['default_bands'] = [1, 2, 3]
    main.write_metadata(main.DATA/old['id'], old)
    def offline(*args, **kwargs): raise URLError('offline')
    monkeypatch.setattr(organizers.yandex, 'api', offline)
    result = finish(client, start(client, IMAGE))
    assert result['reused'] and result['dataset']['id'] == old['id']
    assert result['dataset']['default_bands'] == [1]
    assert requests == []


def test_declared_rgb_defaults_are_preserved(service):
    _, _, _, _ = service
    source = main.DATA.parent / IMAGE.rsplit('/', 1)[1]
    with rasterio.open(source, 'r+') as ds:
        ds.colorinterp = (rasterio.enums.ColorInterp.red, rasterio.enums.ColorInterp.green,
                          rasterio.enums.ColorInterp.blue, rasterio.enums.ColorInterp.alpha)
    meta = raster.inspect(source)
    assert meta['default_bands'] == [1, 2, 3] and meta['alpha'] == 4
    assert meta['display_reason'] == 'Declared red, green and blue color roles'


def test_legacy_adoption_fetches_matching_sidecar(service):
    client, entries, payloads, requests = service
    old = main.save_dataset(io.BytesIO(payloads[IMAGE]), entries[1]['name'])
    imported = finish(client, start(client, IMAGE))
    assert imported['reused'] and imported['dataset']['id'] == old['id']
    assert imported['dataset']['bands'][0]['description'] == 'Green'
    assert requests == [IMAGE+'.aux.xml']
    assert len(main.datasets()) == 1
