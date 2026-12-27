"""Offline V6-C minimum-entry study, run with python -X utf8 study.py."""
from pathlib import Path
import hashlib,sys,bisect,subprocess
import numpy as np
import pandas as pd
from sizing import order,charge,test_orders

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
sys.path.insert(0,str(ROOT))
POOLS={'扩展预案':'--broad','原预案':'--original','实施公告':'--implementation'}
MODES={'整手20万':(200000,True),'原模拟100万':(1000000,False)}
def save(df,name):
    df.to_csv(HERE/name,index=False,encoding='utf-8-sig',float_format='%.13g')

def simulate(r,pool,mode,start,stop,floor,record=True):
    seed,lots=MODES[mode]
    cash=prev=float(seed)
    pos={};pending={};daily=[];ledger=[];events=[];realized=0
    opening=np.round(r.op.astype(float),2)*r.fac if lots else r.opening
    candidates=r.lists['daily' if r.wide else 'narrow']
    begin=bisect.bisect_left(r.ds,str(start))
    for i in range(begin,bisect.bisect_left(r.ds,str(stop+1))):
        h=i-1;day=r.ds[i]
        flow=fees=0.;low_cash=round_fail=0;buys=sells=0
        def nav():
            return cash+sum(q*(opening[i,j] if r.valid[i,j] else r.adj[h,j]) for j,(q,paid,ent) in pos.items())
        for j in pos:
            if r.neg[h,j] or r.low[h,j]:
                pending.setdefault(j,h)
        for j in sorted(pending):
            if not r.sellable[i,j]: continue
            s=pending.pop(j)
            q,paid,ent=pos.pop(j)
            value=q*opening[i,j]
            fee=charge(value,lots)+value*(.001 if day<'2023-08-28' else .0005)
            cash+=value-fee;profit=value-fee-paid;realized+=profit
            flow+=value;fees+=fee;sells+=1
            why='+'.join(x for x,b in [('低息',r.low[s,j]),('扣非下降',r.neg[s,j])] if b)
            ledger.append([day,r.ds[s],'卖',r.codes[j],r.name(j,i),why,None,round(float(r.op[i,j]),2),None,None,None,None,value,fee,cash,len(pos),None,r.ds[ent],(r.dates[i]-r.dates[ent]).days,profit])
        if h>=begin and len(pos)<20 and cash>1e-4:
            pre=nav()
            if cash+1e-8<pre*floor/100+charge(pre*floor/100,lots):
                low_cash=1
            else:
                for rank,j in enumerate(candidates[h],1):
                    if len(pos)>=20 or cash<=1e-4: break
                    if not r.buyable[i,j] or j in pos or sum(r.ind[h,k]==r.ind[h,j] for k in pos)>=3: continue
                    price=round(float(r.op[i,j]),2)
                    value,shares,fee,reason=order(pre,cash,price,r.codes[j],floor,lots)
                    if reason:
                        if reason=='现金不足':
                            low_cash=1
                            break
                        if reason=='取整不足下限':
                            round_fail+=1
                            if record and pool=='扩展预案':
                                events.append([day,r.codes[j],r.name(j,i),rank,price,pre,pre*floor/100,cash,order(pre,cash,price,r.codes[j],0,lots)[0]])
                        continue
                    assert r.daily[h,j] and r.pct[h,j]>0 and 4<100*r.dy[h,j]<10
                    pos[j]=(value/opening[i,j],value+fee,i)
                    cash-=value+fee;flow+=value;fees+=fee;buys+=1
                    ledger.append([day,r.ds[h],'买',r.codes[j],r.name(j,i),'财报更新' if r.ok[h,j] else '每日重筛',rank,price,shares if lots else None,pre,pre/15,pre*floor/100,value,fee,cash,len(pos),value/pre*100,day,0,None])
        assert cash>=-1e-6 and len(pos)<=20
        mv=[q*r.adj[i,k] for k,(q,paid,ent) in pos.items()]
        end=cash+sum(mv)
        assert end>0 and np.isfinite(end)
        daily.append([day,end/seed,end,cash,100*(1-cash/end),len(pos),buys,sells,fees,flow/prev/2,low_cash,round_fail,sum(v<.03*end for v in mv)])
        prev=end
    assert abs(end-seed-realized-sum(q*r.adj[i,k]-paid for k,(q,paid,ent) in pos.items()))<.01
    t=pd.DataFrame(ledger,columns='成交日 信号日 方向 代码 名称 依据 排名 成交价 买入股数 卖后净资产 目标额 下限额 成交额 费用 余款 持股数 建仓比例 建仓日 持有天数 净盈亏'.split())
    d=pd.DataFrame(daily,columns='日期 净值 净资产 现金 仓位 持股数 买入 卖出 费用 单边换手 现金不足 取整跳过 收盘低于3%只数'.split())
    e=pd.DataFrame(events,columns='成交日 代码 名称 排名 开盘 卖后净资产 下限额 可用现金 取整后可买金额'.split())
    for x in [t,d,e]:
        x.insert(0,'最低比例',floor);x.insert(0,'启动年',start);x.insert(0,'方式',mode);x.insert(0,'数据',pool)
    b=t[t.方向=='买']
    assert (t.信号日<t.成交日).all() and (b.成交额+1e-8>=b.下限额).all() and (b.成交额<=b.目标额+1e-8).all()
    assert (seed+((t.成交额.where(t.方向=='卖',-t.成交额)-t.费用).cumsum())-t.余款).abs().max()<.01
    if lots:
        star=b.代码.str.startswith('68')
        assert (b[star].买入股数>=200).all() and (b[~star].买入股数%100==0).all()
        assert (abs(b.买入股数*b.成交价-b.成交额)<.001).all()
    return d,t,e

