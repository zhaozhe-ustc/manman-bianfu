'use strict';
const $=s=>document.getElementById(s);
let state,a,v,tab='总览',operation='',polling=false;
const esc=x=>String(x??'').replace(/[&<>"']/g,x=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[x]));
const num=(x,n=2)=>x==null?'—':(+x).toLocaleString('zh-CN',{minimumFractionDigits:n,maximumFractionDigits:n});
const pct=x=>x==null?'—':num(x)+'%';
const btn=(label,act,c='',style='')=>`<button type="button" class="${style}" data-act="${act}" data-code="${c}">${label}</button>`;
const kv=(k,s)=>`<div class="kv"><span>${k}</span><b>${s}</b></div>`;
const note=(s,w=false)=>`<div class="${w?'warn':'info'}">${s}</div>`;
const badge=(s,style='')=>`<span class="badge ${style}">${s}</span>`;
const company=x=>btn(esc(x.name||x.code),'detail',x.code,'link')+`<small>${x.code}　${esc(x.industry)}</small>`;
const table=(head,rows)=>`<div class="scroll"><table><thead><tr>${head.split(' ').map(h=>'<th>'+h+'</th>').join('')}</tr></thead><tbody>${rows.map(row=>'<tr>'+row.map(x=>'<td>'+x+'</td>').join('')+'</tr>').join('')}</tbody></table></div>`;
const grow=x=>`<span class="${x<0?'red':'green'}">${pct(x)}</span>`;
const stat=(k,s,h,cl='')=>`<div class="stat"><small>${k}</small><strong class="${cl}">${s}</strong><small>${h}</small></div>`;
const txt=()=>Object.entries(a.positions).map(([c,n])=>c+' '+n+' '+(v?.held.find(x=>x.code===c)?.name||'')).join('\n');
async function api(path,p={}){
 const res=await fetch('/'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...p,revision:a?.revision,snapshot:v?.updated??null})});
 const data=await res.json();if(!res.ok)throw Error(data.error||'操作未保存');return data;
}
function message(s){$('message').textContent=s}
function load(s){
 state=s;a=s.account;v=s.analysis;render();
 message(s.job.error||s.job.message);
 if(s.job.busy&&!polling)poll();
}
async function poll(){
 polling=true;$('refresh').disabled=true;
 try{
  while(true){
   const j=await api('status');message(j.error||j.message);
   if(!j.busy){load(await api('view'));break}
   await new Promise(r=>setTimeout(r,1100));
  }
 }catch(e){message(e.message)}finally{polling=false;$('refresh').disabled=false}
}
function render(){
 if(!v){
  $('heading').textContent='先更新收盘数据';
  $('body').innerHTML='<section>已录入 '+Object.keys(a.positions).length+' 只股票。首次联网会读取公开财报、分红、交易日历与未复权收盘数据，通常需要几分钟。'+note('只查询股票代码，不发送股数、现金或成交记录。')+'</section>';
  return;
 }
 const cnt=v.held.length, total=v.sellCount, review=v.held.filter(x=>x.action==='待核对').length;
 $('day').textContent=`${v.day} 收盘　/　正式 V5 · 方案 C　/　${v.stale?'历史快照':'本地复核'}`;
 $('heading').textContent=`${v.stale?'历史信号 · ':''}${total?'清仓信号 '+total+' 只':'无清仓信号'}，${v.plans.length?'计划买入 '+v.plans.length+' 只':'暂无买入计划'}`;
 $('metrics').innerHTML=stat('股票市值 · 元',num(v.marketValue),`${cnt} 只持仓　·　上限 20 只`)+
 stat('可用现金 · 元',a.cash===null?'待填写':num(a.cash),a.cash===null?'填入现金后计算建仓金额':'账户净资产 '+num(v.nav))+
 stat('拟清仓市值 · 元',num(v.missing.length?null:v.sellValue),'按收盘估算，尚未扣费',total?'red':'')+
 stat('单只目标 · 元',num(v.target),'最低计划额 '+num(v.minimum),'green');
 let notice=[];
 if(v.stale)notice.push('数据可能已过期，请先更新收盘数据。若为节假日，请核对最近交易日。');
 if(a.note)notice.push(esc(a.note));
 if(cnt>20)notice.push(`持仓超出上限 ${cnt-20} 只，按既有规则退出，超限本身不触发卖出。`);
 if(review||v.missing.length)notice.push(`持仓数据待核对 ${Math.max(review,v.missing.length)} 只。`);
 if(v.uncertain.length||v.missed.length||v.turnoverMissing.length)notice.push('部分候选数据不完整，排名仅覆盖已核实样本。');
 $('notice').innerHTML=notice.length?note(notice.join('　'),true):'';
 $('tabs').innerHTML=['总览','全部持仓','买入筛选','操作记录','数据说明'].map(x=>btn(x,'tab',x,x===tab?'active':'')).join('');
 $('body').innerHTML=({'总览':overview,'全部持仓':holdings,'买入筛选':buys,'操作记录':historyPage,'数据说明':sources}[tab])();
}
function planTable(){
 return table('股票 排名 股数 收盘价 限价 计划金额 含费预留',v.plans.map(x=>[company(x),x.rank,x.qty,num(x.close),num(x.limit),num(x.amount),num(x.reserve)]));
}
function why(){
 if(!(v.report||v.extra))return '今天没有统一选股安排，也没有已登记的低息单独清仓成交。仅出现卖出信号不产生补位名额。';
 if(!v.slots)return '持股数量已达上限，暂不买入。';
 if(!v.nav)return '请先核对收盘持仓、估值与可用现金。';
 if(!v.plans.length)return '没有满足行业、资金及建仓下限等要求的订单。请查看筛选明细。';
 return '计划仅供下一交易日开盘核对。高于限价、停牌或遇除权息时跳过，不临时换股。';
}
function overview(){
 const sales=v.held.filter(x=>x.cause);
 const low=sales.filter(x=>x.cause===state.reasons[0]).length;
 let left=`<section><div class="row"><h2>清仓检查　${badge(sales.length+' 只','sell')}</h2>${btn('保存本次复核','review')}</div>
 <p class="muted">次一交易日开盘尝试清仓。未成交时保留首次原因，登记实际成交后再计算补位。</p>`;
 left+=sales.length?table('股票 清仓股数 收盘价 股息率 扣非同比 触发原因',sales.map(x=>[company(x),x.shares,num(x.close),pct(x.rate),grow(x.growth),badge(esc(x.cause),'sell')+`<small>${x.locked?'已保留 '+x.locked:'待确认'}${x.issues.length?' · 需核对':''}</small>`])):note('未发现新的清仓条件。缺失数据请在全部持仓中核对。');
 left+=`<p class="muted">单独低息 ${low} 只　·　扣非下降或双重触发 ${sales.length-low} 只</p></section>`;
 const units=Array.from({length:20},(_,i)=>'<i class="'+(i<v.held.length?'on':'')+'"></i>').join('');
 let right=`<div class="panel"><div class="row"><h2>买入安排</h2>${badge(v.report?'统一选股日':v.extra?'额外补位':'等待触发','neutral')}</div><div class="units">${units}</div>`+
 kv('当前空位',v.slots+' 只')+kv('今日已成交 · 仅低息',v.extra+' 只')+kv('本次可安排',v.quota+' 只')+kv('通过基础筛选',v.ranked.length+' 只')+
 `<p>${why()}</p>${btn('查看候选与排名 →','tab','买入筛选','primary')}</div>`;
 return `<div class="grid"><div>${left}${v.plans.length?'<section><h2>下一交易日买入计划</h2>'+planTable()+'</section>':''}
 <section><div class="row"><h2>复核步骤</h2>${btn('全部持仓 →','tab','全部持仓','link')}</div>
 <p>① 收盘后更新数据，核对账户。点击股票查看分红、财报与触发价格。</p>
 <p>② 点击“保存本次复核”保留订单和首次清仓原因。实际卖出后更新至成交日收盘，再逐笔登记成交和现金。</p>
 <p>③ 仅低息卖出可额外补位。扣非下降卖出等到 5 月、9 月、11 月统一买入。</p></section></div>
 <aside>${right}<div class="panel"><h2>集中选股日历</h2>${kv('5 月 · 一季报','4 月 30 日后')+kv('9 月 · 半年报','8 月 31 日后')+kv('11 月 · 三季报','10 月 31 日后')}<p class="muted">截止日后的第 2 个交易日收盘选股，第 3 个交易日开盘尝试买入。按上证指数实际交易日识别。</p></div></aside></div>`;
}
function holdings(){
 return `<section><div class="row"><h2>持仓核对 · ${v.held.length} 只</h2>${btn('修改股数与现金','edit')}</div>
 <p class="muted">触发价是分红不变时，令股息率严格低于 3% 的最低分位收盘价。点击股票名称核对原始数据。</p>`+
 table('股票 状态 持股 市值 权重 收盘价 每股分红 股息率 触发价 扣非同比 登记',v.held.map(x=>[company(x),badge(x.action,x.cause?'sell':x.issues.length?'neutral':'')+(x.locked?'<small>已保留</small>':''),x.shares,num(x.value),pct(x.weight),num(x.close),num(x.dps,4),pct(x.rate),num(x.trigger),grow(x.growth),btn('卖出','fill',x.code)]))+'</section>';
}
function buys(){
 return `<section><div class="row"><h2>${v.report?'统一批次 · '+v.report:'卖后补位'}　${v.plans.length} 笔计划</h2>${btn('导出计划 ↓','export')}</div><p>${why()}</p>`+
 (v.plans.length?planTable()+`<p>按限价预留费用后，预计余款 ${num(v.free)} 元。</p>`:'')+
 `<small>计划日净资产 ${num(v.nav)} 元　·　目标 1/15　·　最低 3%　·　限价上浮 2%　·　同一行业最多 3 只</small></section>
 <section><h2>候选排名 · ${v.ranked.length} 只</h2><p class="muted">按未取整股息率降序。候选仅供复核，只有上方生成的订单计入买入计划。</p>`+
 table('股票 排名 收盘价 股息率 扣非同比 盈利报告期 分红财年 年换手 处理',v.ranked.map(x=>[company(x),x.rank,num(x.close),pct(x.rate),grow(x.growth),x.period,x.fy,pct(x.turn),badge(x.why,x.qty?'':'neutral')]))+
 (v.uncertain.length?'<p>暂未入选</p>'+v.uncertain.map(x=>company(x)+' '+esc(x.why)).join('<br>'):'')+'</section>';
}
function archives(){
 return (a.reviews||[]).map(r=>{
 const sales=r.sells.map(x=>[esc(x.name),x.code,'清仓',x.shares,esc(x.reason)]);
 const buys=r.buys.map(x=>[esc(x.name),x.code,'买入',x.qty,'限价 '+num(x.limit)+' 元 · 排名 '+x.rank]);
 return '<details><summary>'+r.day+' 收盘 · 清仓 '+sales.length+' 只，买入 '+buys.length+' 只</summary><small>保存于 '+r.saved+'　现金 '+num(r.cash)+' 元 · 历史复核，不自动顺延</small>'+
   (sales.length+buys.length?table('股票 代码 方向 股数 依据或限价',sales.concat(buys)):'<p>无计划交易</p>')+'</details>'
 }).join('')||'<p class="muted">在总览点击「保存本次复核」归档计划，同时保留首次清仓原因。</p>';
}
function historyPage(){
 return `<section><div class="row"><h2>已登记成交</h2>${state.undo?btn('撤销上次操作','undo'):''}</div>`+
 (a.fills.length?table('日期 股票 方向 股数 卖出原因 成交后现金',[...a.fills].reverse().map(x=>[x.day,esc(x.name)+' '+x.code,x.side,x.shares,x.reason,num(x.cash)])):'<p>尚未登记成交。手动修改持仓不会增加补位名额。</p>')+
 '</section><section><h2>已保存的复核计划</h2>'+archives()+'</section><section><h2>账户变更</h2>'+a.changes.map(x=>kv(x.at,esc(x.label))).join('')+'</section>';
}
function sources(){
 return `<section><h2>数据覆盖</h2>${kv('收盘日',v.day)+kv('上次成功更新（北京时间）',v.updated.slice(0,19).replace('T',' '))+kv('沪深证券基础表',v.universe+' 只')+kv('持仓和初筛后获取行情',v.quotes+' 只')+kv('缺失行情',esc(v.missed.join('、'))||'无')+kv('缺失换手率',esc(v.turnoverMissing.join('、'))||'无')}
 <p>行情与交易日历来自腾讯证券，定期报告与普通现金分红来自东方财富，滚动一年日换手率来自搜狐或东方财富。自动更新会查询股票代码，股数、现金、成交记录仅保存在本机。</p>
 <p>本工具按北京时间 15:10 后读取当日收盘。休市和网络延迟可能产生日期提示。请以页面显示的收盘日为准，在线更新失败时保留上次快照。</p>
 <p>沪深基础名单使用项目 2026 年 12 月数据，申万一级行业沿用 2026-10-22 快照。行业调整及新股需要更新基础表。现金分红按财年归集并折算送转，特别分红、预案变更、撤销、财报重述和停牌请对照原公告复核。数据缺失不作零处理。</p>
 <p>保存复核后，首次清仓原因会持续显示，直到登记成交或在个股详情里解锁。工具不会回放首次录入前的历史委托，间隔多日使用可能漏掉期间的短暂越界。</p>
 <p>仅使用日线拟定计划，成交方式、最低佣金和滑点假设见 <a href="/rules" target="_blank" rel="noopener">V5 正式规则</a>。本地账户和数据缓存在项目目录 .v5_local 中。</p></section>`;
}
function dialog(op,title,content,submit){
 operation=op;$('editor').reset();$('error').textContent='';$('fields').innerHTML=content;
 $('dialogtitle').textContent=title;$('submit').textContent=submit||'保存';
 $('formbuttons').style.display=submit?'flex':'none';$('dlg').showModal();
}
function edit(){
 dialog('edit','核对账户',`<label>可用现金（元，可留空）<input name="cash" min="0" step="0.01" type="number" placeholder="券商可用于买入的金额" value="${a.cash??''}"></label>
 <div class="row"><strong>持仓清单</strong><div>${btn('导入文件','import')} ${btn('导出持仓','dump')}</div></div>
 <input type="file" accept=".txt,.csv" hidden id="file">
 <small>每行填「六位代码 股数」，可带名称。支持 UTF-8 文本或 CSV，导入会替换编辑框，保存后生效。</small>
 <textarea name="text" aria-label="持仓清单" spellcheck="false" placeholder="000001 200">${esc(txt())}</textarea>
 <label><input type="checkbox" name="clear"> 允许保存空仓</label>
 <small>调账不会触发补位。已完成清仓请用“登记成交”。新增持仓后请更新收盘数据。</small>`,'保存并复核');
 $('file').onchange=async e=>{if(e.target.files.length)$('editor').elements.text.value=await e.target.files[0].text()};
}
function fill(c){
 if(!v)throw Error('请先更新收盘数据');
 const choices=v.held.map(x=>`<option value="${x.code}" ${x.code===c?'selected':''}>${esc(x.name)} · ${x.code}</option>`).join('');
 dialog('fill','登记已经发生的成交',`<small>只在券商实际成交后登记。不发送交易指令。按成交先后逐笔录入，最后一笔填写最新可用余额。</small>
 <div class="pair"><label>方向<select name="side"><option ${choices?'':'disabled'}>卖</option><option ${choices?'':'selected'}>买</option></select></label>
 <label>成交日<select name="day">${v.days.slice().reverse().map(x=>'<option>'+x+'</option>').join('')}</select></label></div>
 <label id="selling">清仓股票<select name="sellcode">${choices}</select></label>
 <label id="buying">新买入代码<input name="buycode" placeholder="六位股票代码" maxlength="6"></label>
 <label>已成交股数<input name="shares" type="number" min="1" step="1" required></label>
 <label id="reasonlabel">首次清仓原因<select name="reason">${state.reasons.map(x=>'<option>'+x+'</option>').join('')}</select></label>
 <small id="lockhint"></small>
 <label>成交后实际可用现金（元）<input name="cash" type="number" min="0" step="0.01" required></label>`,'确认登记');
 const f=$('editor').elements;
 const sync=()=>{
  let x=v.held.find(x=>x.code===f.sellcode.value),sell=f.side.value==='卖';
  $('selling').hidden=$('reasonlabel').hidden=!sell;$('buying').hidden=sell;
  f.shares.readOnly=sell;f.shares.value=sell?x?.shares||'':'';
  f.reason.disabled=!!x?.locked;f.reason.value=x?.locked?x.cause:'其他';
  $('lockhint').textContent=!sell?'登记实际新建仓数量，避免下一次重复选择。':x?.locked?'按已保留的首次信号登记。':'按实际首次信号选择原因，不能依据成交后行情倒推。部分成交请先编辑剩余持仓。';
 };
 f.side.onchange=f.sellcode.onchange=sync;sync();
}
function detail(c){
 let x=[...v.held,...v.ranked,...v.uncertain].find(x=>x.code===c);
 if(!x)return;
 dialog('detail',x.name+' · '+c,
 kv('申万一级',esc(x.industry)||'缺失')+kv('未复权收盘价',num(x.close))+kv('股息率',x.rate==null?'—':num(x.rate,5)+'%')+
 kv('低息触发最低价',num(x.trigger))+kv('完整分红财年',x.fy||'未知')+kv('每股普通税前分红',num(x.dps,6))+
 `<p class="muted">${(x.parts||[]).map(esc).join('<br>')||'请核对分红原文'}</p>`+
 kv('盈利报告期',x.period||'—')+kv('公告日',x.notice||'—')+kv('累计扣非归母净利润',num(x.profit))+kv('上年同期',num(x.prior))+kv('同比变化',grow(x.growth))+
 kv('滚动一年换手率',pct(x.turn)+(x.turnSource?' · '+x.turnSource:''))+
 note(esc(x.cause||x.why||x.action)+(x.locked?' · 首次信号 '+x.locked:''),!!x.cause)+
 ((x.issues||x.warn||[]).length?note(esc((x.issues||x.warn).join('，')),true):'')+
 `<p><a href="https://data.eastmoney.com/yjfp/detail/${c}.html" target="_blank" rel="noopener noreferrer">分红记录 ↗</a>　<a target="_blank" rel="noopener noreferrer" href="https://quote.eastmoney.com/${c[0]==='6'?'sh':'sz'}${c}.html">行情与公告 ↗</a></p>`+
 (x.locked?btn('纠正已保留信号','unlock',c):''),null);
}
function csv(name,rows){
 const body=rows.map(row=>row.map(x=>'"'+String(x??'').replaceAll('"','""')+'"').join(',')).join('\r\n');
 const link=document.createElement('a');link.href=URL.createObjectURL(new Blob(['\uFEFF'+body],{type:'text/csv;charset=utf-8'}));
 link.download=name+'.csv';link.click();setTimeout(()=>URL.revokeObjectURL(link.href),1000);
}
function exportPlan(){
 if(!v)return;
 if(v.stale&&!confirm('当前为历史数据，仅用于复核，仍要导出吗？'))return;
 const entries=[[v.day,'计划状态',v.stale?'历史快照，请先刷新':'收盘复核',v.report||'非集中选股日','可用现金',a.cash,'不自动下单'],
 ['代码','股票','方向','股数','原因','收盘价','限价','含费预留']];
 v.held.filter(x=>x.cause).forEach(x=>entries.push([x.code,x.name,'拟清仓',x.shares,x.cause,x.close,'',x.issues.join(' ')]));
 v.plans.forEach(x=>entries.push([x.code,x.name,'拟买入',x.qty,'排名 '+x.rank,x.close,x.limit,x.reserve]));
 if(!v.plans.length)entries.push(['','','暂无买入','',why()]);
 csv('V5计划_'+v.day,entries);
}
document.addEventListener('click',async e=>{
 const b=e.target.closest('[data-act]');if(!b)return;
 const act=b.dataset.act,c=b.dataset.code;
 try{
  if(act==='stop'){
   if(!confirm('退出本机服务？下次使用请双击启动脚本。'))return;
   await api('stop');document.body.innerHTML='<main class="wrap"><div class="info">本机服务已退出，账户已保存。可关闭本页。</div></main>';return;
  }
  if(act==='close')return $('dlg').close();
  if(act==='tab'){tab=c;render();return}
  if(act==='refresh'){await api('refresh');return poll()}
  if(act==='edit')return edit();
  if(act==='fill')return fill(c);
  if(act==='detail')return detail(c);
  if(act==='import')return $('file').click();
  if(act==='dump')return csv('V5持仓_'+state.today,[['代码','股数','名称'],...Object.entries(a.positions).map(([c,n])=>[c,n,v?.held.find(x=>x.code===c)?.name])]);
  if(act==='export')return exportPlan();
  if(['review','unlock','undo'].includes(act)){
   const text={review:'保存本次计划到操作记录，并保留数据完整的首次清仓原因，直到登记成交。确认保存？',unlock:'解除保留后，将按本次行情重新判断，确认继续？',undo:'恢复上次修改之前的账户、成交记录与未成交信号？'};
   if(!confirm(text[act]))return;
   const result=await api(act,{code:c});$('dlg').close();load(result);message('已保存到本机。');
  }
 }catch(e){if($('dlg').open)$('error').textContent=e.message;else message(e.message)}
});
$('editor').onsubmit=async e=>{
 e.preventDefault();const f=e.target.elements;let p=Object.fromEntries(new FormData(e.target));
 if(operation==='fill'){p.code=p.side==='卖'?p.sellcode:p.buycode.trim();p.reason=f.reason.value}
 $('submit').disabled=true;
 try{
  const result=await api(operation,p);$('dlg').close();tab='总览';load(result);message('账户已更新。需要纠正时，可在“操作记录”撤销上次修改。');
 }catch(e){$('error').textContent=e.message}finally{$('submit').disabled=false}
};
api('view').then(load).catch(e=>message('未连接到本机服务，请重新启动。'+e.message));
