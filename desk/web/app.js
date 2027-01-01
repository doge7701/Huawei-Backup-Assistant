
'use strict';
const $=id=>document.getElementById(id),app=$('app'),ov=$('overlay'),fmt=n=>Number(n).toLocaleString('zh-CN'),esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function bytes(n){if(!n)return '0 B';let k=Math.min(4,Math.floor(Math.log(n)/Math.log(1024)));return (n/1024**k).toFixed(k===0?0:k<3?1:2)+' '+['B','KB','MB','GB','TB'][k]}
const keyNames={home:['备份概览','all'],photo:['照片','image'],video:['视频','movie'],audio:['录音','audio'],sms:['信息','sms'],contact:['联系人','person'],call:['通话记录','call'],modules:['应用与系统文件','folder'],file:['原始文件','file'],trash:['最近删除','trash'],preview:['仅有预览图','photo']};
const nm=k=>keyNames[k]?.[0]||k, ico=k=>keyNames[k]?.[1]||k;
const iconBtn=(id,x,t)=>`<button class="ic" id="${id}" title="${t}" aria-label="${t}">${ic(x)}</button>`;
const brand=`<div class="brand">${LOGO}<span class="brandText"><strong>华为备份助手</strong><small lang="en">Huawei Backup Assistant</small></span></div>`;
const box=i=>`<span class="tileicon ${i}">${ic(i)}</span>`;
let sources=[],source=null,session=null,view='home',mod='',counts={},page=0,list=null,items=[],layout='grid',selected=new Set(),seq=0,task=false,details=-1,picSeq=0,timer=0,queryTimer=0,opTimer=0,mode='',prevMedia=false,playing=false,issue=0,currentMediaId=null;
let filters=blank();
function blank(){return {q:'',album:'',ext:'',flag:'',start:'',end:'',order:'new'}}
const isRecord=()=>['contact','call','sms'].includes(view),isMedia=()=>['photo','video','preview','trash'].includes(view);
async function api(fn,...args){
 let r=await window.pywebview.api[fn](...args);
 if(!r?.ok){let err=new Error(r?.error||'操作没有完成，请重新尝试。');err.cancelled=r?.cancelled;throw err}
 return r.data
}
function say(msg){clearTimeout(timer);$('notice').textContent=msg;$('notice').hidden=false;timer=setTimeout(()=>$('notice').hidden=true,3800)}
function on(id,fn){if($(id))$(id).onclick=fn}
function error(e){if(!e?.cancelled)say(e?.message||'未能完成此次操作。')}
window.addEventListener('unhandledrejection',e=>{e.preventDefault();error(e.reason)});
function begin(title,delay=200){
 task=true;let token=++issue;
 $('opTitle').textContent=title;$('cancel').disabled=false;$('cancel').textContent='取消操作';
 $('prog').style.width='0';$('prog').className='wait';$('opStatus').textContent='正在准备…';
 opTimer=setTimeout(async function poll(){if(token!==issue)return;$('busy').hidden=false;
 try{let [n,t,s]=await api('status');if(token!==issue)return;$('opStatus').textContent=s+(t?'  ·  '+fmt(n)+' / '+fmt(t):'');$('prog').className=t?'':'wait';$('prog').style.width=t?Math.min(100,100*n/t)+'%':'35%'}catch{}
 if(token===issue)opTimer=setTimeout(poll,350)
 },delay)
}
function finish(){task=false;issue++;clearTimeout(opTimer);$('busy').hidden=true}
on('cancel',async()=>{$('cancel').disabled=true;$('cancel').textContent='正在取消…';await api('cancel')});
function closeModal(){
 if(mode==='detail'){picSeq++;details=-1;stopMedia()}
 ov.innerHTML='';mode='';app.inert=false
}
function dialog(title,body,kind='dialog'){
 closeModal();app.inert=true;mode=kind;ov.innerHTML=`<div class="mask"><section class="dialog" role="dialog" aria-modal="true"><div class="line"><h2>${esc(title)}</h2>${iconBtn('dismiss','x','关闭')}</div>${body}</section></div>`;
 on('dismiss',closeModal);$('dismiss').focus({preventScroll:true})
}
function help(){
 dialog('使用说明',`<h4>打开备份</h4><p>选择含 .info.json 和 files 的鸿蒙备份目录，或它的上级文件夹。当前支持已知密码的 JSON v1、加密类型 2 备份。旧版 info.xml 备份暂不支持。</p>
 <h4>预览内容</h4><p>按需读取分类，首次打开较大的图库需要等待分卷索引。HEIC 使用 JPEG 预览，DNG 颜色仅供参考。音视频预览上限为 1.5 GB，部分格式需系统已安装 FFmpeg。未能预览时仍可导出原文件。</p>
 <h4>筛选与导出</h4><p>可用日期、分组、格式和关键词缩小范围。勾选内容会跨页面和分类保留。选择“导出已选”后，可设置相册、月份、原目录等保存方式。通讯记录分类型导出 CSV。</p>
 <h4>本地隐私</h4><p>密码不保存。锁定或正常退出时清理会话缓存和临时副本。导出的文件为明文，请妥善保管。应用不会修改备份。</p>
 <div class="infoBox">华为备份助手 · Huawei Backup Assistant<br>1.0.0　·　Windows x64　·　独立开发，非华为官方产品<br>读取功能基于 Harmony Android Migrate（MIT）。</div><div class="line"><button class="link" id="license">开源许可</button><button class="btn primary" id="got">知道了</button></div>`);
 on('got',closeModal);on('license',()=>dialog('开源许可',`<p class="word" style="white-space:pre-wrap">${esc(LICENSE)}</p>`))
}
function startScreen(msg=''){
 view='start';session=null;closeModal();
 const s=source;
 app.innerHTML=`<header class="homehead line">${brand}<div class="row"><span class="badge green">${ic('safe')}本机运行</span><button class="btn subtle" id="help">${ic('help')}使用帮助</button></div></header>
 <main class="home"><div class="welcome">
 <section class="art">${ART}<h1>浏览与导出手机备份</h1><p>直接查看照片、视频、信息和应用文件<br>选好需要的内容，再导出到电脑</p></section>
 <section class="access"><h2>打开本地备份</h2><p class="muted">${s?'已找到华为手机助手备份，请输入备份密码。':'从电脑或移动硬盘选择鸿蒙备份文件夹。'}</p>
 <div class="formtop line"><span>备份目录</span><div class="row">${sources.length>1?'<button id="switch" class="link">其他备份 ('+sources.length+')</button>':''}<button class="link" id="pick">${ic('folder')}${s?'更换目录':'选择目录'}</button></div></div>
 ${s?`<div class="source"><div class="row"><div class="phonebox">${ic('phone')}</div><div class="sp"><h3 class="ell" title="${esc(s.model)}">${esc(s.model)}</h3><small>${esc(s.date.slice(0,16))}　·　约 ${bytes(s.size)}</small></div><span class="badge">${ic('lock')}加密</span></div><div class="path ell" title="${esc(s.path)}">${esc(s.path)}</div></div>`:`<button class="source emptySource" id="pickEmpty">${ic('folder')}选择备份文件夹</button>`}
 <div class="formtop"><label for="pw">备份密码</label></div><div class="pass">${ic('lock')}<input id="pw" type="password" placeholder="输入备份时设置的密码" autocomplete="off" spellcheck="false" maxlength="512">${iconBtn('eye','eye','显示或隐藏密码')}</div>
 <button id="unlock" class="btn primary" ${s?.supported?'':'disabled'}>解锁并浏览 ${ic('arrow')}</button><div id="pwTip" class="formtip ${msg||s&&!s.supported?'bad':'muted'}">${msg?esc(msg):s&&!s.supported?'该备份类型暂不支持。':ic('safe')+'密码仅用于本次解锁，不会保存。'}</div></section></div></main>
 <div class="footnote">非华为官方产品　 · 　支持鸿蒙 JSON 加密备份　 · 　只读访问原备份</div>`;
 on('help',help);on('pick',browse);on('pickEmpty',browse);on('switch',chooseBackup);
 on('eye',()=>{let p=$('pw');p.type=p.type==='password'?'text':'password';$('eye').innerHTML=ic(p.type==='password'?'eye':'eyeoff')});
 $('pw').onkeydown=e=>{if(e.key==='Enter')$('unlock').click()};on('unlock',unlock);
 if(s)$('pw').focus()
}
function chooseBackup(){
 dialog('选择备份',sources.map((s,i)=>`<button data-source="${i}" class="pick">${box('phone')}<div class="sp"><b class="ell">${esc(s.model)}</b><small>${esc(s.date)} · ${bytes(s.size)}</small><small class="ell">${esc(s.path)}</small></div>${ic('right')}</button>`).join(''));
 for(const b of ov.querySelectorAll('[data-source]'))b.onclick=()=>{source=sources[+b.dataset.source];startScreen()}
}
async function browse(){let found=await api('choose_source');if(!found?.length)return;let a=new Map([...found,...sources].map(s=>[s.path,s]));sources=[...a.values()];source=found[0];startScreen();if(found.length>1)chooseBackup()}
async function unlock(){
 const pw=$('pw');if(!source||!source.supported||task)return;
 if(!pw.value){$('pwTip').textContent='请输入备份密码。';$('pwTip').className='formtip bad';pw.focus();return}
 let pass=pw.value;pw.value='';task=true;$('unlock').disabled=true;$('unlock').textContent='正在验证…';$('pick').disabled=true;if($('switch'))$('switch').disabled=true;
 try{session=await api('unlock',source.path,pass);counts={};selected.clear();shell();home()}
 catch(e){startScreen(e.message)}finally{pass='';task=false}
}
function shell(){
 const nav=(k)=>`<button class="nav" data-go="${k}">${ic(ico(k))}${nm(k)}<span class="cnt" id="cnt-${k}"></span></button>`;
 app.innerHTML=`<div class="shell"><aside class="side">${brand}<div class="device"><span class="phonebox">${ic('phone')}</span><div class="sp"><strong class="ell" title="${esc(source.model)}">${esc(source.model)}</strong><small>${esc(source.date.slice(0,10))}</small></div></div>
 <nav class="navList">${nav('home')}<div class="nl">媒体资料</div>${session.media?nav('photo')+nav('video'):''}${session.audio?nav('audio'):''}
 <div class="nl">通讯记录</div>${session.sms?nav('sms'):''}${session.contacts?nav('contact')+nav('call'):''}
 <div class="nl">更多内容</div>${nav('modules')}${session.media?nav('trash')+nav('preview'):''}</nav>
 <div class="line lockbar"><button class="nav" id="lock">${ic('lock')}锁定备份</button>${iconBtn('help','help','使用说明')}</div></aside><main class="main" id="main"></main></div>`;
 on('help',help);on('lock',async()=>{if(task)return;if(selected.size){dialog('锁定备份？','<p>锁定将清空当前勾选和会话缓存。已导出的文件仍会保留。</p><div class="actions"><button id="no" class="btn">返回</button><button id="yes" class="btn primary">锁定</button></div>');on('no',closeModal);on('yes',lockNow)}else await lockNow()});
 for(const b of app.querySelectorAll('[data-go]'))b.onclick=()=>navigate(b.dataset.go)
}
async function lockNow(){closeModal();seq++;clearTimeout(queryTimer);await api('lock');selected.clear();items=[];list=null;filters=blank();counts={};startScreen()}
function navState(){
 for(const b of app.querySelectorAll('.nav[data-go]')){let k=b.dataset.go;b.classList.toggle('on',k===(view==='file'?'modules':view));$('cnt-'+k).textContent=k==='modules'?session.modules.length:counts[k]!=null?fmt(counts[k]):''}
}
function header(title,note=''){
 return `<header class="header"><div class="row sp"><h1 class="ell">${esc(title)}</h1><span class="count" id="amount">${esc(note)}</span></div><div class="row"><button class="link" id="review">查看已选</button><button class="btn subtle" id="clearSel">清空选择</button></div><button class="btn primary" id="export"></button></header>`
}
function updateSelect(){
 if(!$('export'))return;
 $('export').innerHTML=ic('download')+'导出已选'+(selected.size?' ('+fmt(selected.size)+')':'');$('export').disabled=!selected.size;$('clearSel').hidden=!selected.size;$('review').hidden=!selected.size;on('review',reviewSelection);
 on('export',()=>exportDialog([...selected]));on('clearSel',()=>{selected.clear();syncChecks()});navState()
}
function modRows(modules){
 return modules.map(m=>`<button class="mod" data-mod="${esc(m.key)}">${box('folder')}<div class="sp"><b class="ell">${esc(m.label)}</b><small class="ell">${esc(m.key)}</small></div><span class="badge">${m.group==='BASIC'?'基础数据':m.group==='SYSTEM'?'系统':'应用'}</span><span class="bytes">${bytes(m.size)}</span>${ic('right')}</button>`).join('')
}
function bindModules(){for(const b of app.querySelectorAll('[data-mod]'))b.onclick=()=>navigate('file',b.dataset.mod)}
function home(){
 view='home';const s=source;
 const tile=(k,desc)=>`<button data-card="${k}">${box(ico(k))}<div class="sp"><b>${nm(k)}</b><small class="ell" style="display:block">${counts[k]!=null?fmt(counts[k])+' 项':desc}</small></div>${ic('right')}</button>`;
 $('main').innerHTML=header(nm(view))+`<div class="content overview">
 <div class="stat">${ART.replace('<svg ','<svg class="artwork" ')}<div class="row"><div class="phonebox">${ic('phone')}</div><div><div class="row"><h2>${esc(s.model)}</h2><span class="badge green">${ic('safe')}已解锁</span></div><small>${esc(s.product)}　·　备份于 ${esc(s.date)}</small></div></div>
 <div class="summary"><div><small>预计备份大小</small><b>${bytes(s.size)}</b></div><div><small>可读模块</small><b>${session.modules.length} 个</b></div><div><small>备份应用版本</small><b>${esc(s.version||'未知')}</b></div></div></div>
 <div class="sectiontitle"><h2>浏览备份</h2><small>打开分类后按需读取内容</small></div><div class="quick">
 ${session.media?tile('photo','相册、HEIC 和动态照片')+tile('video','查看视频与拍摄信息'):''}${session.audio?tile('audio','录音机与通话录音'):''}${session.sms?tile('sms','短信、彩信及 RCS'):''}${session.contacts?tile('contact','姓名与联系方式')+tile('call','呼入、呼出与未接来电'):''}</div>
 <div class="sectiontitle"><h2>应用与系统文件</h2><button class="link" id="allmods">查看全部 ${session.modules.length} 个模块 ${ic('right')}</button></div>${modRows(session.modules.slice(0,4))}
 <div class="note ell" title="${esc(s.path)}">${ic('drive')}　${esc(s.path)}</div>${session.skipped?`<p class="note">另有 ${session.skipped} 个目录缺少独立清单或存在重名，暂未加载。</p>`:''}</div>`;
 for(const b of app.querySelectorAll('[data-card]'))b.onclick=()=>navigate(b.dataset.card);
 on('allmods',modules);bindModules();updateSelect()
}
function modules(){
 view='modules';$('main').innerHTML=header(nm(view),session.modules.length+' 个模块')+`<div class="content"><label class="search modsearch">${ic('search')}<input type="search" id="modQuery" placeholder="搜索应用名或包名"></label><div id="modRows">${modRows(session.modules)}</div><p class="note">${session.skipped?'另有 '+session.skipped+' 个没有独立清单或存在重名的目录，暂不支持。':'选择模块后，可检索原始文件路径。'}</p></div>`;
 $('modQuery').oninput=()=>{const q=$('modQuery').value.toLowerCase().trim();$('modRows').innerHTML=modRows(session.modules.filter(m=>(m.label+' '+m.key).toLowerCase().includes(q)))||'<p class="noData">没有找到匹配的模块</p>';bindModules()};bindModules();updateSelect()
}


