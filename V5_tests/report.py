"""Generate a stand-alone HTML comparison from the backtest results."""
from pathlib import Path
import os,json
import numpy as np,pandas as pd
os.chdir(Path(__file__).resolve().parent)
labels={'V5':'原规则 · 15 只 × 1/15','A1':'卖出当日重筛','A2':'有空位每日重筛','B5':'扣非同比降幅 > 5%','B2':'连续两期扣非下降','C20':'20 只 × 1/15','C5':'15 只 × 1/20','C20x5':'20 只 × 1/20'}
notes=['复算包原有 663 只。财报买入基准逐日对齐；重筛只覆盖原预筛股票。','对接沪深日线与分红等数据后，增加 41 只有合格日的股票。基准也在同一扩展池重跑。','复算包原有 652 只，按实施公告生效。该组同时改变了分红生效时间和预筛范围。']
data=[]
for n,sub in enumerate(['','扩展股票池','实施公告']):
 path=Path('results')/sub
 def read(file):return pd.read_csv(path/(file+'.csv'))
 m=read('方案汇总');p=read('每日账户');annual=read('年度表现');five=read('空仓启动五年')
 win=five.pivot(index='启动年',columns='版本',values='年化')
 for start,yr in [(2011,2011),(2011,2016),(2016,2016)]:
  subm=m[(m.启动年==start)&(m.统计起年==yr)].set_index('版本')
  nav=p[p.启动年==start].pivot(index='日期',columns='版本',values='净值')
  scale=nav.loc[:str(yr-1)+'-12-31'].iloc[-1] if start!=yr else 1
  nav=nav.loc[str(yr):]/scale
  index=sorted(set(range(0,len(nav),5))|{len(nav)-1})
  ann=annual[(annual.启动年==start)&(annual.统计起年>=yr)].pivot(index='统计起年',columns='版本',values='区间收益')
  assert len(subm)==8 and np.max(abs((nav.iloc[-1]-1)*100-subm.区间收益))<1e-6
  data.append(dict(note=notes[n],summary=subm.round(6).to_dict('index'),curves=nav.iloc[index].round(5).to_dict('list'),years=ann.index.tolist(),annual=ann.round(4).to_dict('list'),wins=win.gt(win.V5,axis=0).sum().to_dict(),minimum=win.min().round(3).to_dict()))
