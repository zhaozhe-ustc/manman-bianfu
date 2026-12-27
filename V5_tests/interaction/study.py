"""Two-factor V5 study. Uses the existing engine and frozen signals without modifying them."""
import sys, subprocess, hashlib
from pathlib import Path
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0,str(ROOT))
GROUPS = {'扩展预案':'--broad','原预案':'--original','实施公告':'--implementation'}
KEYS = ['V5','A2','C20','A2_C20']
LABELS = ['财报15','每日15','财报20','每日20']
def save(df,path):
    df.to_csv(path, index=False, encoding='utf-8-sig',float_format='%.12g')

def check_ledger(d,t,cap):
    assert (t.成交日>t.信号日).all() and d.现金.min()>-.01
    held=set()
    cash=1e6
    err=0
    for x in t.itertuples():
        if x.方向=='买':
            assert x.代码 not in held and 4<x.股息率<10 and x.扣非同比>0
            assert abs(min(x.卖后净资产/15,cash/1.0008)-x.成交额)<.01
            cash-=x.成交额+x.费用
            held.add(x.代码)
        else:
            held.remove(x.代码)
            cash+=x.成交额-x.费用
        assert len(held)==x.持股数 and x.持股数<=cap
        err=max(err,abs(x.余款-cash))
    assert err<.01 and abs(cash-d.现金.iloc[-1])<.01
    return err

def simulate_pool(group):
    import run as r
    folder=HERE/group
    folder.mkdir(exist_ok=True)
    r.cases['A2_C20']=(20,*r.cases['A2'][1:])
    assert r.cases['A2_C20'][1:]==r.cases['A2'][1:]
    old_d=pd.read_csv(r.out/'每日账户.csv')
    old_t=pd.read_csv(r.out/'逐笔成交.csv',dtype={'代码':str})
    summaries=[];days=[];ledgers=[];rolling=[];checks=[]
    for start in [2011,2016]:
        for key in KEYS:
            d,t=r.simulate(key,start)
            err=check_ledger(d,t,r.cases[key][0])
            if key!='A2_C20':
                prev=old_d[(old_d.启动年==start)&(old_d.版本==key)].reset_index(drop=True)
                prevt=old_t[(old_t.启动年==start)&(old_t.版本==key)].reset_index(drop=True)
                assert d.日期.equals(prev.日期) and abs(d.净值-prev.净值).max()<1e-9
                assert all(t[k].equals(prevt[k]) for k in ['成交日','信号日','方向','代码'])
                assert abs(t.成交额-prevt.成交额).max()<.01
            checks.append([group,start,key,len(d),len(t),err,'与原结果匹配' if key!='A2_C20' else '新组合对账通过'])
            days.append(d);ledgers.append(t)
            for yr in ([2011,2016] if start==2011 else [2016]):
                metrics=r.metrics(d,t,yr)
                metrics['数据']=group
                metrics['区间']='2011启动' if yr==2011 else ('2016延续' if start==2011 else '2016启动')
                buys=t[(t.方向=='买')&(t.成交日>=str(yr))]
                metrics['不足1%笔数']=int((buys.买后个股仓位<1).sum())
                metrics['平均新仓']=buys.买后个股仓位.mean()
                summaries.append(metrics)
    for y in range(2011,2022):
        for key in KEYS:
            d,t=r.simulate(key,y,y+4)
            check_ledger(d,t,r.cases[key][0])
            rolling.append(dict(数据=group,**r.metrics(d,t,y,y+4)))
    for nm,items in [('主结果',summaries),('五年空仓',rolling)]:
        save(pd.DataFrame(items),folder/(nm+'.csv'))
    save(pd.DataFrame(checks,columns='数据 启动年 版本 交易日 交易笔数 现金最大误差元 复核'.split()),folder/'对账.csv')
    save(pd.concat(ledgers),folder/'逐笔交易.csv')
    save(pd.concat(days),folder/'每日账户.csv')
    print(group,'done',flush=True)

