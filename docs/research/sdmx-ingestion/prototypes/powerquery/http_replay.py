"""Separate curl/Python HTTP evidence test. This does NOT execute M or SIS-CC."""

import argparse
import copy
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from urllib.parse import urlencode

HERE = Path(__file__).resolve().parent


def utc():
    return datetime.now(timezone.utc).isoformat()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def requests(config):
    version = config["dataflow_version"]
    if not version or version.lower() in {"latest", "all", "*"}:
        raise ValueError("Exact version required")
    if not config["start_period"] or not config["end_period"]:
        raise ValueError("Both bounds required")
    if len(config["series_key"].split(".")) != len(config["dimensions"]):
        raise ValueError("Wrong key arity")
    flow = ",".join(config[k] for k in ("agency_id", "dataflow_id", "dataflow_version"))
    bounds = urlencode({"startPeriod": config["start_period"], "endPeriod": config["end_period"]})
    return {
        "data": (config["base_url"] + "data/" + flow + "/" + config["series_key"] + "?" + bounds, config["accept"]),
        "metadata": (config["base_url"] + "dataflow/" + "/".join(config[k] for k in ("agency_id", "dataflow_id", "dataflow_version")) + "?" + urlencode(config["metadata_query"]), config["metadata_accept"]),
    }


def fetch(name, url, accept, config, directory):
    body = directory / (name + ".raw")
    headers = directory / (name + ".headers")
    command = ["curl", "--silent", "--show-error", "--location", "--max-time", str(config["curl_max_time_seconds"]),
               "--max-filesize", str(config["curl_max_bytes"]), "--dump-header", str(headers), "--output", str(body),
               "--write-out", "%{json}", "--header", "Accept: " + accept,
               "--header", "Accept-Language: " + config["language"], url]
    started = utc()
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    finished = utc()
    raw = body.read_bytes() if body.exists() else b""
    info = json.loads(result.stdout) if result.stdout.strip() else {}
    record = {"url": url, "accept": accept, "accept_language": config["language"], "command": command,
              "started_utc": started, "completed_utc": finished, "curl_exit": result.returncode,
              "stderr": result.stderr, "http_status": info.get("http_code"), "curl_info": info,
              "bytes": len(raw), "sha256": digest(raw), "body_path": str(body), "headers_path": str(headers),
              "transport_complete": result.returncode == 0}
    (directory / (name + ".request.json")).write_text(json.dumps(record, indent=2) + "\n")
    if result.returncode or info.get("http_code") != 200:
        raise RuntimeError(f"{name}: curl_exit={result.returncode} HTTP={info.get('http_code')}; retained {directory}")
    return record


def inspect_metadata(raw, config):
    content = json.loads(raw)["data"]
    identity = (config["agency_id"], config["dataflow_id"], config["dataflow_version"])
    selected = [x for x in content["dataflows"] if (x["agencyID"], x["id"], x["version"]) == identity]
    if len(selected) != 1:
        raise ValueError("Pinned dataflow absent or ambiguous")
    structures = [x for x in content["dataStructures"] if selected[0]["structure"] in [link.get("urn") for link in x.get("links", [])]]
    if len(structures) != 1:
        raise ValueError("Pinned DSD absent or ambiguous")
    dsd = structures[0]
    components = dsd["dataStructureComponents"]
    dimensions = sorted(components["dimensionList"]["dimensions"], key=lambda x: x["position"])
    if [x["id"] for x in dimensions] != config["dimensions"]:
        raise ValueError("DSD dimension order differs from study config")
    codelists = {link["urn"]: cl for cl in content["codelists"] for link in cl.get("links", []) if "urn" in link}
    references = {}
    labels = {}
    chosen = dict(zip(config["dimensions"], config["series_key"].split(".")))
    for component in dimensions + components["attributeList"]["attributes"]:
        reference = component.get("localRepresentation", {}).get("enumeration")
        if reference:
            if reference not in codelists:
                raise ValueError("DSD-pinned codelist missing: " + reference)
            cl = codelists[reference]
            references[component["id"]] = reference
            labels[component["id"]] = {code["id"]: code["name"] for code in cl["codes"]}
            if component["id"] in chosen and chosen[component["id"]] not in labels[component["id"]]:
                raise ValueError("Configured dimension code not in pinned codelist")
    return {"dataflow_name": selected[0]["name"], "dsd": selected[0]["structure"],
            "dimension_order": config["dimensions"], "codelist_references": references, "labels": labels}