html=r"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>V5 · 买入、退出与仓位对照</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f4f6f4;color:#183941;font:15px/1.65 "Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums}main,.head{max-width:1180px;margin:auto;padding:24px}header{background:#103640;color:white}.head small{color:#acdcd0}h1{font-size:26px;margin:6px 0}h2{font-size:18px;margin:0 0 10px}p{margin:8px 0}b,strong,.pos{color:#007468}.neg{color:#a3462b}.box{padding:19px;background:white;border:1px solid #d7e3e0;border-radius:12px;margin-bottom:16px;min-width:0}.row{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:8px}select,button{border:1px solid #afc9c4;border-radius:5px;color:#15454a;background:#fff;font:inherit;padding:5px 10px;cursor:pointer;max-width:100%}.scroll{overflow:auto}table{width:100%;border-spacing:0;text-align:right;white-space:nowrap;font-size:14px}td,th{padding:9px 10px;border-bottom:1px solid #e3ebe8}th{background:#f1f6f4;font-weight:500}td:first-child,th:first-child{text-align:left;position:sticky;left:0;background:#fff}tr.sel td,tr:hover td{background:#e2f3ee}tr.sel td:first-child{box-shadow:inset 3px 0 #087c68}td button{background:none;padding:0;border:none}small,.muted{color:#5d747a;font-size:13px}.cols{display:grid;grid-template-columns:1.65fr 1fr;gap:16px}svg{width:100%;display:block}#detail{border-top:1px solid #d9e4e1;padding-top:10px}.label{font-size:12px;letter-spacing:1px;color:#46706c}a{color:#007469}summary{cursor:pointer;font-weight:bold}footer{font-size:13px;color:#587078} @media(max-width:800px){.cols{display:block}main,.head{padding:13px}.box{padding:12px}h1{font-size:21px}td,th{padding:7px;font-size:13px}}
</style>
<header><div class=head><small>慢慢变富　/　V5 研究记录　 ·　截止 2026.12.10</small><h1>何时买入、何时卖出、每次买多少</h1>100 万元现金启动，保留费用和次日开盘交易规则。各方案在同一数据范围内对比。</div></header>
<main>
<div class=box><div class=row><label>数据范围　<select id=pool><option>原预案池 · 663 只</option><option>扩展预案池 · 704 只</option><option>实施公告池 · 652 只</option></select></label><label>起点　<select id=start><option>2011 年现金启动</option><option>2016 年起统计 · 延续持仓</option><option>2016 年现金启动</option></select></label></div>
<p id=note class=muted></p>
<div class=scroll><table><thead><tr><th>选择方案看曲线</th><th>年化</th><th>差值 / 百分点</th><th>最大回撤</th><th>平均仓位</th><th>平均只数</th><th>买卖笔数</th><th>年单边换手</th><th>短持卖出</th></tr></thead><tbody id=rows></tbody></table></div>
<p class=muted>差值相对于当前表的 V5。短持卖出指持有不超过 45 个自然日的卖出笔数。计算使用未四舍五入的值。</p></div>
<div class=cols><div class=box><h2 id=title></h2><div id=curve></div><div class=row><small>灰线为同池 V5，绿线为所选方案。区间起点归一为 1。</small><small>每 5 个交易日取样，含期末</small></div><p id=detail></p></div>
<div class=box><div class=label>独立启动 · 2011 至 2021 年逐年建仓</div><h2>换一个起点，结论还成立吗？</h2><p id=windows></p><small>每次从 100 万元现金启动，运行 5 个完整日历年，最后一组截至 2025 年末。共 11 组，窗口重叠。这里仅跟随数据范围和所选方案变化。</small><hr style="border:0;border-top:1px solid #dce6e3"><p id=explain></p></div></div>
<div class=box><h2>各年收益对比</h2><div class=scroll id=annual></div><small>2026 年统计截至 12 月 10 日，未年化。</small></div>
<div class=box><h2>新仓金额怎样计算</h2>
<p><b>单笔目标 = （开盘卖出后现金 + 剩余股票开盘市值）÷ 建仓分母。</b>停牌按上次有效价格估值。同批买入共用一个目标，成交额取目标与可用现金 ÷ 1.0008 的较小值。持有期间不补齐、也不定期调回等权。</p>
<p>原 V5 在 2026 年 3 月 23 日买入塔牌集团，股票市值约 706.98 万元，现金约 83.53 万元，净资产 790.52 万元。目标 527,011.43 元，另扣 421.61 元，剩余 307,913.25 元。</p>
<p>全年报扣非同比增长 10.50%，一季报下降 0.73%。V5 于 4 月 27 日退出，净收益 +1.64%。两种延迟退出方案均于 8 月 13 日退出，净收益 −17.85%。这是原预案池从 2011 年开始的个股示例。</p></div>
<div class=box><details><summary>读懂三项对照与数据限制</summary>
<p><b>A · 买入。</b> A1 在开盘卖出成交时使用前一收盘日的全池排名，其余日期仍等新财报。A2 在有现金、有空位的每一天使用前一收盘日的全池排名。新股和老候选一起按股息率降序，行业限额不变。</p>
<p><b>B · 卖出。</b> 两组均保留股息率低于 3% 的独立清仓条件。降幅按累计扣非金额变化除以上年同期绝对值。连续两期按两次不同的最新有效报告期各自同比下降判断，同时披露只算最新一期。</p>
<p><b>C · 仓位。</b> 20 只 × 1/15 只提高上限，15 只 × 1/20 只减小新仓，20 只 × 1/20 同时调整两项作为对照。所有方案无杠杆，同业至多 3 只，不对老仓位做等权再平衡。</p>
<p>原包已定点修正部分前视问题。扩展池先用沪深全量日线及分红记录筛选，再保留曾有合格信号的新增股票。历史修订、取消分红、特殊分红、退市股票仍可能遗漏。原预案池和实施公告池均为预筛样本。2016 年前用首个行业快照，2026 年 10 月 22 日后沿用末次分类。详见同目录 README。</p></details></div>
<footer>研究用模拟结果　·　分红再投资　·　未模拟整手、最低佣金、个人红利税与市场冲击。历史收益不代表未来表现。</footer>
</main>
<script>
const data=DATASET,labels=LABELS,$=id=>document.getElementById(id);
const info={V5:'财报首次可用时筛选。股息率低于 3% 或扣非同比下降，任一成立就清仓。',A1:'只在卖出成交当天放宽买入时机。其余日期照常按新财报筛选。',A2:'每天检查空位和现金，允许买入先前已公布财报的股票。',B5:'仅在扣非同比严格低于 −5% 时触发盈利退出，低息卖出保留。',B2:'连续两次不同最新报告期均出现同比下降才触发盈利退出，低息卖出保留。',C20:'只提高持股上限，目标仍为净资产的 1/15。现金不足时按余款建仓。',C5:'上限 15 只，单笔 5%。即使 15 只都买满也可能有大量现金。',C20x5:'上限 20 只，单笔 5%。用于观察分散化和减小单笔金额的共同影响。'};
let selected='A2';function pc(x){return x.toFixed(2)+'%'}
function delta(x){return '<span class="'+(x>=0?'pos':'neg')+'">'+(x>0?'+':'')+x.toFixed(2)+'</span>'}
function draw(k){
 selected=k;const block=data[$('pool').selectedIndex*3+$('start').selectedIndex],s=block.summary,r=s[k],b=s.V5;
 $('note').textContent=block.note;
 $('rows').innerHTML=Object.keys(labels).map(key=>{const x=s[key];return '<tr class="'+(key===k?'sel':'')+'" onclick="draw(\''+key+'\')"><td><button>'+key+'　'+labels[key]+'</button></td>'+[pc(x.年化),key==='V5'?'—':delta(x.年化-b.年化),pc(x.最大回撤),pc(x.平均仓位),x.平均只数.toFixed(2),x.成交,pc(x.年单边换手),x.短持卖出].map(v=>'<td>'+v+'</td>').join('')+'</tr>'}).join('');
 $('title').textContent=labels[k]+' · 净值';
 const lines=[block.curves.V5,block.curves[k]],limit=Math.ceil(Math.max(...lines.flat())),first=block.years[0];
 let svg='<svg viewBox="0 0 680 238" role="img" aria-label="所选策略与基准的净值曲线">';
 for(let i=0;i<=4;i++){let y=210-i*48;svg+='<path d="M40 '+y+'H665" stroke="#dce6e3"/><text x="2" y="'+(y+4)+'" font-size="12" fill="#547175">'+(limit*i/4).toFixed(1)+'</text>'}
 for(const [j,line] of lines.entries())svg+='<polyline stroke="'+(j?'#087c68':'#90a5b6')+'" fill="none" stroke-width="2.3" points="'+line.map((v,i)=>(40+625*i/(line.length-1)).toFixed(1)+','+(210-v*192/limit).toFixed(1)).join(' ')+'"/>';
 $('curve').innerHTML=svg+'<text x="40" y="232" font-size="12">'+first+'</text><text x="585" y="232" font-size="12">2026-12-10</text></svg>';
 $('detail').innerHTML='区间净值 <b>'+(1+r.区间收益/100).toFixed(3)+' 倍</b>，最大回撤谷底 '+r.谷底+'。买入 '+r.买入+' 笔，其中 '+r.小额新仓+' 笔现金不足目标金额。最高持有 '+r.最多只数+' 只。';
 $('windows').innerHTML=(k==='V5'?'同池基准':('年化高于同池基准 <b>'+block.wins[k]+' / 11</b> 次'))+'，最低五年年化 <b>'+pc(block.minimum[k])+'</b>，基准最低 '+pc(block.minimum.V5)+'。';
 $('explain').textContent=info[k];
 const row=(h,v)=>'<tr><td>'+h+'</td>'+v.map(x=>'<td>'+x+'</td>').join('')+'</tr>';
 $('annual').innerHTML='<table>'+row('年份',block.years)+row('基准',block.annual.V5.map(pc))+row(k,block.annual[k].map(pc))+row('差值 / 百分点',block.annual[k].map((x,i)=>delta(x-block.annual.V5[i])))+'</table>'
}
$('pool').onchange=$('start').onchange=()=>draw(selected);draw(selected)
</script></html>"""
html=html.replace('全年报扣非','2025 年报扣非').replace('DATASET',json.dumps(data,ensure_ascii=False,allow_nan=False)).replace('LABELS',json.dumps(labels,ensure_ascii=False))
Path('V5_三项独立回测.html').write_text(html,encoding='utf8')
