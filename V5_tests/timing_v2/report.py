"""Audit the daily paths and generate a local, self-contained comparison."""
from pathlib import Path
import html
import pandas as pd
import numpy as np
from replay import MODES, HERE, ROOT

def load(name):
    return pd.read_csv(HERE/(name+'.csv'), dtype={'起点':str,'代码':str})

s,d,t,w,o=map(load,['全组汇总','每日账户','逐笔交易','卖后等待','订单执行'])
assert len(s)==1926
assert (s[s.区间=='最近五年同仓'].groupby('数据').期初资产.nunique()==1).all()
recent=s[s.区间=='最近五年同仓']
assert np.allclose(recent.年化,((recent.期末资产/recent.期初资产)**.2-1)*100,atol=.00001)
main=s[(s.数据=='扩展预案')&(s.测试=='基准')]
data=np.load(ROOT/'signals.npz')
dates=pd.DatetimeIndex(data['dates']).strftime('%Y-%m-%d')
codes=pd.Index(data['codes'])
dy,cl,period,gr=[data[k] for k in ['dy','cl','period','gr']]
change=period>np.roll(period,1,axis=0)
low=(dy<.03)&(cl>0)
keys=['起点','卖出检查','买入方式']
for (start,sell,mode),x in d.groupby(keys):
    def pick(df):
        return df[(df.起点==start)&(df.卖出检查==sell)&(df.买入方式==mode)]
    tr=pick(t)
    od=pick(o)
    purchases=tr[tr.方向=='买']
    sales=pick(w)
    assert (tr.信号日<tr.成交日).all() and len(sales)==(tr.方向=='卖').sum()
    assert (x.现金>=0).all() and x.持股数.max()<=20
    cash=x.现金.iloc[0] if start=='同仓' else 200000.
    assert np.allclose(cash+tr.成交额.where(tr.方向=='卖',-tr.成交额).sub(tr.费用).cumsum(),tr.余款,atol=.03,rtol=0)
    assert (od.计划股数*od.收盘价>=.03*od.计划净资产-.001).all()
    assert (od.计划股数*od.限价<=od.计划净资产/15+.001).all()
    done=od[od.结果=='成交']
    assert (done.开盘价<=done.限价).all()
    assert list(zip(purchases.成交日,purchases.代码,purchases.买入股数))==list(zip(done.执行日,done.代码,done.计划股数))
    if mode=='仅低息补位':
        quota=sales[sales.纯低息==1].成交日.value_counts()
        assert all(n<=quota.get(day,0) for day,n in od[od.建仓来源=='卖后补位'].计划日.value_counts().items())
    for row in sales.itertuples():
        j=codes.get_loc(row.代码)
        i=dates.get_loc(row.信号日)
        first=max(dates.get_loc(row.建仓日),dates.get_loc(x.日期.iloc[0]))
        sl=slice(first,i+1)
        hits=(change[sl,j]&(gr[sl,j]<0)) | (low[sl,j] & ((sell=='每日')|change[sl,j]))
        assert hits[-1] and not hits[:-1].any(),(row.代码,row.信号日)
        nxt=purchases[purchases.信号日>=row.成交日]
        assert (pd.isna(row.下一买日) if nxt.empty else row.下一买日==nxt.成交日.iloc[0])
    if start=='同仓':
        u=pick(main).iloc[0]
        assert x.日期.iloc[0]=='2021-12-10' and x.日期.iloc[-1]=='2026-12-10'
        assert abs(100*((x.净资产.iloc[-1]/x.净资产.iloc[0])**.2-1)-u.年化)<.00001
        assert abs((x.净资产/x.净资产.cummax()-1).min()*100-u.最大回撤)<.00001
        assert u.交易日数==tr.成交日.nunique() and u.买入日数==purchases.成交日.nunique()
print('Verified',len(d),'daily rows,',len(t),'trades,',len(w),'exits')

labels={'统一':'只等统一买入','仅低息补位':'仅低股息率卖出后补位','月初补位':'月初集中补位',
        '卖后补位':'每次卖出后补位','春季限一季报':'按报告期补位 · 春季限一季报',
        '春季可用年报':'按报告期补位 · 春季可用年报'}
