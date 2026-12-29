/* Optional presentation layer. Existing renderer state messages are unchanged. */
(() => {
  if (document.documentElement.dataset.agpEnhanced === 'true') return;
  let names = {}, labels;
  function updateHUD() {
    const hud = document.getElementById('hud');
    if (!hud || !Object.keys(names).length) return;
    const walker = document.createTreeWalker(hud, NodeFilter.SHOW_TEXT);
    const nodes=[];while(walker.nextNode())nodes.push(walker.currentNode);
    for (const node of nodes) node.textContent=node.textContent.replace(/\b([a-z_]+)=([^\s]+)/g,(_,key,value)=>`${names[key]||key}: ${value==='true'?'да':value==='false'?'нет':value==='-'?'—':value}`);
  }
  let frame={};
  function addLegend() {
    const svg=document.getElementById('board');
    if(!labels||!svg||document.getElementById('agp-renderer-legend'))return;
    const legend=document.createElement('div');legend.id='agp-renderer-legend';legend.setAttribute('aria-label','Обозначения карты');
    Object.assign(legend.style,{display:'flex',flexWrap:'wrap',gap:'4px 12px',font:'12px/1.5 system-ui,sans-serif',marginTop:'8px'});
    Object.entries(labels).slice(0,8).forEach(([value,label])=>{const item=document.createElement('span');item.textContent=`${value} — ${label}`;legend.append(item)});
    (svg.closest('.wrap')||svg.parentElement).append(legend);
    const tip=document.createElement('div');tip.hidden=true;Object.assign(tip.style,{position:'fixed',top:'8px',left:'8px',zIndex:'20',padding:'5px 8px',borderRadius:'5px',background:'#081524ee',color:'#e8f2ff',font:'12px system-ui,sans-serif',pointerEvents:'none'});document.body.append(tip);
    svg.addEventListener('pointermove',event=>{
      tip.hidden=true;
      const board=Array.isArray(frame.board)?frame.board:frame.maze;
      if(!Array.isArray(board)||!Array.isArray(board[0]))return;
      let point={x:event.clientX,y:event.clientY},box=svg.getBoundingClientRect();
      if(svg instanceof SVGSVGElement && svg.viewBox.baseVal.width && svg.viewBox.baseVal.height){
        const matrix=svg.getScreenCTM();
        if(!matrix)return;
        point=new DOMPoint(event.clientX,event.clientY).matrixTransform(matrix.inverse());
        box=svg.viewBox.baseVal;
      }
      if(!box.width||!box.height)return;
      const x=Math.floor((point.x-box.x)*board.length/box.width),y=Math.floor((point.y-box.y)*board[0].length/box.height);
      if(x<0||y<0||x>=board.length||y>=board[0].length)return;
      const value=board[x][y];
      tip.textContent=`(${x}, ${y}) · ${labels[String(value)]||`значение ${value}`}`;
      tip.hidden=false;
    });
    svg.addEventListener('pointerleave',()=>{tip.hidden=true});
  }

  function fit() {
    const svg=document.getElementById('board'),wrap=svg?.closest('.wrap');
    const board=Array.isArray(frame.board)?frame.board:frame.maze;
    if(!svg||!wrap||!Array.isArray(board)||!Array.isArray(board[0]))return;
    const w=board.length,h=board[0].length;
    if(!w||!h)return;
    svg.style.aspectRatio=`${w}/${h}`;
    const legend = document.getElementById('agp-renderer-legend');
    const stats = document.getElementById('stats');
    if (svg.matches('div.grid') && stats) {
      // Keep the text at the full pane width. Wrapping it to the board width
      // would change the available height every time the board is resized.
      wrap.style.width = 'auto';
      wrap.style.padding = innerWidth < 480 || innerHeight < 420 ? '8px' : '16px';
      const padding = parseFloat(getComputedStyle(wrap).paddingTop);
      const reserved = 2 * padding + stats.offsetHeight + 14 + (legend ? legend.offsetHeight + 8 : 0);
      const size = Math.min(innerWidth - 2 * padding, (innerHeight - reserved) * w / h);
      svg.style.width = Math.max(40, Math.floor(Math.min(size, 520, .82 * Math.min(innerWidth, innerHeight)))) + 'px';
      return;
    }
    const reserve=(document.getElementById('hud')?.offsetHeight||24)+(legend?.offsetHeight||0)+40;
    wrap.style.width=`${Math.max(40,Math.min(innerWidth-24,(innerHeight-reserve)*w/h))}px`;
  }
  window.addEventListener('message',e=>{if(e.source!==parent)return;if(e.data?.type==='agp.renderer.init'){const ui=e.data.payload?.presentation;names=ui?.hud||{};labels=ui?.legend;updateHUD();addLegend();fit();return}if(e.data?.type!=='agp.renderer.state')return;frame=e.data.payload?.frame||{};updateHUD();addLegend();fit()});
  window.addEventListener('resize',fit);
  window.addEventListener('keydown',event=>{if(['Space','ArrowLeft','ArrowRight','Digit1','Digit2','Digit3','Escape'].includes(event.code)&&!event.ctrlKey&&!event.metaKey&&!event.altKey){event.preventDefault();parent.postMessage({type:'agp.renderer.shortcut',payload:{code:event.code,key:event.key}},'*')}});
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',updateHUD);else updateHUD();
})();
