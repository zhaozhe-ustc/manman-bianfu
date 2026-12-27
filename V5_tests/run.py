"""Run each independent variation. Offline after prepare.py."""
import os,io,bisect,sys
from pathlib import Path
import pandas as pd,numpy as np
os.chdir(Path(__file__).resolve().parent)
from legacy import archive,indnames
impl='--implementation' in sys.argv
wide='--broad' in sys.argv
out=Path('results')/('实施公告' if impl else '扩展股票池' if wide else '.');out.mkdir(parents=True,exist_ok=True)
def save(df,name):
 df.to_csv(out/(name+'.csv'),index=False,encoding='utf-8-sig',float_format='%.12g')
a=np.load('impl.npz' if impl else 'signals.npz')
dates=pd.DatetimeIndex(a['dates']);ds=dates.strftime('%Y-%m-%d').tolist()
codes=a['codes'].tolist();names=a['names'].tolist()
op,cl,fac,trad,ind,gr,pct,dy,period,ok,daily,legacy=[a[k] for k in 'op cl fac trad ind gr pct dy period ok daily legacy'.split()]
turn=a['turn'];fy=a['fy'];streak=a['streak']
opening=op.astype(float)*fac
adj=pd.DataFrame(np.where(cl>0,cl,np.nan)).ffill().to_numpy().astype(float)*fac
gap=opening/np.roll(adj,1,axis=0)-1
limit=np.where(np.char.startswith(a['codes'],'68')[None,:]|((dates>='2020-08-24')[:,None]&np.char.startswith(a['codes'],'30')[None,:]),.195,.095)
valid=trad&(op>0);buyable=valid&(gap<limit);sellable=valid&(gap>-limit)
low=(dy<.03)&(cl>0)
neg=gr<0
two=np.zeros_like(neg)
for i in range(1,len(ds)):
 two[i]=np.where(period[i]!=period[i-1],neg[i-1]&neg[i],two[i-1]&neg[i])
exits={'V5':neg,'B5':neg&(pct< -5),'B2':two}
def sorted_ids(mask):
 return [js[np.argsort(-dy[i,js],kind='stable')] for i,row in enumerate(mask) for js in [np.flatnonzero(row)]]
lists={'regular':sorted_ids(ok&legacy),'broad':sorted_ids(ok),'daily':sorted_ids(daily),'narrow':sorted_ids(daily&legacy)}
# cap, initial position denominator, entry universe, rescreen frequency, earnings exit
cases={'V5':(15,15,'regular','event','V5'),
       'A1':(15,15,'regular','sale','V5'),
       'A2':(15,15,'regular','always','V5'),
       'B5':(15,15,'regular','event','B5'),
       'B2':(15,15,'regular','event','B2'),
       'C20':(20,15,'regular','event','V5'),
       'C5':(15,20,'regular','event','V5'),
       'C20x5':(20,20,'regular','event','V5')}
if wide:
 cases={key:(cap,den,'broad',w,r) for key,(cap,den,pool,w,r) in cases.items()}
def name(j,i):
 if codes[j]=='001872' and ds[i]<'2018-12-26':return '深赤湾A'
 if codes[j]=='000708' and ds[i]<'2019-10-15':return '大冶特钢'
 return names[j]
def simulate(case,start,until=2026):
 cap,den,pool,when,rule=cases[case];earnings=exits[rule]
 pos={};todo={};cost={};cash=1.;history=[];trades=[];last=1.
 begin=bisect.bisect_left(ds,str(start))
 for i in range(begin,bisect.bisect_left(ds,str(until+1))):
  h=i-1;day=ds[i];sold=0;buy=0;fees=0.;flow=0.
  def nav():return cash+sum(q*(opening[i,k] if valid[i,k] else adj[h,k]) for k,q in pos.items())
  def log(j,s,side,v,fee,reason,rank=None,target=None,pre=None):
   nonlocal fees,flow
   fees+=fee;flow+=v
   ent,paid=cost[j]
   assert s<i and not (neg[s,j] and not pct[s,j]<0), (case,ds[s],codes[j],pct[s,j])
   trades.append([case,start,day,ds[s],side,codes[j],name(j,i),indnames[ind[s,j]],reason,rank,round(float(op[i,j]),2),dy[s,j]*100,
                 int(period[s,j]),pct[s,j],int(fy[s,j]),turn[s,j],not legacy[j],ok[s,j],
                 pre*1e6 if pre else None,target*1e6 if target else None,v*1e6,fee*1e6,cash*1e6,len(pos),
                 100*v/nav() if side=='买' else 0,ds[ent],(dates[i]-dates[ent]).days,
                 (v-fee-paid)*1e6 if side=='卖' else None,(100*((v-fee)/paid-1)) if side=='卖' else None])
  for j in pos:
   if earnings[h,j] or low[h,j]:todo.setdefault(j,h)
  for j in sorted(todo):
   if not sellable[i,j]:continue
   s=todo.pop(j);v=pos.pop(j)*opening[i,j];fee=v*(.0008+(.001 if day<'2023-08-28' else .0005))
   cash+=v-fee;sold+=1
   why='+'.join(t for t,b in [('低息',low[s,j]),({'V5':'扣非下降','B2':'连续两期下降','B5':'降幅超5%'}[rule],earnings[s,j])] if b)
   log(j,s,'卖',v,fee,why);cost.pop(j)
  if h>=begin and len(pos)<cap and cash>1e-10:
   pre=nav();target=pre/den
   scan=when=='always' or (when=='sale' and sold)
   key=('daily' if pool=='broad' else 'narrow') if scan else pool
   for rank,j in enumerate(lists[key][h],1):
    if len(pos)>=cap or cash<=1e-10:break
    if not buyable[i,j] or j in pos or sum(ind[h,k]==ind[h,j] for k in pos)>=3:continue
    v=min(target,cash/1.0008)
    if v<=1e-10:continue
    fee=v*.0008;pos[j]=v/opening[i,j];cost[j]=(i,v+fee);cash-=v+fee;buy+=1
    assert daily[h,j] and gr[h,j]>0 and streak[h,j]>=5 and pct[h,j]>0,(ds[h],codes[j],case,pct[h,j])
    log(j,h,'买',v,fee,'重筛' if scan else '财报',rank,target,pre)
  assert cash>=-1e-8 and len(pos)<=cap
  mv=[q*adj[i,k] for k,q in pos.items()]
  end=cash+sum(mv);assert np.isfinite(end) and end>0
  history.append([case,start,day,end,end*1e6,cash*1e6,100*(1-cash/end),len(pos),100*max(mv,default=0)/end,buy,sold,fees*1e6,flow/last/2,100*(end/last-1)])
  last=end
 dailylog=pd.DataFrame(history,columns='版本 启动年 日期 净值 净资产 现金 仓位 持股数 最大单股 买 卖 费用 单边换手 日收益'.split())
 ledger=pd.DataFrame(trades,columns='版本 启动年 成交日 信号日 方向 代码 名称 行业 触发 排名 开盘 股息率 报告期 扣非同比 分红财年 年换手 新增股票池 财报日合格 卖后净资产 新仓目标 成交额 费用 余款 持股数 买后个股仓位 建仓日 持有天数 净盈亏 净收益率'.split())
 realized=ledger.净盈亏.sum()
 assert abs((end-1)*1e6-realized-1e6*sum(q*adj[i,k]-cost[k][1] for k,q in pos.items()))<.01
 return dailylog,ledger