function navigate(k,m=''){
 if(task)return;
 clearTimeout(queryTimer);seq++;items=[];list=null;filters=blank();mod=m;view=k;
 if(k==='home'){home();return}
 if(k==='modules'){modules();return}
 layout=isMedia()?'grid':'list';
 const title=k==='file'?session.modules.find(x=>x.key===m).label:nm(k);
 $('main').innerHTML=header(title)+`<div class="toolbar">
 ${k==='file'?'<button class="btn" id="backMods">'+ic('left')+'模块</button>':''}
 <label class="search">${ic('search')}<input type="search" id="q" placeholder="${isRecord()?'搜索姓名、号码或内容':k==='file'?'搜索文件名或完整路径':'搜索文件名、相册或日期'}" autocomplete="off"></label>
 <select id="order" aria-label="排序"><option value="new">最新优先</option><option value="old">最早优先</option><option value="name">按名称</option>${isRecord()?'':'<option value="size">从大到小</option>'}</select>
 ${isMedia()?`<div class="seg">${iconBtn('grid','all','网格')+iconBtn('list','list','列表')}</div>`:''}
 </div><div class="filters"><select id="album" aria-label="分组"><option>全部分组</option></select>${isRecord()?'':'<select id="ext" aria-label="格式"><option>全部格式</option></select>'}
 ${k==='photo'?'<select id="flag"><option value="">全部照片</option><option value="motion">动态照片</option><option value="favorite">已收藏</option></select>':''}
 <input id="start" type="date" title="开始日期" aria-label="开始日期"><span class="muted">至</span><input id="end" type="date" title="结束日期" aria-label="结束日期">
 <button class="link" id="reset">重置</button></div>
 <div class="selectline"><div class="row"><label><input type="checkbox" id="checkPage">本页全选</label><span class="spacer"></span><button class="link" id="allMatches">选择所有结果</button><button class="link" id="unmatch" hidden>取消选择此范围</button></div><span class="muted ell" id="sub"></span></div>
 <div class="resultBody" id="result"></div><div class="pagenav"><small class="sp" id="range"></small>${iconBtn('pgPrev','left','上一页')}<div class="row"><input type="number" id="pg" aria-label="页码，按回车跳转" min="1" value="1"><span id="pages">/ 1</span></div>${iconBtn('pgNext','right','下一页')}</div>`;
 on('grid',()=>{layout='grid';paint()});on('list',()=>{layout='list';paint()});on('backMods',modules);
 on('reset',()=>navigate(view,mod));
 $('q').oninput=()=>{clearTimeout(queryTimer);queryTimer=setTimeout(()=>{if(!$('q'))return;filters.q=$('q').value;load()},260)};
 for(const f of ['order','album','ext','flag','start','end'])if($(f))$(f).onchange=()=>{if($('end').value&&$('start').value>$('end').value){say('开始日期不能晚于结束日期。');$(f).value=filters[f];return}filters[f]=$(f).value;load()};
 $('checkPage').onchange=e=>choose(items.map(x=>x.id),e.target.checked);
 on('allMatches',async()=>choose(await api('ids'),true));on('unmatch',async()=>choose(await api('ids'),false));
 on('pgPrev',()=>jump(page-1));on('pgNext',()=>jump(page+1));$('pg').onkeydown=e=>{if(e.key==='Enter')jump(Math.max(0,Math.min(pages()-1,Math.floor(+$('pg').value)-1)))};
 updateSelect();load()
}
let reload=false;
async function load(){
 if(task){reload=true;return}
 reload=false;begin(view==='file'?'正在读取模块':'正在读取'+nm(view));
 let ticket=++seq;
 try{
 const data=await api('listing',view,mod,filters);
 if(ticket!==seq)return;
 list=data;page=0;items=data.page;Object.assign(counts,data.counts);
 $('amount').textContent=fmt(data.total)+' 项'+(data.count!==data.total?' / '+fmt(data.count):'');
 const choices=(node,values,label,k)=>{if(!node)return;
 let html=`<option value="">${label}</option>`+values.map(([v,n])=>`<option value="${esc(v)}" title="${esc(v)}">${esc(v)} (${fmt(n)})</option>`).join('');
 if(node.innerHTML!==html)node.innerHTML=html;node.value=filters[k]};
 choices($('album'),data.albums,view==='file'?'常用目录':isMedia()?'全部相册':'全部分组','album');
 choices($('ext'),data.types,'全部格式','ext');
 $('sub').textContent=({preview:'备份只保留了这些预览图',trash:'已与正常图库分开',sms:'彩信及 RCS 显示文本与元数据',file:'可在搜索框筛选完整路径'})[view]||(!isRecord()?'共 '+bytes(data.bytes):'按所选记录导出 CSV');
 $('allMatches').textContent='全选筛选结果 ('+fmt(data.total)+')';
 paint();navState()
 }catch(e){if(ticket===seq){items=[];list=null;empty(e.cancelled?'已取消读取':'读取失败',e.message,'重新读取',load);syncChecks()}}
 finally{finish();if(reload&&$('result'))load()}
}
function pages(){return Math.max(1,Math.ceil((list?.total||0)/48))}
async function jump(n){
 if(task||n<0||n>=pages()||!list)return false;
 const ticket=++seq;let data=await api('page',n);if(ticket!==seq)return false;
 page=n;items=data;paint();return true
}
function empty(title,note,action,fn){
 $('result').innerHTML=`<div class="noData">${ic('search')}<h3>${esc(title)}</h3><p>${esc(note)}</p><button id="again" class="btn">${action}</button></div>`;on('again',fn)
}
function choose(ids,yes){for(const id of ids)yes?selected.add(id):selected.delete(id);syncChecks()}
function syncChecks(){
 updateSelect();if(!$('checkPage'))return;
 let n=0;for(const b of $('result').querySelectorAll('[data-item]')){let yes=selected.has(b.dataset.item);b.classList.toggle('sel',yes);b.querySelector('input').checked=yes;if(yes)n++}
 const c=$('checkPage');c.checked=!!items.length&&n===items.length;c.indeterminate=n>0&&n<items.length;c.disabled=!items.length;
 $('allMatches').disabled=!items.length;$('unmatch').hidden=!selected.size||!items.length
}
function paint(){
 if(!list)return;
 if($('grid')){$('grid').classList.toggle('on',layout==='grid');$('list').classList.toggle('on',layout==='list')}
 const grid=layout==='grid',el=$('result');el.scrollTop=0;const ticket=++seq;
 $('pgPrev').disabled=page===0;$('pgNext').disabled=page+1>=pages();$('pg').max=pages();$('pg').value=page+1;$('pages').textContent='/ '+fmt(pages());
 $('range').textContent=list.total?fmt(page*48+1)+' – '+fmt(page*48+items.length)+' 项，共 '+fmt(list.total)+' 项':'暂无项目';
 if(!items.length){empty(list.count?'没有符合条件的内容':'此分类暂无可读条目',list.count?'试试其他关键词、分组或日期。':'可切换到应用与系统文件，查看模块内的原始文件。',list.count?'重置筛选':'查看所有模块',list.count?()=>navigate(view,mod):modules);syncChecks();return}
 const tick='<label><input type="checkbox" aria-label="选择此项"></label>';
 let html=grid?'<div class="tilegrid">':`<div class="fileRow head"><span style="width:23px"></span><span class="sp">${isRecord()?'标题与内容':'文件名'}</span><span class="col group">${view==='file'?'格式':'分组'}</span><span class="col">时间</span>${isRecord()?'':'<span class="col size">大小</span>'}</div>`;
 html+=items.map((it,i)=>{
 const icon=({audio:'audio',video:'movie',image:'image',text:'file',file:'file',record:ico(view)})[it.kind];
 const meta=`data-item="${it.id}" data-idx="${i}" tabindex="0" title="${esc(it.name)}"`;
 if(grid){let tag=[it.motion?'动态':'',it.fav?'★':'',['HEIC','DNG','GIF'].includes(it.ext)?it.ext:''].filter(Boolean).join(' ');
 return `<div class="pic" ${meta}>${tick}<div class="sym">${ic(icon)}<span>${esc(it.ext)}</span></div>${tag?'<span class="badge">'+tag+'</span>':''}<div class="desc ell">${esc(it.name)}</div></div>`}
 return `<div class="fileRow" ${meta}>${tick}${box(icon)}<div class="sp"><b class="ell">${esc(it.name)}</b><small class="ell">${esc(it.summary||it.ext+(it.motion?' · 动态照片':''))}</small></div><span class="col group ell">${esc(view==='file'?it.ext:it.album)}</span><span class="col">${esc(it.date.slice(0,16))}</span>${isRecord()?'':'<span class="col size">'+bytes(it.size)+'</span>'}</div>`
 }).join('');
 el.innerHTML=html+(grid?'</div>':'');
 for(const b of el.querySelectorAll('[data-item]')){
  b.onclick=e=>{if(!e.target.closest('label,input'))see(+b.dataset.idx)};
  b.onkeydown=e=>{if(e.target===b&&e.key==='Enter')see(+b.dataset.idx)};
  b.querySelector('input').onchange=e=>choose([b.dataset.item],e.target.checked)
 }
 syncChecks();if(grid)thumbnails(ticket)
}
async function thumbnails(ticket){
 let q=items.map((it,i)=>[it,i]).filter(([x])=>x.kind==='image'||x.thumb),idx=0;
 async function worker(){
 while(idx<q.length&&ticket===seq){
  const [it,i]=q[idx++],node=$('result')?.querySelector('[data-idx="'+i+'"]');if(!node)return;
  try{let d=await api('picture',it.id,true);if(ticket!==seq||!node.isConnected)return;let img=new Image;img.alt=it.name;img.src=d;node.querySelector('.sym').replaceWith(img)}catch{}
 }}
 await Promise.all([worker(),worker(),worker()])
}
function stopMedia(){
 const media=$('media');if(media){media.pause();media.removeAttribute('src');media.load()}
 if(prevMedia){api('end_play').catch(()=>{});prevMedia=false}playing=false;currentMediaId=null
}
async function step(n){
 if(details<0)return;
 let target=details+n;
 if(target<0){if(!(await jump(page-1)))return;target=items.length-1}
 else if(target>=items.length){if(!(await jump(page+1)))return;target=0}
 see(target)
}
async function see(i){
 let it=items[i];if(!it)return;
 closeModal();mode='detail';details=i;app.inert=true;let token=++picSeq;
 const record=it.kind==='record';
 ov.innerHTML=`<div class="mask"><div class="rv ${record?'record':''}" role="dialog" aria-modal="true">
 <div class="rvhead row">${iconBtn('dismiss','x','关闭 (Esc)')}<div class="sp"><b class="ell">${esc(it.name)}</b><small>${esc(it.date)}${it.ext?'　·　'+esc(it.ext):''}</small></div>
 ${it.motion?'<button id="motion" class="btn">'+ic('live')+'播放动态</button>':''}
 <button class="btn" id="one"></button><button class="btn primary" id="exportOne">${ic('download')}导出此项</button></div>
 <div class="rvbody"><div class="stage" id="stage"><div class="load">正在读取…</div></div><div class="props" id="props"></div></div>
 <div class="rvfoot line"><small>${it.kind==='image'?(it.category==='preview'?'备份中只有预览图':it.ext==='HEIC'?'当前显示 JPEG 预览，可导出 HEIC 原件':it.ext==='DNG'?'DNG 预览色彩仅供参考':'点击图片按宽度查看，可滚动阅读长图'):''}</small><div class="row">${iconBtn('left','left','上一项 (←)')}${fmt(page*48+i+1)} / ${fmt(list.total)}${iconBtn('right','right','下一项 (→)')}</div></div></div></div>`;
 on('dismiss',closeModal);on('left',()=>step(-1));on('right',()=>step(1));$('left').disabled=i===0&&page===0;$('right').disabled=i+page*48+1>=list.total;
 function reflect(){$('one').innerHTML=ic(selected.has(it.id)?'check':'plus')+(selected.has(it.id)?'已选择':'选择');$('one').classList.toggle('active',selected.has(it.id))}
 reflect();on('one',()=>{choose([it.id],!selected.has(it.id));reflect()});on('exportOne',()=>exportDialog([it.id]));
 on('motion',()=>{if(playing){stopMedia();see(i)}else mediaFile(it,true,token)});
 try{
 let d=await api('details',it.id);if(token!==picSeq)return;
 $('props').innerHTML=Object.entries(d.fields).filter(([k,v])=>v!==null&&v!==undefined&&v!=='').map(([k,v])=>`<div class="prop ${(String(v).length>30||/正文|内容/.test(k))?'wide':''}"><small>${esc(k)}</small>${esc(v)}</div>`).join('');
 if(record)return;
 if(it.kind==='image'){
 let data=await api('picture',it.id,false);if(token!==picSeq||playing)return;
 let img=new Image;img.src=data;img.alt=it.name;img.onclick=()=>{let st=$('stage');st.classList.toggle('read');st.scrollTop=0};$('stage').replaceChildren(img)
 }else if(it.kind==='video'||it.kind==='audio')await mediaFile(it,false,token);
 else if(d.text)$('stage').innerHTML='<pre>'+esc(d.text)+'</pre>';
 else $('stage').innerHTML=`<div class="load">${ic('file')}该文件可查看属性并导出原件。<br>${bytes(it.size)}</div>`
 }catch(e){if(token===picSeq)$('stage').innerHTML='<div class="load">'+esc(e.message)+'</div>'}
}
async function mediaFile(it,motion,token){
 playing=true;prevMedia=true;currentMediaId=it.id;
 if(motion)$('motion').innerHTML=ic('image')+'查看照片';
 $('stage').classList.remove('read');$('stage').innerHTML='<div class="load">正在准备播放，部分格式需要本地转码…</div>';
 try{
 const src=await api('play',it.id,motion);if(token!==picSeq||!playing)return;
 const media=document.createElement(it.kind==='audio'?'audio':'video');media.id='media';media.controls=true;media.loop=motion;media.playsInline=true;media.autoplay=true;
 media.onerror=()=>{if(token===picSeq&&playing&&media.isConnected)$('stage').innerHTML='<div class="load">当前系统无法播放此格式，请导出原文件查看。</div>'};
 media.src=src;$('stage').replaceChildren(media);media.play().catch(()=>{})
 }catch(e){if(token===picSeq)$('stage').innerHTML='<div class="load">'+esc(e.message)+'</div>'}
}


