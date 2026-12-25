// Build the PDFs of one subject from its markdown, in the shared notes design. Titles and texts come from ../notes.json.
// Usage (from this folder):  npm install   then   node build.mjs [part of a file name ...]
// Needs Google Chrome. The .docx files are not touched.
import { readFileSync, writeFileSync, rmSync } from 'node:fs';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { dirname, join, basename, resolve } from 'node:path';
import { Marked } from 'marked';
import hljs from 'highlight.js';
import { PDFDocument, PDFName, PDFDict, PDFArray } from 'pdf-lib';
import { chromium } from 'playwright-core';

const here = dirname(fileURLToPath(import.meta.url));
const NOTES = join(here, '..');
const CSS = readFileSync(join(here, 'style.css'), 'utf8');
const read = f => readFileSync(f, 'utf8').replace(/\r/g, '');

const MERMAID = join(NOTES, 'tools', 'mermaid.min.js');

const NOTE = JSON.parse(read(join(NOTES, 'notes.json')));   // { name, versions, blurbs: { handbook, interview, visual, cheatsheet } }
const FILE = NOTE.name.replace(/[^A-Za-z0-9]+/g, '_');
const DOCS = [
  { src: 'handbook.md', out: FILE + '_Learning_Handbook', color: '#1d4ed8', dark: '#0b1f4d', depth: 3, brk: 2, blurb: NOTE.blurbs.handbook },
  { src: 'interview.md', out: FILE + '_Interview_Answer_Guide', color: '#8b3fc4', dark: '#32104d', depth: 3, brk: 2, blurb: NOTE.blurbs.interview },
  { src: 'visual.md', out: FILE + '_Visual_Learning_Guide', color: '#0f7c8c', dark: '#06333b', depth: 2, brk: 2, blurb: NOTE.blurbs.visual },
  { src: 'cheatsheet.md', out: FILE + '_Revision_Cheat_Sheet', color: '#b45309', dark: '#451a03', depth: 2, compact: true, blurb: NOTE.blurbs.cheatsheet },
].map(d => ({ ...d, src: join(NOTES, d.src), out: join(NOTES, d.out + '.pdf') }));

const esc = s => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');

// The sources put one paragraph on each line; make markdown read them that way.
function oneParagraphPerLine(md) {
  const out = [];
  let fenced = false, prev = '';
  for (let line of md.split('\n')) {
    if (fenced) { out.push(line); fenced = !line.startsWith('```'); prev = 'code'; continue; }
    if (line.startsWith('```')) { out.push('', line); fenced = true; continue; }
    const kind = !line.trim() ? '' : line.startsWith('|') ? 'table' : line.startsWith('- ') ? 'bullet'
      : /^\d+\. /.test(line) ? 'number' : /^#+ /.test(line) ? 'head' : line.startsWith('>') ? 'quote' : 'text';
    if (kind === 'text') line = line.trimStart();
    if (kind && (kind === 'text' || kind !== prev)) out.push('');
    else if (kind === 'quote') out.push('>');
    out.push(line);
    prev = kind;
  }
  return out.join('\n');
}

const CALLOUTS = [
  [/^\*\*(Interview question|Follow-up|FAQ|Practice question)/, 'qa'],
  [/^\*\*(Say|Spoken|Short answer|Answer first)\b/, 'say'],
  [/^\*\*(Stop|Where to stop)\b/, 'mysql'],
  [/^\*\*(Correction|Trap|Pitfall|Warning|Caution|The trade-off|Not run)/, 'warn'],
  [/^\*\*(Add if asked|Add:|Why localhost|Exit codes|Concept|How to read|Why |Analogy|Mental model|Remember|How to answer)/, 'idea'],
];

const highlight = (text, lang) => lang && lang !== 'text' && hljs.getLanguage(lang)
  ? hljs.highlight(text, { language: lang }).value : esc(text);
const NAMES = { python: 'Python', sql: 'SQL', bash: 'Shell', javascript: 'JavaScript', powershell: 'PowerShell', http: 'HTTP', json: 'JSON', yaml: 'YAML', toml: 'TOML', dockerfile: 'Dockerfile' };

