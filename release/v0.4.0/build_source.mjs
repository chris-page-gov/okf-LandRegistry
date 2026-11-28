import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdirSync, readFileSync, writeFileSync} from 'node:fs';
import {dirname, join, resolve} from 'node:path';

const [checkout, destination, action] = process.argv.slice(2);
assert.ok(checkout && destination);
const input = resolve(checkout, 'bundle/okf-bundle.jsonld');
const out = resolve(destination);
assert.ok(!out.startsWith(resolve(checkout) + '/'), 'Use an external output directory');
assert.ok(action === '--build' || action === '--check');
const sha256 = data => createHash('sha256').update(data).digest('hex');
const legacyBytes = readFileSync(input);
const legacyHash = '68ad7d1ce1b919cbb11f90d79205a14853c1db4b7d9776faebbaac3e64e8489b';
assert.equal(sha256(legacyBytes), legacyHash);
const legacy = JSON.parse(legacyBytes);
const graph = legacy['@graph'];
const isAssertion = node => node['@type'].includes('http://www.w3.org/1999/02/22-rdf-syntax-ns#Statement');
const records = graph.filter(node => node.route);
const assertions = graph.filter(node => !node.route);
const ids = new Set(graph.map(node => node['@id']));
assert.equal(new Set(records.map(node => node.route)).size, records.length);
assert.equal(ids.size, graph.length);
assert.equal(records.length, 10951);
assert.equal(assertions.length, 22267);
assert.ok(assertions.every(isAssertion), 'An unclassified graph node would be lost');
assert.ok(records.every(node => !isAssertion(node)), 'Unexpected routed assertion');

if (action === '--build') mkdirSync(out, {recursive: false, mode: 0o700});
const manifests = [];
function retain(relative, material) {
  const bytes = Buffer.from(material);
  const full = join(out, relative);
  if (action === '--check') {
    assert.deepEqual(readFileSync(full), bytes, relative);
  } else {
    mkdirSync(dirname(full), {recursive: true, mode: 0o700});
    writeFileSync(full, bytes, {mode: 0o600, flag:'wx'});
  }
  manifests.push({path:relative, bytes:bytes.length, sha256:sha256(bytes)});
}

const metadata = {...legacy};
delete metadata['@graph'];
retain('proof/frozen-graph-header.json', JSON.stringify(metadata) + '\n');
retain('source/index.md', `---
okf_version: "0.3"
---
# HM Land Registry metadata graph source reconstruction

This versioned Core 0.3 source derives from a frozen public metadata graph.
It keeps each original semantic identifier and all assertion rows.
The checksummed assertion sidecar preserves evidence and governance.
The governed Reader projection is retained from the Core 0.2 predecessor.
`);

const paths = new Set();
const indexes = {};
for (const node of records) {
  assert.match(node.route, /^[A-Za-z0-9_~%.-]+(?:\/[A-Za-z0-9_~%.-]+)*$/);
  assert.ok(node.route.split('/').every(part => !['.', '..'].includes(part)));
  const filename = `records/${node.route}.md`;
  const canonicalPath = filename.toLowerCase();
  assert.ok(!paths.has(canonicalPath), filename);
  paths.add(canonicalPath);
  const title = ['schema:name','dcterms:title','skos:prefLabel'].map(key => node[key])
    .find(value => typeof value === 'string' && value.trim());
  const description = ['schema:description','dcterms:description'].map(key => node[key])
    .find(value => typeof value === 'string' && value.trim());
  const [type] = node['@type'];
  assert.equal(typeof type, 'string');
  assert.ok(type);
  // JSON is a subset of YAML 1.2 and preserves the source node's scalar values.
  const frontmatter = {
    type,
    ...(title ? {title} : {}),
    ...(description ? {description} : {}),
    'x-hmlr-source-node':node,
  };
  const projected = JSON.stringify(frontmatter);
  assert.equal(JSON.stringify(JSON.parse(projected)['x-hmlr-source-node']), JSON.stringify(node));
  retain('source/' + filename, '---\n' + projected + '\n---\n');
  indexes[node.route] = {concept_path: filename, semantic_iri: node['@id']};
}
retain('proof/record-routes.json', JSON.stringify(indexes) + '\n');

const maxChunk = 4 * 1024 * 1024;
const sidecar = [];
let rows = [];
let bytesUsed = 3;
function flush() {
  if (rows.length === 0) return;
  const path = 'proof/assertions-' + String(sidecar.length).padStart(3,'0') + '.json';
  const content = '[' + rows.join(',') + ']\n';
  assert.ok(Buffer.byteLength(content) <= maxChunk);
  retain(path, content);
  sidecar.push({path, assertions:rows.length, bytes:Buffer.byteLength(content)});
  rows = [];
  bytesUsed = 3;
}

for (const assertion of assertions) {
  assert.ok(assertion.source_route in indexes && assertion.target_route in indexes);
  assert.equal(assertion['rdf:subject']['@id'], indexes[assertion.source_route].semantic_iri);
  assert.equal(assertion['rdf:object']['@id'], indexes[assertion.target_route].semantic_iri);
  const row = JSON.stringify(assertion);
  if (bytesUsed + Buffer.byteLength(row) + 1 > maxChunk) flush();
  rows.push(row);
  bytesUsed += Buffer.byteLength(row) + 1;
}
flush();

const record = {
  schema:'hmlr-core03-source-closure-experiment.v1', status:'local-source-proof',
  scope:'Reconstructs 10,951 semantic route identities and all typed assertion rows. Core source validation, Reader closure and release acceptance are recorded separately.',
  frozen_revision:'88343c37cdc437a73078bd179707d16cb5919baf',
  frozen_graph_sha256:legacyHash,
  source_core:'0.3', frozen_core:'0.2', old_reader_visible_records:2203,
  concepts:records.length, typed_assertions:assertions.length,
  typed_assertion_ids_sha256:sha256(JSON.stringify(assertions.map(row=>row['@id']).sort())),
  max_assertion_chunk_bytes:maxChunk,
  assertion_chunks:sidecar,
  files:manifests.slice().sort((a,b)=>a.path<b.path?-1:Number(a.path!==b.path)),
};
retain('manifest.json', JSON.stringify(record,null,2) + '\n');
console.log(JSON.stringify({action, concepts:record.concepts, typed_assertions:record.typed_assertions,
  chunks:sidecar.length, bytes:sidecar.reduce((total, row)=>total+row.bytes,0),
  sourceBytes:manifests.filter(x=>x.path.startsWith('source/')).reduce((total,x)=>total+x.bytes,0),
  manifestSha256:manifests.at(-1).sha256}));
