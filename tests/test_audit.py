import subprocess, sys, tempfile, unittest, json, shutil
from pathlib import Path
import h5py, numpy as np, tifffile

ROOT=Path(__file__).resolve().parents[1]
AUDIT=ROOT/"src/bdv_view_audit.py"

class AuditTests(unittest.TestCase):
    def setUp(self):
        self._tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.d=Path(self._tmp.name)
        subprocess.run([sys.executable,str(ROOT/"examples/generate_fixture.py"),str(self.d)],check=True)
    def call(self, xml="tile.xml", mapping="good-map.json"):
        r=subprocess.run([sys.executable,str(AUDIT),str(self.d/xml),str(self.d/mapping)],capture_output=True,text=True)
        return r.returncode,json.loads(r.stdout)
    def write(self, name, arr, axes="CZYX"):
        tifffile.imwrite(self.d/name,arr,ome=True,metadata={"axes":axes},photometric="minisblack")
    def edit_map(self, transform):
        p=self.d/"good-map.json"; obj=json.loads(p.read_text()); transform(obj); p.write_text(json.dumps(obj))
    def edit_xml(self, old,new):
        p=self.d/"tile.xml"; p.write_text(p.read_text().replace(old,new,1))
    def test_match(self):
        code,r=self.call(); self.assertEqual(code,0); self.assertEqual(r["matched_views"],6)
    def test_channel_major_order(self):
        self.assertEqual(self.call("channel.xml")[0],0)
    def test_repeated_last_tile(self):
        for i in (0,1): shutil.copyfile(self.d/"good-2.ome.tif",self.d/f"good-{i}.ome.tif")
        code,r=self.call(); self.assertEqual(code,1); self.assertEqual(r["matched_views"],2)
        self.assertEqual(sum(v["different_voxels"] for v in r["views"]),384)
    def test_swapped_channels(self):
        self.edit_map(lambda o:o.update(channels=[1,0]))
        code,r=self.call(); self.assertEqual(code,1); self.assertEqual(r["matched_views"],0)
    def test_explicit_channel_order(self):
        self.edit_map(lambda o:o.update(channels=[1,0]))
        for i in range(3): self.write(f"good-{i}.ome.tif",tifffile.imread(self.d/f"good-{i}.ome.tif")[::-1])
        self.assertEqual(self.call()[0],0)
    def test_identical_source_views_legitimate(self):
        with h5py.File(self.d/"tile.h5","r+") as f:
            for i in (0,1,2,3): f[f"t00000/s{i:02d}/0/cells"][...]=f[f"t00000/s{4+i%2:02d}/0/cells"][...]
        for i in (0,1): shutil.copyfile(self.d/"good-2.ome.tif",self.d/f"good-{i}.ome.tif")
        self.assertEqual(self.call()[0],0)
    def test_missing_channel(self):
        self.edit_map(lambda o:o.update(channels=[0])); self.assertEqual(self.call()[0],2)
    def test_missing_tile(self):
        self.edit_map(lambda o:o["tiles"].pop("1")); self.assertEqual(self.call()[0],2)
    def test_duplicate_path(self):
        self.edit_map(lambda o:o["tiles"].update({"1":"good-0.ome.tif"})); self.assertEqual(self.call()[0],2)
    def test_duplicate_json_key(self):
        p=self.d/"good-map.json"; p.write_text('{"channels":[0,1],"channels":[0,1],"tiles":{}}'); self.assertEqual(self.call()[0],2)
    def test_wrong_time(self):
        self.edit_xml("<last>0</last>","<last>1</last>"); self.assertEqual(self.call()[0],2)
    def test_duplicate_setup(self):
        self.edit_xml("<id>1</id>","<id>0</id>"); self.assertEqual(self.call()[0],2)
    def test_incomplete_grid(self):
        self.edit_xml("<tile>0</tile>","<tile>7</tile>"); self.assertEqual(self.call()[0],2)
    def test_wrong_dimensions(self):
        self.edit_xml("<size>8 6 2</size>","<size>9 6 2</size>"); self.assertEqual(self.call()[0],2)
    def test_unsupported_type(self):
        a=tifffile.imread(self.d/"good-0.ome.tif").astype(np.uint8); self.write("good-0.ome.tif",a); self.assertEqual(self.call()[0],2)
    def test_external_hdf_link(self):
        with h5py.File(self.d/"tile.h5","r+") as f:
            del f["t00000/s00/0/cells"]; f["t00000/s00/0/cells"]=h5py.ExternalLink("other.h5","/secret")
        self.assertEqual(self.call()[0],2)
    def test_shape_mismatch(self):
        a=tifffile.imread(self.d/"good-0.ome.tif")[...,:6]; self.write("good-0.ome.tif",a); self.assertEqual(self.call()[0],2)
    def test_doctype_rejected(self):
        self.edit_xml("<SpimData","<!DOCTYPE SpimData [<!ENTITY x 'abc'>]><SpimData"); self.assertEqual(self.call()[0],2)
    def test_little_endian_canonical(self):
        a=tifffile.imread(self.d/"good-0.ome.tif").astype(">u2"); self.write("good-0.ome.tif",a); self.assertEqual(self.call()[0],0)
    def test_pixel_difference(self):
        a=tifffile.imread(self.d/"good-0.ome.tif"); a[0,0,0,0]+=1; self.write("good-0.ome.tif",a); code,r=self.call(); self.assertEqual(code,1); self.assertEqual(sum(v["different_voxels"] for v in r["views"]),1)

if __name__=="__main__":
    unittest.main()