def normalize(raw, config, provenance, metadata=None):
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")))
    required = set(config["dimensions"] + ["DATAFLOW", "TIME_PERIOD", "OBS_VALUE", "OBS_STATUS", "UNIT_MEASURE", "BASE_PERIOD"])
    if not required.issubset(reader.fieldnames or []):
        raise ValueError("Missing required columns")
    rows = []
    expected_flow = f"{config['agency_id']}:{config['dataflow_id']}({config['dataflow_version']})"
    for original in reader:
        key = ".".join(original[k] for k in config["dimensions"])
        period = original["TIME_PERIOD"]
        if original["DATAFLOW"] != expected_flow or key != config["series_key"] or period not in config["expected_periods"]:
            raise ValueError("Wrong flow, key or period")
        row = dict(original)
        row.update({k: config[k] for k in ("agency_id", "dataflow_id", "dataflow_version", "base_period_status", "source_release", "source_vintage")})
        row.update(series_key=key, time_period=period, obs_value_raw=original["OBS_VALUE"],
                   obs_value=original["OBS_VALUE"] if original["OBS_VALUE"] != "" else None,
                   obs_status=original["OBS_STATUS"], unit_measure=original["UNIT_MEASURE"],
                   unit_multiplier=original.get("UNIT_MULT"), adjustment=original.get("TSEST"),
                   base_period=original["BASE_PERIOD"], derived_is_missing=original["OBS_VALUE"] == "")
        row.update(provenance)
        if metadata:
            for field, codes in metadata["labels"].items():
                if original.get(field) in codes:
                    row[field + "_label"] = codes[original[field]]
        rows.append(row)
    periods = [r["time_period"] for r in rows]
    if len(periods) != len(set(periods)) or set(periods) != set(config["expected_periods"]):
        raise ValueError("Duplicate or missing expected quarter")
    return rows


def summary(rows):
    missing = sum(r["derived_is_missing"] for r in rows)
    return {"rows": len(rows), "populated": len(rows) - missing, "explicit_missing": missing, "sample": rows[0]}


def synthetic(config):
    raw = (HERE / "synthetic.csv").read_bytes()
    provenance = {"run_id": config["run_id"], "request_url": "synthetic:no-network", "raw_response_sha256": digest(raw), "fetch_time_utc": "not_fetched"}
    rows = normalize(raw, config, provenance)
    assert summary(rows)["populated"] == 1 and summary(rows)["explicit_missing"] == 1
    assert rows[1]["obs_value"] is None and rows[1]["obs_status"] == "M"
    assert rows[0]["obs_value"] == "123.45" and rows[0]["raw_response_sha256"] == digest(raw)
    failures = [raw.replace(b",10,50,Q,", b",20,50,Q,"), raw.replace(b"2025-Q2", b"2025-Q3"), raw + raw.splitlines(keepends=True)[1], raw.splitlines(keepends=True)[0] + raw.splitlines(keepends=True)[1]]
    for bad in failures:
        try:
            normalize(bad, config, provenance)
        except ValueError:
            continue
        raise AssertionError("Bad key/period/duplicate/missing row was accepted")
    bad_config = copy.deepcopy(config)
    bad_config["dataflow_version"] = "latest"
    try:
        requests(bad_config)
    except ValueError:
        pass
    else:
        raise AssertionError("Unpinned version accepted")
    print(json.dumps({"test": "Python-only synthetic checks; no M engine", "checks_passed": 8, "result": summary(rows)}, indent=2))


