/* The team page (site/team_page.py): a card opens the person's profile, a
   <dialog> already in the page. An open profile has an address of its own,
   #<slug>, so a link can open it; Back closes it. */
(function(){
  if(typeof HTMLDialogElement==='undefined') return;
  var pushed=false;
  function named(){ var d=document.getElementById(location.hash.slice(1)); return d&&d.classList.contains('tm-dlg')?d:null; }
  // A profile taller than a laptop window is drawn smaller as a whole, like a
  // slide, rather than squeezed or scrolled: its proportions stay. Below FLOOR
  // the text would be too small, and the sheet scrolls instead. A phone, one
  // column, scrolls as it always did. --z keeps the height caps in screen pixels.
  // A browser without zoom keeps the scrolling sheet: --z alone would lift the caps.
  var FLOOR=0.66, wide=window.matchMedia('(min-width:821px)'), can=window.CSS&&CSS.supports('zoom','1');
  function fit(d){
    d.style.zoom=''; d.style.removeProperty('--z');
    if(!wide.matches||!can) return;
    var z=Math.max(FLOOR,Math.min(1,Math.floor(1000*(window.innerHeight-34)/(d.querySelector('.tm-sheet').scrollHeight+2))/1000));
    // Scaled text wraps a little differently: measure again, smaller, until it fits.
    for(var s=d.querySelector('.tm-sheet'),i=0;z<1&&i<4;i++){
      d.style.zoom=z; d.style.setProperty('--z',z);
      if(s.scrollHeight<=s.clientHeight+1||z<=FLOOR) break;
      z=Math.max(FLOOR,Math.floor(1000*z*s.clientHeight/s.scrollHeight)/1000);
    }
  }
  // Again when the window changes, and whenever fonts finish loading: a profile
  // opened before they came in measured the fallback font.
  function refit(){ document.querySelectorAll('.tm-dlg[open]').forEach(fit); }
  window.addEventListener('resize',refit);
  if(document.fonts) document.fonts.addEventListener('loadingdone',refit);
  function show(d){ if(d.open) return; document.body.style.overflow='hidden'; d.showModal(); fit(d); d.querySelector('.tm-x').focus(); d.querySelector('.tm-sheet').scrollTop=0; }
  function sync(){
    var want=named();
    document.querySelectorAll('.tm-dlg[open]').forEach(function(d){ if(d!==want){ pushed=false; d.close(); } });
    if(want) show(want);
  }
  document.querySelectorAll('[data-person]').forEach(function(b){
    b.addEventListener('click',function(){ history.pushState(null,'','#'+b.dataset.person); pushed=true; sync(); });
  });
  document.querySelectorAll('.tm-dlg').forEach(function(d){
    d.querySelector('.tm-x').addEventListener('click',function(){ d.close(); });
    // A click on the backdrop lands on the dialog itself, outside the sheet.
    d.addEventListener('click',function(e){ if(e.target===d) d.close(); });
    d.addEventListener('close',function(){
      document.body.style.overflow='';
      // Opened here: step back over our own entry. Opened from a link: drop the hash.
      if(named()===d){ if(pushed){ pushed=false; history.back(); } else history.replaceState(null,'',location.pathname+location.search); }
    });
  });
  window.addEventListener('popstate',sync);
  sync();
})();