async function exportDialog(ids){
 if(!ids.length||task)return;
 const info=await api('summary',ids);
 let folder=info.dest,free=info.free;
 let hasFiles=Object.keys(info.groups).some(k=>!['sms','call','contact'].includes(k));
 let hasRecords=Object.keys(info.groups).some(k=>['sms','call','contact'].includes(k));
 dialog('导出所选内容',`<div class="report"><div class="line"><h3>已选 ${fmt(info.total)} 项</h3><span id="sz"></span></div><div class="labels">${Object.entries(info.groups).map(([k,v])=>`<span class="badge">${nm(k)} ${fmt(v)}</span>`).join('')}</div></div>
 <div class="line"><b>保存位置</b><button class="link" id="dest">${ic('folder')}选择文件夹</button></div><div class="outdest" id="path"></div>
 ${hasFiles?`<div class="outrow"><label for="structure">整理方式</label><select id="structure"><option value="album">分类 / 相册或分组</option><option value="month">分类 / 年月</option><option value="original" ${Object.keys(info.groups).length===1&&info.groups.file?'selected':''}>分类 / 模块 / 原始目录</option><option value="flat">仅按分类</option></select></div>`:''}
 ${info.heic?`<div class="outrow"><label for="heic">HEIC / HEIF（${fmt(info.heic)} 张）</label><select id="heic"><option value="original">保留原件</option><option value="both">原件和 JPEG 副本</option><option value="jpeg">仅导出 JPEG</option></select></div>`:''}
 ${info.motion?`<div class="outrow"><label class="check"><input type="checkbox" id="clips" checked>同时导出 ${fmt(info.motion)} 个动态视频</label><small>${bytes(info.clipSize)}</small></div>`:''}
 <div class="infoBox">${hasRecords?'信息、联系人及通话记录按类别分别保存为 CSV。':''}将在目标目录下新建文件夹，重名文件自动编号。${info.heic?'JPEG 副本另占空间。':''}导出内容不再加密。</div>
 <div class="bad" id="outError"></div><div class="actions"><button class="btn" id="back">取消</button><button class="btn primary" id="save">${ic('download')}开始导出</button></div>`,'export');
 function sync(){
 const n=info.size+($('clips')?.checked?info.clipSize:0);
 $('sz').textContent=hasFiles?'源文件 '+bytes(n):'CSV';
 $('path').innerHTML=folder?esc(folder)+'<small>可用空间 '+(free===null?'未知':bytes(free))+'</small>':'<span class="muted">请选择一个备份以外的文件夹</span>';
 $('save').disabled=!folder;
 $('outError').textContent=folder&&free!=null&&n>free?'所选原文件大于可用空间，请减少选择或更换磁盘。':''
 }
 sync();on('back',closeModal);if($('clips'))$('clips').onchange=sync;
 on('dest',async()=>{try{let r=await api('choose_destination');if(!r)return;folder=r.path;free=r.free;sync()}catch(e){$('outError').textContent=e.message}});
 on('save',async()=>{
 const opts={layout:$('structure')?.value||'album',motion:!!$('clips')?.checked,heic:$('heic')?.value||'original'};
 begin('正在导出',0);
 try{
 let r=await api('export_selected',ids,opts);
 finish();
 const title=r.cancelled?'已停止导出':r.failed?'导出结束，部分项目失败':'导出完成';
 dialog(title,`<div class="report"><h3>成功 ${fmt(r.success)} 项，生成 ${fmt(r.files)} 个文件</h3><p>${r.failed?'失败 '+fmt(r.failed)+' 项。'+(r.log_failed?'未能写入失败日志。':'详情请查看导出目录中的失败清单。'):r.cancelled?'已完成的文件仍然保留。':'原备份保持不变。'}</p></div><div class="word">${esc(r.path)}</div><div class="actions"><button class="btn" id="done">完成</button>${r.path?'<button class="btn primary" id="reveal">'+ic('folder')+'打开导出目录</button>':''}</div>`);
 on('done',closeModal);on('reveal',()=>api('reveal'));
 }catch(e){finish();$('outError').textContent=e.message}
 })
}
document.addEventListener('keydown',e=>{
 if(task)return;
 if(e.key==='Escape'&&mode){e.preventDefault();closeModal();return}
 if(mode==='detail'&&!['VIDEO','AUDIO'].includes(e.target.tagName)){
 if(e.key==='ArrowRight')step(1);else if(e.key==='ArrowLeft')step(-1)
 }else if(!mode&&$('q')&&e.ctrlKey&&e.key.toLowerCase()==='f'){e.preventDefault();$('q').focus()}
});
window.addEventListener('pywebviewready',async()=>{try{sources=await api('detect');source=sources[0]||null;startScreen()}catch(e){startScreen(e.message)}},{once:true});

