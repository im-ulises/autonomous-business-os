import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, existsSync, readdirSync } from "node:fs";
import { resolve, dirname, relative } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../", import.meta.url));
const forbidden = new Set(["lib/demo.ts","lib/bosur-plan.ts","lib/bosur-review.ts","lib/public-sample-docs.ts","app/components/OperatingConsole.tsx"]);
function files(dir) {
  return readdirSync(dir,{withFileTypes:true}).flatMap(e=>e.isDirectory()?files(resolve(dir,e.name)):[resolve(dir,e.name)]);
}
function visit(file, seen) {
  if(seen.has(file))return;
  seen.add(file);
  assert(!forbidden.has(relative(root,file).replaceAll("\\","/")), "Legacy data reachable from public route: "+relative(root,file));
  const source=readFileSync(file,"utf8");
  const imports=source.matchAll(/(?:\bfrom\s*|\bimport\s*\(\s*|\bimport\s*)["']([^"']+)["']/g);
  for(const [,specifier] of imports){
    if(!specifier.startsWith(".")&&!specifier.startsWith("@/"))continue;
    const base=specifier.startsWith("@/")?resolve(root,specifier.slice(2)):resolve(dirname(file),specifier);
    const target=[base+".ts",base+".tsx",base+".js",base+".mjs",resolve(base,"index.ts"),resolve(base,"index.tsx")].find(existsSync);
    if(target)visit(target,seen);
    else assert(specifier.endsWith(".css"),"Unresolved local runtime import: "+specifier);
  }
}
test("public route dependency graph excludes legacy and customer-specific seed modules",()=>{
  const entries=files(resolve(root,"app")).filter(f=>/(?:page|layout|route)\.tsx?$/.test(f));
  assert(entries.length>=5);
  for(const entry of entries)visit(entry,new Set());
});
test("legacy public surfaces fail closed without configuration",()=>{
  const demo=readFileSync(resolve(root,"app/demo/page.tsx"),"utf8");
  assert.match(demo,/notFound\(\)/);
  assert.doesNotMatch(demo,/process\.env|OperatingConsole/);
  for(const route of ["app/api/docs/route.ts","app/api/crobi/status/route.ts"]){
    const src=readFileSync(resolve(root,route),"utf8");
    assert.match(src,/status:\s*404/);
    assert.match(src,/no-store/);
    assert.doesNotMatch(src,/fetch\(|process\.env|publicSampleDocs/);
  }
});
