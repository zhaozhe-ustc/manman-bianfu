"""Build a self-contained, offline reader for the interaction experiment."""
from pathlib import Path
import json
import pandas as pd
from study import HERE, GROUPS, KEYS, LABELS

def load(name):
    return pd.read_csv(HERE/(name+'.csv'))
def records(df):
    return df.to_dict('records')
blocks=load('分块重采样')
windows=load('五年对照')
annual=load('逐年收益')
payload={}
for group in GROUPS:
    m=load(group+'/主结果')
    trades=load(group+'/逐笔交易')
    win=windows[(windows.数据==group)&(windows.指标=='年化')]
    payload[group]={}
    for k,s in m.groupby('区间',sort=False):
        base=s.iloc[0]
        held=trades[(trades.启动年==base.启动年)&(trades.成交日>=str(base.统计起年))&(trades.版本=='A2_C20')&(trades.方向=='买')&(trades.持股数>15)]
        payload[group][k]=dict(m=records(s.set_index('版本').loc[KEYS].reset_index()),more=len(held),old=int((~held.财报日合格).sum()),
         years=records(annual[(annual.数据==group)&(annual.区间==k)]),
         sample=records(blocks[(blocks.数据==group)&(blocks.区间==k)&(blocks.区块月数==12)])[0],win=records(win))

