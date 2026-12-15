// Renders scene3d/index.html frame by frame in headless Chrome.
// MODE file: "stills 0.3,2.5,..." -> JPEG stills; "full 10" -> out/scene.mp4 (30 fps, N seconds)
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { spawn } from 'node:child_process';
import { chromium } from 'playwright-core';

const ROOT = path.resolve(path.dirname(new URL(import.meta.url).pathname), '..');
const OUT = path.join(ROOT, 'scene3d', 'out');
fs.mkdirSync(OUT, { recursive: true });
const TYPES = { '.html': 'text/html', '.js': 'text/javascript', '.mjs': 'text/javascript', '.ttf': 'font/ttf', '.json': 'application/json' };
const server = http.createServer((req, res) => {
  const p = path.join(ROOT, decodeURIComponent(req.url.split('?')[0]));
  if (!p.startsWith(ROOT) || !fs.existsSync(p) || fs.statSync(p).isDirectory()) { res.writeHead(404); return res.end(); }
  res.writeHead(200, { 'Content-Type': TYPES[path.extname(p)] || 'application/octet-stream' }); fs.createReadStream(p).pipe(res);
}).listen(0);
const port = server.address().port;

const [mode, arg] = fs.readFileSync(path.join(ROOT, 'scene3d', 'MODE'), 'utf8').trim().split(/\s+/);
const browser = await chromium.launch({
  executablePath: process.env.CHROME || '/usr/bin/google-chrome',
  args: ['--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--ignore-gpu-blocklist', '--enable-webgl'],
});
const page = await browser.newPage({ viewport: { width: 1080, height: 1920 } });
page.on('console', m => console.log('page:', m.text()));
page.on('pageerror', e => { console.error('PAGE ERROR', e); process.exit(1); });
await page.goto(`http://localhost:${port}/scene3d/index.html`);
await page.waitForFunction('window.READY === true', null, { timeout: 180000 });

const frame = async t => Buffer.from((await page.evaluate(t => window.renderAt(t), t)).split(',')[1], 'base64');
const t0 = Date.now();
if (mode === 'stills') {
  for (const t of arg.split(',').map(Number)) { fs.writeFileSync(path.join(OUT, `still_${t.toFixed(2)}.jpg`), await frame(t)); console.log('still', t, ((Date.now() - t0) / 1000).toFixed(1) + 's'); }
} else {
  const secs = Number(arg || 10), n = Math.round(secs * 30);
  const ff = spawn('ffmpeg', ['-loglevel', 'error', '-y', '-f', 'image2pipe', '-framerate', '30', '-c:v', 'mjpeg', '-i', '-', '-c:v', 'libx264', '-preset', 'slow', '-crf', '17', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', path.join(OUT, 'scene.tmp.mp4')], { stdio: ['pipe', 'inherit', 'inherit'] });
  for (let i = 0; i < n; i++) {
    const buf = await frame(i / 30);
    if (!ff.stdin.write(buf)) await new Promise(r => ff.stdin.once('drain', r));
    if (i % 30 === 0) console.log('frame', i, '/', n, ((Date.now() - t0) / 1000).toFixed(0) + 's');
  }
  ff.stdin.end(); await new Promise(r => ff.on('close', r));
  fs.renameSync(path.join(OUT, 'scene.tmp.mp4'), path.join(OUT, 'scene.mp4'));
}
await browser.close(); server.close();
console.log('done in', ((Date.now() - t0) / 1000).toFixed(0), 's');
