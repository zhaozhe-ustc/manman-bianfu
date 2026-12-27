"""V5: cross daily vs report-only yield exits with six buy calendars."""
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


MODES = ['统一','卖后补位','仅低息补位','月初补位','春季限一季报','春季可用年报']
SELL = ['每日','仅财报']
def simulate(r, pool, start, end, mode, sell, test='基准', dump=False, fork=False):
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
    lo = bisect.bisect_right(r.ds,'2021-12-10') if start==20211210 else bisect.bisect_left(r.ds, str(start))
    hi = bisect.bisect_left(r.ds, str(end+1))
    meta = dict(数据=pool,测试=test,起点='同仓' if fork else str(start),卖出检查=sell,买入方式=mode)
    destination = mode,sell
    if fork:
        mode,sell='统一','每日'
        upper,extra,cap,lag=.02,0.,20,1
    realized = 0.
    waiting = 0
    for i in range(lo,hi):
        day = r.ds[i]
        if fork and r.ds[i-1]=='2021-12-10':
            mode,sell=destination
            upper = .005 if test=='限价0.5%' else .02
            extra = .002 if test=='单边加20基点' else 0.
            lag = 2 if test=='买入延后一天' else 1
            signature=(cash,dict(pos),dict(pending),dict(orders))
            if hasattr(r,'initial'):
                assert r.initial==signature
            else:
                r.initial=signature
            assert not pending and not orders
            waiting=0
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
            assert h<i and why and (r.changed[h,j] or (sell=='每日' and r.low[h,j]))
            trades.append(dict(成交日=day,信号日=r.ds[h],方向='卖',代码=r.codes[j],名称=r.name(j,i),
                报告期=r.period[h,j],依据=why,股息率=r.dy[h,j]*100,扣非同比=r.pct[h,j],价格=price,
                成交额=amount,费用=fees,余款=cash,持有天数=(r.dates[i]-r.dates[ent]).days,
                建仓来源=source,建仓日=r.ds[ent],净盈亏=profit,财报更新=int(r.changed[h,j]),
                前收股息率=r.dy[h-1,j]*100,前收盘价=r.cl[h-1,j],信号收盘价=r.cl[h,j]))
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
        # Earnings change only with reports. A price or dividend change can cross 3% any day.
        for j in pos:
            if r.changed[i,j]:
                checks += 1
            if (r.changed[i,j] and r.neg[i,j]) or ((sell=='每日' or r.changed[i,j]) and r.low[i,j]):
                pending.setdefault(j,i)
        batch = r.batches.get(i)
        waiting += n_sell
        quota = 0
        if mode in ('卖后补位','春季限一季报','春季可用年报'):
            quota = n_sell
        elif mode=='仅低息补位':
            quota = sum(int(r.low[h,j] and not r.neg[h,j]) for j,h in sold_signals)
        elif mode=='月初补位' and day[:7]!=r.ds[i-1][:7] and day[5:7] not in ('05','09','11'):
            quota = waiting
        if batch or quota:
            waiting = 0
            source = '披露后批次' if batch else ('月初补位' if mode=='月初补位' else '卖后补位')
            outstanding = [z for lst in orders.values() for z in lst]
            held = set(pos) | {z[1] for z in outstanding}
            budget = cash - sum(z[2]*z[3]+fee(z[2]*z[3]) for z in outstanding)
            slots = min(cap-len(held),cap if batch else quota)
            counts = Counter(r.ind[i,j] for j in held)
            n = 0
            chosen = []
            # Spring includes a newly published annual report until Q1 comes out.
            # A late sale after the batch uses at least that batch's report.
            target = batch or max((r.period[h,j] for j,h in sold_signals),default=0)
            if not batch:
                target = max(target, max((p for k,p in r.batches.items() if k<=i),default=0))
            allowed = [target]
            if not batch and target%10000==331 and day<=f'{target//10000}-04-30':
                allowed.append((target//10000-1)*10000+1231)
            if not batch and target%10000==1231:
                allowed.append((target//10000+1)*10000+331)
            if not batch and mode=='春季限一季报':
                allowed = [p for p in allowed if p%10000!=1231]
            unrestricted = not batch and mode in ['卖后补位','仅低息补位','月初补位']
            candidates = [j for j in r.candidates[i] if unrestricted or r.period[i,j] in allowed]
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
                报告范围='最新已知' if unrestricted else '/'.join(map(str,allowed)),
                合格数=len(candidates),计划数=n,买入计划=' '.join(chosen),净资产=value,现金=cash))
        daily.append(dict(日期=day,净资产=value,仓位=100*(1-cash/value),持股数=len(pos),
            现金=cash,买入=n_buy,卖出=n_sell,持仓财报数=checks,单边换手=flow/previous/2))
        previous = value
    assert abs(value-seed-realized-sum(q*r.adj[hi-1,j]-cost for j,(q,cost,*_) in pos.items()))<.01
    d,t,a,b = map(pd.DataFrame,[daily,trades,decisions,attempts])
    assert (t.信号日<t.成交日).all()
    assert abs(seed+(t.成交额.where(t.方向=='卖',-t.成交额)-t.费用).sum()-cash)<.01
    if mode=='统一':
        assert (a.类型=='披露后批次').all() and (t[t.方向=='买'].成交日.drop_duplicates().str[:4].value_counts()<=3).all()
    # Match each sale to the first subsequent purchase planned after it was filled.
    # Multiple sales may have the same next trade. No cash-lot matching is implied.
    sales=t[t.方向=='卖'].copy()
    purchase=t[t.方向=='买']
    ix=purchase.信号日.to_numpy().searchsorted(sales.成交日.to_numpy(),side='left')
    sales['下一买日']=np.r_[purchase.成交日.to_numpy(),None][ix]
    sales['等待天数']=(pd.to_datetime(sales.下一买日)-pd.to_datetime(sales.成交日)).dt.days
    sales['纯低息']=sales.依据.eq('低息').astype(int)
    sales['价格上穿对应价']=((sales.前收股息率>=3)&(sales.股息率<3)&
        (sales.信号收盘价>sales.前收盘价)&np.isclose(sales.前收股息率*sales.前收盘价,
         sales.股息率*sales.信号收盘价,rtol=1e-5)).astype(int)
    if dump:
        for df,key in [(d,'每日账户'),(t,'逐笔交易'),(a,'选股记录'),(b,'订单执行'),(sales,'卖后等待')]:
            if fork:
                df=df[df[df.columns[0]]>='2021-12-10']
            r.logs[key].append(df.assign(**meta))
    results=[]
    def report(kind,base,stop,years):
        x=d[(d.日期>base)&(d.日期<=stop)]
        first=seed if x.index[0]==0 else d.净资产.iloc[x.index[0]-1]
        v=x.净资产
        y=t[(t.成交日>base)&(t.成交日<=stop)]
        u=a[(a.计划日>base)&(a.计划日<=stop)]
        z=sales[(sales.成交日>base)&(sales.成交日<=stop)]
        zlow=z[z.纯低息==1]
        w=zlow.loc[zlow.下一买日<=stop,'等待天数']
        buys=y[y.方向=='买']
        active=y.成交日.nunique()
        results.append(dict(**meta,区间=kind,基准日=base,截止=stop,末交易日=x.日期.iloc[-1],
            期初资产=first,期末资产=v.iloc[-1],年化=100*((v.iloc[-1]/first)**(1/years)-1),
            最大回撤=100*(v/v.cummax().clip(lower=first)-1).min(),平均仓位=x.仓位.mean(),
            平均持股=x.持股数.mean(),成交=len(y),买入=len(buys),卖出=len(z),短持卖出=(y.持有天数<=45).sum(),
            交易日数=active,年均交易日=active/years,买入日数=buys.成交日.nunique(),年均买入日=buys.成交日.nunique()/years,
            年均选股日=len(u)/years,年单边换手=x.单边换手.sum()*100/years,低于3=(buys.成交占计划净资产<3-1e-7).sum(),
            低息单独卖出=len(zlow),非财报日低息卖出=(z.财报更新==0).sum(),涨价触发=z.价格上穿对应价.sum(),
            低息后等待中位天=w.median() if len(w) else np.nan,低息后最长等待天=w.max() if len(w) else np.nan,
            低息后等待超30天=(w>30).sum(),低息后未见买入=len(zlow)-len(w),费用=y.费用.sum()))
    if fork:
        report('最近五年同仓','2021-12-10',r.ds[-1],5)
    elif end!=2026:
        report('完整五年空仓',f'{start-1}-12-31',f'{end}-12-31',5)
    elif start==20211210:
        report('最近五年空仓','2021-12-10',r.ds[-1],5)
    else:
        base=f'{start-1}-12-31'
        report('全程',base,r.ds[-1],(r.dates[-1]-pd.Timestamp(base)).days/365.2425)
        report('最近五年承接','2021-12-10',r.ds[-1],5)
        for y0 in range(start,2022):
            report('完整五年承接',f'{y0-1}-12-31',f'{y0+4}-12-31',5)
    return results

def run_pool(pool):
    import run as r
    r.fac=r.fac.astype(float)
    r.adj=r.adj.astype(float)
    r.batches=calendar(r)
    r.changed=r.period>np.roll(r.period,1,axis=0)
    r.candidates=r.lists['daily' if r.wide else 'narrow']
    r.logs={k:[] for k in ['每日账户','逐笔交易','选股记录','订单执行','卖后等待']}
    old=pd.read_csv(ROOT/'quarterly'/'全组汇总.csv')
    old=old[(old.数据==pool)&(old.类型=='独立')&(old.启动年==2011)&(old.测试=='基准')].set_index('方案')
    refs={'统一':'B统一','卖后补位':'A旧报可用','春季限一季报':'A春季限一季报','春季可用年报':'A立即'}
    rows=[]
    for sell in SELL:
        for mode in MODES:
            for y,end in [(2011,2026),(20211210,2026)]+[(k,k+4) for k in range(2011,2022)]:
                result=simulate(r,pool,y,end,mode,sell,dump=pool=='扩展预案' and end==2026)
                if y==2011 and end==2026 and sell=='仅财报' and mode in refs:
                    for field in ['年化','最大回撤','成交','买入','卖出','短持卖出']:
                        assert abs(old.loc[refs[mode],field]-result[0][field])<1e-6,field
                rows.extend(result)
            rows.extend(simulate(r,pool,2011,2026,mode,sell,dump=pool=='扩展预案',fork=True))
            if sell=='每日':
                for test in ['限价0.5%','单边加20基点','买入延后一天','上限15只']:
                    rows.extend(simulate(r,pool,2011,2026,mode,sell,test))
                    if test!='上限15只':
                        rows.extend(simulate(r,pool,2011,2026,mode,sell,test,fork=True))
        print(pool,sell,len(rows),flush=True)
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
