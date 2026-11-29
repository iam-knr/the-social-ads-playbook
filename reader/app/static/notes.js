(function(){
var csrf=document.querySelector('meta[name=csrf]').content,cur=null,timer=null;
var $=function(i){return document.getElementById(i)};
function api(m,u,b,raw){var o={method:m,headers:{'X-CSRF-Token':csrf},credentials:'same-origin'};
 if(raw){o.body=raw}else if(b){o.headers['Content-Type']='application/json';o.body=JSON.stringify(b)}
 return fetch(u,o).then(function(r){return r.json().then(function(j){if(j.suspended){location.href=j.redirect}return {ok:r.ok,j:j}})})}
function esc(s){return String(s).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]})}
function loadList(sel){api('GET','/api/notes?q='+encodeURIComponent($('q').value)).then(function(r){
 $('list').innerHTML=r.j.map(function(n){return '<li class="'+(cur&&cur.id==n.id?'on':'')+'"><button type="button" data-id="'+n.id+'"><strong>'+esc(n.title||'Untitled')+'</strong><span>'+esc(n.snippet||'')+'</span></button></li>'}).join('')||'<li class="muted" style="padding:8px">No notes yet.</li>';
 if(sel){open(sel)}})}
function open(id){api('GET','/api/notes/'+id).then(function(r){if(!r.ok)return;cur=r.j;$('title').value=cur.title;$('body').value=cur.body;$('edit').hidden=false;$('empty').hidden=true;renderImgs();loadList();history.replaceState(null,'','?n='+id)})}
function renderImgs(){$('imgs').innerHTML=cur.images.map(function(i){return '<figure><img src="'+i.url+'" alt="Your screenshot"><button type="button" data-img="'+i.id+'" aria-label="Remove image">x</button></figure>'}).join('')}
function save(){if(!cur)return;$('state').textContent='Saving...';api('PUT','/api/notes/'+cur.id,{title:$('title').value,body:$('body').value}).then(function(){$('state').textContent='Saved';loadList()})}
function queue(){$('state').textContent='';clearTimeout(timer);timer=setTimeout(save,700)}
function upload(files){if(!cur)return;Array.prototype.forEach.call(files,function(f){
 if(!/^image\//.test(f.type))return;var fd=new FormData();fd.append('file',f);$('state').textContent='Checking image...';
 api('POST','/api/notes/'+cur.id+'/images',null,fd).then(function(r){if(r.ok){cur.images.push({id:r.j.id,url:r.j.url});renderImgs();$('state').textContent='Image added'}else{$('state').textContent=r.j.error||'Could not add image'}})})}
$('new').onclick=function(){api('POST','/api/notes',{title:'',body:''}).then(function(r){loadList(r.j.id)})};
$('list').onclick=function(e){var b=e.target.closest('button[data-id]');if(b)open(b.dataset.id)};
$('q').oninput=function(){loadList()};
$('title').oninput=queue;$('body').oninput=queue;
$('file').onchange=function(){upload(this.files);this.value=''};
$('del').onclick=function(){if(cur&&confirm('Delete this note and its images?')){api('DELETE','/api/notes/'+cur.id).then(function(){cur=null;$('edit').hidden=true;$('empty').hidden=false;loadList()})}};
$('imgs').onclick=function(e){var b=e.target.closest('button[data-img]');if(!b)return;api('DELETE','/api/images/'+b.dataset.img).then(function(){cur.images=cur.images.filter(function(i){return i.id!=b.dataset.img});renderImgs()})};
$('edit').addEventListener('paste',function(e){var fs=[];Array.prototype.forEach.call(e.clipboardData.items||[],function(it){if(it.kind==='file'&&/^image\//.test(it.type))fs.push(it.getAsFile())});if(fs.length){e.preventDefault();upload(fs)}});
$('edit').addEventListener('dragover',function(e){e.preventDefault();this.classList.add('drag')});
$('edit').addEventListener('dragleave',function(){this.classList.remove('drag')});
$('edit').addEventListener('drop',function(e){e.preventDefault();this.classList.remove('drag');upload(e.dataTransfer.files)});
var n=new URLSearchParams(location.search).get('n');loadList(n);
})();
