// An article's address follows the reader: as a section's heading reaches the
// top of the window, its id goes into the address, so a copied link opens
// where the reader was. Loaded by every page site/build.py builds as an
// article; the ids are the ones the build gives each <h2>, and the one an
// <h3> has when a link leads to it.
(function(){
  var heads=[].slice.call(document.querySelectorAll('main.prose h2[id],main.prose h3[id]'));
  if(!heads.length || !window.history || !history.replaceState) return;
  var LINE=110;        // under the sticky bar, a little past a heading's scroll-margin
  var shown=location.hash.slice(1), waiting=false;

  function current(){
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
  function follow(){
    waiting=false;
    if(inner()) return;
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
