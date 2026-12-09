// SlideSync preview driver for Node.js Playwright (used by slidesync/preview.py when Python's Playwright is
// missing, e.g. in a sandbox that only has the Node package).
//
//   node preview.cjs job.json
//
// job.json: {html_file, csp, origin, runtime: {"runtime.js": path, "runtime.css": path}, folder, size: [W, H],
// scale, shots: [{t, path}]}. Prints one JSON line: {report, missing, errors} or {unavailable: "why"}.
'use strict';
const fs = require('fs');
const path = require('path');

function load() {
  for (const name of ['playwright', 'playwright-core', '@playwright/test']) {
    try {
      const m = require(name);
      if (m && m.chromium) return m;
    } catch (e) { /* try the next one */ }
  }
  return null;
}

const MIME = { '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.gif': 'image/gif', '.svg': 'image/svg+xml',
  '.webp': 'image/webp', '.css': 'text/css', '.woff2': 'font/woff2', '.woff': 'font/woff', '.ttf': 'font/ttf', '.otf': 'font/otf' };

async function main() {
  const job = JSON.parse(fs.readFileSync(process.argv[2], 'utf8'));
  const pw = load();
  if (!pw) return { unavailable: 'no Node Playwright package (playwright, playwright-core or @playwright/test)' };
  const args = ['--font-render-hinting=none', '--hide-scrollbars', '--disable-lcd-text', '--force-color-profile=srgb'];
  let browser = null;
  const why = [];
  for (const opts of [{}, { channel: 'chrome' }, { channel: 'msedge' }]) {
    try { browser = await pw.chromium.launch({ args, ...opts }); break; } catch (e) { why.push(String(e.message || e).split('\n')[0].slice(0, 160)); }
  }
  if (!browser) return { unavailable: 'no browser: ' + why[0] };
  try {
    const [W, H] = job.size;
    const page = await browser.newPage({ viewport: { width: W, height: H }, deviceScaleFactor: job.scale });
    const errors = [];
    page.on('pageerror', (e) => errors.push(String(e)));
    const html = fs.readFileSync(job.html_file);
    const root = path.resolve(job.folder);
    await page.route('**/*', async (r) => {
      const url = r.request().url();
      if (!url.startsWith(job.origin)) return r.abort();
      const rel = url.slice(job.origin.length).split('?')[0].split('#')[0];
      if (rel === '') return r.fulfill({ body: html, contentType: 'text/html; charset=utf-8', headers: { 'Content-Security-Policy': job.csp } });
      if (rel.startsWith('_ss/')) {
        const p = job.runtime[rel.slice(4)];
        if (!p) return r.abort();
        return r.fulfill({ body: fs.readFileSync(p), contentType: rel.endsWith('.css') ? 'text/css' : 'text/javascript' });
      }
      const p = path.resolve(root, decodeURIComponent(rel));
      if (!p.startsWith(root + path.sep) || p.split(path.sep).includes('.slidesync') || !fs.existsSync(p) || !fs.statSync(p).isFile()) return r.abort();
      return r.fulfill({ body: fs.readFileSync(p), contentType: MIME[path.extname(p).toLowerCase()] || 'application/octet-stream' });
    });
    await page.goto(job.origin, { waitUntil: 'load' });
    await page.evaluate('slidesync.ready');
    const [report, missing] = await page.evaluate('[slidesync.layoutReport(), slidesync.missingSlides()]');
    for (const s of job.shots) {
      await page.evaluate((t) => slidesync.seek(t), s.t);
      await page.screenshot({ path: s.path });
    }
    return { report, missing, errors };
  } finally {
    await browser.close();
  }
}

main().then((r) => console.log(JSON.stringify(r)), (e) => console.log(JSON.stringify({ unavailable: 'Node driver failed: ' + String(e.message || e).split('\n')[0].slice(0, 200) })));
