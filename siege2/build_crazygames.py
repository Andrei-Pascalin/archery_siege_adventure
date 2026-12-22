import os
import re
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, 'index.html')
DST = os.path.join(ROOT, 'crazygames', 'index.html')

s = open(SRC, encoding='utf-8').read()


def rep(old, new):
    global s
    if s.count(old) != 1:
        sys.exit('Expected exactly one match for: ' + old[:80])
    s = s.replace(old, new)


s = re.sub(r'<meta name="claude:search"[^>]*>\n', '', s)
rep('<link rel="preconnect" href="https://fonts.googleapis.com">\n', '')
rep('<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n', '')
rep('<link href="https://fonts.googleapis.com/css2?family=Pirata+One&family=Alegreya+Sans:wght@400;700;800&display=swap" rel="stylesheet">',
    '<link rel="stylesheet" href="fonts/fonts.css">\n<script src="https://sdk.crazygames.com/crazygames-sdk-v3.js"></script>')
rep('<script src="https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js"></script>',
    '<script src="lib/three.min.js"></script>')
rep('body{margin:0;background:#0d1016;color:var(--ink);font:16px/1.5 "Alegreya Sans",system-ui,sans-serif;overflow:hidden}',
    'body{margin:0;background:#0d1016;color:var(--ink);font:16px/1.5 "Alegreya Sans",system-ui,sans-serif;overflow:hidden;-webkit-user-select:none;-moz-user-select:none;-ms-user-select:none;user-select:none;-webkit-touch-callout:none}')

rep("const $=i=>document.getElementById(i);\n", """const $=i=>document.getElementById(i);
const SAVE_KEY='archerySiege.settings';
const CG={on:false,sdk:null,playing:false,
  init(){
    const s=window.CrazyGames&&window.CrazyGames.SDK;
    if(!s)return Promise.resolve();
    this.sdk=s;
    return s.init().then(()=>{this.on=s.environment==='crazygames'||s.environment==='local';if(this.on&&this.playing)this.call(k=>k.game.gameplayStart())}).catch(()=>{this.on=false});
  },
  call(f){if(!this.on)return;try{f(this.sdk)}catch(e){}},
  start(){if(this.playing)return;this.playing=true;this.call(k=>k.game.gameplayStart())},
  stop(){if(!this.playing)return;this.playing=false;this.call(k=>k.game.gameplayStop())},
  happy(){this.call(k=>k.game.happytime())},
  midgame(done){
    if(!this.on){done();return}
    const ov=document.getElementById('ov');let fin=false;
    const end=()=>{if(fin)return;fin=true;ov.style.pointerEvents='';done()};
    ov.style.pointerEvents='none';
    try{this.sdk.ad.requestAd('midgame',{adStarted:()=>{},adFinished:end,adError:end})}catch(e){end()}
  },
  load(){
    try{const v=this.on?this.sdk.data.getItem(SAVE_KEY):localStorage.getItem(SAVE_KEY);return v?JSON.parse(v):null}catch(e){return null}
  },
  save(o){
    const v=JSON.stringify(o);
    try{if(this.on)this.sdk.data.setItem(SAVE_KEY,v);else localStorage.setItem(SAVE_KEY,v)}catch(e){}
  }
};
""")

rep("  releaseTouches();reset();state='play';paused=false;$('ov').hidden=true;tryLock();",
    "  releaseTouches();reset();state='play';paused=false;$('ov').hidden=true;tryLock();\n  CG.save({diff,ff,pFac,eFac,level,sens});CG.start();")
rep("  if(state!=='play')return;paused=true;releaseTouches();P.drawing=false;P.draw=0;",
    "  if(state!=='play')return;paused=true;releaseTouches();P.drawing=false;P.draw=0;CG.stop();")
rep("  $('go').onclick=()=>{paused=false;$('ov').hidden=true;tryLock()};",
    "  $('go').onclick=()=>{paused=false;$('ov').hidden=true;tryLock();CG.start()};")
rep("  reset();state='menu';paused=false;",
    "  reset();state='menu';paused=false;CG.stop();")
rep("function win(){state='won';", "function win(){state='won';CG.stop();CG.happy();")
rep("function lose(){state='over';", "function lose(){state='over';CG.stop();")
rep("  $('go').onclick=()=>begin(false);$('tutB').onclick=()=>begin(true);wireFac();\n  if($('nextB'))$('nextB').onclick=()=>{level=Math.min(LVL.length-1,level+1);$('lvl').value=level;begin(false)};",
    "  $('go').onclick=()=>CG.midgame(()=>begin(false));$('tutB').onclick=()=>begin(true);wireFac();\n  if($('nextB'))$('nextB').onclick=()=>{level=Math.min(LVL.length-1,level+1);$('lvl').value=level;CG.midgame(()=>begin(false))};")
rep("STORE={get(k){try{return localStorage.getItem(k)}catch(e){return null}},set(k,v){try{localStorage.setItem(k,v)}catch(e){}}};",
    "STORE={get(k){try{return CG.on?CG.sdk.data.getItem(k):localStorage.getItem(k)}catch(e){return null}},set(k,v){try{if(CG.on)CG.sdk.data.setItem(k,v);else localStorage.setItem(k,v)}catch(e){}}};")
rep("  if(e.code==='KeyC'||e.code==='ControlLeft'){P.crouch=!P.crouch}",
    "  if(e.code==='KeyC'){P.crouch=!P.crouch}\n  if(/^Arrow/.test(e.code))e.preventDefault();")
rep("setupMenu();\n", """setupMenu();
CG.init().then(()=>{
  loadProgress();const o=CG.load();
  if(o){if(o.diff in DIFF)diff=o.diff;ff=!!o.ff;if(o.pFac in FAC)pFac=o.pFac;if(o.eFac in FAC&&o.eFac!==pFac)eFac=o.eFac;
  if(o.level>=0&&o.level<LVL.length)level=o.level;if(o.sens>0)sens=o.sens}
  if(state==='menu'){$('card').innerHTML=menuHTML;setupMenu()}
});
""")

os.makedirs(os.path.dirname(DST), exist_ok=True)
open(DST, 'w', encoding='utf-8').write(s)
print('Wrote ' + DST)
