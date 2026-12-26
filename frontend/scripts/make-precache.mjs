// After `vite build`: list every built file so the offline worker can save the whole app on first visit,
// and stamp the worker with a build id so phones pick up a new version (and drop the old files) after each release.
import { createHash } from "node:crypto";
import { readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { join } from "node:path";

const dist = new URL("../dist/", import.meta.url).pathname;
const walk = (dir) => readdirSync(dir).flatMap((name) => {
  const full = join(dir, name);
  return statSync(full).isDirectory() ? walk(full) : [full];
});
const files = walk(join(dist, "assets")).map((f) => "/" + f.slice(dist.length)).sort();
const id = createHash("sha256").update(files.join("\n")).digest("hex").slice(0, 10);
writeFileSync(join(dist, "precache.json"), JSON.stringify({ version: id, files }));
const sw = readFileSync(join(dist, "sw.js"), "utf8").replace('const VERSION = "v1";', `const VERSION = "${id}";`);
writeFileSync(join(dist, "sw.js"), sw);
console.log(`precache: ${files.length} files, build ${id}`);