function render(doc) {
  let title = '';
  const md = read(doc.src)
    .replace(/^# (.*)\n/, (_, h) => { title = h.replace(/^Chapter \d+ [–-] /, ''); return ''; })
    .replace(/^\*\*Contents\*\*[\s\S]*?^---$/m, '')   // the PDF builds its own contents page
    .replace(/^(---|<!--pagebreak-->)$/gm, '');
  const blurb = doc.blurb ?? '';
  const headings = [];
  const marked = new Marked({
    gfm: true,
    // A lone ~ is just a tilde here, and __init__ is a name, not bold text.
    tokenizer: { del() { return undefined; }, emStrong(src) { return src.startsWith("_") ? undefined : false; } },
    renderer: {
      html({ text }) { return esc(text); },      // <id> and friends are text, not tags
      heading({ tokens, depth }) {
        const html = this.parser.parseInline(tokens);
        const id = 'h' + (headings.length + 1);
        headings.push({ depth, id, html: html.replace(/<\/?a[^>]*>/g, '') });
        return `<h${depth} id="${id}">${html}</h${depth}>\n`;
      },
      blockquote({ tokens }) {
        const inner = this.parser.parse(tokens);
        const kind = /^<p[^>]*><strong>In simple words/.test(inner) ? 'simple'
          : /^<p[^>]*><strong>Technical definition/.test(inner) ? 'tech'
          : /^<p[^>]*><strong>Sources/.test(inner) ? 'source' : 'added';
        return `<blockquote class="${kind}">${inner}</blockquote>\n`;
      },
      paragraph({ tokens, raw }) {
        if (/^\*Depth \d\*$/.test(raw.trim())) return `<p class="depth">${raw.trim().slice(1, -1)}</p>\n`;
        const inner = this.parser.parseInline(tokens);
        if (tokens.length === 1 && tokens[0].type === 'image') return inner;
        if (/^\*\*(Real |Expected )?[Oo]utput\b/.test(raw)) return `<p class="out">${inner}</p>\n`;
        const hit = CALLOUTS.find(([re]) => re.test(raw));
        if (hit) return `<p class="note ${hit[1]}">${inner}</p>\n`;
        if (/(:|:\*\*|^\*\*Example\*\*)\s*$/.test(raw.trim())) return `<p class="label">${inner}</p>\n`;
        return `<p>${inner}</p>\n`;
      },
      code({ text, lang = '' }) {
        const [name, ...rest] = lang.split(' ');
        if (name === 'mermaid') return `<div class="mermaid">${esc(text)}</div>\n`;
        if (name === 'split') {
          const [left, right = ''] = text.split(/^=====$/m);
          return `<div class="split"><pre class="code"><code>${highlight(left.replace(/\n$/, ''), 'python')}</code></pre><pre class="result"><code>${esc(right.replace(/^\n/, ''))}</code></pre></div>\n`;
        }
        const keep = text.split('\n').length <= 18 ? ' keep' : '';
        const file = rest.length ? `<div class="file">${esc(rest.join(' '))}</div>` : '';
        const label = NAMES[name] ? `<span class="lang">${NAMES[name]}</span>` : '';
        return `${file}<pre class="${NAMES[name] ? 'code' : name === 'text' ? 'result' : 'plain'}${keep}">${label}<code>${highlight(text, name)}</code></pre>\n`;
      },
      image({ href, text }) {
        const file = resolve(dirname(doc.src), doc.compact ? '..' : '.', href);
        const inches = readFileSync(file).readUInt32BE(16) / 209; // the size the Word version used
        return `<figure><img style="width:${inches.toFixed(2)}in" src="${pathToFileURL(file).href}" alt="${esc(text)}"></figure>\n`;
      },
      link({ href, tokens }) {
        const inner = this.parser.parseInline(tokens);
        return /^https?:/.test(href) ? `<a href="${href}">${inner}</a>` : inner;
      },
    },
  });
  let body = marked.parse(oneParagraphPerLine(md));
  // A chapter that opens a part stays on the part's page.
  body = body.replace(/(<\/h1>\s*(?:<p[^>]*>(?:(?!<\/p>)[\s\S])*<\/p>\s*)?<h2 )/g, '$1class="follow" ');
  // A two-line introduction shares the page with the first part.
  const first = body.indexOf('<h2 ');
  if (first > 0 && body.slice(0, first).replace(/<[^>]+>/g, '').trim().length < 300) {
    body = body.slice(0, first) + '<h2 class="follow" ' + body.slice(first + 4).replace(/^class="follow" /, '');
  }
  return { title, blurb, body, headings };
}

function page(doc, d, pages) {
  const items = d.headings.filter(h => h.depth <= doc.depth);
  const list = `<ul>${items.map(t =>
    `<li class="l${t.depth}"><a href="#${t.id}"><span class="t">${t.html}</span><span class="dots"></span><span class="n">${pages[t.id] ?? '000'}</span></a></li>`).join('')}</ul>`;
  const toc = `<nav class="toc${items.length > 22 ? ' cols2' : ''}${doc.depth === 3 ? ' deep' : ''}"><div class="toc-title">Contents</div>${list}</nav>`;
  const vars = `--accent:${doc.color};--dark:${doc.dark}`;
  if (doc.compact) {
    // Keep the introduction above the short contents list.
    const cut = d.body.indexOf('<h2');
    const intro = d.body.slice(0, cut).replace(/<p>Everything on a few pages[^<]*<\/p>/, '');
    return `<section class="doc compact" style="${vars}"><header class="banner"><h1>${d.title}</h1><p>${d.blurb}</p></header>${intro}${toc.replace('class="toc', 'class="toc cols2')}${d.body.slice(cut)}</section>`;
  }
  return `<section class="doc ${doc.brk ? 'break' + doc.brk : ''}" style="${vars}">
<section class="cover"><div class="kicker">${doc.kicker ?? esc(NOTE.name)}</div><h1>${d.title}</h1><p class="blurb">${d.blurb}</p>
<div class="foot"><span>${esc(NOTE.name)} Notes</span><span>${esc(NOTE.versions)}</span></div></section>
${toc}${d.body}</section>`;
}

// Page number of every link target in a PDF, keyed by anchor id.
async function pageNumbers(buf) {
  const pdf = await PDFDocument.load(buf, { updateMetadata: false });
  const index = new Map(pdf.getPages().map((p, i) => [p.ref.toString(), i + 1]));
  const dests = pdf.catalog.lookupMaybe(PDFName.of('Dests'), PDFDict);
  const out = {};
  for (const [key, value] of dests?.entries() ?? []) {
    out[key.decodeText()] = index.get(pdf.context.lookup(value, PDFArray).get(0).toString());
  }
  return out;
}

async function print(context, doc) {
  const name = basename(doc.out, '.pdf');
  const d = render(doc);
  const running = doc.kicker ? `${doc.kicker}: ${d.title}` : d.title;
  const rules = `@page {
  @top-left { content: ${JSON.stringify(running)}; color: ${doc.color}; }
  @top-right { content: ${JSON.stringify(NOTE.name + " Notes")}; }
  @bottom-right { content: counter(page); background: ${doc.color}; }
}`;
  const tmp = join(here, `.tmp-${name}.html`);
  const tab = await context.newPage();
  let pages = {}, buf, problems = [];
  // Two passes: the first finds where each heading lands, the second prints those numbers.
  for (let pass = 0; pass < 2; pass++) {
    writeFileSync(tmp, `<!doctype html><html lang="en"><head><meta charset="utf-8"><title>${esc(running)}</title><style>${CSS}\n${rules}</style></head><body>${page(doc, d, pages)}</body></html>`);
    await tab.goto(pathToFileURL(tmp).href, { waitUntil: 'load', timeout: 0 });
    await tab.addScriptTag({ path: MERMAID });
    problems = await tab.evaluate(async accent => {
      await document.fonts.ready;
      const bad = [];
      mermaid.initialize({ startOnLoad: false, theme: 'base', themeVariables: {
        primaryColor: '#e8eefc', primaryBorderColor: accent, primaryTextColor: '#1a2233',
        lineColor: '#4b5563', secondaryColor: '#e7f6ec', tertiaryColor: '#f8fafc',
        fontFamily: 'Segoe UI', fontSize: '14px' } });
      let n = 0;
      for (const d of document.querySelectorAll('div.mermaid')) {
        const code = d.textContent;
        try { d.innerHTML = (await mermaid.render('m' + ++n, code)).svg; }
        catch (e) { bad.push('diagram failed: ' + code.slice(0, 80)); continue; }
        const svg = d.querySelector('svg'), box = svg.viewBox.baseVal;
        const scale = Math.min(.9, 672 / box.width, 540 / box.height);
        svg.style.maxWidth = 'none';
        svg.setAttribute('width', box.width * scale);
        svg.setAttribute('height', box.height * scale);
      }
      for (const i of document.images) if (!i.complete || !i.naturalWidth) bad.push('missing image ' + i.src);
      for (const el of document.querySelectorAll('pre, table')) if (el.scrollWidth > el.clientWidth + 2) bad.push('too wide: ' + el.textContent.slice(0, 80));
      return bad;
    }, doc.color);
    buf = await tab.pdf({ preferCSSPageSize: true, printBackground: true, outline: true, tagged: true });
    pages = await pageNumbers(buf);
  }
  for (const h of d.headings) if (h.depth <= doc.depth && !pages[h.id]) problems.push('no page number: ' + h.html);
  await tab.close();
  rmSync(tmp);
  try { writeFileSync(doc.out, buf); }
  catch (e) { problems.push(`could not write (is it open in a PDF viewer?): ${e.message}`); }
  for (const p of problems) console.error(`[${name}] ${p}`);
  console.log('built', name);
  return problems.length;
}

const only = process.argv.slice(2);
const browser = await chromium.launch({ channel: 'chrome', args: ['--allow-file-access-from-files'] });
const context = await browser.newContext({ viewport: { width: 702, height: 1000 } });
const queue = DOCS.filter(d => !only.length || only.some(o => d.out.includes(o)));
let problems = 0;
await Promise.all(Array.from({ length: 4 }, async () => {
  for (let doc; (doc = queue.shift());) {
    try { problems += await print(context, doc); }
    catch (e) { problems++; console.error(`[${basename(doc.out)}] ${e.message}`); }
  }
}));
await browser.close();
process.exit(problems ? 1 : 0);
