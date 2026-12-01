"""Verify official runtime sources/API and export one ignored reference patch.

Run from the repository root. Outputs are runtime files, never repository data.
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--import-official', action='store_true', help='Import/reuse only 111 and Sequoia server-side')
    parser.add_argument('--output', type=Path, required=True, help='Ignored runtime output directory')
    args = parser.parse_args()
    from fastapi.testclient import TestClient
    import numpy as np
    from PIL import Image
    from app import main as app, organizers, patches
    args.output.mkdir(parents=True, exist_ok=True)
    selections = ['/elevation/111.tif', '/image/multu_chanels/Sequoia_Sample_GEOTIFF_01.tif']
    if args.import_official:
        for selection in selections:
            try:
                result = organizers.import_selected(selection)
                print(('Reused: ' if result['reused'] else 'Imported: ') + result['dataset']['name'], flush=True)
            except Exception as error:
                raise RuntimeError(organizers.error_message(error)) from None
    client = TestClient(app.app)
    projects = client.get('/api/projects').json()['projects']
    assert all(p['dataset_id'] for p in projects), 'Prepare both official projects first or use --import-official.'
    expected = [('111.tif', 25829759, 'f6f283fa5538947ebdf9d7c4cef794ff'),
                ('Sequoia_Sample_GEOTIFF_01.tif', 41102598, '615e25c782dca53bdcc380e49273d537')]
    sources = []
    for project, (name, size, md5) in zip(projects, expected):
        source, meta = app.get(project['dataset_id'])
        digest = hashlib.md5()
        with source.open('rb') as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                digest.update(chunk)
        assert source.stat().st_size == size and digest.hexdigest() == md5
        sources.append(dict(name=name, size=size, md5=md5, metadata=patches.describe_source(source)))
    dem, image = (p['dataset_id'] for p in projects)
    base = f'/api/datasets/{dem}'
    reads = []
    for _ in range(2):
        started = time.perf_counter()
        response = client.get(base + '/terrain-patch?band=1&factor=1&size=129')
        assert response.status_code == 200, response.text
        reads.append(dict(api_ms=(time.perf_counter()-started)*1000, body_bytes=len(response.content), read_ms=response.json()['read_ms']))
    patch = response.json()
    assert patch['valid_count'] > 0 and np.ptp(np.array(patch['heights'])[np.array(patch['mask'], dtype=bool)]) > 0
    (args.output / '111-patch.json').write_bytes(response.content)
    index = next(i for i, valid in enumerate(patch['mask']) if valid)
    point = client.get(base + f"/elevation?longitude={patch['longitudes'][index]}&latitude={patch['latitudes'][index]}").json()
    assert point['valid'] and np.isfinite(point['value_m'])
    assert client.get(base + '/elevation?longitude=0&latitude=0').json()['valid'] is False
    paths = [(base + '/terrain/18/385833/48755.bin?band=1&factor=1', 'terrain'),
             (base + '/tiles/18/192916/80944.png?style=elevation&bands=1&factor=1', 'overlay')]
    paths += [(f'/api/datasets/{image}/tiles/{z}/{x}/{y}.png?bands=1&stretch=percentile', 'image')
              for z, x, y in [(0,0,0),(2,0,1),(5,6,12),(6,12,25),(18,49524,105526)]]
    checks = []
    for path, kind in paths:
        result = client.get(path)
        assert result.status_code == 200, (path, result.text[:200])
        if kind == 'terrain':
            heights = np.frombuffer(result.content, dtype='<f4')
            assert heights.size == 1089 and np.ptp(heights) > 0
        else:
            pixels = np.array(Image.open(io.BytesIO(result.content)))
            assert pixels.shape == (256,256,4)
            if kind == 'overlay' or '/18/' in path:
                assert pixels[:,:,3].any() and np.ptp(pixels[:,:,:3]) > 0
        checks.append(dict(path=path,status=result.status_code,body_bytes=len(result.content)))
    report = dict(sources=sources, projects=projects, patch_reads=reads, source_pick=point, http_checks=checks,
                  conditions='In-process FastAPI TestClient. Two consecutive reads; filesystem cache uncontrolled. No browser, GPU or time-to-visible claim.')
    (args.output / 'official-api.json').write_text(json.dumps(report, indent=2))
    print(json.dumps(dict(status='passed',patch_reads=reads,source_pick_m=point['value_m'],http_checks=len(checks))),flush=True)


if __name__ == '__main__':
    main()
