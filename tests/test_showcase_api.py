"""Contracts for prepared projects and useful terrain failures."""
import io
import json
import numpy as np
import pytest
from fastapi.testclient import TestClient
from test_raster import make, post
from app import main, organizers

@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(main, 'DATA', tmp_path / 'data')
    main.DATA.mkdir()
    return TestClient(main.app)


def test_projects_missing_and_existing_without_provider_download(client, tmp_path, monkeypatch):
    monkeypatch.setattr(organizers, 'catalog', lambda: pytest.fail('Projects must not depend on Yandex'))
    projects = client.get('/api/projects').json()['projects']
    assert [p['id'] for p in projects] == ['terrain', 'multispectral']
    assert all(p['dataset_id'] is None for p in projects)
    dem = post(client, make(tmp_path / '111.tif', 1, 'float32', dem=True))
    image = post(client, make(tmp_path / 'Sequoia_Sample_GEOTIFF_01.tif', 4, 'uint16'))
    assert client.get('/api/projects').json()['projects'][0]['dataset_id'] is None
    for dataset,selection in [(dem, '/elevation/111.tif'),(image, '/image/multu_chanels/Sequoia_Sample_GEOTIFF_01.tif')]:
        dataset['organizer']={'path':selection}
        main.write_metadata(main.DATA/dataset['id'],dataset)
    projects = client.get('/api/projects').json()['projects']
    assert projects[0]['dataset_id'] == dem['id']
    assert projects[1]['dataset_id'] == image['id']
    assert projects[0]['selection'] == '/elevation/111.tif'
    assert 'fallback' in projects[0]['fallback_reason']
    assert projects[0]['attribution_url'].startswith('https://github.com/Poly-')


def test_heightmap_failure_has_coordinates_reason_and_matching_log(client, tmp_path, monkeypatch, caplog):
    dem = post(client, make(tmp_path / 'dem.tif', 1, 'float32', dem=True))
    def fail(*args):
        raise OSError('fixture: unreadable raster block')
    monkeypatch.setattr(main.raster, 'terrain', fail)
    response = client.get(f"/api/datasets/{dem['id']}/terrain/4/16/7.bin")
    assert response.status_code == 500
    detail = response.json()['detail']
    assert detail['tile'] == dict(z=4, x=16, y=7)
    assert detail['reason'] == 'OSError' and detail['dataset'] == dem['id']
    assert 'bounded mesh' in detail['message']
    assert 'tile=4/16/7' in caplog.text and 'fixture: unreadable raster block' in caplog.text


def test_patch_and_pick_contract(client, tmp_path):
    dem = post(client, make(tmp_path / 'dem.tif', 1, 'float32', dem=True))
    base = f"/api/datasets/{dem['id']}"
    response = client.get(base + '/terrain-patch?size=33')
    assert response.status_code == 200, response.text
    p = response.json()
    assert p['size'] == 33
    assert all(len(p[k]) == 33 * 33 for k in ['heights', 'mask', 'longitudes', 'latitudes'])
    assert p['style']['unit'] == 'm' and p['dataset_id'] == dem['id']
    assert client.get(base + '/terrain-patch?size=1000').status_code == 400
    assert client.get(base + '/terrain-patch?band=999').status_code == 422
    point = client.get(base + '/elevation?longitude=5&latitude=5').json()
    assert point['valid'] and point['unit'] == 'm'
    assert client.get(base + '/elevation?longitude=100&latitude=5').json()['valid'] is False
    assert client.get(base + '/elevation?longitude=nan&latitude=5').status_code == 422


def test_heightmap_grid_keeps_valid_zero_separate_from_nodata(tmp_path):
    import rasterio
    from rasterio.transform import from_bounds
    path = tmp_path / 'zero.tif'
    values = np.zeros((64, 64), dtype='float32')
    values[:16, :16] = -9999
    with rasterio.open(path, 'w', driver='GTiff', width=64, height=64, count=1, dtype='float32',
                       crs='EPSG:4326', transform=from_bounds(0, 0, 11.25, 11.25, 64, 64), nodata=-9999) as ds:
        ds.write(values, 1)
    heights, mask = main.raster.terrain_grid(str(path), 4, 16, 7, 1, 1)
    assert mask.any() and (~mask).any()
    assert np.any(mask & (heights == 0))
    assert not np.any(heights[~mask])
