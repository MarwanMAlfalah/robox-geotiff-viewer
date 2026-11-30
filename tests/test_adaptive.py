"""Behavioral checks for selectable imagery engines and metadata policy."""
import io

import numpy as np
import rasterio
from fastapi.testclient import TestClient
from PIL import Image
from rasterio.enums import ColorInterp
from rasterio.transform import from_bounds

from app import main, raster


def raster_file(path, *, count=1, nodata=None, alpha=False):
    with rasterio.open(path, "w", driver="GTiff", width=64, height=64,
                       count=count, dtype="uint8", crs="EPSG:4326",
                       transform=from_bounds(0, 0, 10, 10, 64, 64), nodata=nodata) as ds:
        for band in range(1, count + 1):
            values = np.full((64, 64), band * 40, dtype="uint8")
            if nodata is not None:
                values[:, :16] = nodata
            if alpha and band == count:
                values.fill(255)
                values[:, :16] = 0
            ds.write(values, band)
        if alpha:
            ds.colorinterp = (ColorInterp.red, ColorInterp.green,
                              ColorInterp.blue, ColorInterp.alpha)
    return path


def rgba(payload):
    return np.asarray(Image.open(io.BytesIO(payload)))


def test_both_engines_keep_nodata_and_outside_pixels_transparent(tmp_path):
    path = raster_file(tmp_path / "unseen.tif", nodata=0)
    metadata = raster.inspect(path)
    limits = ((metadata["bands"][0]["p2"], metadata["bands"][0]["p98"]),)
    results = [rgba(raster.tile(str(path), 4, 8, 7, (1,), "native", limits,
                                  False, engine)) for engine in ("rasterio", "rio-tiler")]
    assert all(image.shape == (256, 256, 4) for image in results)
    assert all(image[230, 10, 3] == 0 and image[230, 85, 3] == 255 for image in results)
    assert np.array_equal(results[0][:, :, 3], results[1][:, :, 3])


def test_declared_alpha_is_honored_by_both_engines(tmp_path):
    path = raster_file(tmp_path / "unseen.tif", count=4, alpha=True)
    metadata = raster.inspect(path)
    limits = tuple((band["p2"], band["p98"]) for band in metadata["bands"][:3])
    for engine in ("rasterio", "rio-tiler"):
        image = rgba(raster.tile(str(path), 4, 8, 7, (1, 2, 3), "native",
                                 limits, False, engine))
        assert image[230, 10, 3] == 0
        assert image[230, 85, 3] == 255


def test_all_nodata_has_ambiguous_policy_and_no_visible_pixels(tmp_path):
    path = raster_file(tmp_path / "unseen.tif", nodata=0)
    with rasterio.open(path, "r+") as ds:
        ds.write(np.zeros((64, 64), dtype="uint8"), 1)
    metadata = raster.inspect(path)
    assert metadata["rendering_policy"]["confidence"] == "low"
    assert metadata["rendering_policy"]["sample_has_data"] is False
    assert "No valid pixels" in metadata["rendering_policy"]["reason"]
    for engine in ("rasterio", "rio-tiler"):
        image = rgba(raster.tile(str(path), 4, 8, 7, (1,), "native", ((0, 1),),
                                 False, engine))
        assert not image[:, :, 3].any()


def test_single_band_without_height_metadata_is_not_dem(tmp_path):
    metadata = raster.inspect(raster_file(tmp_path / "unknown.tif"))
    assert metadata["suggested_kind"] == "image"
    assert metadata["rendering_policy"]["confidence"] == "low"


def test_tile_api_rejects_unknown_engine(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATA", tmp_path / "data")
    main.DATA.mkdir()
    path = raster_file(tmp_path / "unseen.tif")
    with path.open("rb") as source:
        response = TestClient(main.app).post("/api/datasets", files={"file": (path.name, source)})
    dataset = response.json()
    response = TestClient(main.app).get(
        f"/api/datasets/{dataset['id']}/tiles/4/8/7.png?engine=unknown")
    assert response.status_code == 400


def test_organizer_group_does_not_force_empty_raster_to_elevation(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATA", tmp_path / "data")
    main.DATA.mkdir()
    path = raster_file(tmp_path / "unknown.tif", nodata=0)
    with rasterio.open(path, "r+") as ds:
        ds.write(np.zeros((64, 64), dtype="uint8"), 1)
    with path.open("rb") as source:
        metadata = main.save_dataset(source, path.name,
                                     organizer={"suggested_kind": "elevation", "group": "elevation"})
    assert metadata["suggested_kind"] == "image"
    assert metadata["rendering_policy"]["sample_has_data"] is False


def test_alpha_zero_pixels_do_not_enter_percentile_sample(tmp_path):
    path = tmp_path / "unknown.tif"
    with rasterio.open(path, "w", driver="GTiff", width=64, height=64,
                       count=4, dtype="uint16", crs="EPSG:4326",
                       transform=from_bounds(0, 0, 10, 10, 64, 64)) as ds:
        for band in (1, 2, 3):
            values = np.full((64, 64), band * 1000, dtype="uint16")
            values[:, 16:] = 65535
            ds.write(values, band)
        alpha = np.zeros((64, 64), dtype="uint16")
        alpha[:, :16] = 65535
        ds.write(alpha, 4)
        ds.colorinterp = (ColorInterp.red, ColorInterp.green,
                          ColorInterp.blue, ColorInterp.alpha)
    metadata = raster.inspect(path)
    assert [band["sample_max"] for band in metadata["bands"][:3]] == [1000, 2000, 3000]


def test_existing_metadata_is_refreshed_for_new_inspection_policy(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DATA", tmp_path / "data")
    main.DATA.mkdir()
    path = raster_file(tmp_path / "unseen.tif")
    with path.open("rb") as source:
        metadata = main.save_dataset(source, path.name)
    stored = main.DATA / metadata["id"] / "metadata.json"
    old = metadata.copy()
    old.pop("inspection_version")
    old.pop("rendering_policy")
    stored.write_text(__import__("json").dumps(old), encoding="utf8")
    updated = main.get(metadata["id"])[1]
    assert updated["inspection_version"] == raster.INSPECTION_VERSION
    assert updated["rendering_policy"]["sample_has_data"]
    assert updated["id"] == metadata["id"]
