/* The pilot's baseline sheet in the browser (pilot-baseline.html, built by
   site/build.py from site/pilot_sheet.py). The rows come from the page's
   data-rows; what is typed is kept in this browser's localStorage and goes
   nowhere else. "Save as CSV" writes the columns of pilot-baseline.csv, so
   git-baseline.py --into and any spreadsheet take the file; "Load a CSV"
   reads that file, or what git-baseline.py --format sheet printed. */
(function(){
  var root=document.getElementById('sheet'); if(!root)return;
  var ROWS=JSON.parse(root.dataset.rows), EXAMPLE=JSON.parse(root.dataset.example);
  var KEY='sclaude.pilot-baseline.v2', HEAD=['Group','Metric','Source','How to get it','Start (before the pilot)','Week 6','Final (week 13)','Comment'];
  var EX=EXAMPLE.map(function(r){ return r.map(function(x){ return x===''?'':String(x); }); });
  var MEASURED=ROWS.filter(function(r){ return r.better; }).length;
  var saved=null, mine=load(), showing=false, inputs=[];

  // Kept by the metric's name, not its place, so a row added to the sheet
  // later leaves what was typed in the others where it was; a name that
  // lost or gained its unit in brackets is still found.
  function load(){
    var by={};
    try{ var v=JSON.parse(localStorage.getItem(KEY)||'null'); if(v&&v.rows){ by=v.rows; saved=v.saved||null; } }catch(e){}
    var bareBy={}; Object.keys(by).forEach(function(k){ bareBy[bare(k)]=by[k]; });
    return ROWS.map(function(r){ var x=by[r.metric]||bareBy[bare(r.metric)]; return Array.isArray(x)&&x.length===4 ? x.map(String) : ['','','','']; });
  }
  function keep(){
    var rows={}; ROWS.forEach(function(r,i){ if(mine[i].some(function(x){ return x!==''; })) rows[r.metric]=mine[i]; });
    saved=Date.now();
    try{ localStorage.setItem(KEY,JSON.stringify({rows:rows, saved:saved})); state(); }
    catch(e){ state('Could not keep this sheet in the browser (private mode, or storage is off): save it as CSV.'); }
  }
  // Under the toolbar: that the sheet is kept here, and since when.
  function state(problem){
    var el=root.querySelector('.sp-saved'); if(!el)return;
    if(problem){ el.textContent=problem; el.classList.add('bad'); return; }
    el.classList.remove('bad');
    if(!saved){ el.textContent='What you type is kept in this browser only.'; return; }
    var d=new Date(saved), now=new Date(), hm=d.toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'});
    el.textContent='Kept in this browser · '+(d.toDateString()===now.toDateString() ? 'saved at '+hm : 'last saved '+d.toLocaleDateString()+' '+hm)+'. Nothing is sent anywhere.';
  }
  function values(){ return showing ? EX : mine; }
  // A number as people type it: a decimal comma, a currency sign before or after it, a unit such as % or h after it.
  function num(text){ var t=String(text).trim().replace(',','.').replace(/^[$€£]\s*|\s*[$€£]$/g,'').replace(/\s*(%|h|hours?)$/i,''); if(t===''||isNaN(+t)) return null; return +t; }

  // The change of a later column against Start: points for a percentage,
  // a per cent of Start for the rest; better or worse by the row's way.
  function change(i,later){
    var r=ROWS[i], v=values()[i], a=num(v[0]), b=num(v[later]);
    if(!r.better||a===null||b===null) return {text:'', tone:''};
    var d=b-a, text;
    if(r.share) text=(d>0?'+':'')+d.toFixed(1)+' pp';
    else if(a===0) return d===0 ? {text:'0%', tone:'same'} : {text:'—', tone:''};
    else text=(d>0?'+':'')+Math.round(d/a*100)+'%';
    var tone = d===0 ? 'same' : ((d<0)===(r.better==='lower') ? 'good' : 'bad');
    return {text:text, tone:tone};
  }

  // A comment's box grows with its text rather than hiding the end of it.
  function grow(t){ t.style.height='auto'; t.style.height=t.scrollHeight+2+'px'; }
  function cell(tag,cls,text){ var e=document.createElement(tag); if(cls)e.className=cls; if(text!=null)e.textContent=text; return e; }

  function draw(){
    ROWS.forEach(function(r,i){
      var body=root.querySelector('tbody[data-group="'+r.group+'"]');
      var tr=document.createElement('tr');
      var th=cell('th','sp-metric'); th.scope='row';
      th.appendChild(cell('b',null,r.metric));
      th.appendChild(cell('small',null,r.source+' · '+r.how));
      tr.appendChild(th);
      tr.appendChild(cell('td','sp-way', r.better==='lower'?'↓ lower':r.better==='higher'?'↑ higher':''));
      var row=[];
      [0,1,2].forEach(function(k){
        var td=cell('td','sp-in'), inp=document.createElement('input');
        inp.type='text'; inp.inputMode=r.better?'decimal':'text';
        inp.setAttribute('aria-label',r.metric+' — '+['start','week 6','final'][k]);
        if(!r.better) inp.placeholder='notes';
        inp.addEventListener('input',function(){ mine[i][k]=inp.value; keep(); refresh(); });
        td.appendChild(inp); tr.appendChild(td); row.push(inp);
      });
      tr.appendChild(cell('td','sp-delta')); tr.appendChild(cell('td','sp-delta'));
      var td=cell('td','sp-in sp-note'), note=document.createElement('textarea');
      note.rows=1; note.setAttribute('aria-label',r.metric+' — comment');
      note.addEventListener('input',function(){ mine[i][3]=note.value; keep(); grow(note); });
      td.appendChild(note); tr.appendChild(td); row.push(note);
      body.appendChild(tr); inputs.push({row:row, deltas:tr.querySelectorAll('.sp-delta')});
    });
  }

  function refresh(){
    var v=values(), good=0, bad=0, same=0, open=0;
    inputs.forEach(function(x,i){
      x.row.forEach(function(inp,k){ if(document.activeElement!==inp||showing) inp.value=v[i][k]; inp.readOnly=showing; });
      grow(x.row[3]);
      [1,2].forEach(function(later,j){
        var c=change(i,later), td=x.deltas[j];
        td.textContent=''; if(c.text) td.appendChild(cell('span',null,c.text));
        td.className='sp-delta'+(c.tone?' '+c.tone:'');
      });
      if(ROWS[i].better){ var c=change(i,2); if(c.tone==='good')good++; else if(c.tone==='bad')bad++; else if(c.tone==='same')same++; else open++; }
    });
    var score=root.querySelector('.sp-score');
    score.innerHTML = open===MEASURED ? 'Final against start: <span>nothing to compare yet</span>'
      : 'Final against start: <b class="good">'+good+' better</b> <b class="bad">'+bad+' worse</b> '+(same?'<span>'+same+' unchanged</span> ':'')+'<span>'+open+' not compared</span>';
    root.querySelector('.sp-banner').hidden=!showing;
    root.classList.toggle('is-example',showing);
    var ex=root.querySelector('[data-act="example"]');
    ex.textContent=showing?'Back to my sheet':'Show an example'; ex.setAttribute('aria-pressed',showing);
  }

  function say(text){ var m=root.querySelector('.sp-msg'); m.textContent=text; m.hidden=!text; }

  // CSV, as RFC 4180 has it: quoted fields, doubled quotes, any line ending.
  function parse(text){
    var rows=[], row=[], f='', q=false;
    text=text.replace(/^﻿/,'');
    for(var i=0;i<text.length;i++){
      var ch=text[i];
      if(q){ if(ch==='"'){ if(text[i+1]==='"'){ f+='"'; i++; } else q=false; } else f+=ch; }
      else if(ch==='"') q=true;
      else if(ch===','){ row.push(f); f=''; }
      else if(ch==='\n'||ch==='\r'){ if(ch==='\r'&&text[i+1]==='\n')i++; row.push(f); rows.push(row); row=[]; f=''; }
      else f+=ch;
    }
    if(f!==''||row.length){ row.push(f); rows.push(row); }
    return rows;
  }
  function field(s){ s=String(s); return /[",\n\r]/.test(s) ? '"'+s.replace(/"/g,'""')+'"' : s; }
  // A metric matched by its name, or by its name without the unit in
  // brackets, which a table saved before the units were added lacks.
  function bare(m){ return String(m).replace(/\s*\((hours|%)\)\s*$/,''); }

  function loadCsv(text){
    var rows=parse(text), by={}, n=0;
    rows.slice(1).forEach(function(r){ if(r.length>1){ by[r[1]]=r; by[bare(r[1])]=by[bare(r[1])]||r; } });
    ROWS.forEach(function(r,i){
      var got=by[r.metric]||by[bare(r.metric)]; if(!got)return;
      [4,5,6,7].forEach(function(c,k){ var x=(got[c]||'').trim(); if(x!==''){ mine[i][k]=x; n++; } });
    });
    showing=false; keep(); refresh();
    say(n ? 'Loaded '+n+' cell'+(n===1?'':'s')+'. Cells the file left empty keep what was here.' : 'Nothing in that file matched the sheet’s metrics.');
  }

  function save(){
    var lines=[HEAD.map(field).join(',')];
    var v=values();
    ROWS.forEach(function(r,i){ lines.push([r.group,r.metric,r.source,r.how].concat(v[i]).map(field).join(',')); });
    var a=document.createElement('a');
    a.href=URL.createObjectURL(new Blob([lines.join('\n')+'\n'],{type:'text/csv'}));
    a.download=showing?'pilot-baseline-example.csv':'pilot-baseline.csv';
    document.body.appendChild(a); a.click(); a.remove();
  }

  draw(); refresh(); state();
  root.querySelector('.sp-load input').addEventListener('change',function(e){
    var file=e.target.files[0]; if(!file)return;
    file.text().then(loadCsv); e.target.value='';
  });
  root.addEventListener('click',function(e){
    var b=e.target.closest('[data-act]'); if(!b)return;
    var act=b.dataset.act;
    if(act==='example'){ showing=!showing; say(''); refresh(); }
    else if(act==='save') save();
    else if(act==='print') window.print();
    else if(act==='clear'){
      if(showing){ showing=false; refresh(); return; }
      if(confirm('Clear every number and comment on this sheet?')){ mine=ROWS.map(function(){ return ['','','','']; }); keep(); say(''); refresh(); }
    }
  });
})();
