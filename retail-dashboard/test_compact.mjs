import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
const html=fs.readFileSync("dashboard_compact.html","utf8");
const script=html.split("<script>")[1].split("</script>")[0];
const elements=new Map();
function make(id){return {id,value:id==="period"?"2026":"all",innerHTML:"",textContent:"",handlers:{},addEventListener(e,fn){this.handlers[e]=fn},querySelectorAll(){return []}}}
const document={getElementById(id){if(!elements.has(id))elements.set(id,make(id));return elements.get(id)}};
const context=vm.createContext({document,Intl,Math,console,assert});
vm.runInContext(script+`
for(const year of ['2025','2026','all'])for(const category of ['all','Электроника','Дом и сад','Одежда','Спорт'])for(const channel of ['all','Сайт','Маркетплейсы','Розница']){
  $('period').value=year;$('category').value=category;$('channel').value=channel;render();
  const expected=raw.filter(r=>(year==='all'||String(Math.floor(r[0]/100))===year)&&(category==='all'||r[1]===category)&&(channel==='all'||r[2]===channel));
  const revenue=expected.reduce((a,r)=>a+r[4],0),orders=expected.reduce((a,r)=>a+r[3],0),profit=expected.reduce((a,r)=>a+r[5],0);
  assert.match($('kpis').innerHTML,new RegExp('data-kpi="rev" data-value="'+revenue+'"'));
  assert.match($('kpis').innerHTML,new RegExp('data-kpi="orders" data-value="'+orders+'"'));
  assert.match($('kpis').innerHTML,new RegExp('data-kpi="profit" data-value="'+profit+'"'));
  assert.equal(group(expected,0).reduce((a,r)=>a+r.rev,0),revenue);
  assert.equal(group(expected,1).reduce((a,r)=>a+r.rev,0),revenue);
  assert.equal(group(expected,2).reduce((a,r)=>a+r.rev,0),revenue);
  assert.ok($('trend').innerHTML.includes('<polyline'));
  assert.ok($('categories').innerHTML.includes('<rect class="mark"'));
}
$('reset').handlers.click();
assert.equal($('period').value,'2026');assert.equal($('category').value,'all');assert.equal($('channel').value,'all');
assert.match($('kpis').innerHTML,/data-kpi="rev" data-value="77242145"/);
console.log("PASS: 60 combinations, 3 aggregate reconciliations each, KPI DOM updates, non-empty charts and reset handler");
`,context);
