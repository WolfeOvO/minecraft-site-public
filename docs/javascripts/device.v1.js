/* Browser-local device facts. No telemetry or APK-ABI probing. */
(function(root){'use strict';
const missing='未提供';
function windowsVersion(version,ua){
 const major=parseInt(String(version||''),10);
 const ranges={1:'10240（1507）',2:'10586（1511）',3:'14393（1607）',4:'15063（1703）',5:'16299（1709）',6:'17134（1803）',7:'17763（1809）',8:'18362 / 18363（1903 / 1909）',10:'19041 及以上（2004 起）'};
 if(major>=13)return 'Windows 11 · 22000 及以上（Client Hints 映射范围）';
 if(ranges[major])return 'Windows 10 · '+ranges[major]+'（Client Hints 映射）';
 if(major>0)return 'Windows 10（具体构建无法映射）';
 const match=String(ua||'').match(/Windows NT\s+([\d.]+)/i);return match?({'10.0':'Windows 10 / 11（UA 无法区分）','6.3':'Windows 8.1','6.2':'Windows 8','6.1':'Windows 7'}[match[1]]||match[1]):missing;
}
function architectureEvidence(nav,hints,os){
 const samples=[['UA',String(nav.userAgent||'')],['navigator.oscpu',String(nav.oscpu||'')],['navigator.platform',String(nav.platform||'')]];
 function parse(text){
  if(/(?:^|[\s;(])WOW64(?:[\s;)]|$)/i.test(text))return ['x86','32'];
  const found=[];
  if(/arm64-v8a|\baarch64\b|\barm64\b/i.test(text))found.push(['arm64','64']);
  if(/armeabi-v7a|\barmv7[al]?\b|\barm32\b/i.test(text))found.push(['arm32','32']);
  if(/\bx86_64\b|\bamd64\b|Win64\s*;\s*x64|\bx64\b/i.test(text))found.push(['x86_64','64']);
  if(/(?:^|[\s;(])(?:i[3-6]86|x86)(?:[\s;)]|$)/i.test(text)&&!found.some(x=>x[0]==='x86_64'))found.push(['x86','32']);
  if(found.length>1)return ['conflict',missing];
  if(found.length)return found[0];
  if(/\barmv8l\b/i.test(text))return ['armv8l',missing];
  return null;
 }
 const signals=samples.map(([source,text])=>{const value=parse(text);return value?{source,family:value[0],bits:value[1]}:null;}).filter(Boolean);
 const evidence={architecture:missing,bitness:hints.bitness||missing,architectureSource:missing,architectureConfidence:'未确认',architectureConflict:false,supportedAbis:'未验证'};
 const a=String(hints.architecture||'').toLowerCase(),bits=String(hints.bitness||'');
 const hinted=a==='arm'?(bits==='64'?'arm64':bits==='32'?'arm32':'arm'):a==='x86'?(bits==='64'?'x86_64':bits==='32'?'x86':'x86-unknown'):a;
 const families=[...new Set(signals.filter(x=>x.family!=='armv8l').map(x=>x.family))];
 let family;
 if(hinted){family=hinted;evidence.architectureSource='Client Hints';evidence.bitness=bits||missing;evidence.architectureConfidence='浏览器报告';evidence.architectureConflict=signals.some(x=>x.family!==hinted&&x.family!=='armv8l');}
 else if(families.length>1||families.includes('conflict')){family='conflict';evidence.architectureSource=signals.map(x=>x.source).join(' / ');evidence.architectureConflict=true;}
 else if(signals.length){const selected=signals.find(x=>x.family!=='armv8l')||signals[0];family=selected.family;evidence.bitness=selected.bits;evidence.architectureSource=signals.filter(x=>x.family===family).map(x=>x.source).join(' / ');evidence.architectureConfidence='依据明确标记推断';}
 const android=os==='Android';
 evidence.architecture=({arm64:android?'arm64-v8a':'ARM64',arm32:android?'armeabi-v7a':'ARM32',arm:'ARM（位数未提供）',x86_64:'x86_64',x86:'x86','x86-unknown':'x86（位数未提供）',armv8l:'ARMv8（无法确认 APK ABI）',conflict:'浏览器信息冲突'})[family]||family||missing;
 return evidence;
}
function inspect(nav={},hints={}){
 const ua=String(nav.userAgent||''),platform=String(hints.platform||(nav.userAgentData||{}).platform||nav.platform||'');
 const result={os:'未识别',osVersion:missing,deviceType:'桌面 / 其他（根据浏览器标识）',model:hints.model||missing,architecture:missing,bitness:hints.bitness||missing,androidApi:'不适用',browser:missing,browserVersion:missing,wow64:typeof hints.wow64==='boolean'?(hints.wow64?'是（浏览器报告）':'否（浏览器报告）'):missing};
 let match;
 if(/Android/i.test(platform+' '+ua)){
  result.os='Android';match=ua.match(/Android\s+([\d.]+)/i);result.osVersion=hints.platformVersion||(match?match[1]:missing);
  if(!hints.platformVersion&&/Android 10; K(?:[;)])/i.test(ua))result.osVersion='浏览器已隐藏';
  result.deviceType=/Mobile/i.test(ua)?'手机（根据浏览器标识）':'平板 / Android 设备（推断）';
  const api={'5':21,'6':23,'7':24,'8':26,'9':28,'10':29,'11':30,'12':31,'13':33,'14':34,'15':35,'16':36};
  const release=result.osVersion.match(/^(\d+)(?:\.(\d+))?/);
  if(release&&api[release[1]]){let n=api[release[1]];if(release[1]==='7'&&release[2]==='1')n=25;if(release[1]==='8'&&release[2]==='1')n=27;result.androidApi=String(n)+'（按系统版本推断）';}else result.androidApi=missing;
 }else if(/iPhone|iPad|iPod/i.test(ua)||(/Mac/i.test(platform)&&Number(nav.maxTouchPoints)>1)){
  const ipad=/iPad/i.test(ua)||(/Mac/i.test(platform)&&Number(nav.maxTouchPoints)>1);
  result.os=ipad?(/iPad/i.test(ua)?'iPadOS':'iPadOS（推断）'):'iOS';match=ua.match(/(?:CPU(?: iPhone)? OS|iPhone OS)\s+([\d_]+)/i);result.osVersion=match?match[1].replace(/_/g,'.'):missing;result.deviceType=ipad?'平板（根据浏览器标识）':'手机（根据浏览器标识）';
 }else if(/Windows|Win32|Win64/i.test(platform+' '+ua)){
  result.os='Windows';
  result.osVersion=windowsVersion(hints.platformVersion,ua);
 }else if(/CrOS/i.test(ua)){result.os='ChromeOS';result.osVersion=hints.platformVersion||missing;}
 else if(/Mac/i.test(platform+' '+ua)){result.os='macOS';match=ua.match(/Mac OS X\s*([\d_]+)/);result.osVersion=hints.platformVersion||(match?match[1].replace(/_/g,'.')+'（UA 报告，可能缩减）':missing);}
 else if(/Linux/i.test(platform+' '+ua)){result.os='Linux';result.osVersion=hints.platformVersion||missing;}
 Object.assign(result,architectureEvidence(nav,hints,result.os));
 result.platformVersion=hints.platformVersion||missing;
 if(/WOW64/i.test(ua)&&result.wow64===missing)result.wow64='是（UA 报告）';
 if(result.os==='Android'&&result.model===missing&&!/Android 10; K(?:[;)])/i.test(ua)){
  const model=ua.match(/Android\s+[\d.]+;\s*(?:[a-z]{2}[-_][a-z]{2};\s*)?([^;)]+?)(?:\s+Build\/[^;)]*)?[;)]/i);
  if(model&&!/^(?:Mobile|Tablet|K|wv|arm|arm64|aarch64)$/i.test(model[1].trim()))result.model=model[1].trim()+'（UA 报告）';
 }
 const brands=(hints.fullVersionList||hints.brands||[]).filter(b=>b.brand&&!/Not.?A|Not_A|Not;A/i.test(b.brand));
 const brand=brands.find(b=>!/Chromium/i.test(b.brand))||brands[0];
 if(brand){result.browser=brand.brand;result.browserVersion=brand.version||missing;}
 else{const patterns=[['Microsoft Edge',/Edg(?:A|iOS)?\/([\d.]+)/],['Firefox',/(?:Firefox|FxiOS)\/([\d.]+)/],['Opera',/OPR\/([\d.]+)/],['Chrome',/(?:Chrome|CriOS)\/([\d.]+)/],['Safari',/Version\/([\d.]+).*Safari/]];for(const [name,re] of patterns){match=ua.match(re);if(match){result.browser=name;result.browserVersion=match[1];break;}}}
 result.browserDisplay=result.browser===missing?missing:result.browser+' '+(result.browserVersion===missing?'':result.browserVersion);
 return result;
}
function profile(info){
 if(info.os==='Windows')return {name:'Windows',fields:['osVersion','architecture','bitness','browserDisplay'],labels:{osVersion:'Windows 版本',architecture:'浏览器报告架构',bitness:'浏览器报告位数',browserDisplay:'浏览器'},arches:[['x64','Windows x64'],['arm64','Windows ARM64'],['x86','Windows x86']],note:'Firefox 的 Windows NT 10.0 无法区分 Windows 10 与 11。构建范围按微软 Client Hints 契约映射，不等于读取精确补丁号；架构来自浏览器明确标记，不代表已验证真实硬件或全部兼容包。'};
 if(info.os==='Android')return {name:'Android',fields:['osVersion','model','architecture','androidApi','browserDisplay'],labels:{osVersion:'Android 版本',model:'设备型号',architecture:'浏览器报告架构',androidApi:'Android API（推断）',browserDisplay:'浏览器'},arches:[['arm64-v8a','ARM64 · arm64-v8a'],['armeabi-v7a','ARMv7 · armeabi-v7a'],['x86_64','x86_64'],['x86','x86'],['universal','通用 / 多架构']],note:'浏览器可能隐藏 Android 版本、型号和架构；“未提供”不是不支持。API 等级按版本推断，浏览器架构不等于设备支持的全部 APK ABI。'};
 if(/^iPadOS|^iOS/.test(info.os))return {name:info.os.startsWith('iPad')?'iPadOS':'iOS',fields:['deviceType','osVersion','browserDisplay'],labels:{deviceType:'设备类型',osVersion:'系统版本',browserDisplay:'浏览器'},arches:[],note:'iPhone / iPad 的具体型号、芯片及可用安装签名不能通过浏览器可靠检测；安装 IPA 仍需符合签名与系统要求。'};
 if(info.os==='macOS')return {name:'macOS',fields:['osVersion','architecture','browserDisplay'],labels:{osVersion:'macOS 版本',architecture:'浏览器报告架构',browserDisplay:'浏览器'},arches:[['arm64','Apple Silicon · ARM64'],['x64','Intel · x86_64']],note:'UA 可能缩减版本；Intel 字样不证明实际芯片，Apple Silicon / Intel 只在浏览器明确报告时识别。'};
 if(info.os==='Linux'||info.os==='ChromeOS')return {name:info.os,fields:['osVersion','architecture','browserDisplay'],labels:{osVersion:'系统版本',architecture:'浏览器报告架构',browserDisplay:'浏览器'},arches:[['x64','x86_64'],['arm64','ARM64'],['x86','x86']],note:'浏览器通常不公开发行版、内核版本或完整硬件信息；未提供的字段不推测。'};
 return {name:'当前设备',fields:['os','deviceType','browserDisplay'],labels:{os:'操作系统',deviceType:'设备类型',browserDisplay:'浏览器'},arches:[],note:'当前浏览器未提供足够信息，不能可靠判断系统或硬件；不会据此屏蔽任何下载。'};
}
async function collect(nav,{timeoutMs=1200}={}){
 let hints={};const diagnostics=[];
 try{
  const data=nav.userAgentData;
  if(data){
   try{hints=typeof data.toJSON==='function'?data.toJSON():{platform:data.platform,brands:data.brands,mobile:data.mobile};}catch(_){hints={};}
   if(typeof data.getHighEntropyValues==='function'){
    async function request(keys){
     let timer;
     try{
      const response=await Promise.race([Promise.resolve().then(()=>data.getHighEntropyValues(keys)),new Promise((_,reject)=>{timer=setTimeout(()=>reject(Error('timeout')),timeoutMs);})]);
      const selected={};for(const key of keys)if(response&&response[key]!==undefined&&response[key]!==null&&response[key]!=='')selected[key]=response[key];
      return {ok:true,values:selected};
     }catch(error){diagnostics.push({fields:keys,status:String(error&&error.message)==='timeout'?'timeout':'unavailable'});return {ok:false,values:{}};}
     finally{clearTimeout(timer);}
    }
    const coreKeys=['platform','platformVersion','architecture','bitness'];
    const core=await request(coreKeys);Object.assign(hints,core.values);
    const absent=coreKeys.filter(key=>hints[key]===undefined||hints[key]===null||hints[key]==='');
    const retried=await Promise.all(absent.map(key=>request([key])));retried.forEach(row=>Object.assign(hints,row.values));
    const optional=await Promise.all([request(['model']),request(['fullVersionList']),request(['wow64'])]);optional.forEach(row=>Object.assign(hints,row.values));
   }
  }
 }catch(_){diagnostics.push({fields:['userAgentData'],status:'unavailable'});}
 const result=inspect(nav,hints);result.detectionDiagnostics=diagnostics;return result;
}
function mount(){const panel=document.querySelector('[data-device-panel]');if(!panel||panel.dataset.mounted)return;panel.dataset.mounted='1';const nav=navigator;
 const set=(key,value)=>{const node=panel.querySelector('[data-device-field="'+key+'"]');if(node)node.textContent=value===undefined||value===null||value===''?missing:String(value);};
 const select=panel.querySelector('[data-device-arch]');
 function renderProfile(info){
  const config=profile(info),grid=panel.querySelector('[data-device-primary]');grid.replaceChildren();
  config.fields.forEach(key=>{const item=document.createElement('div'),label=document.createElement('dt'),value=document.createElement('dd');item.className='ore-device-item';label.textContent=config.labels[key];value.dataset.deviceField=key;value.textContent=info[key]||missing;item.append(label,value);grid.append(item);});
  set('platform',config.name);
  const evidence='架构依据：'+info.architectureSource+'；'+info.architectureConfidence+(info.architectureConflict?'；其他浏览器标记存在冲突':'')+'。'+(info.os==='Windows'&&info.platformVersion!==missing?' Client Hints 平台原值：'+info.platformVersion+'，映射值不是精确 winver。':'')+(info.os==='Android'?' 完整 APK ABI 列表：未验证。':'');
  set('note',config.note+' '+evidence);panel.dataset.deviceOs=config.name;
  const arch=grid.querySelector('[data-device-field=architecture]');if(arch){arch.title=evidence;arch.dataset.source=info.architectureSource;arch.dataset.confidence=info.architectureConfidence;}
  const statuses=(info.detectionDiagnostics||[]).map(row=>row.fields.join('/')+'：'+(row.status==='timeout'?'读取超时':'未获提供'));if(statuses.length)set('note',config.note+' '+evidence+' 部分字段降级：'+statuses.join('；')+'。');
  const old=select.value;select.replaceChildren();const auto=document.createElement('option');auto.value='';auto.textContent='自动 / 未指定';select.append(auto);
  config.arches.forEach(([value,label])=>{const option=document.createElement('option');option.value=value;option.textContent=label;select.append(option);});
  if([...select.options].some(option=>option.value===old))select.value=old;
  panel.querySelector('[data-device-target-control]').hidden=!config.arches.length;panel.querySelector('[data-device-field=target]').hidden=!config.arches.length;
  const wow=panel.querySelector('[data-device-field=wow64]');wow.closest('.ore-device-item').hidden=config.name!=='Windows';
  updateTarget();
 }
 function updateTarget(){set('target',select.value?'手动指定：'+select.options[select.selectedIndex].text:'未指定；不会据此屏蔽下载');}
 async function refresh(){set('status','正在读取浏览器信息…');const info=await collect(nav);renderProfile(info);set('language',(nav.languages||[nav.language]).filter(Boolean).join(' / '));set('viewport',innerWidth+' × '+innerHeight+' CSS px');set('screen',screen.width+' × '+screen.height+' CSS px · DPR '+devicePixelRatio);set('touch',nav.maxTouchPoints===undefined?missing:nav.maxTouchPoints+' 个触摸点（上限）');set('memory',nav.deviceMemory?nav.deviceMemory+' GiB（浏览器粗略值）':missing);set('cores',nav.hardwareConcurrency?nav.hardwareConcurrency+' 个逻辑线程（浏览器报告）':missing);set('wow64',info.wow64);set('ua',nav.userAgent||missing);set('status','检测完成 · 仅本机显示，不上传');}
 panel.querySelector('[data-device-refresh]').addEventListener('click',refresh);select.addEventListener('change',updateTarget);
 refresh();let timer;window.addEventListener('resize',()=>{clearTimeout(timer);timer=setTimeout(()=>set('viewport',innerWidth+' × '+innerHeight+' CSS px'),120);},{passive:true});
}
const api={inspect,profile,collect,mount};if(typeof module==='object'&&module.exports)module.exports=api;else{root.OreDevice=api;if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',mount,{once:true});else mount();}
})(typeof globalThis==='object'?globalThis:this);
