import {createRequire} from 'node:module';
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {createHash} from 'node:crypto';
import {readFile,stat,writeFile} from 'node:fs/promises';
import {resolve,relative,extname} from 'node:path';
import {performance} from 'node:perf_hooks';

const [candidatePath, explorerApp, output] = process.argv.slice(2);
const root=resolve(candidatePath);
const fromExplorer=createRequire(resolve(explorerApp,'package.json'));
const {chromium}=fromExplorer('@playwright/test');
const {default:AxeBuilder}=fromExplorer('@axe-core/playwright');
const files=new Map([['.html','text/html; charset=utf-8'],['.css','text/css; charset=utf-8'],['.svg','image/svg+xml'],['.json','application/json']]);
const rootDigest=(await readFile(resolve(root,'CHECKSUMS.sha256'),'utf8')).trimEnd().split('\n').at(-1).split(' ').at(-1);
const sha=bytes=>createHash('sha256').update(bytes).digest('hex');

const server=createServer(async (request,response)=>{
  try{
    const pathname=decodeURIComponent(new URL(request.url,'http://127.0.0.1').pathname);
    const path=resolve(root,'.'+pathname+(pathname.endsWith('/')?'index.html':''));
    if(relative(root,path).startsWith('..')||!(await stat(path)).isFile()) throw Error('Unavailable');
    const body=await readFile(path);
    response.writeHead(200,{'Content-Type':files.get(extname(path))??'application/octet-stream','Cache-Control':'no-store'});
    response.end(body);
  }catch{response.writeHead(404).end();}
});
await new Promise((done,reject)=>{server.once('error',reject);server.listen(0,'127.0.0.1',done)});
const origin='http://127.0.0.1:'+server.address().port;
const browser=await chromium.launch({headless:true});
const profiles=[
  {name:'desktop',viewport:{width:1440,height:900}},
  {name:'phone',viewport:{width:390,height:844}},
  {name:'no-script',viewport:{width:390,height:844},javaScriptEnabled:false},
  {name:'200-percent-equivalent',viewport:{width:640,height:720}},
  {name:'400-percent-equivalent',viewport:{width:320,height:640}},
  {name:'forced-colours',viewport:{width:390,height:812},forcedColors:'active'},
  {name:'reduced-motion',viewport:{width:390,height:812},reducedMotion:'reduce'},
  {name:'keyboard',viewport:{width:1440,height:900}}
];
const routeNames=['/','/accessibility.html','/catalogue-index.html','/404.html'];
const journeys=[];
try{
 for(const pathname of routeNames) for(const profile of profiles){
  const {name,...settings}=profile;
  const context=await browser.newContext({...settings,serviceWorkers:'block',reducedMotion:settings.reducedMotion??'no-preference'});
  const page=await context.newPage();
  const errors=[],external=[],pending=[];
  page.on('pageerror',err=>errors.push(String(err)));
  page.on('console',msg=>{if(['warning','error'].includes(msg.type()))errors.push(msg.text())});
  page.on('response',response=>{if(response.status()>=400)errors.push(response.status()+' '+response.url());pending.push(response)});
  await context.route('**/*',route=>{
    if(new URL(route.request().url()).origin!==origin){
      external.push(route.request().url());return route.abort();
    }
    return route.continue();
  });
  const start=performance.now();
  await page.goto(origin+pathname,{waitUntil:'load',timeout:20000});
  await page.getByRole('main').getByRole('heading',{level:1}).waitFor();
  const usableMs=Math.round(performance.now()-start);
  await page.keyboard.press('Tab');
  assert.equal(await page.locator(':focus').textContent(),'Skip to main content');
  await page.keyboard.press('Enter');
  assert.equal(new URL(page.url()).hash,'#main');
  const state=await page.evaluate(()=>({
    width:innerWidth, documentWidth:document.documentElement.scrollWidth,
    focused:document.activeElement.id, local:localStorage.length, session:sessionStorage.length
  }));
  assert.equal(state.focused,'main');
  assert.equal(state.documentWidth,state.width);
  assert.equal(state.local+state.session+(await context.cookies()).length,0);
  assert.deepEqual(external,[]);
  assert.deepEqual(errors,[]);
  const bytes=(await Promise.all(pending.map(async response=>(await response.body()).length))).reduce((a,b)=>a+b,0);
  assert.ok(bytes<128*1024,'Excessive authored-site initial transfer');
  let axe=null;
  if(name==='desktop'||name==='phone'){
    const scanned=await new AxeBuilder({page}).withTags(['wcag2a','wcag2aa','wcag21a','wcag21aa']).analyze();
    axe={violations:scanned.violations.map(({id,impact,nodes})=>({id,impact,targets:nodes.map(node=>node.target)})),
      incomplete:scanned.incomplete.map(({id,impact,nodes})=>({id,impact,targets:nodes.map(node=>node.target)}))};
  }
  if(pathname==='/'){
    const source=page.getByRole('link',{name:'Open the official Form DB page on GOV.UK'});
    assert.equal(await source.getAttribute('href'),'https://www.gov.uk/government/publications/exact-line-of-boundary-registration-db');
    assert.equal(await page.getByRole('link',{name:'question and evidence packet'}).getAttribute('href'),'ai-context.json');
  }
  journeys.push({route:pathname,profile:name,status:'passed',state,initial_bytes:bytes,request_count:pending.length,usable_ms:usableMs,axe});
  await context.close();
 }
 const critical=journeys.flatMap(row=>row.axe?.violations??[]).filter(row=>['critical','serious'].includes(row.impact));
 const incomplete=journeys.flatMap(row=>row.axe?.incomplete??[]);
 const receipt={schema:'hmlr-v040-authored-site-browser-observation.v1',candidate_root:rootDigest,
  descriptor_sha256:sha(await readFile(resolve(root,'okf-explorer.json'))),
  browser:browser.version(),status:critical.length?'failed':'observed',
  journeys,critical_or_serious:critical,incomplete};
 await writeFile(output,JSON.stringify(receipt,null,2)+'\n',{flag:'wx',mode:0o600});
 if(critical.length)process.exitCode=1;
}finally{await browser.close();await new Promise(done=>server.close(done))}
