"""Check the report calendar and the exported ledgers, then render an offline report."""
from pathlib import Path
import html
import numpy as np
import pandas as pd

root = Path(__file__).resolve().parent
def read(name):
    return pd.read_csv(root/(name+'.csv'),dtype={'代码':str})

s = read('全组汇总')
t = read('逐笔交易')
d = read('每日账户')
orders = read('订单执行')
a = read('选股记录')
npz = np.load(root.parent/'signals.npz')
dates = pd.DatetimeIndex(npz['dates']).strftime('%Y-%m-%d')
codes = pd.Index(npz['codes'])
p = npz['period']
assert len(s)==312
assert s.groupby(['数据','测试','启动年','截止','统计起年','方案']).size().max()==1
assert (t.信号日<t.成交日).all()
for (yr,m),g in t.groupby(['启动年','方案']):
    def block(z):
        return z[(z.方案==m)&(z.启动年==yr)]
    summary = block(s[(s.数据=='扩展预案')&(s.测试=='基准')&(s.类型=='独立')]).iloc[0]
    acc = block(d)
    assert abs(acc.净资产.iloc[-1]/10000-summary.期末万元)<1e-5
    assert g.成交日.nunique()==summary.交易日数 and len(g)==summary.成交
    assert np.allclose(200000+(g.成交额.where(g.方向=='卖',-g.成交额)-g.费用).cumsum(),g.余款,rtol=0,atol=.02)
    x = g[g.方向=='卖']
    i,j = dates.get_indexer(x.信号日),codes.get_indexer(x.代码)
    assert (i>0).all() and (j>=0).all() and (p[i,j]>p[i-1,j]).all()
    assert ((x.股息率<3)|(x.扣非同比<0)).all()
    buys = g[g.方向=='买']
    plan = block(orders)
    filled = plan[plan.结果=='成交']
    assert (filled.开盘价<=filled.限价).all()
    assert (plan.收盘价*plan.计划股数>=plan.计划净资产*.03-.001).all()
    assert (plan.限价*plan.计划股数<=plan.计划净资产/15+.001).all()
    assert list(zip(buys.成交日,buys.代码,buys.买入股数))==list(zip(filled.执行日,filled.代码,filled.计划股数))
    assert (dates.get_indexer(plan.执行日)==dates.get_indexer(plan.计划日)+1).all()
    for row in block(a).itertuples():
        if row.类型=='卖后补位':
            assert m!='B统一' and row.当日卖出>=row.计划数 and row.当日卖出>0
        else:
            assert any(dates.searchsorted(row.计划日[:4]+cut,side='right')+1==dates.get_loc(row.计划日)
                       for cut in ['-04-30','-08-31','-10-31'])
    if m in ['A春季限一季报','B统一']:
        assert not (buys.报告期%10000==1231).any()

names={'A立即':'卖后补位 · 春季可用年报','A春季限一季报':'卖后补位 · 春季须有一季报',
       'B统一':'披露期后统一买入','A旧报可用':'卖后补位 · 可用上轮报告'}
def table(head, rows):
    def row(items,tag):
        return '<tr>'+''.join(f'<{tag}>{html.escape(str(v))}</{tag}>' for v in items)+'</tr>'
    return '<div class="scroll"><table><thead>'+row(head,'th')+'</thead><tbody>'+''.join(row(r,'td') for r in rows)+'</tbody></table></div>'

main = s[(s.类型=='独立')&(s.测试=='基准')&(s.数据=='扩展预案')]
def compare(year):
    z = main[main.启动年==year].set_index('方案')
    rows = []
    for m,n in names.items():
        r = z.loc[m]
        rows.append([n,f'{r.年化:.2f}%',f'{r.最大回撤:.2f}%',f'{r.平均仓位:.2f}%',f'{r.年均买入日:.2f}',
                     f'{r.年均交易日:.2f}',int(r.短持卖出),int(r.成交)])
    return table('执行方式 年化 最大回撤 平均仓位 年均买入天数 年均交易天数 短持卖出 总成交笔数'.split(), rows)

