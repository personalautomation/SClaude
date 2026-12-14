/* The site's glossary, on every page (index.html, contact.html and the
   pages site/build.py writes link docs/glossary.js, which the build makes
   from this file and site/glossary.html):

   - the nav's i button (data-glossary) opens "AI SDLC in plain words", a
     panel over the page; #about-ai-sdlc in the address opens it too. On a
     first visit to the main page, and to no other, it opens by itself,
     once, on a computer, unless the reader has opened it before;
     closed, it shrinks into the i button, which then pulses, so the reader
     knows where it lives. On a phone or a tablet (a narrow screen, or a
     touch one up to 1100px) it would cover most of the page, which Google ranks down as
     an intrusive interstitial, so there a one-line note under the nav
     offers it instead, and closed, it shrinks into the i button the same
     way;
   - the first mention of each term on a page gets a dotted underline and a
     card with its definition on hover, focus or a tap.

   The panel and the terms come from site/glossary.html, put in at the
   marker below by the build. */
(function(){
  var G=/*GLOSSARY*/null;
  if(!G)return;
  var HASH='#about-ai-sdlc', SEEN='sclaude.glossary.seen';
  var me=document.currentScript&&document.currentScript.src;
  var ROOT=me?me.replace(/glossary\.js(\?.*)?$/,''):'';
  var here=location.pathname.replace(/^.*\//,'')||'index.html';
  var reduce=window.matchMedia('(prefers-reduced-motion: reduce)').matches;

  // Links are written from the site's root; make them right from this page.
  function fix(html){
    return html.replace(/href="(?!https?:|#|mailto:)([^"]+)"/g,function(_,h){ return 'href="'+ROOT+h+'"'; });
  }

  var css=document.createElement('style');
  css.textContent=[
    '.nav-info{display:inline-grid;place-items:center;flex:none;width:30px;height:30px;padding:0;border-radius:50%;border:1px solid rgba(0,240,200,.28);background:rgba(0,240,200,.06);color:var(--hero-ink,#EEF1F6);font:italic 600 16px/1 Georgia,"Instrument Serif",serif;cursor:pointer;transition:background .15s,border-color .15s}',
    '.nav-info:hover,.nav-info[aria-expanded="true"]{background:rgba(0,240,200,.16);border-color:rgba(0,240,200,.5)}',
    '.nav-info:focus-visible{outline:2px solid #00F0C8;outline-offset:2px}',
    '.gl-term{all:unset;cursor:help;color:inherit;font:inherit;text-decoration:underline dotted;text-decoration-color:color-mix(in srgb,currentColor 55%,transparent);text-underline-offset:3px;text-decoration-thickness:1.5px}',
    '.gl-term:hover,.gl-term[aria-expanded="true"]{text-decoration-style:solid;text-decoration-color:var(--accent,#0F766E)}',
    '.gl-term:focus-visible{outline:2px solid var(--accent,#0F766E);outline-offset:2px;border-radius:3px}',
    '.gl-card{position:fixed;z-index:120;width:min(340px,calc(100vw - 24px));padding:14px 16px 12px;border-radius:12px;background:var(--surface,#fff);color:var(--ink,#121826);border:1px solid var(--line,#E2DED5);box-shadow:0 12px 40px rgba(8,19,33,.18);font:400 14.5px/1.55 var(--sans,Inter,system-ui,sans-serif);text-align:left;opacity:0;transform:translateY(4px);transition:opacity .14s,transform .14s;pointer-events:none}',
    '.gl-card.on{opacity:1;transform:none;pointer-events:auto}',
    '.gl-card b{display:block;font-weight:600;margin-bottom:4px;color:var(--ink,#121826)}',
    '.gl-card p{margin:0;color:var(--ink-2,#3A4356)}',
    '.gl-card p a{display:none}',
    '.gl-card .gl-links{display:flex;gap:14px;margin-top:10px;padding-top:9px;border-top:1px solid var(--line,#E2DED5);font-size:13.5px}',
    '.gl-card .gl-links a,.gl-card .gl-links button{all:unset;cursor:pointer;color:var(--accent,#0F766E);font-weight:500}',
    '.gl-card .gl-links a:hover,.gl-card .gl-links button:hover{text-decoration:underline}',
    '.gl-veil{position:fixed;inset:0;z-index:130;background:rgba(8,19,33,.45);opacity:0;transition:opacity .2s;pointer-events:none}',
    '.gl-veil.on{opacity:1;pointer-events:auto}',
    '.gl-panel{position:fixed;z-index:131;top:0;right:0;bottom:0;width:min(640px,100vw);overflow-y:auto;overscroll-behavior:contain;background:var(--bg,#F7F5F0);color:var(--ink,#121826);box-shadow:-20px 0 60px rgba(8,19,33,.25);transform:translateX(100%);transition:transform .28s cubic-bezier(.2,.7,.2,1);font:400 16px/1.7 var(--sans,Inter,system-ui,sans-serif)}',
    '.gl-panel.on{transform:none}',
    '.gl-panel .gl-in{padding:28px 40px 56px}',
    '.gl-panel .gl-close{position:sticky;top:12px;float:right;margin:-8px -20px 0 0;width:36px;height:36px;border-radius:50%;border:1px solid var(--line,#E2DED5);background:var(--surface,#fff);color:var(--ink,#121826);font:400 22px/1 system-ui;cursor:pointer}',
    '.gl-panel .gl-close:hover{border-color:var(--accent,#0F766E)}',
    '.gl-panel h2{font:400 36px/1.1 var(--serif,"Instrument Serif",Georgia,serif);letter-spacing:-.01em;margin:8px 0 14px}',
    '.gl-panel h3{font:600 19px/1.3 var(--sans,Inter,sans-serif);margin:30px 0 8px}',
    '.gl-panel p,.gl-panel li{color:var(--ink-2,#3A4356)}',
    '.gl-panel p{margin:0 0 12px}',
    '.gl-panel .gl-lede{font-size:18px;color:var(--ink,#121826)}',
    '.gl-panel ul,.gl-panel ol{margin:0 0 12px;padding-left:22px}',
    '.gl-panel li{margin:4px 0}',
    '.gl-panel b{color:var(--ink,#121826)}',
    '.gl-panel a{color:var(--accent,#0F766E)}',
    '.gl-panel dl{margin:8px 0 0;border-top:1px solid var(--line,#E2DED5)}',
    '.gl-panel dt{font-weight:600;color:var(--ink,#121826);padding-top:12px;scroll-margin-top:20px}',
    '.gl-panel dd{margin:2px 0 0;padding-bottom:12px;border-bottom:1px solid var(--line,#E2DED5);color:var(--ink-2,#3A4356);font-size:15px}',
    '.gl-panel dt.gl-hit{color:var(--accent,#0F766E)}',
    '.gl-terms{margin-top:30px;border-top:1px solid var(--line,#E2DED5)}',
    '.gl-terms summary{display:flex;align-items:baseline;gap:12px;padding:14px 0;cursor:pointer;list-style:none}',
    '.gl-terms summary::-webkit-details-marker{display:none}',
    '.gl-terms summary::before{content:"";flex:none;align-self:center;width:8px;height:8px;border:solid var(--accent,#0F766E);border-width:0 2px 2px 0;transform:rotate(-45deg);transition:transform .2s}',
    '.gl-terms[open] summary::before{transform:rotate(45deg)}',
    '.gl-terms summary h3{margin:0!important}',
    '.gl-terms summary span{font-size:14px;color:var(--muted,#5F6779)}',
    '.gl-terms dl{margin-top:0}',
    '.nav-info.gl-ping{animation:gl-ping 0.9s ease-out 3}',
    '.gl-tip{position:fixed;left:0;right:0;z-index:55;box-shadow:0 6px 18px rgba(8,19,33,.12);display:flex;align-items:center;gap:12px;padding:10px 12px 10px 16px;background:var(--accent-soft,#DDF0EC);color:var(--ink,#121826);border-bottom:1px solid var(--line,#E2DED5);font:500 14.5px/1.35 var(--sans,Inter,system-ui,sans-serif);overflow:hidden}',
    '.gl-tip button{all:unset;cursor:pointer}',
    '.gl-tip .gl-tip-go{flex:1;color:var(--accent-2,#0B5C56)}',
    '.gl-tip .gl-tip-go b{font-weight:600;text-decoration:underline;text-underline-offset:3px}',
    '.gl-tip .gl-tip-x{flex:none;width:32px;height:32px;border-radius:50%;text-align:center;font:400 22px/32px system-ui;color:var(--muted,#5F6779)}',
    '.gl-tip button:focus-visible{outline:2px solid var(--accent,#0F766E);outline-offset:2px;border-radius:6px}',
    '@keyframes gl-ping{0%{box-shadow:0 0 0 0 rgba(0,240,200,.75);background:rgba(0,240,200,.35)}100%{box-shadow:0 0 0 14px rgba(0,240,200,0)}}',
    '.gl-panel .gl-toc{display:flex;flex-wrap:wrap;justify-content:center;gap:8px;margin:4px 0 8px;padding:0;list-style:none;font-size:14px}',
    '.gl-panel .gl-toc li{margin:0}',
    '.gl-panel .gl-toc a{display:inline-block;padding:5px 13px;border:1px solid color-mix(in srgb,var(--accent,#0F766E) 32%,transparent);border-radius:999px;background:color-mix(in srgb,var(--accent,#0F766E) 6%,transparent);font-weight:500;text-decoration:none;transition:background .15s,border-color .15s}',
    '.gl-panel .gl-toc a:hover,.gl-panel .gl-toc a:focus-visible{background:color-mix(in srgb,var(--accent,#0F766E) 14%,transparent);border-color:var(--accent,#0F766E)}',
    '.gl-panel .gl-toc li:last-child a{border-style:dashed}',
    'html.gl-open{overflow:hidden;scrollbar-gutter:stable}',
    '@media (max-width:600px){.gl-panel .gl-in{padding:22px 20px 48px}.gl-panel .gl-close{margin-right:-8px}.gl-panel h2{font-size:30px}}',
    '@media print{.gl-card,.gl-veil,.gl-panel,.gl-tip,.nav-info{display:none!important}.gl-term{text-decoration:none}}'
  ].join('\n');
  document.head.appendChild(css);

  var terms=G.terms.map(function(t){ t.re=new RegExp('\\b(?:'+t.match+')\\b','i'); return t; });

  // --- the panel -----------------------------------------------------------
  var veil, panel, opener=null, before='';
  function build(){
    if(panel)return;
    veil=document.createElement('div'); veil.className='gl-veil';
    panel=document.createElement('aside'); panel.className='gl-panel';
    panel.setAttribute('role','dialog'); panel.setAttribute('aria-modal','true'); panel.setAttribute('aria-labelledby','gl-title');
    var toc='<ul class="gl-toc">'+G.toc.map(function(x){ return '<li><a href="#'+x[0]+'" data-gl-go>'+x[1]+'</a></li>'; }).join('')+'<li><a href="#gl-terms" data-gl-go>Terms</a></li></ul>';
    var list='<details class="gl-terms" id="gl-terms"><summary><h3>Terms</h3><span>'+terms.length+' words used on this site</span></summary><dl>'+terms.map(function(t){
      return '<dt id="gl-'+t.id+'">'+t.name+'</dt><dd>'+fix(t.html)+'</dd>'; }).join('')+'</dl></details>';
    panel.innerHTML='<div class="gl-in"><button class="gl-close" type="button" aria-label="Close">×</button>'
      +fix(G.panel).replace('<h3','\n'+toc+'<h3')+list+'</div>';
    document.body.appendChild(veil); document.body.appendChild(panel);
    veil.addEventListener('click',close);
    panel.querySelector('.gl-close').addEventListener('click',close);
    panel.addEventListener('click',function(e){
      var a=e.target.closest('[data-gl-go]'); if(!a)return;
      e.preventDefault(); go(a.getAttribute('href').slice(1));
    });
    panel.addEventListener('keydown',function(e){
      if(e.key!=='Tab')return;
      // What can take focus now: not a link inside the closed Terms.
      var f=[].filter.call(panel.querySelectorAll('a[href],button,summary'),function(x){ return x.getClientRects().length; }); if(!f.length)return;
      var first=f[0], last=f[f.length-1];
      if(e.shiftKey&&document.activeElement===first){ last.focus(); e.preventDefault(); }
      else if(!e.shiftKey&&document.activeElement===last){ first.focus(); e.preventDefault(); }
    });
  }
  function go(id){
    var el=panel.querySelector('#'+id); if(!el)return;
    var d=el.closest('details'); if(d) d.open=true;
    panel.querySelectorAll('.gl-hit').forEach(function(x){ x.classList.remove('gl-hit'); });
    if(el.tagName==='DT') el.classList.add('gl-hit');
    panel.scrollTo({top:el.offsetTop-16,behavior:reduce?'auto':'smooth'});
  }
  // Seen: the main page does not open the panel, or offer it, by itself again.
  function saw(){ try{ localStorage.setItem(SEEN,'1'); }catch(e){} }
  function open(at,quiet){
    build(); hide();
    var note=document.querySelector('.gl-tip'); if(note) note.remove();
    if(panel.classList.contains('on')){ if(at)go(at); return; }
    opener=document.activeElement;
    if(!quiet&&location.hash!==HASH){ before=location.hash; try{ history.replaceState(null,'',location.pathname+location.search+HASH); }catch(e){} }
    document.documentElement.classList.add('gl-open');
    veil.classList.add('on'); panel.classList.add('on');
    buttons(true); saw();
    panel.scrollTop=0;
    setTimeout(function(){ panel.querySelector('.gl-close').focus({preventScroll:true}); if(at)go(at); }, reduce?0:60);
  }
  function close(){
    if(!panel||!panel.classList.contains('on')||panel.dataset.closing)return;
    veil.classList.remove('on');
    document.documentElement.classList.remove('gl-open');
    shrink();
    buttons(false);
    if(location.hash===HASH){ try{ history.replaceState(null,'',location.pathname+location.search+before); }catch(e){} }
    if(opener&&opener.focus) opener.focus({preventScroll:true});
  }
  // Closing: the panel shrinks into the i button in the nav and the button
  // pulses; with no button in view, or less motion wanted, it just slides out.
  function shrink(){
    var b=infoButton(), r=b&&b.getBoundingClientRect();
    function done(){
      if(!panel.dataset.closing)return;
      panel.getAnimations({subtree:true}).forEach(function(x){ x.cancel(); });
      panel.style.transition='none'; panel.classList.remove('on'); void panel.offsetWidth; panel.style.transition='';
      delete panel.dataset.closing; ping(b);
    }
    if(!r||!r.width||reduce||!panel.animate){ panel.classList.remove('on'); ping(b); return; }
    var p=panel.getBoundingClientRect();
    panel.dataset.closing='1';
    panel.querySelector('.gl-in').animate([{opacity:1},{opacity:0}],{duration:160,fill:'forwards'});
    fly(panel,p,r).onfinish=done;
    setTimeout(done,900);  // a tab in the background holds animations back
  }
  // The visible i button (a page may hide one of its copies).
  function infoButton(){ return [].slice.call(document.querySelectorAll('[data-glossary]')).filter(function(x){ return x.offsetParent; })[0]; }
  // el, at box p, flies into box r: the panel when it closes, the note.
  function fly(el,p,r){
    var tx=(r.left+r.width/2)-(p.left+p.width/2), ty=(r.top+r.height/2)-(p.top+p.height/2);
    return el.animate([
      {transform:'none',borderRadius:'0px',opacity:1},
      {transform:'translate('+tx+'px,'+ty+'px) scale('+(r.width/p.width)+','+(r.height/p.height)+')',borderRadius:'50%',opacity:.35}
    ],{duration:560,easing:'cubic-bezier(.65,0,.35,1)'});
  }
  function ping(b){
    if(!b)return;
    b.classList.remove('gl-ping'); void b.offsetWidth; b.classList.add('gl-ping');
    setTimeout(function(){ b.classList.remove('gl-ping'); },2700);
  }
  // On a phone or a tablet, a first visit to the main page: a note under the nav offers the
  // panel. It is fixed, over the page rather than in it, so the page does
  // not move when it comes or goes; it follows the nav in the document, for
  // the reading and focus order. A tap on it opens the panel (as the i
  // button does, which removes it too); its x flies it into the i button,
  // which pulses. data-nosnippet keeps it out of search snippets.
  function tip(){
    var nav=document.querySelector('nav.nav'), b=infoButton();
    if(!nav||!b) return false;
    var t=document.createElement('div'); t.className='gl-tip'; t.setAttribute('data-nosnippet','');
    t.innerHTML='<button type="button" class="gl-tip-go">New to AI SDLC? <b>Read it in plain words \u2192</b></button>'
      +'<button type="button" class="gl-tip-x" aria-label="Close">\u00d7</button>';
    t.style.top=nav.getBoundingClientRect().bottom+'px';
    nav.parentNode.insertBefore(t,nav.nextSibling);
    // Over the page, it would cover what scrolls under it: a scroll takes it
    // away, and the i button pulses where the panel lives. It starts
    // listening a second after it shows, so a flick already under way does
    // not take it away unseen; a jump to an anchor in that second leaves it
    // until the next scroll. A longer momentum scroll can still take it away
    // nearly unseen, with the visit counted: left so at the author's word
    // (2026-12-07), as the i button pulses where the panel lives anyway.
    var y0;
    function scrolled(){ if(!t.isConnected) return gone(); if(Math.abs(window.scrollY-y0)>40){ gone(); ping(b); } }
    setTimeout(function(){ if(!t.isConnected) return; y0=window.scrollY; window.addEventListener('scroll',scrolled,{passive:true}); },1000);
    function gone(){ window.removeEventListener('scroll',scrolled); t.remove(); }
    t.querySelector('.gl-tip-go').addEventListener('click',function(){ b.focus({preventScroll:true}); open(); });
    t.querySelector('.gl-tip-x').addEventListener('click',function(){
      var r=t.getBoundingClientRect(), s=b.getBoundingClientRect();
      if(reduce||!t.animate||!s.width){ gone(); ping(b); return; }
      var c=t.cloneNode(true); c.removeAttribute('data-nosnippet');
      c.style.cssText='position:fixed;z-index:140;margin:0;left:'+r.left+'px;top:'+r.top+'px;width:'+r.width+'px;height:'+r.height+'px;pointer-events:none';
      document.body.appendChild(c);
      fly(c,r,s).onfinish=function(){ c.remove(); ping(b); };
      gone();
      b.focus({preventScroll:true});
    });
    return true;
  }
  function buttons(on){ document.querySelectorAll('[data-glossary]').forEach(function(b){ b.setAttribute('aria-expanded',on); }); }

  document.querySelectorAll('[data-glossary]').forEach(function(b){
    b.hidden=false; b.setAttribute('aria-expanded','false'); b.setAttribute('aria-haspopup','dialog');
    b.addEventListener('click',function(){ panel&&panel.classList.contains('on') ? close() : open(); });
  });
  document.addEventListener('click',function(e){
    var a=e.target.closest('a[href$="'+HASH+'"]'); if(!a)return;
    e.preventDefault(); open();
  });
  window.addEventListener('hashchange',function(){ if(location.hash===HASH) open(); });
  if(location.hash===HASH) open();
  else if(location.href.replace(/(index\.html)?([?#].*)?$/,'')===ROOT){
    // A first visit to the main page: the panel opens by itself, once (on a
    // phone or a tablet a note under the nav offers it instead; see the top of
    // this file). On any other page a person came for that page, and the panel
    // would cover it (the user's decision, 2026-12-14).
    var seen=true;
    try{ seen=!!localStorage.getItem(SEEN); }catch(e){}
    // Not over the place a link opened the page at, nor over an open deck.
    if(!seen&&!location.hash) setTimeout(function(){ if(!document.documentElement.classList.contains('pv-open')){
      // With nothing to show the note under, the visit does not count.
      if(!window.matchMedia('(max-width:760px),(pointer:coarse) and (max-width:1100px)').matches) open(null,true); else if(tip()) saw();
    } },700);
  }

  // --- the hints ------------------------------------------------------------
  // dialog: a hint's card would open behind a modal one.
  var SKIP='a,button,dialog,h1,h2,h3,h4,code,pre,kbd,label,summary,input,textarea,select,option,svg,script,style,nav,footer,'
    +'.nav,.dots,.toc,.crumbs,.btn,.kicker,.gl-panel,.gl-card,[role=tooltip],.reel-nav,.tabs';
  function mark(){
    var left=terms.filter(function(t){ return !(t.href&&t.href.replace(/^.*\//,'')===here); });
    if(!left.length)return;
    var walker=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT,{acceptNode:function(n){
      if(!n.nodeValue.trim())return NodeFilter.FILTER_REJECT;
      var p=n.parentElement; if(!p||p.closest(SKIP))return NodeFilter.FILTER_REJECT;
      return NodeFilter.FILTER_ACCEPT;
    }});
    var nodes=[]; while(walker.nextNode()) nodes.push(walker.currentNode);
    nodes.forEach(function(node){
      while(left.length&&node){
        var best=null, at=Infinity, m;
        left.forEach(function(t){ var x=t.re.exec(node.nodeValue); if(x&&x.index<at){ at=x.index; best=t; m=x; } });
        if(!best)break;
        var rest=node.splitText(at); node=rest.splitText(m[0].length);
        var b=document.createElement('button'); b.type='button'; b.className='gl-term'; b.dataset.term=best.id;
        b.setAttribute('aria-expanded','false'); b.setAttribute('aria-describedby','gl-card');
        rest.parentNode.replaceChild(b,rest); b.appendChild(rest);
        left.splice(left.indexOf(best),1);
      }
    });
  }

  var card=null, shown=null, timer=0;
  function cardFor(t){
    if(!card){
      card=document.createElement('div'); card.className='gl-card'; card.id='gl-card'; card.setAttribute('role','tooltip');
      document.body.appendChild(card);
      card.addEventListener('mouseenter',function(){ clearTimeout(timer); });
      card.addEventListener('mouseleave',later);
      card.addEventListener('click',function(e){ var more=e.target.closest('[data-more]'); if(more) open('gl-'+more.dataset.more); });
    }
    card.innerHTML='<b>'+t.name+'</b><p>'+fix(t.html)+'</p><div class="gl-links"><button type="button" data-more="'+t.id+'">In plain words</button>'
      +(t.href?'<a href="'+(/^[a-z]+:/.test(t.href)?'':ROOT)+t.href+'">'+t.title+' →</a>':'')+'</div>';
    return card;
  }
  function show(b){
    clearTimeout(timer);
    var t=terms.filter(function(x){ return x.id===b.dataset.term; })[0]; if(!t)return;
    if(shown&&shown!==b) shown.setAttribute('aria-expanded','false');
    var c=cardFor(t); shown=b; b.setAttribute('aria-expanded','true');
    var r=b.getBoundingClientRect(), w=c.offsetWidth, h=c.offsetHeight;
    var left=Math.max(12,Math.min(r.left+r.width/2-w/2, innerWidth-w-12));
    var top=r.bottom+8; if(top+h>innerHeight-12&&r.top-h-8>70) top=r.top-h-8;
    c.style.left=left+'px'; c.style.top=top+'px'; c.classList.add('on');
  }
  function hide(){ clearTimeout(timer); if(card) card.classList.remove('on'); if(shown){ shown.setAttribute('aria-expanded','false'); shown=null; } }
  function later(){ clearTimeout(timer); timer=setTimeout(hide,220); }

  document.addEventListener('mouseover',function(e){
    var b=e.target.closest&&e.target.closest('.gl-term'); if(!b)return;
    clearTimeout(timer); timer=setTimeout(function(){ show(b); },120);
  });
  document.addEventListener('mouseout',function(e){ if(e.target.closest&&e.target.closest('.gl-term')) later(); });
  document.addEventListener('focusin',function(e){ var b=e.target.closest&&e.target.closest('.gl-term'); if(b) show(b); });
  document.addEventListener('click',function(e){
    var b=e.target.closest('.gl-term');
    if(b){ e.preventDefault(); shown===b&&card.classList.contains('on') ? hide() : show(b); return; }
    if(card&&!e.target.closest('.gl-card')) hide();
  });
  document.addEventListener('keydown',function(e){ if(e.key==='Escape'){ if(card&&card.classList.contains('on')) hide(); else close(); } });
  window.addEventListener('scroll',function(){ if(shown) hide(); },{passive:true});

  mark();
})();