def process(directory, config):
    record = json.loads((directory / "data.request.json").read_text())
    meta_record = json.loads((directory / "metadata.request.json").read_text())
    for name, evidence in (("data", record), ("metadata", meta_record)):
        if not evidence["transport_complete"] or evidence["http_status"] != 200:
            raise ValueError("Incomplete transport in retained evidence")
        if digest((directory / (name + ".raw")).read_bytes()) != evidence["sha256"]:
            raise ValueError("Raw evidence hash mismatch")
    configured = requests(config)
    if record["url"] != configured["data"][0] or meta_record["url"] != configured["metadata"][0]:
        raise ValueError("Retained request differs from config")
    metadata = inspect_metadata((directory / "metadata.raw").read_bytes(), config)
    provenance = {"run_id": directory.name, "request_url": record["url"], "raw_response_sha256": record["sha256"], "fetch_time_utc": record["completed_utc"]}
    rows = normalize((directory / "data.raw").read_bytes(), config, provenance, metadata)
    encoded = (json.dumps(rows, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    destination = directory / "normalized-http.json"
    previous = destination.read_bytes() if destination.exists() else None
    destination.write_bytes(encoded)
    result = {"test": "curl/Python HTTP only; M execution unverified", "request": record["url"],
              "http_status": record["http_status"], "transport_complete": record["transport_complete"],
              "raw_sha256": record["sha256"], "metadata_sha256": meta_record["sha256"],
              "metadata": {k: v for k, v in metadata.items() if k != "labels"},
              "normalized_path": str(destination), "normalized_sha256": digest(encoded),
              "replay_matches_previous": digest(previous) == digest(encoded) if previous is not None else None,
              "counts": summary(rows), "coverage_basis": config["expected_coverage_basis"],
              "reconciliation": "not performed; base remains quarantined"}
    (directory / "http-result.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--synthetic", action="store_true")
    mode.add_argument("--live", action="store_true", help="Explicit opt-in: two small ABS GET requests")
    mode.add_argument("--replay", type=Path, help="No network: read retained raw HTTP evidence")
    mode.add_argument("--discover", action="store_true", help="Read-only local runtime discovery")
    parser.add_argument("--evidence-dir", type=Path)
    args = parser.parse_args()
    config = json.loads((HERE / "study-config.json").read_text())
    if args.discover:
        roots = [Path("/Applications"), Path.home() / "Applications"]
        caches = [Path.home() / p for p in (".cursor/extensions", ".vscode/extensions", ".vscode-insiders/extensions", ".nuget/packages")]
        matches = [str(p) for root in caches if root.exists() for p in root.rglob("*") if any(s in p.name.lower() for s in ("pqtest", "microsoft.mashup", "powerquery", "power-query", "sdmx.mez"))]
        print(json.dumps({"checked_utc": utc(), "python": sys.version, "platform": platform.platform(),
                          "executables": {x: shutil.which(x) for x in ("PQTest", "pqtest", "dotnet", "mono", "wine", "pwsh", "code")},
                          "host_apps": [str(p) for root in roots for p in root.glob("*.app") if any(s in p.name.lower() for s in ("excel", "power bi", "visual studio"))],
                          "searched_caches": [str(p) for p in caches], "cache_matches": matches,
                          "m_execution": "unverified: no available engine established"}, indent=2))
    elif args.synthetic:
        synthetic(config)
    elif args.live:
        if args.evidence_dir is None or args.evidence_dir.resolve().is_relative_to(HERE.parents[4]):
            parser.error("--evidence-dir must be outside this checkout")
        args.evidence_dir.mkdir(parents=True, exist_ok=False)
        (args.evidence_dir / "study-config.json").write_text(json.dumps(config, indent=2) + "\n")
        (args.evidence_dir / "runtime.json").write_text(json.dumps({"python": sys.version, "platform": platform.platform(), "curl": subprocess.check_output(["curl", "--version"], text=True), "processing_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=HERE, text=True).strip(), "processing_script_sha256": digest(Path(__file__).read_bytes())}, indent=2) + "\n")
        for name, (url, accept) in requests(config).items():
            fetch(name, url, accept, config, args.evidence_dir)
        process(args.evidence_dir, config)
    else:
        process(args.replay, config)


if __name__ == "__main__":
    main()
