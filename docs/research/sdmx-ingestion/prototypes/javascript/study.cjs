// Research adapter: sdmx-rest builds queries and transports messages. This file
// supplies the JSON decoding, scoped checks and raw evidence the library lacks.
const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const { execFileSync } = require('node:child_process');
const assert = require('node:assert/strict');
const sdmx = require(require.resolve('sdmx-rest', {
  paths: [process.env.STUDY_RUNTIME || __dirname],
}));
const sha = bytes => crypto.createHash('sha256').update(bytes).digest('hex');
const jsonBytes = value => Buffer.from(JSON.stringify(value, null, 2) + '\n');
const load = file => JSON.parse(fs.readFileSync(file, 'utf8'));
const config = load(path.join(__dirname, 'study-config.json'));

function queries(c) {
  for (const k of ['agency', 'flow', 'version', 'key', 'start', 'end', 'evidence', 'verified_on']) {
    assert.ok(c[k], `Missing required study config: ${k}`);
  }
  assert.ok(!['latest', 'all', '*'].includes(c.version), 'Exact version required');
  assert.ok(c.start <= c.end, 'Reversed bounds');
  return {
    metadata: sdmx.getMetadataQuery({ resource: 'dataflow', agency: c.agency,
      id: c.flow, version: c.version, references: 'all', detail: 'full' }),
    data: sdmx.getDataQuery({ flow: `${c.agency},${c.flow},${c.version}`,
      key: c.key, start: c.start, end: c.end }),
  };
}

function metadataView(message, c) {
  const data = message.data;
  const flow = data.dataflows.find(x => x.agencyID === c.agency && x.id === c.flow && x.version === c.version);
  assert.ok(flow, 'Pinned dataflow missing');
  const dsd = data.dataStructures.find(x => x.links.some(l => l.urn === flow.structure));
  assert.ok(dsd, 'Referenced exact DSD missing');
  const parts = dsd.dataStructureComponents;
  const dimensions = [...parts.dimensionList.dimensions].sort((a, b) => a.position - b.position);
  assert.equal(c.key.split('.').length, dimensions.length, 'DSD key arity mismatch');
  const lists = new Map(data.codelists.map(l => [
    `urn:sdmx:org.sdmx.infomodel.codelist.Codelist=${l.agencyID}:${l.id}(${l.version})`, l,
  ]));
  const components = [...dimensions, ...parts.attributeList.attributes];
  const label = (id, code) => {
    if (code === null || code === undefined) return null;
    const enumeration = components.find(x => x.id === id)?.localRepresentation?.enumeration;
    if (!enumeration) return null;
    const list = lists.get(enumeration);
    assert.ok(list, `Missing exact codelist ${enumeration}`);
    const item = list.codes.find(x => x.id === code);
    assert.ok(item, `Code ${code} missing from ${enumeration}`);
    return item.name ?? item.names?.en ?? null;
  };
  for (const [i, dim] of dimensions.entries()) {
    for (const code of c.key.split('.')[i].split('+')) label(dim.id, code);
  }
  return { dimensions, label, dsd_urn: flow.structure, title: flow.name,
    codelists: components.filter(x => x.localRepresentation?.enumeration)
      .map(x => ({ component: x.id, urn: x.localRepresentation.enumeration })) };
}