one = t[(t.启动年==2011)&(t.方案=='A立即')]
short = one[one.持有天数<=45].merge(one[one.方向=='买'],on=['代码','建仓日'],suffixes=('卖','买'))
assert len(short)==22 and ((short.报告期买%10000==1231)&(short.报告期卖%10000==331)&(short.扣非同比卖<0)).sum()==21
short_table = table('公司 建仓日 买入报告期 卖出日 卖出报告期 扣非同比 持有天数'.split(),
    [[r.名称卖,r.建仓日,r.报告期买,r.成交日卖,r.报告期卖,f'{r.扣非同比卖:.2f}%',int(r.持有天数卖)] for r in short.itertuples()])

def matrix(frame, label):
    return table([label,'补位用年报或一季报','补位须一季报','统一买入','补位可用上轮报告'],
                 [[key]+[f'{r[m]:.2f}%' for m in names] for key,r in frame.iterrows()])

tests = s[(s.类型=='独立')&(s.启动年==2011)]
stress = matrix(tests[tests.数据=='扩展预案'].pivot(index='测试',columns='方案',values='年化'),'单项改动')
pool = matrix(tests[tests.测试=='基准'].pivot(index='数据',columns='方案',values='年化'),'数据样本')
w = s[(s.类型=='五年')&(s.数据=='扩展预案')].pivot(index='启动年',columns='方案',values='年化')
windows = matrix(w,'独立启动年')
assert (w.B统一>w.A立即).sum()==6 and (w.B统一>w.A春季限一季报).sum()==4

