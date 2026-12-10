import { existsSync, mkdirSync, readFileSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
const root = fileURLToPath(new URL("../", import.meta.url));
mkdirSync(`${root}public`, { recursive: true });
if (!existsSync(`${root}public/assets-manifest.json`))
  execFileSync("tar", [
    "-xzf",
    `${root}assets/demo-assets.tar.gz`,
    "-C",
    `${root}public`,
  ]);
const manifest = JSON.parse(
  readFileSync(`${root}public/assets-manifest.json`, "utf8"),
);
for (const file of manifest.files) {
  if (
    file.path.includes("..") ||
    file.path.startsWith("/") ||
    !existsSync(`${root}public/${file.path}`)
  )
    throw new Error(`Missing or unsafe asset: ${file.path}`);
}
console.log(`Verified ${manifest.files.length} source assets and data files.`);
