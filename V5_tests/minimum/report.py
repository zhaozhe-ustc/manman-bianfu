"""Standalone comparison and order-size calculator."""
import json
import pandas as pd
import numpy as np
from study import HERE,POOLS,MODES,save
from sizing import DEFAULT_FLOOR_PCT

data={}; results=[]; windows=[]; audit=[]
for pool in POOLS:
    root=HERE/pool
    m=pd.read_csv(root/'方案汇总.csv')
    t=pd.read_csv(root/'逐笔交易.csv',dtype={'代码':str})
    d=pd.read_csv(root/'每日账户.csv')
    w=pd.read_csv(root/'五年空仓.csv')
    data[pool]={}
    for mode,(seed,lots) in MODES.items():
        a=w[w.方式==mode].pivot(index='启动年',columns='最低比例',values='年化')
        perf=a.sub(a[0],axis=0)
        groups={}
        for k in range(6):
            windows.append([pool,mode,k,int((perf[k]>0).sum()),a[k].median(),perf[k].median(),perf[k].min(),perf[k].max()])
            for y in [2011,2016]:
                b=t[(t.方式==mode)&(t.最低比例==k)&(t.启动年==y)]
                day=d[(d.方式==mode)&(d.最低比例==k)&(d.启动年==y)]
                portfolio=set();cash=seed;err=0
                for row in b.itertuples():
                    if row.方向=='买':
                        assert row.代码 not in portfolio
                        assert row.成交额+1e-6>=row.卖后净资产*k/100
                        assert row.成交额<=row.卖后净资产/15+1e-6
                        if lots:
                            assert abs(row.买入股数*row.成交价-row.成交额)<.01
                            assert row.买入股数>=200 if row.代码.startswith('68') else row.买入股数%100==0
                        portfolio.add(row.代码);cash-=row.成交额+row.费用
                    else:
                        portfolio.remove(row.代码);cash+=row.成交额-row.费用
                    err=max(err,abs(row.余款-cash))
                    assert len(portfolio)==row.持股数<=20 and cash>-.01
                assert err<.01 and abs(cash-day.现金.iloc[-1])<.01
                assert (day.买入+day.卖出).sum()==len(b)
                audit.append([pool,mode,k,y,len(day),len(b),err])
        for y,start,label in [(2011,2011,'2011启动'),(2016,2016,'2016启动'),(2011,2016,'2016延续')]:
            z=m[(m.方式==mode)&(m.启动年==y)&(m.统计起年==start)].sort_values('最低比例').copy()
            z['口径']=label
            z['五年胜出']=(perf>0).sum().to_numpy()
            z['五年年化差中位']=perf.median().to_numpy()
            results.append(z)
            groups[label]=z.to_dict('records')
        data[pool][mode]=dict(groups=groups,five=a.to_numpy().tolist())
