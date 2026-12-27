/* A deck shown inside a page (index.html, a material): a picture of it
   first, the deck itself once the reader moves and the frame is near.

   A search engine renders a page in a very tall window and never scrolls,
   so loading="lazy" counts as on screen there, and the whole deck, its own
   <h1> included, is read as this page's text. A scroll, a pointer or a key
   is what only a reader gives; after it, loading="lazy" does the rest. The
   frame carries data-deck="<address>" and no src; the picture is
   .deck-poster in the same .deck-live box. */
(function(){
  var frames=document.querySelectorAll('iframe[data-deck]');
  // The list of decks in index.html gives the frame an address too.
  frames.forEach(function(f){
    f.addEventListener('load',function(){ if(f.getAttribute('src')) f.closest('.deck-live').classList.add('live'); });
  });
  var signs=['scroll','pointermove','pointerdown','touchstart','keydown','click'];
  function start(){
    signs.forEach(function(s){ window.removeEventListener(s,start); });
    frames.forEach(function(f){ if(!f.getAttribute('src')) f.src=f.dataset.deck; });
  }
  if(window.scrollY>0) start();
  else signs.forEach(function(s){ window.addEventListener(s,start,{passive:true}); });
})();
