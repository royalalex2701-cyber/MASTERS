/* Offline interaction smoke test: no browser, no network or annotation writes. */
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('assert');
const source = fs.readFileSync(path.join(__dirname,'页面视觉聚类说明.html'),'utf8');
const script = source.match(/<script>([\s\S]*?)<\/script>/)[1];
const elems = {cut:{value:'2'},boundary:{checked:false},mask:{checked:false},groups:{innerHTML:''}};
for (const e of Object.values(elems)) e.addEventListener = () => {};
const ctx = {document:{getElementById:id=>elems[id]}};
vm.createContext(ctx);
vm.runInContext(script,ctx);
const count = () => elems.groups.innerHTML.split('class="card"').length-1;
assert.strictEqual(count(),182);
for (let k=2;k<=12;k++) {
  elems.cut.value=String(k);vm.runInContext('show()',ctx);assert.strictEqual(count(),182);
}
elems.boundary.checked=true;
vm.runInContext('show()',ctx);
const expected=vm.runInContext('pages.filter(p=>p.silhouette<=.05).length',ctx);
assert.strictEqual(count(),expected);
elems.mask.checked=true;
vm.runInContext('show()',ctx);
assert(elems.groups.innerHTML.includes('feature_masks/'));
assert.strictEqual(vm.runInContext('esc(String.fromCharCode(34,60,62,38,39))',ctx),'&quot;&lt;&gt;&amp;&#39;');
console.log(JSON.stringify({status:'BROWSER_SCRIPT_SMOKE_PASS',pages:182,cuts_checked:11,boundary_pages:expected,
                           mask_toggle:true,html_escaping:true,real_browser_render_tested:false}));
