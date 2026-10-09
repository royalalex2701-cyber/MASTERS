// Advisory syntax only, never official CDM or scoring.
const fs = require('fs'), path = require('path');
const root = path.resolve(__dirname, '..');
const katex = require(path.join(root, 'assets', 'katex.min.js'));
const pages = JSON.parse(fs.readFileSync(path.join(root,'annotations/end2end_scoring.json'),'utf8'));
const warnings=[]; let total=0;
for (const page of pages) for (const b of page.layout_dets) {
  if (b.category_type!=='equation_isolated') continue;
  total++;
  let s=b.latex.trim();
  if ((s.startsWith('\\[')&&s.endsWith('\\]'))||(s.startsWith('\\(')&&s.endsWith('\\)'))) s=s.slice(2,-2);
  else if (s.startsWith('$$')&&s.endsWith('$$')) s=s.slice(2,-2);
  else if (s.startsWith('$')&&s.endsWith('$')&&(s.match(/\$/g)||[]).length===2) s=s.slice(1,-1);
  try { katex.renderToString(s,{throwOnError:true,displayMode:true,strict:'ignore',trust:false}); }
  catch(e) { warnings.push({image_path:page.page_info.image_path,anno_id:b.anno_id,message:e.message}); }
}
console.log(JSON.stringify({scope:'Local KaTeX syntax only, not official CDM',katex_version:katex.version,total,passed:total-warnings.length,warnings,official_cdm_run:false}));
if(warnings.length) process.exitCode=1;
