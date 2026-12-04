const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const source = fs.readFileSync(require.resolve('../companion/static/app.js'), 'utf8');
const start = source.indexOf('async function showComputer()');
const end = source.indexOf('async function showRename()', start);

async function check(mode, reject = false) {
  let resolve, fail, pending;
  const request = new Promise((ok, no) => {resolve = ok; fail = no;});
  const dialogs = [], modal = {open: false, dataset: {}};
  const node = () => ({isConnected: true, append() {}});
  const context = {
    el: node, button: node, state: {config: {name: 'Dot', computer_enabled: false}},
    $: () => modal, api: () => request,
    settingsDialog(title, children) {
      if (pending) pending.isConnected = false;
      pending = children[0]; modal.open = true; dialogs.push(title);
    },
  };
  vm.createContext(context);
  vm.runInContext(source.slice(start, end), context);
  const task = context.showComputer();
  assert.equal(dialogs.length, 1);
  if (mode === 'closed') modal.open = false;
  if (mode === 'replaced') context.settingsDialog('Another dialog', [node()]);
  const before = dialogs.length;
  if (reject) fail(new Error('Unavailable'));
  else resolve({ready: true, permissions: {screen: true, accessibility: true}});
  await task;
  assert.equal(dialogs.length, before + (mode === 'current' ? 1 : 0));
}
(async () => {
  for (const mode of ['closed', 'replaced', 'current']) {
    await check(mode); await check(mode, true);
  }
  console.log('Dialog lifecycle: late success and failure cannot reopen closed or replaced dialogs.');
})().catch(error => {console.error(error); process.exitCode = 1;});
