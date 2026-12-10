"""Small research experiment, not an ingestion pipeline. Network is opt-in."""

import argparse
import hashlib
import importlib
import importlib.metadata
import json
import platform
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import requests


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def utc():
    return datetime.now(timezone.utc).isoformat()


class EvidenceSession(requests.Session):
    """Capture library-issued requests, or replay them without network access."""

    def __init__(self, directory, live):
        super().__init__()
        self.directory, self.live = directory, live
        self.records = []

    def send(self, request, **kwargs):
        kwargs['timeout'] = self.timeout
        index = len(self.records)
        record_path = self.directory / f'request-{index}.json'
        body_path = self.directory / f'response-{index}.xml'
        if self.live:
            if record_path.exists() or body_path.exists():
                raise FileExistsError('Use a new evidence directory for each live run')
            record = {'url': request.url, 'accept': request.headers.get('Accept'),
                      'started_utc': utc(), 'method': request.method}
            try:
                response = super().send(request, **kwargs)
                body = response.content  # Force completion before claiming transport success.
                body_path.write_bytes(body)
                record.update(status=response.status_code, headers=dict(response.headers),
                              sha256=sha256(body), body_path=str(body_path.resolve()),
                              bytes=len(body), transport='completed')
            except Exception as exc:
                record.update(transport='failed', error=f'{type(exc).__name__}: {exc}')
                raise
            finally:
                record['finished_utc'] = utc()
                record_path.write_text(json.dumps(record, indent=2) + '\n')
                self.records.append(record)
            return response
        record = json.loads(record_path.read_text())
        assert request.url == record['url'], (request.url, record['url'])
        assert request.headers.get('Accept') == record['accept']
        assert record['transport'] == 'completed'
        body = body_path.read_bytes()
        assert sha256(body) == record['sha256'], 'Evidence hash mismatch'
        response = requests.Response()
        response.status_code = record['status']
        response.headers.update(record['headers'])
        response._content = body
        response.url, response.request = request.url, request
        self.records.append(record)
        return response


def load_config(path):
    config = json.loads(path.read_text())
    for field in ['agency', 'dataflow', 'version', 'series_key', 'startPeriod',
                  'endPeriod', 'evidence', 'verified_on']:
        if not config.get(field) or config[field] == 'latest':
            raise ValueError(f'Missing or unpinned {field}')
    return config


def extract_observations(message):
    """Flatten dimensions and all attribute attachment levels without numeric coercion."""
    for dataset in message.data:
        for observation in dataset.obs:
            key = {k: str(v.value) for k, v in observation.key.values.items()}
            # Observation.attrib includes series attrs, but not dataset attrs.
            attrs = {k: str(v.value) for k, v in dataset.attrib.items()}
            attrs.update({k: str(v.value) for k, v in observation.attrib.items()})
            yield key, attrs, observation.value


