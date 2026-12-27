"""Audit ledgers and isolate the 2026-01-30 case without changing the V5 history."""
import os,io,hashlib
from pathlib import Path
import pandas as pd,numpy as np
os.chdir(Path(__file__).resolve().parent)
from legacy import archive,indnames
stats=[]
for sub in ['','扩展股票池','实施公告']:
 path=Path('results')/sub
 t=pd.read_csv(path/'逐笔成交.csv',dtype={'代码':str})
 d=pd.read_csv(path/'每日账户.csv')
 m=pd.read_csv(path/'方案汇总.csv')
 for (variant,start),rows in t.groupby(['版本','启动年']):
  s=d[(d.版本==variant)&(d.启动年==start)]
  b=rows[rows.方向=='买']
  assert (rows.成交日>rows.信号日).all()
  assert (b.股息率>4).all() and (b.股息率<10).all()
  assert np.max(abs(b.新仓目标-b.卖后净资产/(20 if variant in ['C5','C20x5'] else 15)))<.01
  assert (s.持股数<=(20 if variant in ['C20','C20x5'] else 15)).all()
  assert s.现金.min()>-.01 and len(s)==s.日期.nunique()
  m1=m[(m.启动年==start)&(m.统计起年==start)&(m.版本==variant)].iloc[0]
  assert abs(s.净值.iloc[-1]*100-m1.期末万元)<.00001
  assert abs(100*(s.净值/s.净值.cummax().clip(lower=1)-1).min()-m1.最大回撤)<1e-5
  cash=1e6;held=set();err=0
  for r in rows.itertuples():
   if r.方向=='买':
    assert r.代码 not in held
    held.add(r.代码)
    assert abs(min(r.新仓目标,cash/1.0008)-r.成交额)<.01
    cash-=r.成交额+r.费用
   else:
    held.remove(r.代码);cash+=r.成交额-r.费用
   err=max(err,abs(cash-r.余款))
   assert len(held)==r.持股数
  assert err<.01
  stats.append([sub or '原预案池',variant,start,len(rows),len(s),err])
pd.DataFrame(stats,columns='数据 版本 启动年 交易笔数 交易日数 逐笔现金最大误差元'.split()).to_csv('results/对账.csv',index=False,encoding='utf-8-sig')
a=np.load('signals.npz')
p=pd.read_csv(io.BytesIO(archive.read('results/positions_2016.csv')),dtype={'代码':str})
p=p[(p.日期=='2026-01-29')&(p.代码!='601336')]
assert len(p)==14
i=list(a['dates'].astype('datetime64[D]').astype(str)).index('2026-01-29')
dy=a['dy'][i];js=np.flatnonzero(a['daily'][i]);group=a['ind'][i];taken=False;rec=[]
lookup=dict(zip(a['codes'],group))
for k,j in enumerate(js[np.argsort(-dy[js],kind='stable')],1):
 c=a['codes'][j];sn=sum(lookup[x]==group[j] for x in p.代码)
 price=a['op'][i+1,j];gap=price*a['fac'][i+1,j]/(a['cl'][i,j]*a['fac'][i,j])-1
 msg='名额已满' if taken else '无法成交' if (not a['trad'][i+1,j] or price<=0 or gap>=(.195 if c.startswith(('30','68')) else .095)) else '已持有' if c in set(p.代码) else '行业满额' if sn>=3 else '模拟买入'
 taken|=msg=='模拟买入'
 rec.append([k,c,a['names'][j],indnames[group[j]],dy[j]*100,a['period'][i,j],a['pct'][i,j],round(float(price),2),sn,msg])
pd.DataFrame(rec,columns='排名 代码 名称 行业 股息率 报告期 扣非同比 开盘 卖后同业数 处理'.split()).to_csv('results/单日假设_20260130.csv',index=False,encoding='utf-8-sig')
print('verified',len(stats),'runs',sum(r[3] for r in stats),'trades. Jan 30:',[r[2] for r in rec if r[-1]=='模拟买入'])
for f in ['signals.npz','impl.npz']:print(f,hashlib.sha256(Path(f).read_bytes()).hexdigest())