html="""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>买入时机与持股上限 · V5 回测</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f2f5f4;color:#183a40;font:15px/1.65 "Microsoft YaHei",system-ui,sans-serif;font-variant-numeric:tabular-nums}
header{background:#103640;color:white}main,.wrap{max-width:1120px;margin:auto;padding:23px}h1{font-size:26px;letter-spacing:.5px;margin:6px 0}h2{font-size:17px;margin:0 0 8px}p{margin:6px 0}header small{color:#a8ded4}small,footer{color:#556f73;font-size:13px}
.box{background:white;padding:19px;border:1px solid #d7e3e0;border-radius:11px;margin-bottom:14px;min-width:0}
.flex{display:flex;align-items:center;gap:10px;flex-wrap:wrap;justify-content:space-between}
.grid{display:grid;grid-template-columns:1.15fr 1fr;gap:14px}select{font:inherit;background:#fff;color:#15454a;border-radius:6px;padding:6px;border:1px solid #b3c9c7;max-width:100%}
.big{font-size:27px;font-weight:650;line-height:1.6}b,.up{color:#007666}.dn{color:#ac4d33}.sc{overflow:auto}table{width:100%;border-spacing:0;white-space:nowrap;text-align:right;font-size:14px}
td,th{padding:8px;border-bottom:1px solid #e3ebe8}th{background:#edf4f2;color:#375e60;font-weight:500}td:first-child,th:first-child{text-align:left}
#matrix td{font-size:16px}#matrix td:first-child{font-size:14px}#matrix tr:last-child,#rows tr:last-child{background:#eaf7f2}
.bar{position:relative;width:100%;height:11px;background:linear-gradient(to right,#f5f5f5 49.8%,#9cb1b0 49.8%,#9cb1b0 50.2%,#f5f5f5 50.2%)}.bar i{position:absolute;height:100%;top:0}
summary{cursor:pointer;font-weight:600}a{color:#007068}hr{border:none;border-top:1px solid #e1e8e7}
@media(max-width:800px){.grid{display:block}.wrap,main,.box{padding:12px}h1{font-size:21px}td,th{padding:6px}#matrix td{font-size:14px}}
</style>
<header><div class=wrap><small>慢慢变富　/　V5 研究　　2011.01.04 — 2026.12.10</small><h1>每日重筛的效果，是否取决于持股上限？</h1>固定每只新仓目标为开盘卖出后净资产的 1/15，四个组合只改变买入时机与持股上限。</div></header>
<main>
<div class=box><div class=flex><label>数据　<select id=g><option value="扩展预案">扩展预案池 · 704 只</option><option value="原预案">原预案池 · 663 只</option><option value="实施公告">实施公告池 · 652 只</option></select></label>
<label>统计口径　<select id=p><option value="2011启动">2011 年现金启动</option><option value="2016启动">2016 年现金启动</option><option value="2016延续">2016 年起统计，承接 2015 年末持仓</option></select></label></div><p id=source></p></div>
<div class=grid>
<div class=box><h2>改用每日重筛，年化收益如何变化？</h2><div id=matrix class=sc></div><p id=math></p><small>差值均为百分点，用未舍入数值计算。正值表示提高上限后，每日重筛的相对效果变好。</small></div>
<div class=box><h2>两项一起改，超出单项效果之和多少？</h2><div id=did></div><hr><div id=band></div><small>四组按相同的连续 12 个月区块同步重采样 10,000 次。此区间仅反映历史月收益样本的波动。</small></div>
</div>
<div class=box><h2>收益、回撤与执行成本</h2><div class=sc id=rows></div><p id=notes></p><small>短持卖出指持有不超过 45 个自然日的卖出。目标不足笔数统计买入时受可用现金限制的交易。</small></div>
<div class=box><div class=flex><h2>交互差在哪些年份改变方向？</h2><select id=kind><option>五年空仓启动</option><option>逐年收益</option></select></div><p id=wins></p><div id=bars class=sc></div></div>
<div class=box><details><summary>实验定义、对账和数据边界</summary>
<p>财报组只在新的正式财报首次可用时筛选。每日组有空位且有现金就检查前收盘全部候选，首次建仓也适用。买卖都在次日开盘模拟，先卖后买。行业限额 3 只，不加杠杆、不定期恢复等权。每边成本 0.08%，卖出另计历史印花税，沿用 V5 的分红再投资与涨跌停近似。没有模拟整手、最低佣金、个人红利税及额外冲击成本。</p>
<p>15 只财报、15 只每日、20 只财报分别对应 V5、A2、C20，20 只每日为 A2_C20。18 条旧路径已逐日逐笔与上轮比对，新组合另做现金、仓位与持股数量核对。分块重采样直接使用已运行路径的月度收益，未重建假设市场下的交易。</p>
<p>预筛池可能漏选，实施公告组也更换了股票池。历史财报更正、方案修订、退市覆盖等未完全恢复。2016 年前行业按首张快照回填。历史结果无法保证未来收益。</p>
</details></div><footer>原始数据与算法请参阅 <a href="../README.md">V5 复算说明</a>　·　同目录附逐笔交易和每日账户。</footer>
</main>
<script>
const data=PAYLOAD,$=s=>document.getElementById(s),pc=(x,n=2)=>x.toFixed(n)+'%',diff=(x,n=3)=>'<span class="'+(x>=0?'up':'dn')+'">'+(x>0?'+':'')+x.toFixed(n)+'</span>';
const names=['财报 · 15 只','每日 · 15 只','财报 · 20 只','每日 · 20 只'];
const table=(h,body)=>'<table><thead><tr>'+h.map(v=>'<th>'+v+'</th>').join('')+'</tr></thead><tbody>'+body.map(row=>'<tr>'+row.map(v=>'<td>'+v+'</td>').join('')+'</tr>').join('')+'</tbody></table>';
function draw(){
 const group=$('g').value,x=data[group][$('p').value],s=x.m,[a,b,c,d]=s.map(r=>r.年化),q=d-c-b+a,t=x.sample,last=s[3];
 $('source').textContent=({'扩展预案':'主分析。原池补入 41 只有合格日的股票，四组都用扩展池重新计算。','原预案':'沿用上次预案基准，可与原报告核对。重筛仅覆盖原预筛股票。','实施公告':'分红按实施公告生效，股票池范围也有变化，作为敏感性对照。'})[group];
 $('matrix').innerHTML=table(['上限','财报更新','每日重筛','每日 − 财报'],[['15 只',pc(a,3),pc(b,3),diff(b-a)],['20 只',pc(c,3),pc(d,3),diff(d-c)]]);
 $('math').innerHTML='从 15 只提高到 20 只，财报组年化变化 '+diff(c-a)+'，每日组变化 '+diff(d-b)+'。';
 $('did').innerHTML='<div class=big>'+diff(q)+' 个百分点</div>两项合计变化 '+diff(d-a)+'，单独改变两项的效果之和为 '+diff(b-a+c-a)+'。';
 $('band').innerHTML='交互差的中间 95% 区间为 '+diff(t.下界,2)+' 至 '+diff(t.上界,2)+' 个百分点。'+(t.下界<0&&t.上界>0?'区间跨过零，方向不稳。':'');
 $('rows').innerHTML=table(['规则','年化','最大回撤','平均仓位','平均只数','成交笔数','年单边换手','短持卖出','目标不足笔数'],s.map((r,i)=>[names[i],pc(r.年化),pc(r.最大回撤),pc(r.平均仓位),r.平均只数.toFixed(2),r.成交,pc(r.年单边换手),r.短持卖出,r.小额新仓]));
 $('notes').innerHTML='每日 20 只共买入 <b>'+last.买入+'</b> 笔，其中 '+x.more+' 笔成交后持有 16–20 只，这些交易中有 '+x.old+' 笔使用先前已披露的财报信号。共 '+last['不足1%笔数']+' 笔新仓不足净资产的 1%。';
 const five=$('kind').selectedIndex===0,w=five?x.win:x.years,scale=Math.max(...w.map(r=>Math.abs(r.交互差)))||1;
 $('wins').textContent=(five?'每年初从现金独立启动五年，仅随股票池变化，窗口相互重叠。':'按所选账户路径计算，2026 年仅到 12 月 10 日。')+'共 '+w.length+' 组，交互差为正 '+w.filter(r=>r.交互差>0).length+' 组，每日 20 只超过每日 15 只 '+w.filter(r=>r.每日20>r.每日15).length+' 组。';
 $('bars').innerHTML=table([five?'五年年化':'年度收益','财报 15','每日 15','财报 20','每日 20','交互差（百分点）','负 ← 0 → 正'],w.map(r=>{
 const z=r.交互差,v=Math.abs(z)*49/scale;
 return [five?r.启动年+'–'+(r.启动年+4):r.年度,pc(r.财报15),pc(r.每日15),pc(r.财报20),pc(r.每日20),diff(z,2),'<div class=bar style="min-width:124px"><i style="left:'+(z<0?50-v:50)+'%;width:'+v+'%;background:'+(z<0?'#bd6648':'#168477')+'"></i></div>']}));
}
for(const k of ['g','p','kind'])$(k).onchange=draw;draw()
</script></html>"""
(HERE/'买入时机与持股上限.html').write_text(html.replace('PAYLOAD',json.dumps(payload,ensure_ascii=False,allow_nan=False,separators=(',',':'))),encoding='utf8')