window.addEventListener('dragover',e=>e.preventDefault());
window.addEventListener('drop',e=>e.preventDefault());



async function reviewSelection(){
 if(!selected.size)return;
 let known=await api('review',[...selected]),sub=0,shown=[],needle='';
 dialog('查看已选项目',`<div class="row"><label class="search">${ic('search')}<input id="findSelected" type="search" placeholder="搜索已选项目"></label><select id="reviewCat"><option value="">全部分类</option>${[...new Set(known.map(x=>x[1]))].map(k=>`<option value="${k}">${nm(k)}</option>`).join('')}</select></div><div id="checkList"></div><div class="actions"><button class="link" id="removeRange">移除匹配项</button>${iconBtn('reviewPrev','left','上一页')}<span id="reviewPages"></span>${iconBtn('reviewNext','right','下一页')}<button class="btn primary" id="reviewExport">导出已选</button></div>`,'review');
 ov.querySelector('.dialog').classList.add('review');
 function draw(){
  if(!selected.size){closeModal();say('已清空选择。');return}
  const cat=$('reviewCat').value;needle=$('findSelected').value.trim().toLowerCase();
  shown=known.filter(r=>selected.has(r[0])&&(!cat||r[1]===cat)&&(!needle||r.slice(2,5).join(' ').toLowerCase().includes(needle)));
  const n=Math.max(1,Math.ceil(shown.length/40));sub=Math.max(0,Math.min(sub,n-1));
  $('reviewPages').textContent=(sub+1)+' / '+fmt(n);$('reviewPrev').disabled=sub<=0;$('reviewNext').disabled=sub>=n-1;
  $('reviewExport').textContent='导出已选 ('+fmt(selected.size)+')';
  $('removeRange').disabled=!shown.length;$('removeRange').textContent='移除匹配项 ('+fmt(shown.length)+')';
  $('checkList').innerHTML=shown.slice(sub*40,sub*40+40).map(([id,k,name,alb,t,n])=>`<div class="line">${box(ico(k))}<div class="sp"><b class="ell">${esc(name)}</b><small class="ell">${nm(k)} · ${esc(alb)} · ${esc(t.slice(0,16))}</small></div><small>${n?bytes(n):'CSV'}</small><button data-remove="${id}" class="ic" title="移出选择">${ic('x')}</button></div>`).join('')||'<p class="noData">没有匹配的已选项目</p>';
  for(let b of $('checkList').querySelectorAll('[data-remove]'))b.onclick=()=>{choose([b.dataset.remove],false);draw()}
 }
 $('findSelected').oninput=$('reviewCat').onchange=()=>{sub=0;$('checkList').scrollTop=0;draw()};
 on('reviewPrev',()=>{sub--;$('checkList').scrollTop=0;draw()});on('reviewNext',()=>{sub++;$('checkList').scrollTop=0;draw()});
 on('removeRange',()=>{choose(shown.map(x=>x[0]),false);draw()});on('reviewExport',()=>exportDialog([...selected]));draw()
}
