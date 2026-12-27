# BDV View Audit

**A microscopy image conversion can finish successfully, yet output the wrong tile.** This read-only checker compares explicitly mapped OME-TIFF exports to their original BigDataViewer HDF5 full-resolution voxel arrays. It checks voxel values rather than dimensions, image appearance, or file counts. It does not modify source or output files.

## Demo

![BDV View Audit demo](docs/demo.gif)

*30-second visual reconstruction from the saved evidence in this repository, not a live screen recording.*

## Demonstrated problem

[Bio-Formats issue #4541](https://github.com/ome/bioformats/issues/4541), reported December 16, 2026, describes duplicate tiles across series in version 9.0.0. We independently generated a tiny BDV XML/HDF5 fixture with 3 tiles, 2 channels per tile and 2 Z planes, each with different known uint16 voxel values. Bio-Formats 9.0.0 successfully exported all 3 series but returned tile 2 for each of the three. We observed this both for tile-major and channel-major setup enumeration with `-noflat`. 4/6 expected views differed (384/576 voxels), while independent correct OME-TIFF exports matched 6/6 views. See `evidence/native-bf9.json`.

This is a **synthetic but actual native-reader execution**; the issue's external Zenodo sample was not available to us (HTTP 403). No claim is made about the reporter's sample, Fiji GUI operation or a fix to upstream Bio-Formats.

## Run

Python 3.12, dependencies pinned in requirements.txt. Install once; audit can then run fully offline.

```sh
python -m pip install -r requirements.txt
python examples/generate_fixture.py demo
python src/bdv_view_audit.py demo/tile.xml demo/good-map.json
python -m unittest discover -s tests -v
```

For your own dataset, provide a mapping JSON alongside the exported TIFFs:
```json
{"channels":[0,1],"tiles":{"0":"tile0.ome.tif","1":"tile1.ome.tif","2":"tile2.ome.tif"}}
```
The channel array lists original XML channel IDs in the **actual TIFF channel index order**. The tile keys are original XML tile IDs; their filenames must be distinct. You must independently establish the intended tile/channel pairing from your export workflow; do not infer identity from duplicated image contents. The parser uses explicit XML ViewSetup IDs to select HDF5 `t00000/sNN/0/cells`; it does not guess based on filenames or setup sorting.

Exit 0 = all mapped full-resolution voxels equal. Exit 1 = at least one voxel differs. Exit 2 = input cannot be checked (missing mapping, incompatible dtype or dimensions, etc.). JSON includes per-view voxel count, mismatches, and SHA-256 of canonical little-endian uint16 decoded bytes. Legitimately identical tiles pass if their own source tiles match. This is not a perceptual comparison, nor does it locate tiles or validate spatial registration.

### Deliberately narrow scope

Single timepoint 0; same-directory BDV HDF5 with explicit tile and channel attributes; full-resolution (level 0); no varying angle/illumination/other view attributes or missing views. Only unsigned 16-bit HDF5 arrays and single-series nonpyramidal uint16 OME-TIFF with C/Z/Y/X axes (singleton C/Z permitted), <=128 MiB decoded per stack; no resampling, signed data reinterpretation, transforms, stitching, external HDF5 links, or intensity adjustments. If conversion deliberately transforms images, mismatch does not indicate a software defect. It checks content, not the medical/scientific validity of acquisition.

## Reproduce with the actual Bio-Formats 9.0.0 CLI

Download the released package from [Maven Central](https://repo.maven.apache.org/maven2/org/openmicroscopy/bioformats_package/9.0.0/bioformats_package-9.0.0.jar) (Java 11+, reproduced on Java 21). The test script verifies exact JAR SHA-256 before executing:
```sh
python examples/reproduce_bf9.py bioformats_package-9.0.0.jar
```
Expected: the checker returns 1 on each native faulty export and 0 for independently generated correct outputs; the reproduction wrapper exits 0 only when the expected historical failure is reproduced. This is a regression *witness*, not a patch. The commercial/public original datasets, Bio-Formats JAR and copied upstream code are not distributed in this package.

[BDV HDF5 format documentation](https://imagej.github.io/plugins/bdv/index) · [Bio-Formats 9.0.0 release](https://www.openmicroscopy.org/2026/12/15/bio-formats-9-0-0.html)
