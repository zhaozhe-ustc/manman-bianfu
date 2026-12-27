"""V5 replay.py preprocessing and corrections, with input read from the original ZIP."""
import numpy as np,pandas as pd,io,json,zipfile
from pathlib import Path
archive=zipfile.ZipFile(next(Path(__file__).resolve().parent.parent.glob('V5*2016*.zip')))
stocks=json.loads(archive.read('stocks.json'))
props=json.loads(archive.read('proposals.json'))
indnames='未知 农林牧渔 基础化工 有色金属 电子 汽车 家用电器 食品饮料 纺织服饰 轻工制造 医药生物 交通运输 房地产 商贸零售 非银金融 综合 建筑材料 建筑装饰 电力设备 机械设备 计算机 通信 传媒 采掘 钢铁 社会服务 公用事业 国防军工 银行 煤炭 环保 美容护理 石油石化'.split()
def frozen(mode,year=2011,end='2026-12-10',detail=False):
 m='actual' if mode=='implementation' else 'plan'
 z=np.load(io.BytesIO(archive.read(m+'5.npz')));dates=pd.DatetimeIndex(z['dates']);stop=dates.searchsorted(end,side='right');dates=dates[:stop]
 ds=dates.strftime('%Y-%m-%d').tolist();codes=z['codes'].tolist()
 op,cl,trad,fac,ind,ok,gr,dy,dps,fy,streak,kind=[z[k][:stop] for k in 'op cl trad factor ind ok growth dy dps fy streak kind'.split()]
 extra=np.load(io.BytesIO(archive.read('other.npz')));sel=pd.Index(extra['codes']).get_indexer(codes)
 turn=extra['turn'][:stop,sel];event=extra['event'][:stop,sel]
 if mode!='original':
  # Security code change. No cash or bonus-share event on the resumption day.
  if '001872' in codes and end>='2018-12-26':
   j=codes.index('001872');u=dates.searchsorted('2018-12-26')
   fac[u:,j]/=float(fac[u,j])
  for code,date,last,v in [('000708','2019-04-23','2019-08-20',-1),('000858','2025-04-26','2025-10-31',1)]:
   if code not in codes:continue
   j=codes.index(code);loc=(dates>date)&(dates<=last)
   gr[loc,j]=v
   # The only positive overrides have their eligibility gates checked below.
   ok[loc,j]=False
   if v>0:
    valid=loc & event[:,j] & (turn[:,j]>0)&(turn[:,j]<300)&(trad[:,j]>0)&(ind[:,j]>0)&(dy[:,j]>.03)&(fy[:,j]>=dates.year.to_numpy()-2)&(dates>=pd.Timestamp(stocks[code][1])+pd.DateOffset(years=5))
    ok[valid,j]=True
  if '601098' in codes:
   j=codes.index('601098');loc=(dates>'2020-02-12')&(dates<='2020-04-28')
   ok[loc,j]=False;gr[loc,j]=gr[dates.searchsorted('2020-02-12'),j] if end>'2020-02-12' else 0
  # Exact proposal-vs-final differences. Change at next usable announcement only.
  for code,y,first,last,delta in [
   ('600548',2014,'2015-03-21','2016-03-19',-.255),
   ('000708',2025,'2026-03-17',props['0007082025-12-31'][3],.446-.4457954),
   ('000858',2025,'2026-04-30','2026-07-10',2.578-2.5796852),
   ('002540',2019,'2020-04-28','2020-05-22',.08-.0800249),
   ('601006',2023,'2024-04-27','2024-07-03',.44-.38193)]:
   if code not in codes or (m=='actual' and code!='600548'):continue
   j=codes.index(code);loc=(dates>first)&(dates<=last)&(fy[:,j]==y)
   dps[loc,j]=np.round(dps[loc,j]+delta,9)
   dy[loc,j]=dps[loc,j]/np.where(cl[loc,j]>0,np.round(cl[loc,j].astype(float),2),np.nan)
  # Before confirmed board plans, use the last complete fiscal year.
  if m=='plan':
   for c,s,e in [('300628','2025-04-14','2025-04-21'),('002327','2019-01-29','2019-04-10')]:
    if c not in codes or end<=s:continue
    j=codes.index(c);a=dates.searchsorted(s,side='right');b=dates.searchsorted(e,side='right')
    for ar in [dps,fy,kind,streak]:ar[a:b,j]=ar[a-1,j]
    dy[a:b,j]=dps[a:b,j]/np.where(cl[a:b,j]>0,np.round(cl[a:b,j].astype(float),2),np.nan)
 return dict(dates=dates.values,codes=np.asarray(codes),op=op,cl=cl,trad=trad>0,fac=fac,ind=ind,ok=ok,gr=gr,dy=dy,fy=fy,streak=streak,turn=turn,event=event)
