// Hand-authored synthetic messages; these are not ABS statistical evidence.
const assert = require('node:assert/strict');
const http = require('node:http');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawnSync } = require('node:child_process');
const { sdmx, config, queries, decode, retrieve, sha, jsonBytes } = require('./study.cjs');

function fixture() {
  const codes = { MEASURE: ['1'], INDEX: ['10001'], TSEST: ['10'], REGION: ['50'], FREQ: ['M'],
    OBS_STATUS: ['m'], UNIT_MEASURE: ['IN'], UNIT_MULT: ['0'] };
  const urn = 'urn:sdmx:org.sdmx.infomodel.datastructure.DataStructure=SYNTHETIC:EXAMPLE(1)';
  const component = (id, position) => ({ id, position, localRepresentation: {
    enumeration: `urn:sdmx:org.sdmx.infomodel.codelist.Codelist=SYNTHETIC:CL_${id}(1)` } });
  const metadata = { data: { dataflows: [{ agencyID: config.agency, id: config.flow,
    version: config.version, name: 'Synthetic test, not ABS data', structure: urn }],
  dataStructures: [{ links: [{ urn }], dataStructureComponents: {
    dimensionList: { dimensions: config.key.split('.').map((_, i) => component(Object.keys(codes)[i], i + 1)) },
    attributeList: { attributes: ['OBS_STATUS', 'UNIT_MEASURE', 'UNIT_MULT'].map(id => component(id)) },
  } }], codelists: Object.entries(codes).map(([id, values]) => ({ agencyID: 'SYNTHETIC',
    id: `CL_${id}`, version: '1', codes: values.map(code => ({ id: code, name: `Synthetic ${id} ${code}` })) })) } };
  const descriptor = id => ({ id, values: codes[id].map(code => ({ id: code })) });
  const message = { data: { dataSets: [{ structure: 0, attributes: [0], series: {
    '0:0:0:0:0': { attributes: [0], observations: { '0': [0, null], '1': [null, 0], '2': [1.2, null] } },
  } }], structures: [{ dimensions: { dataSet: [], series: Object.keys(codes).slice(0, 5).map(descriptor),
    observation: [{ id: 'TIME_PERIOD', values: config.expected_periods.map(id => ({ id })) }] },
  attributes: { dataSet: [descriptor('UNIT_MULT')], dimensionGroup: [], series: [descriptor('UNIT_MEASURE')],
    observation: [descriptor('OBS_STATUS')] }, measures: { observation: [{ id: 'OBS_VALUE' }] } }] } };
  return { metadata, message };
}

