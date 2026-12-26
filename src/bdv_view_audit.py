"""Compare explicit tile/channel mappings against original single-timepoint BDV pixels."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

import h5py
import numpy as np
import tifffile

MAX_BYTES = 128 * 1024 * 1024

def require(condition, message):
    if not condition:
        raise ValueError(message)

def integer(text):
    require(isinstance(text, str) and text.isascii() and text.isdecimal(), "expected nonnegative integer")
    return int(text)

def unique_object(pairs):
    out = {}
    for k, v in pairs:
        require(k not in out, f"duplicate JSON key: {k}")
        out[k] = v
    return out

def parse_xml(path):
    require(path.stat().st_size <= 4 * 1024 * 1024, "XML exceeds size limit")
    raw = path.read_bytes()
    require(b'\x00' not in raw and b'<!DOCTYPE' not in raw.upper() and b'<!ENTITY' not in raw.upper(), "unsupported XML encoding or declarations")
    root = ET.fromstring(raw)
    require(root.tag == "SpimData", "not a supported SpimData document")
    seq = root.find("SequenceDescription")
    require(seq is not None, "missing SequenceDescription")
    loader = seq.find("ImageLoader")
    require(loader is not None and loader.get("format") == "bdv.hdf5", "only BDV HDF5 supported")
    name = loader.findtext("hdf5")
    require(name and Path(name).name == name and "\\" not in name, "only same-directory HDF5 reference supported")
    require(root.findtext("BasePath", ".") in (".", ""), "only local BasePath supported")
    ts = seq.find("Timepoints")
    require(ts is not None and ts.get("type") == "range" and ts.findtext("first") == "0" and ts.findtext("last") == "0", "only timepoint 0 supported")
    require(not seq.findall(".//MissingView"), "missing views unsupported")
    groups = {}
    ids = set()
    other = None
    for node in seq.findall("ViewSetups/ViewSetup"):
        i = integer(node.findtext("id"))
        a = node.find("attributes")
        require(a is not None, "missing view attributes")
        tile = integer(a.findtext("tile"))
        channel = integer(a.findtext("channel"))
        extra = tuple(sorted((child.tag, child.text) for child in a if child.tag not in ("tile", "channel")))
        if other is None:
            other = extra
        require(extra == other, "varying angle/illumination/other attributes unsupported")
        require(i not in ids and (tile, channel) not in groups, "duplicate setup or tile/channel")
        ids.add(i)
        dims = tuple(integer(x) for x in (node.findtext("size") or "").split())
        require(len(dims) == 3 and all(d > 0 for d in dims), "invalid ViewSetup size")
        groups[tile, channel] = (i, dims[::-1])
    require(groups, "no ViewSetup entries")
    tiles = {t for t, c in groups}
    channels = {c for t, c in groups}
    require(set(groups) == {(t,c) for t in tiles for c in channels}, "incomplete tile/channel grid")
    return name, groups, tiles, channels

def read_mapping(path, tiles, channels):
    require(path.stat().st_size <= 4 * 1024 * 1024, "mapping exceeds size limit")
    obj = json.loads(path.read_text(encoding="utf8"), object_pairs_hook=unique_object)
    require(isinstance(obj, dict) and set(obj)=={"channels", "tiles"}, "mapping must contain channels and tiles")
    ch = obj["channels"]
    require(isinstance(ch,list) and all(type(c) is int for c in ch) and len(ch)==len(channels) and set(ch)==channels, "channel order must cover XML channel IDs exactly")
    mapping = obj["tiles"]
    require(isinstance(mapping,dict) and set(mapping)=={str(t) for t in tiles}, "tile mapping must cover XML tile IDs exactly")
    files = {}
    for key, value in mapping.items():
        require(isinstance(value,str) and value, "invalid TIFF path")
        p = (path.parent / value).resolve()
        require(p.is_file(), "mapped TIFF missing")
        files[int(key)] = p
    require(len(set(files.values())) == len(files), "one distinct TIFF required for each tile")
    return ch, files

def hard_dataset(f, parts):
    obj = f
    for part in parts:
        require(isinstance(obj, h5py.Group) and isinstance(obj.get(part, getlink=True), h5py.HardLink), "missing dataset or nonlocal HDF5 link")
        obj = obj[part]
    require(isinstance(obj,h5py.Dataset) and not obj.is_virtual and not obj.external, "unsupported HDF5 dataset")
    return obj

def load_tiff(path):
    with tifffile.TiffFile(path) as f:
        require(f.is_ome and len(f.series)==1, "expected single-series OME-TIFF")
        s=f.series[0]
        require(len(s.levels)==1 and s.dtype.kind=="u" and s.dtype.itemsize==2, "expected nonpyramidal uint16 OME-TIFF")
        axes=s.axes
        require(axes in ("CZYX","CYX","ZYX","YX"), "unsupported TIFF axes: "+axes)
        require(s.nbytes <= MAX_BYTES, "TIFF decoded volume exceeds 128 MiB limit")
        arr=s.asarray()
        if "C" not in axes:
            arr=arr[None,...]; axes="C"+axes
        if "Z" not in axes:
            arr=arr[:,None,...]
        return arr

def digest(array):
    return hashlib.sha256(np.ascontiguousarray(array,dtype="<u2").tobytes()).hexdigest()

def audit(xml, mapping):
    h5name, setups, tiles, channels = parse_xml(xml)
    order, files = read_mapping(mapping, tiles, channels)
    h5path = xml.parent / h5name
    require(h5path.is_file(), "HDF5 referenced by XML is missing")
    entries=[]
    with h5py.File(h5path,"r") as f:
        for tile in sorted(tiles):
            tiff=load_tiff(files[tile])
            require(tiff.shape[0] == len(order), "OME-TIFF channel count does not match mapping")
            for output_channel, source_channel in enumerate(order):
                setup, shape = setups[tile,source_channel]
                dataset_path=f"t00000/s{setup:02d}/0/cells"
                ds=hard_dataset(f,dataset_path.split("/"))
                require(ds.dtype.kind=="u" and ds.dtype.itemsize==2 and ds.shape==shape, "source dataset dtype/shape inconsistent with supported XML")
                require(ds.nbytes <= MAX_BYTES, "source volume exceeds 128 MiB limit")
                actual=tiff[output_channel]
                require(actual.shape==shape, "output volume shape differs from source")
                source=ds[...]
                bad=int(np.count_nonzero(source != actual))
                entries.append({"tile":tile,"source_channel":source_channel,"tiff_channel_index":output_channel,"setup":setup,"shape_zyx":list(shape),
                  "source_sha256":digest(source),"export_sha256":digest(actual),"different_voxels":bad,"total_voxels":int(source.size)})
    return {"status":"mismatch" if any(x["different_voxels"] for x in entries) else "match","views":entries,
            "matched_views":sum(x["different_voxels"]==0 for x in entries),"total_views":len(entries)}

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("xml",type=Path)
    parser.add_argument("mapping",type=Path)
    args=parser.parse_args(argv)
    try:
        report=audit(args.xml,args.mapping)
    except (ValueError,TypeError,KeyError,AttributeError,RuntimeError,OSError,ET.ParseError,OverflowError) as exc:
        print(json.dumps({"status":"uncheckable","reason":str(exc)},ensure_ascii=True))
        return 2
    print(json.dumps(report,indent=2))
    return int(report["status"] == "mismatch")

if __name__=="__main__":
    sys.exit(main())
