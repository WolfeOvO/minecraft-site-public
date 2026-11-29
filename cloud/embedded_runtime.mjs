// Execute shipped Spectrollay JavaScript against run-private files only.
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';

const site=path.resolve(process.argv[2]);
const scenarios=[
  ['bedrock-directory','download_index_main.js','/spectrollay/download/bedrock/','bedrock_main.json'],
  ['education-directory','download_index_main.js','/spectrollay/download/education/','education_main.json'],
  ['bedrock-versions','download_index_version.js','/spectrollay/download/bedrock/versions.html?version=1.21&platform=android','bedrock_versions.json'],
  ['community-data','data_driven.js','/spectrollay/index.html','donors.json','reciprocal_links.json']
];
const results=[];
for(const [name,script,page,...expected]of scenarios){
  const requests=[],failures=[];
  const onRejection=error=>failures.push(String(error?.message||error));
  process.on('unhandledRejection',onRejection);
  const element=()=>({innerHTML:'',style:{},appendChild(){},setAttribute(){},getAttribute(){return '';},querySelectorAll(){return [];}});
  const pageURL=new URL(page,'https://mc.wolfeovo.top');
  const context={URL,URLSearchParams,Intl,console,
    window:{location:pageURL},
    document:{querySelector:element,getElementById:element,querySelectorAll:()=>[],createElement:element,addEventListener(){}},
    localStorage:{getItem:()=>null},setTimeout(){},setInterval(){return 0;},clearInterval(){},
    mainHandleScroll(){},replaceLoadingImages(){},jumpToPage(){},ifNavigating(){},
    logManager:{log(message,level){if(level==='error')failures.push(String(message));}},
    fetch(value){
      const url=new URL(value,pageURL);
      let rel=decodeURIComponent(url.pathname).replace(/^\//,'').replace(/^gamelib\/minecraft\/(spectrollay|bbk)(\/|$)/,'$1$2');
      const target=path.resolve(site,rel);
      const present=target.startsWith(site+path.sep)&&fs.existsSync(target)&&fs.statSync(target).isFile();
      const request={url:url.pathname,present,consumed:false};
      requests.push(request);
      if(!present){failures.push('Missing fetch target: '+url.pathname);return Promise.reject(new Error('missing input'));}
      // Complete the actual response so the shipped async parser and version
      // traversal execute. DOM stubs are not a full browser-rendering test.
      const body=fs.readFileSync(target,'utf8');
      return Promise.resolve({ok:true,status:200,text:async()=>{request.consumed=true;return body;}});
    }
  };
  try{vm.runInNewContext(fs.readFileSync(path.join(site,'spectrollay/javascript',script),'utf8'),context,{timeout:1000});}
  catch(error){failures.push(error.message);}
  // Local reads and response.text resolve immediately. Yield through event-loop
  // turns to drain their continuation chains and observe unhandled rejections.
  await new Promise(resolve=>setImmediate(resolve));
  await new Promise(resolve=>setImmediate(resolve));
  process.removeListener('unhandledRejection',onRejection);
  for(const filename of expected){
    if(!requests.some(row=>row.url.endsWith('/'+filename)&&row.present&&row.consumed))failures.push('Expected actual fetch consumption not verified: '+filename);
  }
  results.push({name,success:failures.length===0,requests,failures});
}
const report={success:results.every(row=>row.success),scope:'real shipped JS response consumption, JSON parsing and async data traversal with DOM stubs; no full browser rendering, network, downloads or count writes',rows:results};
console.log(JSON.stringify(report));
if(!report.success)process.exitCode=1;
