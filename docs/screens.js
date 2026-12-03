/* A page read screen by screen, like a deck: shared by index.html and
   roadmap.html (site/build.py links it there).

   - .reveal blocks fade in as they come into view;
   - the dots on the right (ul.dots, one link per screen) light the screen
     in view, turn pale on a dark one, and put its id into the address;
   - once scrolling stops near the next screen, the page glides to it;
   - a screen with room to spare is drawn larger, until it fills the window.

   A screen is .hero, .phero or a section; a dark one carries .hero, .phero,
   .dark or .final. */
(function(){
  var els=document.querySelectorAll('.reveal');
  if(!('IntersectionObserver' in window)||window.matchMedia('(prefers-reduced-motion: reduce)').matches){
    els.forEach(function(e){e.classList.add('in')});return;
  }
  var io=new IntersectionObserver(function(entries){
    entries.forEach(function(en){if(en.isIntersecting){en.target.classList.add('in');io.unobserve(en.target)}});
  },{rootMargin:'0px 0px -8% 0px',threshold:.08});
  els.forEach(function(e){io.observe(e)});
})();
(function(){
  var dots=document.querySelector('.dots'); if(!dots||!('IntersectionObserver' in window))return;
  var DARK=['hero','phero','dark','final'];
  var links={}; dots.querySelectorAll('a').forEach(function(a){links[a.getAttribute('href').slice(1)]=a});
  var io=new IntersectionObserver(function(entries){
    entries.forEach(function(en){
      if(!en.isIntersecting)return;
      var id=en.target.id;
      Object.keys(links).forEach(function(k){links[k].classList.toggle('on',k===id)});
      dots.classList.toggle('on-dark',DARK.some(function(c){ return en.target.classList.contains(c); }));
      try{ history.replaceState(null,'',id==='top'?location.pathname+location.search:'#'+id); }catch(e){}
    });
  },{rootMargin:'-45% 0px -45% 0px'});
  Object.keys(links).forEach(function(k){var el=document.getElementById(k); if(el)io.observe(el)});
})();
(function(){
  // Settle on a screen: once scrolling has stopped for a moment, and the
  // next screen in the scroll's direction starts within 46% of the window,
  // glide to it, easing in and out. Farther away, the page stays where the
  // reader left it; a turn of the wheel during the glide stops it. Not on
  // phones, short windows, with a deck open, or for readers who want less
  // motion.
  var big=window.matchMedia('(min-width:761px) and (min-height:701px)');
  var calm=window.matchMedia('(prefers-reduced-motion: reduce)');
  var screens=[].slice.call(document.querySelectorAll('.hero, .phero, section'));
  var timer=null, gliding=false, NAV=60, REACH=0.46, WAIT=150, GLIDE=700;
  var lastY=window.scrollY, dir=0, frame=0;
  var ease=function(x){ return x<.5 ? 4*x*x*x : 1-Math.pow(-2*x+2,3)/2; };
  function stop(){ if(gliding){ cancelAnimationFrame(frame); gliding=false; lastY=window.scrollY; } }
  function glide(to){
    var from=window.scrollY, t0=performance.now(); gliding=true;
    (function step(now){
      var k=Math.min(1,(now-t0)/GLIDE);
      window.scrollTo({top:from+(to-from)*ease(k),behavior:'instant'});
      if(k<1&&gliding) frame=requestAnimationFrame(step); else { gliding=false; lastY=window.scrollY; }
    })(t0);
  }
  function settle(){
    if(!big.matches||calm.matches||document.documentElement.classList.contains('pv-open'))return;
    // Only in the direction of the scroll: going down it moves on to a
    // screen that is near, and never pulls the reader back.
    var best=null, dist=Infinity;
    screens.forEach(function(s){ var d=s.getBoundingClientRect().top-NAV;
      if(dir>0&&d<0)return; if(dir<0&&d>0)return;
      if(Math.abs(d)<Math.abs(dist)){dist=d;best=s;} });
    var end=document.documentElement.scrollHeight-window.innerHeight-window.scrollY;
    if(!best||Math.abs(dist)<3||Math.abs(dist)>window.innerHeight*REACH)return;
    if(dist>0&&end<3)return;   // at the very bottom: the footer's place
    glide(window.scrollY+dist);
  }
  ['wheel','touchstart','keydown','mousedown'].forEach(function(ev){ window.addEventListener(ev,stop,{passive:true}); });
  window.addEventListener('scroll',function(){
    if(gliding)return;
    var y=window.scrollY; if(y!==lastY){ dir=y>lastY?1:-1; lastY=y; }
    clearTimeout(timer); timer=setTimeout(settle,WAIT);
  },{passive:true});
})();
(function(){
  // Fill the screen: a screen whose content leaves part of the window empty
  // is drawn larger, up to MAX, until it fills it — the same layout, every
  // line where it was, only bigger (CSS zoom). One that already fills the
  // window, or runs past it, stays as it is. Measured on load, once the
  // fonts are in, and when the window changes size; not on phones or short
  // windows, where screens are not kept a window high.
  var big=window.matchMedia('(min-width:761px) and (min-height:701px)');
  var MAX=1.25, NAV=60;
  var wraps=[].slice.call(document.querySelectorAll('.hero > .wrap, .phero > .wrap, section > .wrap'));
  if(!wraps.length || !('zoom' in document.documentElement.style))return;
  // The column keeps its width on the page: zoomed by z, its max-width is
  // divided by z, so the lines wrap within the same edges as the nav's and
  // the screen grows only in height. The screen is measured whole, at its
  // natural height, and z is found by halving the interval.
  function set(w,z,max){ w.style.zoom=z===1?'':z; w.style.maxWidth=z===1?'':(max/z)+'px'; }
  function fit(){
    wraps.forEach(function(w){ set(w,1); });
    if(!big.matches)return;
    var room=window.innerHeight-NAV-4;
    wraps.forEach(function(w){
      var box=w.parentNode, max=parseFloat(getComputedStyle(w).maxWidth);
      if(!max)return;
      box.style.minHeight='0';
      var tall=function(){ return box.offsetHeight>room; };
      if(!tall()){
        var lo=1, hi=MAX;
        set(w,hi,max);
        if(tall()){
          for(var i=0;i<7;i++){ var mid=(lo+hi)/2; set(w,mid,max); if(tall()) hi=mid; else lo=mid; }
          set(w,lo>1.02?Math.floor(lo*1000)/1000:1,max);
        }
      }
      box.style.minHeight='';
    });
  }
  // Grown screens move the one an address names (#formats) further down
  // than the browser scrolled to: until the reader scrolls, each fit goes
  // back to it.
  var moved=false;
  ['wheel','touchstart','keydown','mousedown'].forEach(function(ev){ window.addEventListener(ev,function(){ moved=true; },{passive:true,once:true}); });
  function refit(){
    fit();
    var el=!moved && location.hash.length>1 && document.getElementById(location.hash.slice(1));
    if(el) window.scrollTo({top:el.getBoundingClientRect().top+window.scrollY-NAV,behavior:'instant'});
  }
  var t=0;
  window.addEventListener('resize',function(){ clearTimeout(t); t=setTimeout(fit,150); });
  refit();
  if(document.fonts&&document.fonts.ready) document.fonts.ready.then(refit);
  window.addEventListener('load',refit);
})();
