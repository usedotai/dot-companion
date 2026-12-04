/* Shared select interaction: one focusable trigger, keyboard list navigation. */
(() => {
 if (typeof HTMLElement.prototype.showPopover !== 'function') return;
 let sequence = 0;
 function enhance(select) {
  if (select.dataset.controlReady || select.multiple || select.size > 1) return;
  const hadFocus = document.activeElement === select;
  select.dataset.controlReady = 'true';
  const wrap = document.createElement('span'); wrap.className = 'select-control';
  select.before(wrap); wrap.append(select); select.classList.add('select-source'); select.tabIndex = -1;
  const trigger = document.createElement('button'); trigger.type = 'button'; trigger.className = 'select-trigger';
  const value = document.createElement('span'); value.className = 'select-value';
  const arrow = document.createElement('span'); arrow.className = 'select-chevron'; arrow.setAttribute('aria-hidden', 'true');
  trigger.append(value, arrow); wrap.append(trigger);
  const list = document.createElement('div'); list.className = 'select-options'; list.id = 'select-options-' + (++sequence);
  list.setAttribute('role', 'listbox'); list.setAttribute('popover', 'auto'); wrap.append(list);
  trigger.setAttribute('aria-haspopup', 'listbox'); trigger.setAttribute('aria-controls', list.id); trigger.setAttribute('aria-expanded', 'false');
  let typed = '', typedAt = 0;
  function sync() {
   const label = select.getAttribute('aria-label') || select.closest('label')?.querySelector('span')?.textContent || 'Choose';
   value.textContent = select.selectedOptions[0]?.textContent || 'Choose'; trigger.setAttribute('aria-label', label + ': ' + value.textContent);
   list.setAttribute('aria-label', label); trigger.disabled = select.disabled;
  }
  function close(focus = false) { if (list.matches(':popover-open')) list.hidePopover(); trigger.setAttribute('aria-expanded', 'false'); if (focus) trigger.focus(); }
  function choose(option) { select.value = option.value; select.dispatchEvent(new Event('change', {bubbles:true})); sync(); close(true); }
  function open(last = false) {
   sync(); if (trigger.disabled) return;
   list.replaceChildren();
   for (const option of select.options) {
    const item = document.createElement('button'); item.type = 'button'; item.textContent = option.textContent; item.setAttribute('role', 'option');
    item.disabled = option.disabled; item.setAttribute('aria-selected', String(option.selected)); item.tabIndex = -1;
    item.onclick = event => { event.preventDefault(); choose(option); }; list.append(item);
   }
   list.showPopover(); trigger.setAttribute('aria-expanded', 'true');
   const rect = trigger.getBoundingClientRect(), gap = 6, viewport = window.visualViewport;
   const width = Math.min(Math.max(rect.width, 200), (viewport?.width || innerWidth) - 24);
   const bottom = (viewport?.height || innerHeight) - rect.bottom - 12;
   const above = bottom < 180 && rect.top > bottom;
   list.style.width = width + 'px'; list.style.left = Math.max(12, Math.min(rect.left, innerWidth - width - 12)) + 'px';
   list.style.maxHeight = Math.max(80, Math.min(300, above ? rect.top - 20 : bottom)) + 'px';
   list.style.top = (above ? rect.top - list.getBoundingClientRect().height - gap : rect.bottom + gap) + 'px';
   const items = [...list.querySelectorAll('button:not(:disabled)')];
   (last ? items.at(-1) : items.find(x=>x.getAttribute('aria-selected')==='true') || items[0])?.focus();
  }
  trigger.onclick = event => { event.preventDefault(); list.matches(':popover-open') ? close(true) : open(); };
  trigger.onkeydown = event => { if (['ArrowDown','ArrowUp'].includes(event.key)) {event.preventDefault();open(event.key==='ArrowUp');} };
  list.onkeydown = event => {
   const items = [...list.querySelectorAll('button:not(:disabled)')], index = items.indexOf(document.activeElement);
   if (event.key === 'Escape') {event.preventDefault();event.stopPropagation();close(true);return;}
   if (event.key === 'Tab') { close(true); return; }
   if (['ArrowDown','ArrowUp','Home','End'].includes(event.key)) {
    event.preventDefault(); const next = event.key==='Home'?0:event.key==='End'?items.length-1:(index+(event.key==='ArrowDown'?1:-1)+items.length)%items.length;
    items[next]?.focus(); return;
   }
   if (event.key.length===1 && !event.metaKey && !event.ctrlKey && event.key!==' ') {
    event.preventDefault();typed = Date.now()-typedAt>700?event.key:typed+event.key;typedAt=Date.now();items.find(x=>x.textContent.toLowerCase().startsWith(typed.toLowerCase()))?.focus();
   }
  };
  list.addEventListener('toggle',()=>trigger.setAttribute('aria-expanded',String(list.matches(':popover-open'))));
  select.addEventListener('change',sync);
  const observer = new MutationObserver(sync); observer.observe(select,{childList:true,subtree:true,attributes:true,attributeFilter:['disabled','selected','aria-label']});
  wrap._disposeSelect = () => observer.disconnect();
  sync(); if (hadFocus) trigger.focus({preventScroll:true});
 }
 function scan(root) { if (!(root instanceof Element)) return; if (root.matches('select')) enhance(root); root.querySelectorAll('select').forEach(enhance); }
 const observer = new MutationObserver(records=>{for(const r of records){r.addedNodes.forEach(scan);for(const n of r.removedNodes)if(n instanceof Element&&!n.isConnected){n._disposeSelect?.();n.querySelectorAll('.select-control').forEach(x=>x._disposeSelect?.());}}});
 observer.observe(document.body,{childList:true,subtree:true});scan(document.body);
 document.addEventListener('scroll',event=>{document.querySelectorAll('.select-options:popover-open').forEach(list=>{if(!list.contains(event.target))list.hidePopover()})},true);
 window.addEventListener('resize',()=>document.querySelectorAll('.select-options:popover-open').forEach(x=>x.hidePopover()));
})();