order=list(labels)
def table(head,rows):
    def line(r,tag):
        return '<tr>'+''.join(f'<{tag}>{html.escape(str(x))}</{tag}>' for x in r)+'</tr>'
    return '<div class="scroll"><table><thead>'+line(head,'th')+'</thead><tbody>'+''.join(line(r,'td') for r in rows)+'</tbody></table></div>'
def pct(x):
    return f'{x:.2f}%'
def sub(df,kind,sell='每日'):
    return df[(df.区间==kind)&(df.卖出检查==sell)].set_index('买入方式')
def summary(kind):
    a,b=sub(main,kind),sub(main,kind,'仅财报')
    rows=[]
    for m in order:
        u=a.loc[m]
        rows.append([labels[m],pct(b.loc[m].年化),pct(u.年化),pct(u.最大回撤),pct(u.平均仓位),
                     u.买入日数,u.交易日数,u.短持卖出])
    return table('买入方式 财报日卖·年化 每日卖·年化 最大回撤 平均仓位 买入天数 交易天数 短持卖出'.split(),rows)
def matrix(frame,index):
    v=frame.pivot(index=index,columns='买入方式',values='年化')
    return table([index,'统一','仅低息补','月初补','每卖都补','按期·限一季报','按期·可用年报'],
                 [[k]+[pct(r[m]) for m in order] for k,r in v.iterrows()])
def windows(kind):
    z=main[(main.区间==kind)&(main.卖出检查=='每日')].copy()
    z['五年区间']=(z.截止.str[:4].astype(int)-4).astype(str)+'–'+z.截止.str[:4]
    return matrix(z,'五年区间')
wait=w[(w.起点=='2011')&(w.卖出检查=='每日')&(w.纯低息==1)]
rows=[]
for m in order:
    v=wait[wait.买入方式==m]
    assert v.等待天数.notna().all()
    rows.append([labels[m],len(v),v.价格上穿对应价.sum(),f'{v.等待天数.median():g}',int(v.等待天数.max()),(v.等待天数>30).sum()])
waiting=table('补位规则 仅低息卖出 其中涨价触发 中位天数 最长天数 超30天笔数'.split(),rows)
examples=[]
for dt in ['2020-05-22','2021-05-31','2022-01-10']:
    v=wait[(wait.成交日==dt)&(wait.价格上穿对应价==1)].set_index('买入方式')
    examples.append([v.loc['统一'].名称,dt,f"{v.loc['统一'].股息率:.4f}%"]+
                    [v.loc[m].下一买日+f"（{int(v.loc[m].等待天数)}天）" for m in ['统一','月初补位','仅低息补位']])
cases=table('公司 卖出日期 信号日股息率 统一买入 月初补位 仅低息补位'.split(),examples)
stress=matrix(recent[(recent.卖出检查=='每日')&(recent.数据=='扩展预案')],'测试')
pools=matrix(recent[(recent.卖出检查=='每日')&(recent.测试=='基准')],'数据')
chart=[]
for m,color in zip(order[:4],['#707d86','#007663','#b76527','#395bba']):
    series=d[(d.起点=='同仓')&(d.卖出检查=='每日')&(d.买入方式==m)].净资产
    pts=' '.join(f'{54+k*915/(len(series)-1):.2f},{297-(val-.8)*150:.2f}' for k,val in enumerate(series/series.iloc[0]))
    chart.append(f'<polyline fill="none" stroke="{color}" stroke-width="2" points="{pts}"/>')
