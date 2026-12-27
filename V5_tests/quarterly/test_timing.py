"""Offline comparison of report-driven exits and two replacement schedules."""
from pathlib import Path
import sys, bisect, hashlib, subprocess
from collections import Counter
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(ROOT), str(ROOT / 'minimum')]
from study import POOLS
from sizing import charge, test_orders


def save(rows, path):
    pd.DataFrame(rows).to_csv(HERE / (path+'.csv'), index=False, encoding='utf-8-sig',
                              float_format='%.10g')


def calendar(r):
    # The first trading day strictly after the cutoff can see cutoff-day reports.
    # Allow one more session for exits. The batch is planned after those sales.
    batches = {}
    for y in range(2011, 2027):
        for date, report in [('04-30',331), ('08-31',630), ('10-31',930)]:
            i = bisect.bisect_right(r.ds, f'{y}-{date}') + 1
            if i+1 < len(r.ds):
                batches[i] = y*10000 + report
    return batches


def simulate(r, pool, start, end, mode, test='基准', dump=False):
    seed = cash = previous = 200000.
    upper = .005 if test=='限价0.5%' else .02
    extra = .002 if test=='单边加20基点' else 0.
    cap = 15 if test=='上限15只' else 20
    lag = 2 if test=='买入延后一天' else 1
    def fee(x):
        return charge(x, True) + x*extra
    pos = {}
    pending = {}
    orders = {}
    daily, trades, decisions, attempts = [], [], [], []
    lo = bisect.bisect_left(r.ds, str(start))
    hi = bisect.bisect_left(r.ds, str(end+1))
    meta = dict(数据=pool,测试=test,启动年=start,截止=r.ds[hi-1],方案=mode)
    realized = 0.
    for i in range(lo,hi):
        day = r.ds[i]
        n_sell = n_buy = checks = 0
        sold_signals = []
        flow = 0.
        for j,h in list(pending.items()):
            if not r.sellable[i,j]:
                continue
            del pending[j]
            q, cost, ent, source = pos.pop(j)
            price = round(float(r.op[i,j]),2)
            amount = q * price * r.fac[i,j]
            fees = fee(amount) + amount*(.001 if day<'2023-08-28' else .0005)
            cash += amount-fees
            profit = amount-fees-cost
            realized += profit
            flow += amount
            n_sell += 1
            sold_signals.append((j,h))
            why = '+'.join(s for s,b in [('低息',r.low[h,j]),('扣非下降',r.neg[h,j])] if b)
            assert h<i and r.changed[h,j] and why
            trades.append(dict(成交日=day,信号日=r.ds[h],方向='卖',代码=r.codes[j],名称=r.name(j,i),
                报告期=r.period[h,j],依据=why,股息率=r.dy[h,j]*100,扣非同比=r.pct[h,j],价格=price,
                成交额=amount,费用=fees,余款=cash,持有天数=(r.dates[i]-r.dates[ent]).days,
                建仓来源=source,建仓日=r.ds[ent],净盈亏=profit))
        for h,j,num,limit,source,rank,nav in orders.pop(i,[]):
            # Quantities, tickers, and prices were fixed before the opening print.
            price = round(float(r.op[i,j]),2)
            reason = '成交'
            if lag>1 and r.changed[h+1:i,j].any():
                reason = '途中财报变化'
            elif not r.buyable[i,j]:
                reason = '不可买'
            elif r.fac[i,j]!=r.fac[h,j]:
                reason = '除权息跳过'
            elif price>limit:
                reason = '超过限价'
            attempts.append(dict(计划日=r.ds[h],执行日=day,建仓来源=source,代码=r.codes[j],
                名称=r.name(j,i),报告期=r.period[h,j],排名=rank,收盘价=round(float(r.cl[h,j]),2),
                限价=limit,开盘价=price,计划股数=num,计划净资产=nav,结果=reason))
            if reason!='成交':
                continue
            assert h<i and j not in pos and len(pos)<cap and r.daily[h,j]
            assert num>=200 if r.codes[j].startswith('68') else num%100==0
            amount = price*num
            fees = fee(amount)
            cash -= amount+fees
            flow += amount
            n_buy += 1
            pos[j] = (num/r.fac[i,j],amount+fees,i,source)
            trades.append(dict(成交日=day,信号日=r.ds[h],方向='买',代码=r.codes[j],名称=r.name(j,i),
                报告期=r.period[h,j],依据=source,股息率=r.dy[h,j]*100,扣非同比=r.pct[h,j],
                价格=price,成交额=amount,费用=fees,余款=cash,建仓来源=source,建仓日=day,
                排名=rank,买入股数=num,计划净资产=nav,成交占计划净资产=amount/nav*100))
        assert cash>=-1e-6 and len(pos)<=cap
        value = cash + sum(q*r.adj[i,j] for j,(q,*_) in pos.items())
        assert np.isfinite(value) and value>0
        # Exits are checked only on the held company's own new report.
        for j in pos:
            if r.changed[i,j]:
                checks += 1
                if r.neg[i,j] or r.low[i,j]:
                    pending.setdefault(j,i)
        batch = r.batches.get(i)
        if batch or (n_sell and mode!='B统一'):
            source = '披露后批次' if batch else '卖后补位'
            outstanding = [z for lst in orders.values() for z in lst]
            held = set(pos) | {z[1] for z in outstanding}
            budget = cash - sum(z[2]*z[3]+fee(z[2]*z[3]) for z in outstanding)
            slots = min(cap-len(held),cap if batch else n_sell)
            counts = Counter(r.ind[i,j] for j in held)
            n = 0
            chosen = []
            # Spring includes a newly published annual report until Q1 comes out.
            # A late sale after the batch uses at least that batch's report.
            target = batch or max(r.period[h,j] for j,h in sold_signals)
            if not batch:
                target = max(target, max((p for k,p in r.batches.items() if k<=i),default=0))
            allowed = [target]
            if not batch and target%10000==331 and day<=f'{target//10000}-04-30':
                allowed.append((target//10000-1)*10000+1231)
            if not batch and target%10000==1231:
                allowed.append((target//10000+1)*10000+331)
            if not batch and mode=='A春季限一季报':
                allowed = [p for p in allowed if p%10000!=1231]
            candidates = [j for j in r.candidates[i] if r.period[i,j] in allowed or
                          (not batch and mode=='A旧报可用')]
            for rank,j in enumerate(candidates,1):
                if n>=slots or budget<value*.03+fee(value*.03):
                    break
                if j in held or counts[r.ind[i,j]]>=3:
                    continue
                close = round(float(r.cl[i,j]),2)
                limit = np.floor(close*(1+upper)*100+1e-7)/100
                max_amount = min(value/15, budget/(1.0008+extra), (budget-5)/(1.0005+extra))
                num = int((max_amount+1e-8)/limit)
                if r.codes[j].startswith('68'):
                    num = min(num,100000) if num>=200 else 0
                else:
                    num = min(num//100*100,1000000)
                if num*close+1e-8<value*.03:
                    continue
                assert num*limit<=value/15+1e-6 and r.pct[i,j]>0
                budget -= num*limit+fee(num*limit)
                assert budget>=-1e-5
                orders.setdefault(i+lag,[]).append((i,j,num,limit,source,rank,value))
                held.add(j)
                counts[r.ind[i,j]] += 1
                chosen.append(r.codes[j])
                n += 1
            decisions.append(dict(计划日=day,类型=source,当日卖出=n_sell,可买名额=slots,
                报告范围='最新已知' if not batch and mode=='A旧报可用' else '/'.join(map(str,allowed)),
                合格数=len(candidates),计划数=n,买入计划=' '.join(chosen),净资产=value,现金=cash))
        daily.append(dict(日期=day,净资产=value,仓位=100*(1-cash/value),持股数=len(pos),
            现金=cash,买入=n_buy,卖出=n_sell,持仓财报数=checks,单边换手=flow/previous/2))
        previous = value
    assert abs(value-seed-realized-sum(q*r.adj[hi-1,j]-cost for j,(q,cost,*_) in pos.items()))<.01
    d,t,a,b = map(pd.DataFrame,[daily,trades,decisions,attempts])
    assert (t.信号日<t.成交日).all()
    assert abs(seed+(t.成交额.where(t.方向=='卖',-t.成交额)-t.费用).sum()-cash)<.01
    if mode=='B统一':
        assert (a.类型=='披露后批次').all() and (t[t.方向=='买'].成交日.drop_duplicates().str[:4].value_counts()<=3).all()
    if dump:
        for df,key in [(d,'每日账户'),(t,'逐笔交易'),(a,'选股记录'),(b,'订单执行')]:
            r.logs[key].append(df.assign(**meta))
    results = []
    for year in ([start,2016] if start==2011 and end==2026 else [start]):
        x = d[d.日期>=str(year)]
        v = x.净资产
        y = t[t.成交日>=str(year)]
        u = a[a.计划日>=str(year)]
        orders_done = b[b.执行日>=str(year)]
        initial = seed if year==start else d.净资产.iloc[x.index[0]-1]
        years = (pd.Timestamp(x.日期.iloc[-1])-pd.Timestamp(f'{year-1}-12-31')).days/365.2425
        buys = y[y.方向=='买']
        active = ((x.买入+x.卖出)>0).sum()
        results.append(dict(**meta,统计起年=year,类型='五年' if end!=2026 else '独立' if year==start else '延续',
            年化=100*((v.iloc[-1]/initial)**(1/years)-1),最大回撤=100*(v/v.cummax().clip(lower=initial)-1).min(),
            期末万元=v.iloc[-1]/10000,平均仓位=x.仓位.mean(),平均持股=x.持股数.mean(),成交=len(y),
            买入=len(buys),卖出=len(y)-len(buys),短持卖出=(y.持有天数<=45).sum(),
            交易日数=active,年均交易日=active/years,买入日数=buys.成交日.nunique(),年均买入日=buys.成交日.nunique()/years,
            年均持仓财报检查日=(x.持仓财报数>0).sum()/years,年均选股日=len(u)/years,年单边换手=x.单边换手.sum()*100/years,
            卖后补位=(buys.依据=='卖后补位').sum(),低于3=(buys.成交占计划净资产<3-1e-7).sum(),
            未成交买单=(orders_done.结果!='成交').sum(),费用=y.费用.sum()))
    return results


def run_pool(pool):
    import run as r
    r.fac = r.fac.astype(float)
    r.adj = r.adj.astype(float)
    r.batches = calendar(r)
    r.changed = r.period>np.roll(r.period,1,axis=0)
    r.candidates = r.lists['daily' if r.wide else 'narrow']
    r.logs = {k:[] for k in ['每日账户','逐笔交易','选股记录','订单执行']}
    rows = []
    for mode in ['A立即','B统一','A旧报可用','A春季限一季报']:
        for y,end in [(2011,2026),(2016,2026)]+[(k,k+4) for k in range(2011,2022)]:
            rows.extend(simulate(r,pool,y,end,mode,dump=pool=='扩展预案' and end==2026))
        if mode in ['A立即','B统一','A春季限一季报','A旧报可用']:
            for test in ['限价0.5%','单边加20基点','买入延后一天','上限15只']:
                for y in [2011,2016]:
                    rows.extend(simulate(r,pool,y,2026,mode,test))
        print(pool,mode,len(rows),flush=True)
    save(rows,pool)
    if pool=='扩展预案':
        for k,v in r.logs.items():
            save(pd.concat(v),k)


if __name__=='__main__':
    test_orders()
    if len(sys.argv)==1:
        for line in (ROOT/'SHA256.txt').read_text('utf-8-sig').splitlines():
            h,name=line.split('  ',1)
            if name in ['signals.npz','impl.npz','legacy.py','run.py']:
                assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==h
        for flag in POOLS.values():
            subprocess.run([sys.executable,'-X','utf8',str(Path(__file__).resolve()),flag],check=True)
        save(pd.concat(pd.read_csv(HERE/(k+'.csv')) for k in POOLS),'全组汇总')
    else:
        run_pool(next(k for k,v in POOLS.items() if v==sys.argv[1]))
