// An article's address follows the reader: as a section's heading reaches the
// top of the window, its id goes into the address, so a copied link opens
// where the reader was. Loaded by every page site/build.py builds as an
// article; the ids are the ones the build gives each <h2>, and the one an
// <h3> has when a link leads to it. The team page loads it too, and marks
// its sections and each implementation with data-place (site/team_page.py).
(function(){
  var heads=[].slice.call(document.querySelectorAll('main.prose h2[id],main.prose h3[id],[data-place][id]'));
  if(!heads.length || !window.history || !history.replaceState) return;
  var LINE=110;        // under the sticky bar, a little past a heading's scroll-margin
  var shown=location.hash.slice(1), waiting=false;

  function current(){
    // At the very bottom the last place is the one in view, though its top
    // never reaches the line.
    var end=document.documentElement;
    if(end.scrollTop>0 && end.scrollTop+window.innerHeight>=end.scrollHeight-2) return heads[heads.length-1].id;
    var id='';
    for(var i=0;i<heads.length;i++){
      if(heads[i].getBoundingClientRect().top<=LINE) id=heads[i].id; else break;
    }
    return id;
  }
  // An address that names a place inside a section (a link someone followed)
  // stays while that place is still in view.
  function inner(){
    var el=shown && document.getElementById(shown);
    if(!el || heads.indexOf(el)>=0) return false;
    var r=el.getBoundingClientRect();
    return r.bottom>0 && r.top<window.innerHeight;
  }
  // A link to a section lands on it and stays: what loads above (a picture,
  // the emulator) moves the section, and the page goes back to it, until the
  // reader moves or a few seconds pass. Not on a reload or on Back, where the
  // browser returns the reader to the line they were on.
  var held=null, timer=0;
  function letGo(){ held=null; clearTimeout(timer); }
  function hold(){
    letGo();
    var el=location.hash.length>1 && document.getElementById(location.hash.slice(1));
    if(!el || !el.closest('main.prose')) return;
    held=el; shown=el.id; timer=setTimeout(letGo,5000);
  }
  if(window.ResizeObserver){
    var opened=performance.getEntriesByType && performance.getEntriesByType('navigation')[0];
    if(!opened || opened.type==='navigate') hold();
    // A new address from a click is a link followed; from Back, it is not.
    var clicked=false;
    window.addEventListener('click',function(e){ var a=e.target.closest && e.target.closest('a[href*="#"]'); clicked=!!a && a.hash!==location.hash; });
    window.addEventListener('hashchange',function(){ if(clicked) hold(); else letGo(); clicked=false; });
    ['wheel','touchstart','keydown','mousedown'].forEach(function(e){ window.addEventListener(e,letGo,{passive:true}); });
    new ResizeObserver(function(){ if(held) held.scrollIntoView({behavior:'instant'}); }).observe(document.body);
  }

  function follow(){
    waiting=false;
    if(held) return;
    // An open dialog (a team profile, #<person>) owns the address until it closes.
    if(inner() || document.querySelector('dialog[open]')) return;
    var id=current();
    if(id===shown) return;
    shown=id;
    // replaceState, not location.hash: no jump, and Back still leaves the page.
    try{ history.replaceState(history.state,'',id?'#'+id:location.pathname+location.search); }catch(e){}
  }
  window.addEventListener('scroll',function(){
    if(waiting) return;
    waiting=true;
    requestAnimationFrame(follow);
  },{passive:true});
})();
