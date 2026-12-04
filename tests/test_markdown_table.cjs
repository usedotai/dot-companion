const assert=require('node:assert/strict');
const {splitMarkdownRow,parseMarkdownTable}=require('../companion/static/markdown-table.js');
assert.deepEqual(splitMarkdownRow('| **Name** | `a|b` | a\\|b |'),['**Name**','`a|b`','a|b']);
const t=parseMarkdownTable(['| Name | Details |','| :--- | ---: |','| Moss | Gentle |','| Nova |','', 'After'],0);
assert.deepEqual(t,{headers:['Name','Details'],rows:[['Moss','Gentle'],['Nova','']],align:['left','right'],length:4});
assert.equal(parseMarkdownTable(['a | b','not a divider'],0),null);
assert.equal(parseMarkdownTable(['a | b','--- | --- | ---'],0),null);
assert.deepEqual(parseMarkdownTable(['a | b','--- | ---','<img onerror=alert(1)> | hello'],0).rows,[['<img onerror=alert(1)>','hello']]);
console.log('Markdown table parsing checks passed');