function decode(message, metadata, c, runId) {
  assert.ok(!message.errors?.length, 'SDMX errors present');
  const view = metadataView(metadata, c);
  const rows = [];
  for (const ds of message.data.dataSets) {
    const structure = message.data.structures[ds.structure];
    assert.equal(structure.dimensions.dataSet.length, 0, 'Dataset dimensions unsupported in this small adapter');
    assert.equal(structure.attributes.dimensionGroup?.length || 0, 0, 'Dimension-group attributes unsupported');
    assert.deepEqual(structure.measures.observation.map(x => x.id), ['OBS_VALUE']);
    const indexed = (descriptors, key) => {
      const indices = key === '' ? [] : key.split(':').map(Number);
      assert.equal(indices.length, descriptors.length, 'Index arity mismatch');
      return Object.fromEntries(descriptors.map((d, i) => {
        const value = d.values[indices[i]];
        assert.ok(value, `Invalid index for ${d.id}`);
        return [d.id, value.id];
      }));
    };
    const attrs = (descriptors, values = []) => Object.fromEntries(descriptors.map((d, i) => {
      const index = values[i];
      if (index === undefined || index === null) return [d.id, null];
      assert.ok(d.values[index], `Invalid attribute index for ${d.id}`);
      return [d.id, d.values[index].id];
    }));
    const series = ds.series || { '': { observations: ds.observations } };
    for (const [sk, item] of Object.entries(series)) {
      const sd = indexed(structure.dimensions.series, sk);
      for (const [ok, observation] of Object.entries(item.observations)) {
        const dimensions = { ...sd, ...indexed(structure.dimensions.observation, ok) };
        const attributes = { ...attrs(structure.attributes.dataSet, ds.attributes),
          ...attrs(structure.attributes.series, item.attributes),
          ...attrs(structure.attributes.observation, observation.slice(1)) };
        const key = view.dimensions.map(d => dimensions[d.id]).join('.');
        assert.ok(c.expected_series.includes(key), `Unexpected series ${key}`);
        assert.ok(c.expected_periods.includes(dimensions.TIME_PERIOD), 'Out-of-bounds period');
        assert.ok(observation.length && (observation[0] === null ||
          (typeof observation[0] === 'number' && Number.isFinite(observation[0]))), 'Invalid observation');
        const row = { agency_id: c.agency, dataflow_id: c.flow, dataflow_version: c.version,
          series_key: key, time_period: dimensions.TIME_PERIOD, obs_value: observation[0],
          obs_status: attributes.OBS_STATUS ?? null, base_period_status: attributes.BASE_PERIOD ? 'quarantined' : 'not_stated',
          base_period_check: 'Not implemented; delivered base retained without semantic acceptance',
          run_id: runId, source_release: 'unknown', source_vintage: 'unknown',
          unit_mult: attributes.UNIT_MULT ?? null, ...dimensions, ...attributes };
        for (const [id, code] of Object.entries({ ...dimensions, ...attributes })) {
          if (id !== 'TIME_PERIOD') row[`${id}_label`] = view.label(id, code);
        }
        rows.push(row);
      }
    }
  }
  rows.sort((a, b) => `${a.series_key}:${a.time_period}`.localeCompare(`${b.series_key}:${b.time_period}`));
  const ids = rows.map(x => `${x.series_key}:${x.time_period}`);
  assert.equal(new Set(ids).size, ids.length, 'Duplicate observations');
  for (const key of c.expected_series) for (const period of c.expected_periods) {
    assert.ok(ids.includes(`${key}:${period}`), `Unexplained missing row ${key}:${period}`);
  }
  return { rows, populated: rows.filter(x => x.obs_value !== null).length,
    explicit_missing: rows.filter(x => x.obs_value === null).length,
    dsd_urn: view.dsd_urn, codelists: view.codelists,
    title: `${view.title} (${c.agency},${c.flow},${c.version}), ${c.key}, ${c.start} to ${c.end}` };
}

async function retrieve(query, service, accept, file, timeoutMs) {
  const record = { url: sdmx.getUrl(query, service), accept, started_utc: new Date().toISOString(),
    transport: 'incomplete', raw_path: file };
  try {
    const response = await sdmx.request2(query, service, {
      headers: { accept }, signal: AbortSignal.timeout(timeoutMs),
    });
    record.http_status = response.status;
    record.headers = Object.fromEntries(response.headers);
    const bytes = Buffer.from(await response.arrayBuffer());
    fs.writeFileSync(file, bytes, { flag: 'wx' });
    Object.assign(record, { sha256: sha(bytes), bytes: bytes.length, transport: 'completed' });
    try { sdmx.checkMediaType(accept, response); record.library_media_check = 'accepted'; }
    catch (error) { record.library_media_check = error.message; }
    // request2 does not reject non-success HTTP responses itself.
    sdmx.checkStatus(query, response);
    assert.equal(response.status, 200);
    const type = record.headers['content-type'].split(';').map(x => x.trim())
      .filter(x => !/^charset=/i.test(x)).join(';');
    assert.equal(type, accept);
  } catch (error) { record.error = `${error.name}: ${error.message}`; }
  record.finished_utc = new Date().toISOString();
  return record;
}

function readEvidenceFile(directory, name) {
  // Fixed local names are the archive contract. Legacy raw_path values remain
  // untouched provenance, never instructions for resolving a replay input.
  assert.ok(['manifest.json', 'metadata.bin', 'data.bin'].includes(name), 'Unknown evidence file');
  const file = path.join(fs.realpathSync(directory), name);
  assert.ok(fs.lstatSync(file).isFile(), 'Evidence must be a regular file, not a symbolic link');
  const descriptor = fs.openSync(file, fs.constants.O_RDONLY | fs.constants.O_NOFOLLOW);
  try {
    assert.ok(fs.fstatSync(descriptor).isFile(), 'Evidence must be a regular file');
    return fs.readFileSync(descriptor);
  } finally { fs.closeSync(descriptor); }
}

