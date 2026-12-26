"""Run Bio-Formats 9.0.0 against synthetic BDV tile/channel fixture."""
import argparse, hashlib, json, subprocess, sys, tempfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SHA="330db98c88671e65e11bfd01ce1743a8e47fb1ebf49e3227d77515a71a1b790d"
p=argparse.ArgumentParser(description=__doc__)
p.add_argument("jar",type=Path)
args=p.parse_args()
jar=args.jar.resolve()
with jar.open("rb") as f:
    if hashlib.file_digest(f,"sha256").hexdigest()!=SHA:
        raise SystemExit("Unexpected Bio-Formats JAR SHA-256.")
with tempfile.TemporaryDirectory() as directory:
    d=Path(directory)
    subprocess.run([sys.executable,str(ROOT/"examples/generate_fixture.py"),str(d)],check=True)
    def audit(order,map_name):
        run=subprocess.run([sys.executable,str(ROOT/"src/bdv_view_audit.py"),str(d/(order+".xml")),str(d/(map_name+"-map.json"))],capture_output=True,text=True)
        return run.returncode,json.loads(run.stdout)
    rc,r=audit("tile","good")
    if rc!=0 or r["matched_views"]!=6:
        raise SystemExit("Independent reference unexpectedly failed.")
    result={"reference":r,"bioformats_version":"9.0.0","jar_sha256":SHA,"native":{}}
    for layout in ("tile","channel"):
        for i in range(3):
            command=["java","-cp",str(jar),"loci.formats.tools.ImageConverter","-noflat","-series",str(i),str(d/(layout+".xml")),str(d/f"{layout}-{i}.ome.tif")]
            run=subprocess.run(command,capture_output=True,text=True)
            if run.returncode:
                raise SystemExit(run.stderr+run.stdout)
        rc,r=audit(layout,layout)
        expected=rc==1 and r["matched_views"]==2 and sum(x["different_voxels"] for x in r["views"])==384
        result["native"][layout]={"converter_exits":[0,0,0],"audit_exit":rc,"expected_reproduced":expected,"report":r}
    print(json.dumps(result,indent=2))
    sys.exit(0 if all(v["expected_reproduced"] for v in result["native"].values()) else 1)
