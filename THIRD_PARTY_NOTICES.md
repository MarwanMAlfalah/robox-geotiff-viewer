# Third-party components

## MARTINI

The unmodified UMD build at `web/vendor-source/martini.js` is vendored from
`@mapbox/martini` **0.2.0**, published by Mapbox under the ISC License. The full
copyright and permission notice is included at `web/vendor-source/martini.LICENSE`.

- Source: <https://github.com/mapbox/martini>
- Release source commit: `66124b64153c2b34f89c6551db8ceacaa0778c9a`
- Package: <https://registry.npmjs.org/@mapbox/martini/-/martini-0.2.0.tgz>
- Package SHA-1: `1af70211fbe994abf26e37f1388ca69c02cd43b4`
- Vendored JavaScript SHA-256: `ba824fd683601411152a39becba669f3b2cc44984c6cd9864679c70e2c234e6b`

GeoStream3D uses MARTINI's RTIN error hierarchy and mesh extraction. Its wrapper
adds conservative mask refinement, common cell coverage, and measured reference
sample errors. MARTINI's tolerance is a requested simplification parameter, not
a substitute for the observed MAE, p95, and maximum error.

## CTOD (design reference)

[Cesium Terrain On Demand](https://github.com/sogelink-research/ctod) is licensed
under MIT, copyright 2024 Sogelink research. No CTOD implementation code is copied.
Its [tile stitching documentation](https://github.com/sogelink-research/ctod/wiki/Tile-stitching)
was consulted for the need to share edge samples and normals. This release renders
one bounded patch; it does not claim to implement a global quantized-mesh provider
or multi-patch stitching. Both compared meshes read the same patch samples.
