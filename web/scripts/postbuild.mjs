// Accessibility fixes Framework 1.13 has no option for (PLAN 10.6):
// * <html> gets lang="en" (screen readers pick the right voice),
// * the viewport tag drops maximum-scale=1 so phone users can pinch-zoom.
import {readdirSync, readFileSync, writeFileSync} from "node:fs";
import {join} from "node:path";

const dist = new URL("../dist/", import.meta.url).pathname.replace(/^\/([A-Za-z]:)/, "$1");
let n = 0;
for (const f of readdirSync(dist).filter((f) => f.endsWith(".html"))) {
  const p = join(dist, f);
  const s = readFileSync(p, "utf8");
  const t = s.replace("<html>", '<html lang="en">').replace(", maximum-scale=1", "");
  if (t !== s) writeFileSync(p, t), n++;
}
console.log(`postbuild: ${n} page(s) fixed`);