async function main() {
  let passed = 0;
  const check = (name, fn) => { fn(); passed++; console.log(`ok ${passed} - ${name}`); };
  const { metadata, message } = fixture();
  let result;
  check('zero, explicit missing, status and unknown vintage remain distinct', () => {
    result = decode(message, metadata, config, 'synthetic-run');
    assert.equal(result.populated, 2); assert.equal(result.explicit_missing, 1);
    assert.equal(result.rows[0].obs_value, 0); assert.equal(result.rows[1].obs_value, null);
    assert.equal(result.rows[1].obs_status, 'm'); assert.equal(result.rows[0].unit_mult, '0');
    assert.equal(result.rows[0].source_vintage, 'unknown');
    assert.equal(result.rows[0].base_period_status, 'not_stated');
  });
  check('multiple observation dimensions are decoded by descriptor index', () => {
    const altered = structuredClone(message);
    const structure = altered.data.structures[0];
    structure.dimensions.observation = [...structure.dimensions.series, ...structure.dimensions.observation];
    structure.dimensions.series = [];
    const observations = altered.data.dataSets[0].series['0:0:0:0:0'].observations;
    altered.data.dataSets[0].series = { '': { attributes: [0], observations: Object.fromEntries(
      Object.entries(observations).map(([key, value]) => [`0:0:0:0:0:${key}`, value])) } };
    assert.deepEqual(decode(altered, metadata, config, 'synthetic-run').rows, result.rows);
  });
  check('a missing row is not converted into an explicit null observation', () => {
    const altered = structuredClone(message); delete altered.data.dataSets[0].series['0:0:0:0:0'].observations['1'];
    assert.throws(() => decode(altered, metadata, config, 'synthetic-run'), /Unexplained missing/);
  });
  check('unversioned codelist cannot satisfy a pinned DSD reference', () => {
    const altered = structuredClone(metadata); altered.data.codelists[0].version = '2';
    assert.throws(() => decode(message, altered, config, 'synthetic-run'), /Missing exact codelist/);
  });
  check('DSD key arity and bounds are checked before retrieval', () => {
    assert.throws(() => decode(message, metadata, { ...config, key: '1.2' }, 'x'), /arity/);
    for (const field of ['version', 'start', 'end']) assert.throws(() => queries({ ...config, [field]: '' }));
  });
  check('library builds exact versioned metadata and bounded data URLs', () => {
    const q = queries(config); const url = new URL(sdmx.getUrl(q.data, config.service));
    assert.ok(url.pathname.includes(`${config.agency},${config.flow},${config.version}`));
    assert.equal(url.searchParams.get('startPeriod'), config.start);
    assert.equal(url.searchParams.get('endPeriod'), config.end);
    assert.ok(sdmx.getUrl(q.metadata, config.service).includes('/dataflow/ABS/CPI/2.0.0'));
    assert.throws(() => sdmx.getService('ABS'), /not in the list/);
  });
  const temp = fs.mkdtempSync(path.join(os.tmpdir(), 'abs-sdmx-js-offline-'));
  const original = path.join(temp, 'original');
  const relocated = path.join(temp, 'relocated');
  fs.mkdirSync(original);
  const manifest = { run_id: 'synthetic-run', config, config_sha256: sha(jsonBytes(config)),
    normalized_sha256: sha(jsonBytes(result.rows)),
    counts: { expected: 3, actual: 3, populated: 2, explicit_missing: 1 }, requests: {} };
  for (const [name, message] of Object.entries({ metadata, data: fixture().message })) {
    const bytes = jsonBytes(message);
    const rawPath = path.join(original, `${name}.bin`);
    fs.writeFileSync(rawPath, bytes);
    manifest.requests[name] = { raw_path: rawPath, url: sdmx.getUrl(queries(config)[name], config.service),
      accept: config[`${name}_accept`], sha256: sha(bytes), bytes: bytes.length,
      transport: 'completed', http_status: 200 };
  }
  fs.writeFileSync(path.join(original, 'manifest.json'), jsonBytes(manifest));
  const manifestHash = sha(fs.readFileSync(path.join(original, 'manifest.json')));
  fs.renameSync(original, relocated);
  const replay = directory => spawnSync(process.execPath, [path.join(__dirname, 'study.cjs'), '--replay', directory],
    { encoding: 'utf8', env: process.env });
  const variant = name => {
    const directory = path.join(temp, name); fs.cpSync(relocated, directory, { recursive: true }); return directory;
  };
  const editManifest = (directory, edit) => {
    const file = path.join(directory, 'manifest.json');
    const content = JSON.parse(fs.readFileSync(file)); edit(content); fs.writeFileSync(file, jsonBytes(content));
  };
  check('CLI replay succeeds after relocation with original paths absent and manifest unchanged', () => {
    assert.ok(!fs.existsSync(original));
    const replayed = replay(relocated);
    assert.equal(replayed.status, 0, replayed.stderr);
    assert.equal(JSON.parse(replayed.stdout).normalized_sha256, manifest.normalized_sha256);
    assert.equal(sha(fs.readFileSync(path.join(relocated, 'manifest.json'))), manifestHash);
  });
  check('missing local snapshot never falls back to an accessible original path', () => {
    const directory = variant('missing-local');
    fs.mkdirSync(original); fs.copyFileSync(path.join(relocated, 'data.bin'), path.join(original, 'data.bin'));
    fs.renameSync(path.join(directory, 'data.bin'), path.join(directory, 'held-data.bin'));
    const failed = replay(directory); assert.notEqual(failed.status, 0); assert.match(failed.stderr, /ENOENT/);
  });
  check('wrong local snapshot is rejected by its original recorded hash', () => {
    const directory = variant('wrong-bytes'); fs.appendFileSync(path.join(directory, 'data.bin'), ' ');
    const failed = replay(directory); assert.notEqual(failed.status, 0); assert.match(failed.stderr, /Raw snapshot changed/);
  });
  check('swapped metadata and data snapshots are rejected', () => {
    const directory = variant('swapped');
    fs.copyFileSync(path.join(relocated, 'metadata.bin'), path.join(directory, 'data.bin'));
    const failed = replay(directory); assert.notEqual(failed.status, 0); assert.match(failed.stderr, /Raw snapshot changed/);
  });
  check('snapshot symlink cannot escape the selected directory', () => {
    const directory = variant('snapshot-symlink');
    fs.renameSync(path.join(directory, 'data.bin'), path.join(directory, 'held-data.bin'));
    fs.symlinkSync(path.join(relocated, 'data.bin'), path.join(directory, 'data.bin'));
    const failed = replay(directory); assert.notEqual(failed.status, 0); assert.match(failed.stderr, /regular file|symbolic link/);
  });
  check('manifest symlink cannot select another directory snapshot', () => {
    const directory = variant('manifest-symlink');
    fs.renameSync(path.join(directory, 'manifest.json'), path.join(directory, 'held-manifest.json'));
    fs.symlinkSync(path.join(relocated, 'manifest.json'), path.join(directory, 'manifest.json'));
    const failed = replay(directory); assert.notEqual(failed.status, 0); assert.match(failed.stderr, /regular file|symbolic link/);
  });
  check('untrusted raw_path cannot redirect a corrupt local snapshot to good outside bytes', () => {
    const directory = variant('path-escape');
    editManifest(directory, value => { value.requests.data.raw_path = '../relocated/data.bin'; });
    fs.appendFileSync(path.join(directory, 'data.bin'), ' ');
    const failed = replay(directory); assert.notEqual(failed.status, 0); assert.match(failed.stderr, /Raw snapshot changed/);
  });
  check('manifest config must hash to its original recorded config hash', () => {
    const directory = variant('wrong-config');
    editManifest(directory, value => { value.config.version = 'other-snapshot'; });
    const failed = replay(directory); assert.notEqual(failed.status, 0); assert.match(failed.stderr, /Manifest config hash differs/);
  });
  const server = http.createServer((req, res) => {
    if (req.url.includes('/truncated/')) {
      res.writeHead(200, { 'content-type': config.data_accept, 'content-length': 9999 });
      res.write('{'); res.socket.destroy(); return;
    }
    if (req.url.includes('/rate/')) {
      res.writeHead(429, { 'content-type': config.data_accept, 'retry-after': '2' }); res.end('{}'); return;
    }
    if (req.url.includes('/absent/')) {
      res.writeHead(404, { 'content-type': config.data_accept }); res.end('{}'); return;
    }
    assert.equal(req.headers.accept, config.data_accept);
    const type = req.url.includes('/charset-first/')
      ? config.data_accept.replace(';version=', '; charset=utf-8; version=')
      : config.data_accept + '; charset=utf-8';
    res.writeHead(200, { 'content-type': type });
    res.end(jsonBytes(message));
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  try {
    const base = `http://127.0.0.1:${server.address().port}`;
    const service = { ...config.service, url: base };
    const q = queries(config).data;
    const record = await retrieve(q, service, config.data_accept, path.join(temp, 'synthetic.bin'), config.timeout_ms);
    check('actual library request2, headers, raw bytes and decoder run offline over loopback', () => {
      assert.equal(record.http_status, 200); assert.equal(record.transport, 'completed');
      assert.equal(record.error, undefined); assert.equal(record.sha256, sha(jsonBytes(message)));
      assert.deepEqual(decode(JSON.parse(fs.readFileSync(record.raw_path)), metadata, config, 'synthetic-run').rows, result.rows);
      assert.match(record.library_media_check, /Not an SDMX format/);
    });
    const charsetFirst = await retrieve(q, { ...service, url: base + '/charset-first' }, config.data_accept,
      path.join(temp, 'charset-first.bin'), config.timeout_ms);
    check('charset preceding version is accepted by the study adapter', () => assert.equal(charsetFirst.error, undefined));
    const response = await sdmx.request2(q, { ...service, url: base + '/rate' });
    check('request2 resolves 429 and preserves Retry-After; checkStatus rejects it', () => {
      assert.equal(response.status, 429); assert.equal(response.headers.get('retry-after'), '2');
      assert.throws(() => sdmx.checkStatus(q, response), /429/);
    });
    await response.text();
    for (const route of ['rate', 'absent', 'truncated']) {
      const failure = await retrieve(q, { ...service, url: base + '/' + route }, config.data_accept,
        path.join(temp, `${route}.bin`), config.timeout_ms);
      check(`adapter records and rejects ${route} response without automatic retries`, () => assert.ok(failure.error));
    }
    assert.equal(passed, 20);
    console.log(`20 passed; 0 failed; synthetic evidence retained at ${temp}`);
  } finally { await new Promise(resolve => server.close(resolve)); }
}
main().catch(error => { console.error(error.stack); process.exitCode = 1; });
