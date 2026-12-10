"""Package the hand-authored synthetic SDK connector; generated .mez stays outside Git."""
import argparse
import hashlib
from pathlib import Path
import zipfile

here = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--output", required=True, type=Path)
args = parser.parse_args()
if args.output.resolve().is_relative_to(here.parents[4]):
    parser.error("The generated connector must be outside this checkout")
args.output.parent.mkdir(parents=True, exist_ok=True)
with zipfile.ZipFile(args.output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
    for name in ("engine-study.pq", "normalize.pq", "study-config.json", "synthetic.csv"):
        archive_name = "EngineStudy.m" if name == "engine-study.pq" else name
        info = zipfile.ZipInfo(archive_name, date_time=(2026, 12, 11, 0, 0, 0))
        archive.writestr(info, (here / name).read_bytes())
print(args.output)
print("sha256=" + hashlib.sha256(args.output.read_bytes()).hexdigest())