def compare(d,t,year):
 suffix='implementation' if impl else 'revised'+('_fresh' if year==2016 else '')
 def load(kind):
  return pd.read_csv(io.BytesIO(archive.read('results/'+suffix+'_'+kind+'.csv')),dtype={'代码':str},encoding='utf-8-sig')
 p=load('portfolio');b=load('trades')
 assert p.日期.equals(d.日期)
 assert np.max(np.abs(d.净值-p.净值))<1e-10
 for col in ['代码','方向','成交日','信号日']:assert t[col].equals(b[col]),col
 assert np.max(abs(t.成交额-b.成交额元))<.01
 print('verified',year,len(d),len(t),np.max(abs(d.净值-p.净值)))
def metrics(d,t,y,yr=None):
 lo=str(y);hi=str(yr+1) if yr else '9999'
 prev=d[d.日期<lo].净值;seed=prev.iloc[-1] if len(prev) else 1.
 s=d[(d.日期>=lo)&(d.日期<hi)];u=t[(t.成交日>=lo)&(t.成交日<hi)]
 sells=u[u.方向=='卖'];buys=u[u.方向=='买']
 n=s.净值/seed;years=(pd.Timestamp(s.日期.iloc[-1])-pd.Timestamp(str(y-1)+'-12-31')).days/365.2425
 dd=n/n.cummax().clip(lower=1)-1
 return dict(版本=s.版本.iloc[0],启动年=int(s.启动年.iloc[0]),统计起年=y,截止=s.日期.iloc[-1],年化=100*(n.iloc[-1]**(1/years)-1),区间收益=100*(n.iloc[-1]-1),最大回撤=100*dd.min(),谷底=s.日期[dd.idxmin()],平均仓位=s.仓位.mean(),平均只数=s.持股数.mean(),最多只数=s.持股数.max(),期末万元=s.净资产.iloc[-1]/1e4,成交=len(u),买入=len(buys),卖出=len(sells),短持卖出=int((sells.持有天数<=45).sum()),年单边换手=s.单边换手.sum()*100/years,费用万元=s.费用.sum()/1e4,小额新仓=int((buys.成交额<buys.新仓目标-.01).sum()),非财报日买入=int((~buys.财报日合格).sum()),补充池买入=int(buys.新增股票池.sum()),超15只天数=int((s.持股数>15).sum()),最高个股=s.最大单股.max())
if __name__=='__main__':
 dd=[];tt=[];summary=[];annual=[];rolling=[]
 for y in [2011,2016]:
  for case in cases:
   d,t=simulate(case,y)
   if case=='V5' and not wide:
    if impl and y==2016:
     assert abs(d.净值.iloc[-1]-5.03770653011373)<1e-10
    else:compare(d,t,y)
   dd.append(d);tt.append(t)
   for yr in [y]+([2016] if y==2011 else []):summary.append(metrics(d,t,yr))
   for yr in range(y,2027):annual.append(metrics(d,t,yr,yr))
   for yr in range(y,2022):rolling.append(metrics(d,t,yr,yr+4))
   print(case,y,round(summary[-(1+(y==2011))]['年化'],3),len(t),flush=True)
 save(pd.concat(dd),'每日账户');save(pd.concat(tt),'逐笔成交')
 for r,n in [(summary,'方案汇总'),(annual,'年度表现'),(rolling,'完整五年窗口')]:save(pd.DataFrame(r),n)
 resets=[]
 for y in range(2011,2022):
  for case in cases:
   d,t=simulate(case,y,y+4)
   resets.append(metrics(d,t,y,y+4))
 save(pd.DataFrame(resets),'空仓启动五年')