grid=''.join(f'<path d="M54 {y} H969" stroke="#dee8e5"/><text x="12" y="{y+5}">{v:.1f}</text>' for v in [1,1.4,1.8,2.2,2.6] for y in [297-(v-.8)*150])
ticks=''.join(f'<text x="{25+i*182}" y="321">{year}.12</text>' for i,year in enumerate(range(2021,2027)))
svg='<svg viewBox="0 0 1010 335" role="img" aria-label="同一持仓起步的五年净值走势">'+grid+ticks+''.join(chart)+'</svg>'
doc="""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>V5｜每日卖出检查与五年收益</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f2f5f3;color:#183846;font:16px/1.75 "Microsoft YaHei",sans-serif}
header{background:#103742;color:#fff;padding:30px 18px}main,header div{max-width:1130px;margin:auto}main{padding:18px 10px}
h1,h2,p{margin:6px 0 12px}h1{font-size:clamp(24px,4vw,34px)}h2{font-size:21px}
section{border:1px solid #dce5e0;border-radius:12px;background:white;padding:18px 24px;margin-bottom:16px}
small{color:#ace1d6}.note{color:#586f79;font-size:14px}.scroll{overflow:auto;margin:12px 0}table{border-collapse:collapse;font-size:14px;white-space:nowrap;width:100%;font-variant-numeric:tabular-nums}
th,td{padding:9px 10px;border-bottom:1px solid #e4ebe9;text-align:right}td:first-child,th:first-child{text-align:left}
th{background:#eef4f1}tbody tr:hover{background:#edf8f6}summary,b,a{color:#006b59}summary{cursor:pointer;padding:7px 0;font-weight:bold}
svg{width:100%;min-width:580px;font-size:14px;fill:#556775}.key{display:flex;flex-wrap:wrap;gap:16px;font-size:14px;font-weight:bold}
@media(max-width:650px){section{padding:14px}body{font-size:15px}}
</style><header><div><small>慢慢变富　/　V5 买卖时机复核　　2021.12.10 — 2026.12.10</small>
<h1>每天检查卖出，什么时候再买？</h1>同一组 16 只持仓，期初资产 689,363.35 元，现金 5,184.08 元。比较两种卖出时机与六种买入方式。</div></header><main>
<section><h2>最近五年年化收益</h2>
<p>若优先减少操作，<b>仅低股息率卖出后补位</b>比统一买入多出 3 个买入日，年化从 16.68% 升至 17.15%。每次卖出都补位年化 19.16%，五年买入 63 天，持有不超过 45 天就卖出的交易有 16 笔。</p>
<p class="note">两列年化分别按只在财报日检查、每日收盘检查股息率计算。其余各列均为每日检查组。天数和笔数为整个区间合计，交易天数含卖出，按成交日去重。</p>
"""+summary('最近五年同仓')+"""
<div class="key"><span style="color:#707d86">━ 统一买入</span><span style="color:#007663">━ 仅低息补位</span><span style="color:#b76527">━ 月初补位</span><span style="color:#395bba">━ 每次卖出补位</span></div>
<div class="scroll">"""+svg+"""</div>
<p class="note">图中净值从 1 起算，横轴按交易日排列。以 2011 年起 20 万元运行每日检查、统一买入至 2021 年 12 月 10 日，复制相同的股票、股数和现金，再分别运行五年。年化收益率按（期末净资产 ÷ 期初净资产）的五次方根减一计算。</p>
<details><summary>换成 20 万元空仓起步，最近五年</summary><p>起点同为 2021 年 12 月 10 日。首次建仓等到 2022 年 5 月，包含最初空仓时间。</p>"""+summary('最近五年空仓')+"""</details>
<details><summary>各方案分别承接自身历史持仓，最近五年</summary>"""+summary('最近五年承接')+"""</details>
<details><summary>2011 年初至 2026 年 12 月 10 日全程</summary>"""+summary('全程')+"""</details></section>
<section><h2>卖出后资金要等多久？</h2>
<p>下面三例的每股分红未变，股价上涨让股息率从至少 3% 降到 3% 以下。统一组的 5 月卖出确实等到了 9 月。</p>"""+cases+"""
<p>全程统计只因股息率低于 3% 而卖出的记录，剔除同时触发扣非下降的卖出。月初或即时补位都可能因没有合格标的、现金不足或限价单未成交而继续等待。</p>"""+waiting+"""
<p class="note">等待按自然日计算，从卖出成交到下一个实际成交且在该次卖出后才计划的买单。多笔卖出可能对应同一买入日，不能据此推断每一笔资金都已用完。各方案持仓不同，卖出样本也不同。</p></section>
<section><h2>五年收益对执行假设有多敏感？</h2>"""+stress+"""
<p>在同一起点把买入延后一个交易日，每次卖出补位与仅低息补位的年化分别变为 17.13% 和 17.30%。日线只能近似开盘成交，无法重建盘中成交顺序、排队和部分成交。</p>
<details><summary>更换股票池及分红公告口径</summary>"""+pools+"""<p>各样本内部共享起始持仓，样本之间起始持仓不同。实施公告组同时改变股票池和分红可用日期。</p></details>
<details><summary>11 个完整五年区间，每年初从 20 万元空仓启动</summary>"""+windows('完整五年空仓')+"""</details>
<details><summary>11 个完整五年区间，保留各方案已有持仓</summary>"""+windows('完整五年承接')+"""</details>
<p class="note">完整区间截至 2025 年末，窗口彼此重叠。新规则用同一批历史数据比较，未做独立样本外验证。历史收益不代表未来表现。</p></section>
<section><h2>规则与春季财报口径</h2>
<p><b>卖出。</b>每日收盘用最近可用完整财年的每股普通税前现金分红除以未复权收盘价，严格低于 3% 时发出清仓信号。恰好 3% 继续持有。最新累计扣非归母净利润同比下降也卖出。公告次一交易日起可用，信号后的下一个交易日开盘尝试卖出，受阻顺延。对照组将股息率检查也限制在新报告期首次可用日。</p>
<p><b>春季统一买入。</b>例如 2026 年 5 月，盈利比较 2026 年一季度与 2025 年一季度的累计扣非归母净利润。分红仍按最近确认的完整财年归集，2025 年方案已确认时使用 2025 年普通现金分红，未确认可沿用符合时效的上一完整财年。无需一季度分红，也不要求年报和一季报的利润同时增长。年报先披露仍可触发持仓卖出。</p>
<ol>
<li>统一买入为各组共同安排。4 月、8 月、10 月末后的第二个交易日收盘选股，第三个交易日开盘尝试成交。分别要求一季报、半年报、三季报已可用。延期未披露的不入选。</li>
<li>仅低息补位只在股息率单独触发清仓时额外尝试补位；扣非下降或两者同时触发仍等统一批次。</li>
<li>月初补位按上次安排后实际卖出数在月初首个交易日收盘安排，5、9、11 月合并到统一批次。</li>
<li>每卖都补按当天实际卖出数尝试等量补位。以上三种额外补位都可用当时最新已知报告，即使新一轮报告尚未发布。</li>
<li>另两组限制候选报告期，以触发卖出的最新报告期与上次统一批次所需报告期较新者为准。春季若进入年报或一季报披露轮，一组排除仅有年报的候选，另一组允许年报。上一轮仍为三季报的非财报卖出可用三季报候选。详见选股记录的报告范围。</li>
</ol>
<p><b>下单。</b>卖出成交后收盘确定代码与股数，按股息率降序，沿用 V5 的 4% 至 10% 开区间、连续分红至少五年、盈利增长、上市及换手条件。持股最多 20 只，同一行业最多 3 只。以计划日收盘净资产的 1/15 为目标，按收盘价检查建仓至少 3%，预留费用和 2% 上浮限价空间，股数向下取整。次日开盘超过限价、不可交易或遇除权息则跳过，当场不改选。低开可能使实际新仓低于 3%。</p>
<p class="note">佣金每边 0.03% 且最低 5 元，另加 0.05% 滑点，卖出印花税沿用旧模型。分红再投资用后复权近似，未计个人红利税，历史行业回填、预案修订和退市覆盖仍有限制。</p>
<p><a href="全组汇总.csv">全部结果</a>　<a href="卖后等待.csv">卖后等待</a>　<a href="逐笔交易.csv">交易</a>　<a href="每日账户.csv">每日账户</a>　<a href="订单执行.csv">订单</a>　<a href="选股记录.csv">选股</a></p>
<p class="note">主样本明细中，起点“同仓”为共同持仓，2011 为全程独立路径，20211210 为最近五年空仓。在本目录依次运行 python -X utf8 replay.py 和 python -X utf8 report.py 复算及审计。</p></section></main></html>"""
(HERE/'五年买卖时机.html').write_text(doc,'utf8')