def run(args):
    config = load_config(args.config)
    args.evidence_dir.mkdir(parents=True, exist_ok=True)
    context_path = args.evidence_dir / 'run-context.json'
    package = 'pandaSDMX' if args.library == 'pandasdmx' else 'sdmx1'
    if args.live:
        context = {'library': args.library, 'runtime': platform.python_version(),
                   'package_version': importlib.metadata.version(package),
                   'code_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip(),
                   'probe_sha256': sha256(Path(__file__).read_bytes()),
                   'config_sha256': sha256(args.config.read_bytes())}
        with context_path.open('x') as stream:
            json.dump(context, stream, indent=2)
    else:
        context = json.loads(context_path.read_text())
        assert context['library'] == args.library
        assert context['package_version'] == importlib.metadata.version(package)
        assert context['config_sha256'] == sha256(args.config.read_bytes())
    library = importlib.import_module(args.library)
    session = EvidenceSession(args.evidence_dir, args.live)
    session.timeout = config['timeout_seconds']
    factory = library.Request if args.library == 'pandasdmx' else library.Client
    if args.library == 'pandasdmx':
        # 1.10.0's built-in ABS profile points at the retired SDMX-JSON service.
        # Its explicit-url get path also rejects its own default resource args.
        source_class = importlib.import_module('pandasdmx.source').Source
        source = source_class(id=config['agency'], name='ABS study endpoint',
                              url=config['base_url'].rstrip('/'))
        client = factory(session=session)
        client.source = source
    else:
        client = factory('ABS', session=session)
    # Both clients accept timeout on the instance; avoid provider auto-discovery.
    client.timeout = config['timeout_seconds']
    identity = f"{config['agency']},{config['dataflow']},{config['version']}"
    structure_url = (f"{config['base_url']}dataflow/{config['agency']}/"
                     f"{config['dataflow']}/{config['version']}")
    structure_kwargs = ({'resource_type': 'dataflow', 'resource_id': config['dataflow'],
                         'provider': config['agency'], 'version': config['version']}
                        if args.library == 'pandasdmx' else {'url': structure_url})
    structure = client.get(**structure_kwargs, params={'references': 'all'},
                           headers={'Accept': config['structure_accept']})
    flow = structure.dataflow[config['dataflow']]
    assert str(flow.version) == config['version']
    assert flow.maintainer.id == config['agency']
    dsd = flow.structure
    dimensions = [d for d in dsd.dimensions.components if d.id != 'TIME_PERIOD']
    dimensions.sort(key=lambda d: d.order)
    codes = config['series_key'].split('.')
    assert len(dimensions) == len(codes), 'Series-key arity mismatch'
    labels, codelists = {}, {}
    for dimension, code in zip(dimensions, codes):
        cl = dimension.local_representation.enumerated
        assert cl.version and str(cl.version) != 'latest', 'Unversioned codelist'
        assert code in cl.items, (dimension.id, code)
        labels[dimension.id] = str(cl.items[code].name)
        codelists[dimension.id] = {'id': cl.id, 'version': str(cl.version),
                                 'agency': cl.maintainer.id, 'urn': cl.urn}
    attribute_lists = {}
    for attribute in dsd.attributes.components:
        representation = attribute.local_representation
        cl = representation.enumerated if representation else None
        if cl is not None:
            assert cl.version and str(cl.version) != 'latest'
            attribute_lists[attribute.id] = cl
            codelists[attribute.id] = {'id': cl.id, 'version': str(cl.version),
                                      'agency': cl.maintainer.id, 'urn': cl.urn}
    data_kwargs = ({'resource_type': 'data', 'resource_id': identity, 'key': config['series_key']}
                   if args.library == 'pandasdmx' else
                   {'url': f"{config['base_url']}data/{identity}/{config['series_key']}"})
    data = client.get(**data_kwargs,
                      params={k: config[k] for k in ['startPeriod', 'endPeriod']},
                      headers={'Accept': config['data_accept']})
    run_id = sha256(json.dumps({'context': context,
        'raw_sha256s': [record['sha256'] for record in session.records]}, sort_keys=True).encode())
    rows = []
    for key, attrs, value in extract_observations(data):
        row_key = '.'.join(key[d.id] for d in dimensions)
        assert row_key == config['series_key'], 'Unexpected series'
        assert key['TIME_PERIOD'] in config['expected_periods'], 'Unexpected period'
        attribute_labels = {}
        for name, code in attrs.items():
            if name in attribute_lists:
                assert code in attribute_lists[name].items, ('Unknown attribute code', name, code)
                attribute_labels[f'{name.lower()}_label'] = str(attribute_lists[name].items[code].name)
        rows.append({'agency_id': config['agency'], 'dataflow_id': config['dataflow'],
                     'dataflow_version': config['version'], 'series_key': row_key,
                     'time_period': key['TIME_PERIOD'], 'obs_value': value,
                     'obs_status': attrs.get('OBS_STATUS'),
                     'base_period_status': 'quarantined' if 'BASE_PERIOD' in attrs else 'not_stated',
                     'base_validation': 'not run in this parser experiment',
                     'attributes': attrs, 'dimension_codes': key,
                     **{f'{name.lower()}_label': label for name, label in labels.items()},
                     **attribute_labels,
                     'frequency': key.get('FREQ'), 'adjustment': key.get('TSEST'),
                     'unit': attrs.get('UNIT_MEASURE'), 'multiplier': attrs.get('UNIT_MULT'),
                     'source_vintage': 'unknown', 'run_id': run_id})
    rows.sort(key=lambda row: (row['series_key'], row['time_period']))
    observed = [row['time_period'] for row in rows]
    assert observed == sorted(config['expected_periods']), ('Coverage/duplicates mismatch', observed)
    payload = (json.dumps(rows, indent=2, ensure_ascii=False, allow_nan=False) + '\n').encode()
    output_path = args.evidence_dir / f'normalized-{args.library}.json'
    if not args.live and output_path.exists():
        assert output_path.read_bytes() == payload, 'Replay differs from live normalization'
    output_path.write_bytes(payload)
    summary = {**context, 'run_id': run_id,
               'mode': 'live' if args.live else 'offline-replay',
               'flow_title': str(flow.name), 'dsd_id': dsd.id, 'dsd_version': str(dsd.version),
               'dimensions': [d.id for d in dimensions], 'codelists': codelists,
               'metadata_sha256': session.records[0]['sha256'],
               'requests': session.records, 'populated': sum(r['obs_value'] is not None for r in rows),
               'explicit_missing': sum(r['obs_value'] is None for r in rows),
               'expected_coverage_basis': config['expected_coverage_basis'],
               'normalized_sha256': sha256(payload), 'sample': rows[0] if rows else None,
               'limitations': 'No economic parity, base, revision, licence or release-cadence acceptance.'}
    (args.evidence_dir / f'summary-{args.library}-{summary["mode"]}.json').write_text(
        json.dumps(summary, indent=2, ensure_ascii=False) + '\n')
    if args.live:
        (args.evidence_dir / f'manifest-{run_id}.json').write_text(
            json.dumps(summary, indent=2, ensure_ascii=False) + '\n')
    print(json.dumps(summary, indent=2, ensure_ascii=False))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--library', choices=['pandasdmx', 'sdmx'], required=True)
    parser.add_argument('--config', type=Path, default=Path(__file__).with_name('study-config.json'))
    parser.add_argument('--evidence-dir', type=Path, required=True)
    parser.add_argument('--live', action='store_true', help='Explicitly permit bounded live requests')
    run(parser.parse_args())
