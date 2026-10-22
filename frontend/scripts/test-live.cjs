const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const Module = require('node:module');
const ts = require('typescript');

// Exercise the real store without a browser or an additional test dependency.
const filename = path.resolve(__dirname, '../src/data/live.ts');
const compiled = ts.transpileModule(fs.readFileSync(filename, 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS },
}).outputText;
const mod = new Module(filename, module);
mod.filename = filename;
mod.paths = Module._nodeModulePaths(path.dirname(filename));
mod._compile(compiled, filename);
const store = mod.exports.useLive;

store.getState().seedWire([{ id: 'pending', ts: 1 }, { id: 'kept', ts: 2 }]);
store.getState().seedWire([{ id: 'kept', ts: 2, state: 'done' }]);
assert.deepEqual(store.getState().wire.map((e) => e.id), ['kept']);
store.getState().seedWire([]);
assert.deepEqual(store.getState().wire, []);

store.getState().mergeQuotes({ NVDA: { price: 10, peTtm: 20, time: '2026-10-22T01:00:00Z' } });
store.getState().mergeQuotes({ NVDA: { price: 11, time: '2026-10-22T01:01:00Z' } });
store.getState().mergeQuotes({ NVDA: { price: 9, time: '2026-10-22T00:59:00Z' } });
assert.equal(store.getState().quotes.NVDA.price, 11);
assert.equal(store.getState().quotes.NVDA.peTtm, 20);
console.log('Live snapshot and quote reconciliation passed');