def summarize(d,t,yr):
    lo=str(yr)
    seed=d.净资产.iloc[0]/d.净值.iloc[0]
    past=d[d.日期<lo]
    first=past.净值.iloc[-1] if len(past) else 1
    x=d[d.日期>=lo];v=x.净值/first
    u=t[t.成交日>=lo];b=u[u.方向=='买'];s=u[u.方向=='卖']
    years=(pd.Timestamp(x.日期.iloc[-1])-pd.Timestamp(f'{yr-1}-12-31')).days/365.2425
    return dict(数据=x.数据.iloc[0],方式=x.方式.iloc[0],启动年=int(x.启动年.iloc[0]),统计起年=yr,截止=x.日期.iloc[-1],
        最低比例=x.最低比例.iloc[0],年化=100*(v.iloc[-1]**(1/years)-1),最大回撤=100*(v/v.cummax().clip(lower=1)-1).min(),
        期末万元=x.净值.iloc[-1]*seed/1e4,平均仓位=x.仓位.mean(),平均持股=x.持股数.mean(),成交=len(u),买入=len(b),
        低于1=int((b.建仓比例<1-1e-9).sum()),低于2=int((b.建仓比例<2-1e-9).sum()),低于3=int((b.建仓比例<3-1e-9).sum()),
        最小新仓=b.建仓比例.min(),平均新仓=b.建仓比例.mean(),日均低于3只数=x['收盘低于3%只数'].mean(),
        短持卖出=int((s.持有天数<=45).sum()),年单边换手=x.单边换手.sum()*100/years,费用元=x.费用.sum(),
        取整跳过次数=x.取整跳过.sum(),现金不足天数=x.现金不足.sum())

def compute(pool):
    import run as r
    target=HERE/pool
    target.mkdir(exist_ok=True)
    prev=ROOT/'interaction'/pool
    prior=pd.read_csv(prev/'每日账户.csv')
    prior_t=pd.read_csv(prev/'逐笔交易.csv',dtype={'代码':str})
    sums=[];windows=[];daily=[];trades=[];skips=[]
    for mode in MODES:
        for floor in range(6):
            for start in (2011,2016):
                d,t,e=simulate(r,pool,mode,start,2026,floor)
                if not floor and mode=='原模拟100万':
                    old=prior[(prior.版本=='A2_C20')&(prior.启动年==start)].reset_index(drop=True)
                    ot=prior_t[(prior_t.版本=='A2_C20')&(prior_t.启动年==start)].reset_index(drop=True)
                    assert old.日期.equals(d.日期) and (old.净值-d.净值).abs().max()<1e-8
                    assert all(t[k].equals(ot[k]) for k in ['方向','代码','成交日','信号日'])
                    assert (ot.成交额-t.成交额).abs().max()<.01
                    print(pool,start,'verified',len(d),len(t),flush=True)
                sums.append(summarize(d,t,start))
                if start==2011:sums.append(summarize(d,t,2016))
                daily.append(d);trades.append(t)
                if len(e):skips.append(e)
            for start in range(2011,2022):
                d,t,_=simulate(r,pool,mode,start,start+4,floor,False)
                windows.append(summarize(d,t,start))
    for name,df in [('方案汇总',pd.DataFrame(sums)),('五年空仓',pd.DataFrame(windows)),('每日账户',pd.concat(daily)),('逐笔交易',pd.concat(trades))]:
        save(df,target/(name+'.csv'))
    if skips: save(pd.concat(skips),target/'取整跳过.csv')

if __name__=='__main__':
    test_orders()
    if len(sys.argv)==1:
        for line in (ROOT/'SHA256.txt').read_text('utf-8-sig').splitlines():
            h,name=line.split('  ',1)
            if name in ['signals.npz','impl.npz','legacy.py','run.py']:
                assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==h
        for flag in POOLS.values():
            subprocess.run([sys.executable,'-X','utf8',str(HERE/'study.py'),flag],check=True)
    else:
        compute(next(k for k,v in POOLS.items() if v==sys.argv[1]))
