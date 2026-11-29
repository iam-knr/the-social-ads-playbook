(function(){
var r=document.getElementById('am-root');if(!r)return;var D=r.dataset,csrf=D.csrf;
function api(m,u,b){var o={method:m,headers:{'X-CSRF-Token':csrf,'Content-Type':'application/json'},credentials:'same-origin'};if(b)o.body=JSON.stringify(b);return fetch(u,o).then(function(x){return x.json()})}
function toast(t){var e=document.getElementById('am-toast');if(!e){e=document.createElement('div');e.id='am-toast';document.body.appendChild(e)}e.textContent=t;e.style.display='block';clearTimeout(e._t);e._t=setTimeout(function(){e.style.display='none'},3500)}
// watermark
if(D.wm==='1'){var w=document.createElement('div');w.id='am-wm';var h='';for(var y=0;y<12;y++)for(var x=0;x<6;x++)h+='<span style="top:'+(y*110-40)+'px;left:'+(x*300-60+(y%2)*130)+'px">'+D.email.replace(/</g,'')+'</span>';w.innerHTML=h;document.body.appendChild(w)}
// event strikes
function ev(kind){api('POST','/api/event',{kind:kind,page:location.pathname}).then(function(j){if(j.suspended){location.href=j.redirect}else if(j.strikes){toast('Printing and saving book pages is not allowed ('+j.strikes+' of '+j.limit+').')}}).catch(function(){})}
// Screenshots are not blocked. Taking one pauses the account until support restores it.
addEventListener('keyup',function(e){if(e.key==='PrintScreen'){toast('Screenshot detected. This account is paused until support restores access.');ev('PrintScreen')}});
addEventListener('keydown',function(e){var k=(e.key||'').toLowerCase();if((e.ctrlKey||e.metaKey)&&(k==='p'||k==='s')){e.preventDefault();ev(k==='p'?'print':'save')}});
addEventListener('beforeprint',function(){ev('print')});
addEventListener('contextmenu',function(e){if(e.target.tagName==='IMG')e.preventDefault()});
addEventListener('dragstart',function(e){if(e.target.tagName==='IMG')e.preventDefault()});
// notes drawer
var bar=document.createElement('div');bar.id='am-bar';bar.innerHTML='<button type="button" id="am-n">Notes</button><a href="'+D.dash+'">Dashboard</a>';document.body.appendChild(bar);
var dr=document.createElement('div');dr.id='am-draw';dr.innerHTML='<div class="row"><h4>Notes for this chapter</h4><button type="button" id="am-x" aria-label="Close">x</button></div><textarea id="am-t" placeholder="Write a note. Paste your own screenshots here too."></textarea><div class="imgs" id="am-i"></div><div class="row"><small id="am-s"></small><a href="'+D.notes+'">All notes</a></div><small>Screenshots of the book itself are not allowed. Help: '+D.support+'</small>';document.body.appendChild(dr);
var note=null,tm=null;var S=function(t){document.getElementById('am-s').textContent=t};
function img(){document.getElementById('am-i').innerHTML=note.images.map(function(i){return '<img src="'+i.url+'" alt="">'}).join('')}
function load(){if(note)return;api('POST','/api/notes/by-chapter',{chapter:D.chapter,title:D.title}).then(function(j){note=j;document.getElementById('am-t').value=j.body||'';img()})}
document.getElementById('am-n').onclick=function(){dr.classList.toggle('open');load()};
document.getElementById('am-x').onclick=function(){dr.classList.remove('open')};
var T=document.getElementById('am-t');
T.oninput=function(){S('');clearTimeout(tm);tm=setTimeout(function(){if(!note)return;S('Saving...');api('PUT','/api/notes/'+note.id,{body:T.value}).then(function(){S('Saved')})},700)};
T.addEventListener('paste',function(e){if(!note)return;Array.prototype.forEach.call(e.clipboardData.items||[],function(it){if(it.kind==='file'&&/^image\//.test(it.type)){e.preventDefault();var fd=new FormData();fd.append('file',it.getAsFile());S('Checking image...');fetch('/api/notes/'+note.id+'/images',{method:'POST',headers:{'X-CSRF-Token':csrf},body:fd,credentials:'same-origin'}).then(function(x){return x.json()}).then(function(j){if(j.suspended){location.href=j.redirect}else if(j.url){note.images.push(j);img();S('Image added')}else S(j.error||'Could not add image')})}})});
})();
