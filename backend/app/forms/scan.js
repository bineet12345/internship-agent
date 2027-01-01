// Lists every question on the page. Runs inside the browser page; returns plain data only.
// Each answerable element gets data-ia="<n>" so the agent can find it again.
() => {
  const visible = (e) => { const r = e.getBoundingClientRect(), s = getComputedStyle(e); if (r.right + scrollX <= 0 || r.bottom + scrollY <= 0) return false; for (let p = e.parentElement; p; p = p.parentElement) { const q = getComputedStyle(p), b = p.getBoundingClientRect(); if (q.opacity === '0' || (q.overflow !== 'visible' && (b.width < 2 || b.height < 2))) return false; } return r.width > 1 && r.height > 1 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const text = (e) => (e ? (e.innerText || e.textContent || '') : '').replace(/\s+/g, ' ').trim();
  const fields = []; let n = 0;
  document.querySelectorAll('[data-ia]').forEach((e) => e.removeAttribute('data-ia'));
  const mark = (e) => { e.setAttribute('data-ia', String(++n)); return String(n); };
  const google = location.hostname === 'docs.google.com' || !!document.querySelector('form[data-google-form]');

  if (google) {
    for (const item of document.querySelectorAll('[role="listitem"]')) {
      if (item.parentElement.closest('[role="listitem"]')) continue;
      const head = item.querySelector('[role="heading"]');
      if (!head) continue;
      const raw = text(head);
      const required = /\*\s*$/.test(raw) || !!item.querySelector('[aria-label="Required question"]') || !!item.querySelector('[required],[aria-required="true"]');
      const f = { label: raw.replace(/\s*\*\s*$/, ''), required, options: [], help: '' };
      const groups = item.querySelectorAll('[role="radiogroup"]');
      const boxes = item.querySelectorAll('[role="checkbox"]');
      const list = item.querySelector('[role="listbox"]');
      if (groups.length > 1) { f.type = 'unsupported'; f.id = mark(item); f.help = 'grid question'; }
      else if (groups.length === 1) {
        f.type = 'radio'; f.id = mark(groups[0]);
        f.options = [...groups[0].querySelectorAll('[role="radio"]')].map((o) => o.getAttribute('data-value') || o.getAttribute('aria-label') || '').filter((v) => v && v !== '__other_option__');
      } else if (boxes.length) {
        f.type = 'checkboxes'; f.id = mark(item);
        f.options = [...boxes].map((o) => o.getAttribute('data-answer-value') || o.getAttribute('aria-label') || '').filter((v) => v && v !== '__other_option__');
      } else if (list) {
        f.type = 'listbox'; f.id = mark(list);
        f.options = [...list.querySelectorAll('[role="option"]')].map((o) => o.getAttribute('data-value') || '').filter(Boolean);
      } else {
        const inputs = [...item.querySelectorAll('input:not([type=hidden]),textarea')].filter(visible);
        const upload = [...item.querySelectorAll('[role="button"]')].find((b) => /add file/i.test(text(b) + (b.getAttribute('aria-label') || '')));
        if (upload) { f.type = 'unsupported'; f.id = mark(upload); f.help = 'Google file upload'; }
        else if (inputs.length === 1) { const e = inputs[0]; f.id = mark(e); f.type = e.tagName === 'TEXTAREA' ? 'textarea' : ['date', 'email', 'number', 'url', 'tel'].includes(e.type) ? e.type : 'text'; }
        else if (inputs.length > 1) { f.type = 'unsupported'; f.id = mark(item); f.help = 'several boxes in one question'; }
        else continue;
      }
      fields.push(f);
    }
    return { kind: 'google', fields };
  }

  const labelOf = (e) => {
    const by = e.getAttribute('aria-labelledby');
    if (by) { const t = by.split(/\s+/).map((i) => text(document.getElementById(i))).join(' ').trim(); if (t) return t; }
    if (e.labels && e.labels.length) { const c = e.labels[0].cloneNode(true); c.querySelectorAll('input,select,textarea,option,script,style').forEach((x) => x.remove()); const t = text(c); if (t) return t; }
    if (e.getAttribute('aria-label')) return e.getAttribute('aria-label').trim();
    let p = e.parentElement;
    for (let i = 0; i < 4 && p && p.tagName !== 'FORM' && p.tagName !== 'BODY'; i++, p = p.parentElement) {
      const controls = p.querySelectorAll('input:not([type=hidden]),select,textarea').length;
      const l = p.querySelector('label,legend,.label,.application-label,[class*="label" i],[class*="question" i]');
      if (l && !l.contains(e) && text(l) && (controls === 1 || e.type === 'radio' || e.type === 'checkbox')) return text(l);
      if (controls > 1 && e.type !== 'radio' && e.type !== 'checkbox') break;
    }
    return e.placeholder || e.name || '';
  };
  const groupLabel = (els) => {
    const fs = els[0].closest('fieldset,[role="radiogroup"],[role="group"]');
    if (fs && els.every((e) => fs.contains(e))) { const l = fs.querySelector('legend'); if (l) return text(l); const a = fs.getAttribute('aria-labelledby'); if (a) return text(document.getElementById(a.split(' ')[0])); if (fs.getAttribute('aria-label')) return fs.getAttribute('aria-label'); }
    let p = els[0].parentElement;
    while (p && !els.every((e) => p.contains(e))) p = p.parentElement;
    for (let i = 0; i < 3 && p && p.tagName !== 'FORM' && p.tagName !== 'BODY'; i++, p = p.parentElement) {
      const own = els.flatMap((e) => [...(e.labels || [])]);
      const l = [...p.querySelectorAll('label,legend,p,h3,h4,h5,.label,.application-label,[class*="label" i],[class*="question" i]')].find((x) => text(x) && !own.some((o) => o === x || o.contains(x) || x.contains(o)));
      if (l) return text(l);
      if (p.previousElementSibling && /^(LABEL|P|H[2-6]|LEGEND|DIV|SPAN)$/.test(p.previousElementSibling.tagName) && !p.previousElementSibling.querySelector('input,select,textarea') && text(p.previousElementSibling)) return text(p.previousElementSibling);
    }
    return els[0].name || '';
  };
  const star = (t) => /(\*|✱|\(required\))\s*$/i.test(t);
  const tidy = (t) => t.replace(/\s*(\*|✱|\(required\))\s*$/i, '').replace(/\s*[:：]\s*$/, '').trim();
  const optionText = (e) => { const t = e.labels && e.labels.length ? text(e.labels[0]) : ''; return t || e.getAttribute('aria-label') || (e.nextSibling && (e.nextSibling.textContent || '').trim()) || e.value; };
  const scope = [...document.forms].filter((f) => f.querySelectorAll('input:not([type=hidden]),textarea,select').length >= 2 && !f.querySelector('input[type=search]')).sort((a, b) => b.querySelectorAll('input,textarea,select').length - a.querySelectorAll('input,textarea,select').length)[0] || document.body;
  const seen = new Set();
  for (const e of scope.querySelectorAll('input,textarea,select')) {
    const type = (e.type || '').toLowerCase();
    if (['hidden', 'submit', 'button', 'reset', 'image', 'search'].includes(type) || e.disabled || seen.has(e)) continue;
    if (/^(g-recaptcha|h-captcha|cf-turnstile)-response/.test(e.name || '') || e.closest('.grecaptcha-badge')) continue;
    if (type === 'file') {
      const l = labelOf(e); fields.push({ id: mark(e), type: 'file', label: tidy(l) || e.name || 'File', required: e.required || star(l), options: [], help: e.accept || '' }); continue;
    }
    if (type === 'radio' || type === 'checkbox') {
      const key = e.name; const els = key ? [...scope.querySelectorAll(`input[type=${type}]`)].filter((x) => x.name === key) : [e];
      els.forEach((x) => seen.add(x));
      if (!els.some((x) => visible(x) || (x.labels && x.labels[0] && visible(x.labels[0])))) continue;
      const ids = els.map(mark), options = els.map(optionText);
      if (type === 'checkbox' && els.length === 1) { const l = labelOf(e); fields.push({ id: ids[0], ids, type: 'checkbox', label: tidy(l), required: e.required || star(l), options: [], help: '' }); continue; }
      const l = groupLabel(els); fields.push({ id: ids[0], ids, type: type === 'radio' ? 'radio' : 'checkboxes', label: tidy(l), required: els.some((x) => x.required) || star(l), options, help: '' }); continue;
    }
    if (!visible(e)) {  // honeypots and hidden helpers are left alone
      continue;
    }
    const l = labelOf(e), required = e.required || e.getAttribute('aria-required') === 'true' || star(l);
    if (e.tagName === 'SELECT') fields.push({ id: mark(e), type: e.multiple ? 'unsupported' : 'select', label: tidy(l), required, options: [...e.options].filter((o) => o.value !== '' && !o.disabled).map((o) => text(o)), help: '' });
    else if (e.getAttribute('role') === 'combobox' || e.getAttribute('aria-autocomplete') === 'list') fields.push({ id: mark(e), type: 'combobox', label: tidy(l), required, options: [], help: '' });
    else fields.push({ id: mark(e), type: e.tagName === 'TEXTAREA' ? 'textarea' : type || 'text', label: tidy(l), required, options: [], help: e.maxLength > 0 ? `max ${e.maxLength}` : '' });
  }
  return { kind: 'html', fields };
}