save(pd.concat(results),'全部方案.csv')
save(pd.DataFrame(windows,columns='数据 方式 最低比例 五年胜出 五年年化中位 年化差中位 最差年化差 最好年化差'.split()),'五年稳定性.csv')
save(pd.DataFrame(audit,columns='数据 方式 最低比例 启动年 交易日 成交 现金最大误差元'.split()),'对账.csv')
print(len(audit),sum(x[5] for x in audit),max(x[6] for x in audit))
html="""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>最低建仓金额 · V6-C</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f1f5f3;color:#153a40;font:15px/1.65 "Microsoft YaHei",system-ui,sans-serif;font-variant-numeric:tabular-nums}
header{background:#103640;color:white}main,.wrap{max-width:1180px;margin:auto;padding:24px}header small{color:#a8ded4}h1{font-size:26px;margin:5px 0}h2{font-size:18px;margin:0 0 10px}small,footer{color:#556f73;font-size:13px}
.box{padding:19px;border-radius:11px;border:1px solid #d6e3df;background:#fff;margin-bottom:15px;min-width:0}.row{display:flex;flex-wrap:wrap;gap:12px;align-items:center;justify-content:space-between}
select,input,button{font:inherit;color:#184249;background:white;padding:5px 9px;border:1px solid #bdcfca;border-radius:6px;max-width:100%}select,button{cursor:pointer}button{border:none;background:none;padding:2px 6px;text-decoration:underline;text-underline-offset:3px}
.stats,.cols,.fields{display:grid;grid-template-columns:repeat(4,1fr);gap:14px}.cols,.fields{grid-template-columns:1fr 1fr}.fields input,.fields select{width:100%}
.stats b{display:block;font-size:25px;line-height:1.45}b,.up,a{color:#007568}.dn{color:#b05234}
.scroll{overflow:auto}table{width:100%;border-spacing:0;font-size:14px;white-space:nowrap;text-align:right}td,th{padding:8px 10px;border-bottom:1px solid #e3ebe8}th{background:#eef4f1;font-weight:500}td:first-child,th:first-child{text-align:left}
#compare tbody tr{cursor:pointer}#compare tbody tr:hover,tr.active{background:#e5f5ef}tr.active td:first-child{box-shadow:inset 3px 0 #007568}
p{margin:9px 0}.note{background:#ecf5f2;border-left:3px solid #167b70;padding:10px 13px;margin-top:12px}.bars{width:96px;height:8px;background:#edf1ef;border-radius:3px;display:inline-block;margin-left:10px;overflow:hidden}.bars i{display:block;height:100%;background:#4a9287}
@media(max-width:780px){main,.wrap,.box{padding:12px}.stats{grid-template-columns:1fr 1fr;gap:8px}.cols{display:block}.stats b{font-size:21px}.stats .box{margin-bottom:5px}.stats{margin-bottom:12px}td,th{padding:6px}h1{font-size:22px}}
</style>
<header><div class=wrap><small>慢慢变富　/　V6-C 研究版　·　截至 2026-12-10</small><h1>最低建仓金额对组合的影响</h1>每日重筛，最多 20 只。每笔目标为开盘卖出后净资产的 1/15，按实际成交额检查下限。</div></header>
<main>
<div class=box><div class=row>
<label>股票池　<select id=pool><option value=扩展预案>扩展预案 · 704 只</option><option value=原预案>原预案 · 663 只</option><option value=实施公告>实施公告 · 652 只</option></select></label>
<label>成交方式　<select id=mode><option value=整手20万>20 万元 · 整手买入</option><option value=原模拟100万>100 万元 · 原模拟</option></select></label>
<label>起点　<select id=start><option value=2011启动>2011 年空仓启动</option><option value=2016启动>2016 年空仓启动</option><option value=2016延续>2016 年起 · 延续持仓</option></select></label></div></div>
<div class=stats id=stats></div>
<div class=box><div class=row><h2>六档门槛对照</h2><small>点击一行切换门槛。小仓指建仓金额低于净资产 3%。</small></div><div id=compare class=scroll></div>
<div id=detail class=note></div><p><small>新仓比例按成交金额除以当批开盘卖出后净资产计算，不含费用。日均小仓为每日收盘时权重低于 3% 的持股数均值，包含建仓后跌破 3% 的股票。</small></p></div>
<div class=cols>
<div class=box><h2>整手建仓计算器</h2><small>仅试算金额，假设该股票已通过选股、名额与行业检查。下限跟随上表，输入可修改。</small>
<div class=fields><label>开盘卖后净资产（元）<input id=nav type=number min=1 step=0.01 value=200000></label>
<label>当前可用现金（元）<input id=cash type=number min=0 step=0.01 value=6400></label>
<label>开盘价（元）<input id=price type=number min=0.01 step=0.01 value=10></label>
<label>买入单位<select id=board><option value=normal>100 股整数倍</option><option value=star>科创板 · 200 股起</option></select></label></div>
<div class=note id=calc aria-live=polite></div>
<p><button id=example>载入 2014 年 8 月 28 日案例</button></p>
<small>案例按扩展池、20 万元起步、2011 年启动、3% 门槛模拟。可用现金 9,346.10 元，皖能电力取整后最多买 8,710 元，低于下限 8,877.40 元。继续检查候选，万科 A 可买 9,160 元。</small></div>
<div class=box><h2>五年空仓启动检验</h2><p id=win></p><div class=scroll id=runs></div><small>按每年年初独立启动，窗口相互重叠。此表随股票池、成交方式及门槛切换，不随上方起点变化。</small></div></div>
<div class=box><h2>执行范围与假设</h2>
<p>20 万元组按整手买入，佣金假设万分之三、每笔至少 5 元，滑点万分之五。原模拟组允许零股、每边 0.08%，无最低佣金。两组保留原卖出印花税及后复权再投资，卖出为等效全仓。未模拟实际分红到账、个人红利税及额外冲击成本。对照同一口径的 0% 行可以隔离门槛影响。</p>
<p>下限只约束新买入。现金不足时等待下一交易日；若单只取整后不足则继续尝试下一名。不自动加仓或卖出已有小仓。历史修订、特殊分红和退市覆盖仍可能影响结果。<a href="README.md">规则与复算说明</a></p></div>
<footer>所有试算均在本地完成。历史模拟结果不代表未来收益。</footer></main>
<script>
const data=PAYLOAD,$=id=>document.getElementById(id),num=x=>x.toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2}),pc=x=>num(x)+'%',sign=x=>(x>0?'+':'')+num(x);
let k=FLOOR;
function table(h,rows,choose=false){return '<table><thead><tr>'+h.map(x=>'<th>'+x+'</th>').join('')+'</tr></thead><tbody>'+rows.map((r,i)=>'<tr '+(choose?'onclick="pick('+i+')" class="'+(i==k?'active':'')+'"':'')+'>'+r.map(x=>'<td>'+x+'</td>').join('')+'</tr>').join('')+'</tbody></table>'}
function pick(n){k=n;draw()}
function draw(){
 let d=data[$('pool').value][$('mode').value],s=d.groups[$('start').value],a=s[k],b=s[0];
 $('stats').innerHTML=[['最低比例',k+'%','目标 6.67%'],['小仓买入',a.低于3+' 笔','无下限 '+b.低于3+' 笔'],['年化收益',pc(a.年化),'较无下限 '+sign(a.年化-b.年化)+' 个百分点'],['最大回撤',pc(a.最大回撤),'无下限 '+pc(b.最大回撤)]].map(r=>'<div class=box><small>'+r[0]+'</small><b>'+r[1]+'</b><small>'+r[2]+'</small></div>').join('');
 $('compare').innerHTML=table(['门槛','小仓买入','日均小仓','年化','最大回撤','平均仓位','平均持股','成交笔数','年单边换手'],s.map((r,i)=>['<button>'+i+'%</button>',r.低于3+'<span class=bars><i style="width:'+100*r.低于3/Math.max(...s.map(x=>x.低于3),1)+'%"></i></span>',num(r.日均低于3只数),pc(r.年化),pc(r.最大回撤),pc(r.平均仓位),num(r.平均持股),r.成交,pc(r.年单边换手)]),true);
 $('detail').innerHTML='共买入 <b>'+a.买入+'</b> 笔，最小一笔占净资产 <b>'+pc(a.最小新仓)+'</b>，平均新仓 '+pc(a.平均新仓)+'。平均现金比例 '+pc(100-a.平均仓位)+'，持有不超过 45 天即卖出 '+a.短持卖出+' 笔。';
 $('win').textContent=k?k+'% 门槛年化高于无下限 '+a.五年胜出+' / 11 次，年化差的中位数为 '+sign(a.五年年化差中位)+' 个百分点。':'选择高于 0% 的门槛可与无下限比较。';
 $('runs').innerHTML=table(['区间','无下限',k+'% 门槛','差值（百分点）'],d.five.map((r,i)=>[(2011+i)+'–'+(2015+i),pc(r[0]),pc(r[k]),'<span class="'+(r[k]>=r[0]?'up':'dn')+'">'+sign(r[k]-r[0])+'</span>']));
 calc()
}
function calc(){
 let n=+$('nav').value,c=+$('cash').value,p=+$('price').value,star=$('board').value==='star';
 if(!(n>0&&c>=0&&c<=n&&p>=.01&&Math.abs(Math.round(p*100)-p*100)<1e-7&&$('cash').value!=='')){ $('calc').textContent='请检查净资产、现金及股价。股价最多两位小数，现金不得超过净资产。';return}
 let target=n/15,min=n*k/100,budget=Math.min(target,c/1.0008,(c-5)/1.0005);
 let q=Math.floor((budget+1e-8)*100/Math.round(p*100));q=star?(q>=200?Math.min(100000,q):0):Math.max(0,Math.min(1000000,Math.floor(q/100)*100));
 let v=q*Math.round(p*100)/100,f=Math.max(v*.0003,5)+v*.0005;
 $('calc').innerHTML='目标 '+num(target)+' 元，下限 '+num(min)+' 元（'+k+'%）。<br>'+(budget<=0||budget+1e-8<min?'现金不足，保留现金。':!q?'不足起购股数，检查下一名。':v+1e-8<min?'取整后 '+num(v)+' 元未达下限，检查下一名。':'可买 <b>'+q+' 股 · '+num(v)+' 元</b>，占净资产 '+pc(v/n*100)+'。费用约 '+num(f)+' 元，剩余 '+num(c-v-f)+' 元。')
}
for(let id of ['pool','mode','start'])$(id).onchange=draw;
for(let id of ['nav','cash','price','board'])$(id).oninput=calc;
$('example').onclick=()=>{$('nav').value=295913.35;$('cash').value=9346.10;$('price').value=6.70;$('board').value='normal';$('pool').selectedIndex=$('mode').selectedIndex=$('start').selectedIndex=0;pick(3)};
draw()
</script></html>"""
(HERE/'最低建仓金额.html').write_text(html.replace('PAYLOAD',json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(',',':'))).replace('FLOOR',str(DEFAULT_FLOOR_PCT)),encoding='utf8')
