# Based on minimum/study.py, parameterized for cap and screening schedule.
from pathlib import Path
import sys, subprocess, bisect, hashlib
import pandas as pd
import numpy as np
HERE=Path(__file__).resolve().parent
ROOT=HERE.parent
sys.path.insert(0,str(ROOT/'minimum'))
from study import POOLS, MODES, summarize
from sizing import order, charge, test_orders
def simulate(r,pool,mode,start,stop,floor,cap,rescreen,record=False):
    seed,lots=MODES[mode]
    cash=prev=float(seed)
    pos={};pending={};daily=[];ledger=[];events=[];realized=0
    opening=np.round(r.op.astype(float),2)*r.fac if lots else r.opening
    if rescreen:
        candidates=r.lists['daily' if r.wide else 'narrow']
    else:
        candidates=r.lists['broad' if r.wide else 'regular']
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
        if h>=begin and len(pos)<cap and cash>1e-4:
            pre=nav()
            if cash+1e-8<pre*floor/100+charge(pre*floor/100,lots):
                low_cash=1
            else:
                for rank,j in enumerate(candidates[h],1):
                    if len(pos)>=cap or cash<=1e-4: break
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
        assert cash>=-1e-6 and len(pos)<=cap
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

def run_pool(pool):
    import run as r
    mode='整手20万'
    old=ROOT/'minimum'/pool
    old_daily=pd.read_csv(old/'每日账户.csv')
    old_trades=pd.read_csv(old/'逐笔交易.csv',dtype={'代码':str})
    allrows=[]
    for cap in [15,20]:
        for screen in [False,True]:
            for floor in [0,3]:
                for y,end in [(2011,2026),(2016,2026)]+[(k,k+4) for k in range(2011,2022)]:
                    d,t,_=simulate(r,pool,mode,y,end,floor,cap,screen)
                    if end==2026 and cap==20 and screen:
                        def prev(x):
                            return x[(x.方式==mode)&(x.启动年==y)&(x.最低比例==floor)].reset_index(drop=True)
                        a,b=prev(old_daily),prev(old_trades)
                        assert a.日期.equals(d.日期) and (a.净值-d.净值).abs().max()<1e-8
                        assert all(t[k].equals(b[k]) for k in ['成交日','信号日','代码','方向'])
                        assert (b.成交额-t.成交额).abs().max()<.01
                    if not screen:assert t[t.方向=='买'].依据.eq('财报更新').all()
                    for yr in ([y,2016] if (y,end)==(2011,2026) else [y]):
                        row=summarize(d,t,yr)
                        part=d[d.日期>=str(yr)]
                        row.update(筛选='每日' if screen else '财报',上限=cap,类型='五年' if end!=2026 else '延续' if yr!=y else '独立',超15只天数=int((part.持股数>15).sum()),总天数=len(part))
                        allrows.append(row)
    m=pd.DataFrame(allrows)
    m.to_csv(HERE/(pool+'.csv'),encoding='utf-8-sig',index=False)
    print(pool, 'OK',len(m),flush=True)
if __name__=='__main__':
    test_orders()
    if len(sys.argv)==1:
        for line in (ROOT/'SHA256.txt').read_text('utf-8-sig').splitlines():
            h,name=line.split('  ',1)
            if name in ['signals.npz','impl.npz','legacy.py','run.py']:
                assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==h
        for flag in POOLS.values():
            subprocess.run([sys.executable,'-X','utf8',str(HERE/'compare.py'),flag],check=True)
        x=pd.concat(pd.read_csv(HERE/(k+'.csv')) for k in POOLS)
        x.to_csv(HERE/'同口径对照.csv',encoding='utf-8-sig',index=False,float_format='%.8f')
    else:
        run_pool(next(k for k,v in POOLS.items() if v==sys.argv[1]))
