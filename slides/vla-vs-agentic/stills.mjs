// Stills with one bundle. Run from this folder (after npm i):  node <dir>/stills.mjs <Vla|Agentic|Slide> <scale> <outdir> <seconds...>
import { createRequire } from 'node:module';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
const here = path.dirname(fileURLToPath(import.meta.url));
const require = createRequire(path.join(process.cwd(), 'package.json'));
const { bundle } = require('@remotion/bundler');
const { renderStill, selectComposition, openBrowser } = require('@remotion/renderer');
const [id, scale, out, ...secs] = process.argv.slice(2);
fs.mkdirSync(out, { recursive: true });
const serveUrl = await bundle({ entryPoint: path.join(here, 'src/index.tsx'), publicDir: here,
  webpackOverride: (c) => ({ ...c, resolve: { ...c.resolve, modules: [path.join(process.cwd(), 'node_modules'), 'node_modules'] } }) });
const chromiumOptions = { gl: 'angle' };
const browser = await openBrowser('chrome', { chromiumOptions });
const composition = await selectComposition({ serveUrl, id, puppeteerInstance: browser, chromiumOptions });
for (const sec of secs) {
  const frame = Math.min(composition.durationInFrames - 1, Math.round(Number(sec) * composition.fps));
  await renderStill({ composition, serveUrl, output: path.join(out, `${id}_t${Number(sec).toFixed(2).padStart(5, '0')}.png`), frame, scale: Number(scale), puppeteerInstance: browser, chromiumOptions, imageFormat: 'png' });
}
await browser.close({ silent: true });
console.log('stills:', id, secs.length);
process.exit(0);
