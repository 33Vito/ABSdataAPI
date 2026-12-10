"""Offline experiments using real library clients/readers and synthetic messages."""

import importlib
import json
import tempfile
import unittest
from pathlib import Path

import requests

from probe import EvidenceSession, extract_observations, load_config, sha256

HERE = Path(__file__).parent
URL = 'https://example.invalid/data/TEST,STUDY,1.0/M.A+B'
ACCEPT = 'application/vnd.sdmx.genericdata+xml;version=2.1'


def stage(directory, body, status=200):
    (directory / 'response-0.xml').write_bytes(body)
    (directory / 'request-0.json').write_text(json.dumps({
        'url': URL, 'accept': ACCEPT, 'status': status,
        'headers': {'Content-Type': ACCEPT}, 'sha256': sha256(body),
        'transport': 'completed', 'fixture': 'hand-authored synthetic.xml'}))


def query(name, directory):
    lib = importlib.import_module(name)
    session = EvidenceSession(directory, live=False)
    session.timeout = 1
    factory = lib.Request if name == 'pandasdmx' else lib.Client
    client = factory(session=session)
    if name == 'pandasdmx':
        source = importlib.import_module('pandasdmx.source').Source
        client.source = source(id='TEST', name='Synthetic study', url='https://example.invalid')
        args = {'resource_type': 'data', 'resource_id': 'TEST,STUDY,1.0', 'key': 'M.A+B'}
    else:
        args = {'url': URL}
    return client.get(**args, headers={'Accept': ACCEPT}), session


class LibraryChecks(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.body = (HERE / 'synthetic.xml').read_bytes()

    def test_multidimensional_explicit_missing_and_zero(self):
        for name in ['pandasdmx', 'sdmx']:
            with self.subTest(library=name):
                stage(self.directory, self.body)
                message, session = query(name, self.directory)
                rows = list(extract_observations(message))
                self.assertEqual(len(rows), 4)
                self.assertEqual({r[0]['REGION'] for r in rows}, {'A', 'B'})
                self.assertEqual(sum(r[2] is None for r in rows), 1)
                self.assertEqual(rows[0][2], '0')
                self.assertEqual(rows[2][2], '12.30')
                self.assertEqual(len(session.records), 1)

    def test_dataset_series_observation_attribute_inheritance(self):
        for name in ['pandasdmx', 'sdmx']:
            with self.subTest(library=name):
                stage(self.directory, self.body)
                message, _ = query(name, self.directory)
                rows = list(extract_observations(message))
                self.assertEqual(rows[1][1], {'BASE_PERIOD': 'synthetic-base',
                    'UNIT_MEASURE': 'SYNTHETIC', 'UNIT_MULT': '3', 'OBS_STATUS': 'M'})
                self.assertNotIn('OBS_STATUS', rows[0][1])
                self.assertEqual(rows[2][1]['UNIT_MULT'], '0')

    def test_tampered_snapshot_rejected(self):
        stage(self.directory, self.body)
        (self.directory / 'response-0.xml').write_bytes(self.body + b' ')
        for name in ['pandasdmx', 'sdmx']:
            with self.subTest(library=name), self.assertRaisesRegex(AssertionError, 'hash mismatch'):
                query(name, self.directory)

    def test_changed_request_rejected(self):
        stage(self.directory, self.body)
        path = self.directory / 'request-0.json'
        record = json.loads(path.read_text())
        record['url'] = URL + '?unrecorded=true'
        path.write_text(json.dumps(record))
        for name in ['pandasdmx', 'sdmx']:
            with self.subTest(library=name), self.assertRaises(AssertionError):
                query(name, self.directory)

    def test_http_failures_are_exposed(self):
        for name in ['pandasdmx', 'sdmx']:
            for status in [404, 413, 429, 503]:
                with self.subTest(library=name, status=status):
                    stage(self.directory, b'failure', status)
                    with self.assertRaises(requests.HTTPError) as caught:
                        query(name, self.directory)
                    self.assertEqual(caught.exception.response.status_code, status)

    def test_truncated_message_rejected(self):
        for name in ['pandasdmx', 'sdmx']:
            with self.subTest(library=name):
                # A correctly hashed but incomplete transport body must still fail parsing.
                stage(self.directory, self.body[:-100])
                with self.assertRaises(Exception):
                    query(name, self.directory)

    def test_missing_bounds_and_latest_rejected(self):
        original = json.loads((HERE / 'study-config.json').read_text())
        for field, value in [('version', 'latest'), ('startPeriod', ''), ('endPeriod', '')]:
            with self.subTest(field=field):
                config = dict(original, **{field: value})
                path = self.directory / 'config.json'
                path.write_text(json.dumps(config))
                with self.assertRaises(ValueError):
                    load_config(path)


if __name__ == '__main__':
    unittest.main(verbosity=2)
