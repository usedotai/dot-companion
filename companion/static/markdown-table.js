function splitMarkdownRow(line) {
  const cells=[];let cell='',ticks=0;
  const text=line.trim().replace(/^\|/,'').replace(/(?<!\\)\|$/,'');
  for(let i=0;i<text.length;i++) {
    const c=text[i];
    if(c==='\\' && text[i+1]==='|'){cell+='|';i++;continue;}
    if(c==='`') {let count=1;while(text[i+count]==='`')count++;ticks=ticks===count?0:ticks||count;cell+='`'.repeat(count);i+=count-1;continue;}
    if(c==='|'&&!ticks){cells.push(cell.trim());cell='';}else cell+=c;
  }
  cells.push(cell.trim());return cells;
}
function parseMarkdownTable(lines,start) {
  if(!lines[start]?.includes('|')||!lines[start+1]?.includes('|'))return null;
  const headers=splitMarkdownRow(lines[start]),dividers=splitMarkdownRow(lines[start+1]);
  if(headers.length<2||headers.length!==dividers.length||!dividers.every(c=>/^:?-{3,}:?$/.test(c)))return null;
  const align=dividers.map(c=>c.startsWith(':')&&c.endsWith(':')?'center':c.endsWith(':')?'right':'left');
  const rows=[];let end=start+2;
  while(end<lines.length&&lines[end].trim()&&lines[end].includes('|')&&!/^\s*```/.test(lines[end])){
    const cells=splitMarkdownRow(lines[end]);rows.push(headers.map((_,i)=>cells[i]||''));end++;
  }
  return {headers,rows,align,length:end-start};
}
if(typeof module!=='undefined')module.exports={splitMarkdownRow,parseMarkdownTable};