def effects(v):
    a,b,c,d=v
    return [a,b,c,d,b-a,d-c,c-a,d-b,d-a,d-b-c+a]
def table(frame,by,fields):
    rows=[]
    for idx,part in frame.groupby(by,sort=False):
        for field in fields:
            v=part.set_index('版本').loc[KEYS,field].to_numpy()
            rows.append([*idx,field,*effects(v)])
    return pd.DataFrame(rows,columns=[*by,'指标',*LABELS,'15只改每日','20只改每日','财报提上限','每日提上限','组合相对V5','交互差'])

def sensitivity(nav,seed):
    # Draw the same contiguous blocks of monthly log returns for all four paths.
    n=len(nav)
    end=nav.groupby(nav.index.str[:7]).last()
    logs=np.diff(np.log(np.vstack([np.ones(4),end.values])),axis=0)
    months=len(logs)
    days=(pd.Timestamp(nav.index[-1])-pd.Timestamp(str(int(nav.index[0][:4])-1)+'-12-31')).days
    rng=np.random.default_rng(seed)
    rows=[]
    for size in [6,12,24]:
        starts=rng.integers(0,months,(10000,(months+size-1)//size))
        idx=((starts[:,:,None]+np.arange(size))%months).reshape(len(starts),-1)[:,:months]
        growth=np.expm1(logs[idx].sum(axis=1)*365.2425/days)*100
        delta=growth@np.array([1,-1,-1,1])
        rows.append([n,months,size,*np.percentile(delta,[2.5,50,97.5]),100*np.mean(delta>0)])
    return rows

def aggregate():
    def collect(nm):
        return pd.concat([pd.read_csv(HERE/g/(nm+'.csv')) for g in GROUPS])
    raw=collect('主结果')
    result=table(raw,['数据','区间'],['年化','最大回撤','平均仓位','成交','年单边换手','短持卖出','平均只数','小额新仓','不足1%笔数'])
    save(result,HERE/'交互差.csv')
    print(result[result.指标=='年化'].round(3).to_string(index=False))
    reset=table(collect('五年空仓'),['数据','启动年'],['年化','最大回撤'])
    save(reset,HERE/'五年对照.csv')
    print(reset[reset.指标=='年化'].groupby('数据').交互差.describe())
    rows=[];annual=[]
    for gi,g in enumerate(GROUPS):
        d=pd.read_csv(HERE/g/'每日账户.csv')
        for start,yr,tag in [(2011,2011,'2011启动'),(2011,2016,'2016延续'),(2016,2016,'2016启动')]:
            nav=d[d.启动年==start].pivot(index='日期',columns='版本',values='净值')[KEYS]
            if yr!=start:nav=nav.loc[str(yr):]/nav.loc[:str(yr-1)+'-12-31'].iloc[-1]
            rows.extend([[g,tag,*r] for r in sensitivity(nav,407+start+yr)])
            year=nav.groupby(nav.index.str[:4]).last()
            for y,rec in ((year/year.shift(fill_value=1)-1)*100).iterrows():
                annual.append([g,tag,y,*effects(rec.values)])
    save(pd.DataFrame(annual,columns=['数据','区间','年度',*result.columns[3:]]),HERE/'逐年收益.csv')
    save(pd.DataFrame(rows,columns='数据 区间 交易日数 月数 区块月数 下界 中位数 上界 正交互占比'.split()),HERE/'分块重采样.csv')
    save(collect('对账'),HERE/'对账汇总.csv')

if __name__=='__main__':
    if len(sys.argv)==1:
        for line in (ROOT/'SHA256.txt').read_text('utf-8-sig').splitlines():
            h,name=line.split('  ',1)
            if name in ['signals.npz','impl.npz','run.py','legacy.py']:
                assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest()==h
        for flag in GROUPS.values():
            subprocess.run([sys.executable,'-X','utf8',str(Path(__file__).resolve()),flag],check=True)
        aggregate()
    else:
        simulate_pool(next(k for k,v in GROUPS.items() if v==sys.argv[1]))
