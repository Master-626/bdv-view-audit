"""Create small, deterministic native BDV inputs and independent good exports."""
import argparse
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import h5py
import numpy as np
import tifffile

def child(parent, tag, value, **attrs):
    node = ET.SubElement(parent, tag, **attrs)
    node.text = str(value)
    return node

def generate(directory, order):
    root = ET.Element("SpimData", version="0.2")
    child(root,"BasePath",".",type="relative")
    seq = ET.SubElement(root, "SequenceDescription")
    loader = ET.SubElement(seq, "ImageLoader", format="bdv.hdf5")
    child(loader,"hdf5",f"{order}.h5",type="relative")
    setups = ET.SubElement(seq, "ViewSetups")
    timepoints = ET.SubElement(seq, "Timepoints", type="range")
    child(timepoints,"first",0)
    child(timepoints,"last",0)
    registrations = ET.SubElement(root, "ViewRegistrations")
    pairs = [(t,c) for t in range(3) for c in range(2)]
    if order == "channel":
        pairs.sort(key=lambda pair: (pair[1],pair[0]))
    with h5py.File(directory/f"{order}.h5","w") as f:
        for i,(tile,channel) in enumerate(pairs):
            setup = ET.SubElement(setups,"ViewSetup")
            child(setup,"id",i)
            child(setup,"name",f"tile{tile} ch{channel}")
            child(setup,"size","8 6 2")
            voxel = ET.SubElement(setup,"voxelSize")
            child(voxel,"unit","um")
            child(voxel,"size","1 1 1")
            attributes = ET.SubElement(setup,"attributes")
            for name,value in (("tile",tile),("channel",channel),("angle",0),("illumination",0)):
                child(attributes,name,value)
            reg = ET.SubElement(registrations,"ViewRegistration",timepoint="0",setup=str(i))
            tr = ET.SubElement(reg,"ViewTransform",type="affine")
            child(tr,"Name","identity")
            child(tr,"affine",f"1 0 0 {tile*8} 0 1 0 0 0 0 1 0")
            pixels = np.arange(96,dtype=np.uint16).reshape(2,6,8)+1000*tile+100*channel
            f.create_dataset(f"t00000/s{i:02d}/0/cells",data=pixels,chunks=(1,6,8))
            f.create_dataset(f"s{i:02d}/resolutions",data=[[1.,1.,1.]])
            f.create_dataset(f"s{i:02d}/subdivisions",data=[[8,6,1]],dtype="int32")
        for name,count in (("channel",2),("tile",3),("angle",1),("illumination",1)):
            attrs = ET.SubElement(setups,"Attributes",name=name)
            for i in range(count):
                item = ET.SubElement(attrs,name.capitalize())
                child(item,"id",i)
                child(item,"name",i)
    ET.ElementTree(root).write(directory/f"{order}.xml",encoding="utf-8",xml_declaration=True)

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path)
    directory = parser.parse_args().directory
    directory.mkdir(parents=True,exist_ok=True)
    for order in ("tile","channel"):
        generate(directory,order)
    # Independent reference bypasses Bio-Formats and reads HDF5 arrays by setup.
    with h5py.File(directory/"tile.h5","r") as f:
        for tile in range(3):
            pixels = np.stack([f[f"t00000/s{2*tile+c:02d}/0/cells"][...] for c in range(2)])
            tifffile.imwrite(directory/f"good-{tile}.ome.tif",pixels,ome=True,
                             metadata={"axes":"CZYX"},photometric="minisblack")
    for kind in ("good","tile","channel"):
        mapping = {"channels":[0,1],"tiles":{str(i):f"{kind}-{i}.ome.tif" for i in range(3)}}
        (directory/f"{kind}-map.json").write_text(json.dumps(mapping,indent=2),encoding="utf-8")

if __name__ == "__main__":
    main()
