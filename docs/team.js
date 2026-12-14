/* The team page (site/team_page.py): a card opens the person's profile, a
   <dialog> already in the page. An open profile has an address of its own,
   #<slug>, so a link can open it; Back closes it. */
(function(){
  if(typeof HTMLDialogElement==='undefined') return;
  var pushed=false;
  function named(){ var d=document.getElementById(location.hash.slice(1)); return d&&d.classList.contains('tm-dlg')?d:null; }
  function show(d){ if(d.open) return; document.body.style.overflow='hidden'; d.showModal(); d.querySelector('.tm-x').focus(); d.querySelector('.tm-sheet').scrollTop=0; }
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