doc = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>V5 · 卖出后何时买入</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f3f6f4;color:#153542;font:16px/1.75 "Microsoft YaHei",sans-serif}
header{background:#113944;color:white;padding:34px 5vw}main,header>div{max-width:1140px;margin:auto}
main{padding:18px 12px 50px}section{padding:18px 26px;background:white;border:1px solid #dce6e1;border-radius:12px;margin-bottom:16px}
h1,h2,p{margin:6px 0 12px}h1{font-size:clamp(23px,4vw,34px)}h2{font-size:20px}small{color:#a3ded1;letter-spacing:1px}
.scroll{overflow:auto;margin:12px 0}table{border-collapse:collapse;width:100%;white-space:nowrap;font:14px/1.65 "Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums}
td,th{padding:9px 12px;border-bottom:1px solid #e3eae7;text-align:right}td:first-child,th:first-child{text-align:left}th{background:#eef4f1}
tbody tr:hover{background:#eff7f5}a,summary,b{color:#006c5d}summary{cursor:pointer;font-weight:bold;padding:5px 0}
.note{font-size:14px;color:#536b72}.callout{border-left:4px solid #078771;padding-left:14px}
@media(max-width:620px){section{padding:14px}body{font-size:15px}}
</style><header><div><small>慢慢变富　 /　 V5 财报交易复核　　 2011.01.04 — 2026.12.10</small>
<h1>卖出后立即补位，还是等财报披露结束？</h1>
<div>只在持仓公司披露新定期报告时检查卖出。20 万元空仓启动，预先确定买单。</div></div></header><main>
<section><h2>执行成本优先时，选择披露期后统一买入</h2>
<p class="callout">统一买入每年只需集中选股 3 次。主样本实际年均买入 2.76 天，计入分散的卖出后，年均有交易 10.29 天。持仓财报仍需年均约 22 天查阅。</p>
<p>年报与一季报间隔短，是短期换手的主要来源。若希望提早补位，春季只买已披露一季报的公司，也能减少短期卖出。等待没有稳定的收益优势。</p>
""" + compare(2011) + """
<p class="note">扩展预案样本。短持指买入后 45 个自然日以内卖出。交易天数按有成交的日期去重，同一天 6 笔只算 1 天。最后一行额外允许上轮财报仍符合条件的公司参与补位。</p>
<details><summary>改从 2016 年初空仓启动</summary>""" + compare(2016) + """</details></section>
<section><h2>同一轮披露的两种处理方式</h2>
<p>2026 年 4 月 21 日，两条模拟路径均卖出国光股份。立即补位组按年报买入立霸股份，4 月 22 日成交，4 月 30 日因一季报扣非同比下降卖出。统一组等到 5 月 8 日一次买入 6 只。</p>
<p>立即补位组 22 笔短持卖出中，21 笔是按年报买入后因一季报扣非下降退出。限定春季补位只用一季报后，短持卖出降到 1 笔，与统一组相同。</p>
<details><summary>逐笔查看 22 笔短持卖出</summary>""" + short_table + """</details></section>
<section><h2>具体怎样下单</h2>
<ol><li>沿用 V5 的选股门槛。每只持仓仅在最新报告期更新时检查，公告日之后首个交易日收盘读取。扣非归母净利润累计同比下降或股息率低于 3%，下一交易日开盘尝试卖出。受阻卖单保留，其他时间价格波动不触发卖出。</li>
<li>立即补位组在实际卖出当天收盘按未取整股息率降序选股，每卖一只最多补一只，次日尝试买入。仅选本轮已披露公司，春季允许年报或一季报，另测春季只用一季报和允许上轮财报两组。未补足的名额留至统一批次。卖出日恰逢统一选股日时只做一次选股。</li>
<li>统一组在披露期间只卖，所有组统一在 4 月 30 日、8 月 31 日、10 月 31 日之后第二个交易日收盘安排买入，第三个交易日开盘尝试成交。首日消化最后一批公告，次日执行卖出。春季用一季报，之后分别用半年报、三季报。按<a href="https://www.csrc.gov.cn/csrc/c101800/c1003876/content.shtml">常规披露时限</a>划分，延期公司缺当期报告就跳过。共同首次建仓也等统一批次。</li>
<li>上限 20 只，同一申万一级行业最多 3 只，不追加旧仓。以计划日收盘净资产为基数，目标 1/15，按收盘价检查最低 3%，按上浮 2% 的模拟限价向下取股数、预留费用。下单前锁定代码与数量。次日高开超过限价、不可交易或遇除权息即跳过，不临时换股。低开可能让实际占比小于 3%，2011 年启动的扩展预案四组均未发生。</li></ol>
<p class="note">单边佣金 0.03%，最低 5 元，另计 0.05% 滑点。卖出税费模拟按 2023 年 8 月 28 日前 0.10%、之后 0.05%。日线开盘只近似成交，无法复现盘中路径、排队或部分成交。未单独计入人工时间与个人红利税。沿用后复权再投资、历史行业回填及预案修订等数据局限。</p></section>
<section><h2>年化收益对成交假设和样本敏感</h2>""" + stress + """
<p>将买入限价从前收盘上浮 2% 改为 0.5%，年报可补位组与统一组的收益排序就反转。延后一天组保持原委托计划，多等一个交易日，期间有新财报则取消。每项测试单独改变一项参数。</p>
""" + pool + """
<p class="note">实施公告组同时改变分红可用时间和股票池。相互重叠的五年窗口不能当成独立样本。历史模拟结果不保证未来表现。</p>
<details><summary>11 组独立空仓启动的五年窗口</summary><p>统一组跑赢可用年报的补位组 6 次，跑赢春季只用一季报的补位组 4 次。</p>""" + windows + """</details></section>
<section><h2>复核数据</h2><p>主样本明细含 2011 与 2016 两次独立启动，请按方案及启动年筛选。</p>
<a href="全组汇总.csv">全组汇总</a>　<a href="逐笔交易.csv">逐笔交易</a>　<a href="订单执行.csv">订单执行</a>　<a href="选股记录.csv">选股记录</a>　<a href="每日账户.csv">每日账户</a>
<p class="note">在本目录依次运行 python -X utf8 test_timing.py 和 python -X utf8 review.py 可离线复核。</p></section></main></html>"""
(root/'财报季买入时机.html').write_text(doc,encoding='utf8')
print('Checked',len(t),'trades,',len(orders),'orders and',len(s),'summary rows.')
