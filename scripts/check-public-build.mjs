import { readdirSync, readFileSync, existsSync, statSync } from "node:fs";
import { resolve, relative } from "node:path";
import { fileURLToPath } from "node:url";

const root=fileURLToPath(new URL("../",import.meta.url));
// Scan actual generated bundles, including server chunks and source maps.
// Do not scan the repository source or print potentially sensitive matches.
const candidates=["dist",".next",".vinext","build",".output"];
const markers=[
  ["legacy local store","autonomous-os-simple-ui-v1"],
  ["legacy project seed","sample-bigmedia"],
  ["legacy mission seed","sample-task-1"],
  ["client-specific roadmap ID","bosur-operations-workplan-v1"],
  ["client-specific review ID","bosur-repo-audit-2026-10-30-v1"],
  ["client-specific milestone ID","bosur-m05-roles"],
  ["public sample docs identifier","business-os.docs.contract"],
];
let scanned=0,js=0;
const failures=[];
function walk(dir){
  for(const e of readdirSync(dir,{withFileTypes:true})){
    if(e.isSymbolicLink()||["node_modules","cache",".cache"].includes(e.name))continue;
    const file=resolve(dir,e.name);
    if(e.isDirectory()){walk(file);continue;}
    if(!e.isFile()||! /\.(?:[cm]?js|json|html|map|rsc|txt|css|jsx|tsx|ts)$/i.test(e.name))continue;
    const text=readFileSync(file,"utf8");
    scanned++;
    if(/\.(?:[cm]?js)$/i.test(e.name))js++;
    for(const [label,marker] of markers)if(text.includes(marker))failures.push({file:relative(root,file),label});
  }
}
for(const candidate of candidates){
  const dir=resolve(root,candidate);
  if(existsSync(dir)&&statSync(dir).isDirectory())walk(dir);
}
if(js===0)throw new Error("No compiled JavaScript found: inspect build output paths");
if(failures.length){
  for(const f of failures)console.error("Legacy marker found:",f.label,"in",f.file);
  process.exitCode=1;
}else{
  console.log("Artifact inspection passed:",scanned,"files,",js,"JavaScript bundles.");
}
