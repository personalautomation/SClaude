// The config emulator in the article on the process as BPMN: a project's
// settings above, the process map they draw below. Every map is drawn by
// sclaude's own code and kept in presentations/process_configs.json, built by
// docs/presentations/build.py (process_configs.py); this script only picks one
// and puts its pieces together.
(function(){
  var box=document.querySelector('.emu[data-maps]');
  if(!box || !window.fetch || !box.attachShadow) return;

  var FIELDS=[
    ['review','AI review',[['github','On'],['off','Off']]],
    ['preview','Preview server',[['on','Yes'],['off','No']]],
    ['previewTests','Tests on the preview',[['on','Run'],['off','Skip']]],
    ['qa','QA on the preview',[['github','A person checks'],['auto-own','A person, unless the issue is yours'],['auto','Green tests are enough'],['none','No QA']]],
    ['merge','Merge',[['both','You say yes'],['github','You merge on GitHub'],['auto','By itself']]],
    ['ship','Release to production',[['ask','You say yes'],['auto','By itself'],['off','SClaude does not release']]],
    ['prodTests','Tests on production',[['on','Run'],['off','Skip']]],
    ['auto','Auto mode',[['off','Off'],['on','On: a queue of issues']]]
  ];
  var TEAM={review:'github',preview:'on',qa:'github',previewTests:'on',merge:'both',ship:'ask',prodTests:'on',auto:'off'};
  var PRESETS=[
    ['A team with QA',{}],
    ['Working alone',{qa:'none'}],
    ['No preview server',{preview:'off'}],
    ['Release by hand',{ship:'off'}],
    ['No questions after your yes to the work',{qa:'auto',merge:'auto',ship:'auto'}],
    ['Auto mode: a queue of issues',{auto:'on'}]
  ];
  var now=copy(TEAM), view=0, data=null, before=null, selects={};

  function copy(a,b){ var o={},k; for(k in a) o[k]=a[k]; for(k in b||{}) o[k]=b[k]; return o; }
  function el(tag,cls,text){ var e=document.createElement(tag); if(cls) e.className=cls; if(text) e.textContent=text; return e; }

  // What the other settings leave no choice about: the value it takes, and why.
  function held(s){
    var h={};
    if(s.preview==='off'){ h.qa=['none','there is no preview to check']; h.previewTests=['off','there is no preview']; }
    if(s.auto==='on'){
      if(!h.qa && s.qa!=='none') h.qa=['auto','auto mode answers it'];
      h.merge=['auto','auto mode answers it'];
      if(s.ship!=='off') h.ship=['auto','auto mode answers it'];
    }
    if(s.ship==='off') h.prodTests=['off','SClaude releases nothing'];
    return h;
  }
  function settled(s){ var h=held(s), o=copy(s), k; for(k in h) o[k]=h[k][0]; return o; }

  // The project's own settings: auto mode's answers are not written to them.
  function configText(){
    var s=settled(copy(now,{auto:'off'})), c={review:s.review};
    if(s.qa!=='none') c.qa=s.qa;
    if(s.preview==='on') c.previewRegression=s.previewTests==='on'?'full':'none';
    c.merge=s.merge; c.ship=s.ship;
    if(s.ship!=='off') c.prodRegression=s.prodTests==='on'?'full':'none';
    return JSON.stringify(c,null,2);
  }
  function configNotes(s){
    var n=[];
    if(s.review!=='off') n.push('The review can also run on your computer: "review": "local".');
    if(s.previewTests==='on' || s.prodTests==='on') n.push('The tests themselves are named in regression: the project’s own commands for each stage.');
    if(s.preview==='off') n.push('No preview: the project is not on Vercel and names no deploy command for one.'+(s.ship==='off'?'':' deploy.prod names the command that releases.'));
    else if(s.qa==='none') n.push('No QA: the project’s board has no Done column, or there is no board.');
    else n.push('QA needs a board: board names its columns, Done among them.');
    if(s.auto==='on') n.push('Auto mode is not a setting. You start it with the command sclaude auto, and it answers the questions for that run.');
    return n;
  }
  function yours(s){
    var y=[];
    if(s.auto==='on') y.push('the queue at the start','the clean-up at the end');
    else y.push('the plan','the finished work');
    if(s.qa==='github') y.push('QA'); else if(s.qa==='auto-own') y.push('QA on other people’s issues');
    if(s.merge!=='auto') y.push('the merge');
    // merge_offer (merge.sh): auto still asks where nothing says QA passed it.
    else if(s.auto==='off' && s.preview==='on' && s.qa==='none') y.push('the merge (no QA has passed it)');
    if(s.ship==='ask') y.push('the release');
    return y;
  }

  // ---- the controls
  var presets=el('div','emu-presets'), grid=el('div','emu-grid');
  PRESETS.forEach(function(p){
    var b=el('button','emu-preset',p[0]); b.type='button';
    b.onclick=function(){ now=copy(TEAM,p[1]); draw(); };
    b.settings=JSON.stringify(settled(copy(TEAM,p[1])));
    presets.appendChild(b);
  });
  FIELDS.forEach(function(f){
    var l=el('label','emu-field'), s=el('select');
    l.appendChild(el('span','',f[1]));
    f[2].forEach(function(o){ var x=el('option','',o[1]); x.value=o[0]; s.appendChild(x); });
    s.onchange=function(){ now[f[0]]=s.value; draw(); };
    selects[f[0]]=s; l.appendChild(s); l.appendChild(el('small')); grid.appendChild(l);
  });
  var says=el('p','emu-says'), changed=el('p','emu-changed'); changed.setAttribute('aria-live','polite');
  var conf=el('details','emu-config'), pre=el('pre'), notes=el('div');
  conf.appendChild(el('summary','','The settings behind this map')); conf.appendChild(pre); conf.appendChild(notes);
  var bar=el('div','emu-bar'), tabs=['At a glance','Every step'].map(function(t,i){
    var b=el('button','',t); b.type='button'; b.onclick=function(){ view=i; before=null; draw(); }; bar.appendChild(b); return b;
  });
  if(box.requestFullscreen){
    var full=el('button','emu-full','⛶ Full screen'); full.type='button';
    full.onclick=function(){ if(document.fullscreenElement) document.exitFullscreen(); else box.requestFullscreen(); };
    document.addEventListener('fullscreenchange',function(){ full.textContent=document.fullscreenElement===box?'✕ Close':'⛶ Full screen'; });
    bar.appendChild(full);
  }
  var stage=el('div','emu-map waits'), root=stage.attachShadow({mode:'open'}), tip=el('div','emu-tip'); tip.hidden=true;
  var style=el('style'), maps=el('div','maps'); root.appendChild(style); root.appendChild(maps);
  box.textContent='';
  [presets,grid,says,conf,bar,changed,stage,tip].forEach(function(e){ box.appendChild(e); });
  maps.textContent='The map is loading…';

  // ---- the map
  function svg(list){ return list.map(function(i){ return data.pieces[i]; }).join(''); }
  function blocks(){
    var o={};
    maps.querySelectorAll('.cycle .node').forEach(function(g){
      var s=g.querySelector('.shape');
      o[g.dataset.key]={g:g,name:nameOf(g),is:g.textContent+'|'+(s&&(s.getAttribute('x')||s.getAttribute('cx')||(s.getAttribute('points')||'').split(',')[0]))};
    });
    return o;
  }
  function nameOf(g){ var t=g.querySelector('.t'); return t?t.textContent:''; }
  function noteOf(g){ return data.notes[+g.dataset.d]; }
  function draw(){
    var s=settled(now), h=held(now);
    FIELDS.forEach(function(f){
      var x=selects[f[0]]; x.value=s[f[0]]; x.disabled=!!h[f[0]];
      x.nextSibling.textContent=h[f[0]]?h[f[0]][1]:'';
    });
    [].forEach.call(presets.children,function(b){ b.setAttribute('aria-pressed',String(b.settings===JSON.stringify(s))); });
    tabs.forEach(function(b,i){ b.setAttribute('aria-pressed',String(i===view)); });
    var y=yours(s);
    says.textContent=''; says.appendChild(el('b','','You decide: ')); says.appendChild(document.createTextNode(y.join(', ')+'.'));
    pre.textContent=configText(); notes.textContent='';
    configNotes(s).forEach(function(n){ notes.appendChild(el('p','',n)); });
    hush();
    if(!data) return;
    var pair=data.maps[data.order.map(function(k){ return s[k]; }).join('|')];
    maps.innerHTML=(s.auto==='on'?'<h4>The queue</h4><div class="one">'+svg(data.queue)+'</div><h4>Each feature in the queue <small>— its retrospective and clean-up wait until the queue ends</small></h4>':'')
      +'<div class="one cycle">'+svg(pair[view])+'</div>';
    maps.querySelectorAll('.node[data-d]').forEach(function(g){
      var t=nameOf(g);
      g.setAttribute('tabindex','0'); g.setAttribute('role','img');
      g.setAttribute('aria-label',(t?t+': ':'')+noteOf(g));
    });
    var after=blocks(), news=[], gone=[], k;
    if(before){
      for(k in after) if(!before[k] || before[k].is!==after[k].is){ news.push(after[k].name); after[k].g.classList.add('new'); }
      for(k in before) if(!after[k]) gone.push(before[k].name);
      changed.textContent=news.length||gone.length
        ? (news.length?'Changed, lit on the map: '+news.join(', ')+'. ':'')+(gone.length?'Gone: '+gone.join(', ')+'.':'')
        : 'The blocks stay the same.';
    } else changed.textContent='Change a setting, and the blocks it touches light up. Point at a block, or tap it, to read what it does.';
    before=after;
  }

  // ---- what a block does
  var at=null;
  function hush(){ at=null; tip.hidden=true; }
  function explain(e){
    at=e.target;
    var g=e.target.closest && e.target.closest('.node[data-d]');
    if(!g){ hush(); return; }
    var r=g.getBoundingClientRect(), b=box.getBoundingClientRect(), m=stage.getBoundingClientRect();
    if(r.right<m.left || r.left>m.right){ tip.hidden=true; return; }
    tip.textContent=''; tip.appendChild(el('b','',nameOf(g))); tip.appendChild(el('span','',noteOf(g)));
    tip.hidden=false;
    var w=tip.offsetWidth, left=Math.max(8,Math.min(r.left-b.left,box.clientWidth-w-8)), top=r.bottom-b.top+8;
    if(r.bottom+tip.offsetHeight+12>window.innerHeight && r.top-tip.offsetHeight-8>0) top=r.top-b.top-tip.offsetHeight-8;
    tip.style.left=left+'px'; tip.style.top=top+box.scrollTop+'px';
  }
  maps.addEventListener('pointerover',explain); maps.addEventListener('click',explain);
  maps.addEventListener('focusin',explain); maps.addEventListener('focusout',hush);
  // The map scrolls sideways on a narrow screen: the note goes with its block.
  stage.addEventListener('scroll',function(){ if(at) explain({target:at}); });
  stage.addEventListener('pointerleave',function(e){ if(e.pointerType==='mouse') hush(); });

  function load(){
    fetch(box.dataset.maps).then(function(r){ if(!r.ok) throw r.status; return r.json(); }).then(function(d){
      data=d;
      style.textContent=d.style+':host{font:15px/1.45 var(--body);color:var(--ink)}'
        +'svg.map-detail{min-width:1100px!important}h4{font-size:15px;margin:14px 12px 8px}small{font-weight:400;color:var(--muted)}'
        +'.node[data-d]{cursor:help}.node.new .shape{stroke-width:4.5;filter:drop-shadow(0 0 7px var(--here))}';
      draw();
    }).catch(function(){ maps.textContent='The map did not load. The full map is linked below.'; })
      .then(function(){ stage.classList.remove('waits'); });
  }
  draw();
  if(window.IntersectionObserver){
    var seen=new IntersectionObserver(function(a){ if(a.some(function(x){ return x.isIntersecting; })){ seen.disconnect(); load(); } },{rootMargin:'900px'});
    seen.observe(box);
  } else load();
})();