async function run(mode, directory) {
  const q = queries(config);
  let manifest;
  let replayManifestBytes;
  if (mode === '--live') {
    assert.ok(directory, 'Supply an external evidence directory');
    directory = path.resolve(directory);
    const repo = execFileSync('git', ['rev-parse', '--show-toplevel'], { cwd: __dirname, encoding: 'utf8' }).trim();
    assert.ok(directory !== repo && !directory.startsWith(repo + path.sep), 'Raw evidence must be outside Git');
    assert.ok(!fs.existsSync(directory) || fs.readdirSync(directory).length === 0,
      'Use a fresh evidence directory; previous runs must remain intact');
    fs.mkdirSync(directory, { recursive: true });
    manifest = { run_id: crypto.randomUUID(), runtime: process.version, library: 'sdmx-rest@2.20.0',
      processing_commit: execFileSync('git', ['rev-parse', 'HEAD'], { cwd: __dirname, encoding: 'utf8' }).trim(),
      config, config_sha256: sha(jsonBytes(config)), source_vintage: 'unknown',
      rights: config.rights, requests: {} };
    for (const name of ['metadata', 'data']) {
      if (name === 'data') {
        assert.ok(!manifest.requests.metadata.error, 'Metadata fetch failed');
        metadataView(load(manifest.requests.metadata.raw_path), config);
      }
      manifest.requests[name] = await retrieve(q[name], config.service, config[`${name}_accept`],
        path.join(directory, `${name}.bin`), config.timeout_ms);
      fs.writeFileSync(path.join(directory, 'manifest.json'), jsonBytes(manifest));
    }
  } else {
    assert.equal(mode, '--replay', 'Use --live DIR, --replay DIR or node self-check.cjs');
    assert.ok(directory, 'Supply the directory containing the retained manifest and snapshots');
    replayManifestBytes = readEvidenceFile(directory, 'manifest.json');
    manifest = JSON.parse(replayManifestBytes);
    assert.equal(manifest.config_sha256, sha(jsonBytes(config)), 'Replay config changed');
    assert.equal(sha(jsonBytes(manifest.config)), manifest.config_sha256, 'Manifest config hash differs');
  }
  const snapshots = {};
  for (const name of ['metadata', 'data']) {
    const r = manifest.requests[name];
    assert.ok(!r.error, r.error);
    assert.equal(r.transport, 'completed');
    assert.equal(r.http_status, 200);
    assert.equal(r.url, sdmx.getUrl(q[name], config.service));
    assert.equal(r.accept, config[`${name}_accept`], 'Snapshot Accept differs');
    snapshots[name] = readEvidenceFile(directory, `${name}.bin`);
    assert.equal(sha(snapshots[name]), r.sha256, 'Raw snapshot changed');
    assert.equal(snapshots[name].length, r.bytes, 'Raw snapshot byte count differs');
  }
  const result = decode(JSON.parse(snapshots.data), JSON.parse(snapshots.metadata), config, manifest.run_id);
  const bytes = jsonBytes(result.rows);
  const contentHash = sha(bytes);
  if (mode === '--live') {
    fs.writeFileSync(path.join(directory, 'normalized.json'), bytes, { flag: 'wx' });
    manifest.normalized_sha256 = contentHash;
    manifest.counts = { expected: config.expected_series.length * config.expected_periods.length,
      actual: result.rows.length, populated: result.populated, explicit_missing: result.explicit_missing };
    manifest.metadata = { dsd_urn: result.dsd_urn, codelists: result.codelists, title: result.title };
    fs.writeFileSync(path.join(directory, 'manifest.json'), jsonBytes(manifest));
  } else assert.equal(contentHash, manifest.normalized_sha256, 'Offline reconstruction differs');
  console.log(JSON.stringify({ mode, run_id: manifest.run_id, counts: manifest.counts,
    normalized_sha256: contentHash, manifest_sha256: sha(replayManifestBytes ?? readEvidenceFile(directory, 'manifest.json')),
    evidence_directory: fs.realpathSync(directory),
    resolved_snapshots: Object.fromEntries(['metadata', 'data'].map(name =>
      [name, path.join(fs.realpathSync(directory), `${name}.bin`)])),
    sample: result.rows[0], requests: manifest.requests }, null, 2));
}

module.exports = { sdmx, config, queries, metadataView, decode, retrieve, sha, jsonBytes };
if (require.main === module) run(process.argv[2], process.argv[3]).catch(error => {
  console.error(error.stack); process.exitCode = 1;
});
