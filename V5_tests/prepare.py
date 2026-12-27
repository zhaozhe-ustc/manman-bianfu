"""Build the aligned daily signal data and screen additional mainland stocks."""
from pathlib import Path
import sys,io,os,json,gzip,collections,bisect
os.chdir(Path(__file__).resolve().parent)
sys.path.insert(0,'cache/lib')
import numpy as np,pandas as pd,duckdb as db
from legacy import archive,stocks,indnames,frozen
db.execute("set threads=4")
def query(s):return db.sql(s).fetchall()
def read(f):return json.load(gzip.open('cache/'+f+'.json.gz','rt',encoding='utf8'))
implementation='--implementation' in sys.argv
base=frozen('implementation' if implementation else 'revised')
dates=pd.DatetimeIndex(base['dates'])
ds=dates.strftime('%Y-%m-%d').tolist()
N=len(ds)
year=dates.year.to_numpy()
names={c:[name,ipo] for c,name,ipo in query("select stock_code,stock_name,ipo_date from 'cache/stock_basic.parquet'")}
names.update(stocks)
original=set(base['codes'])
manual=json.loads(archive.read('manual.json'))
finance=collections.defaultdict(list)
for c,d,p,x,y,old in json.loads(gzip.decompress(archive.read('financial.json.gz'))):
 if c=='601098' and p=='2019-12-31': d='2020-04-28'
 if c+p in manual:x,y,g=manual[c+p]
 else:g=None
 if g is None and y and x is not None and (not old or old<=d):g=(x-y)/abs(y)*100
 finance[c].append((d,p,g))
raw={}
for r in read('RPT_DMSK_FN_INCOME'):
 if not r['NOTICE_DATE']:continue
 raw[r['SECURITY_CODE'],r['REPORT_DATE'][:10]]=(r['NOTICE_DATE'][:10],r['DEDUCT_PARENT_NETPROFIT'])
for c,p,d,x in query("select stock_code,stat_date,pub_date,deducted_net_profit from 'cache/fundamentals.parquet'"):
 if d and x is not None:raw[c,p]=(d,x)
for (c,p),(d,x) in raw.items():
 if c in stocks or not d:continue
 prev=str(int(p[:4])-1)+p[4:]
 old,y=raw.get((c,prev),('',None))
 g=100*(x-y)/abs(y) if y and old<=d and x is not None else None
 finance[c].append((d,p,g))
def reports(codes):
 pct=np.full((N,len(codes)),np.nan)
 period=np.zeros(pct.shape,np.int32)
 new=np.zeros(pct.shape,bool)
 for j,c in enumerate(codes):
  current=''
  for d,p,g in sorted(finance[c]):
   if p<=current:continue
   current=p
   a=bisect.bisect_right(ds,d)
   if a<N:
    new[a,j]=True
    period[a,j]=int(p.replace('-',''))
    pct[a,j]=np.nan if g is None else g
 idx=np.maximum.accumulate(np.arange(N)[:,None]*new,axis=0)
 return np.take_along_axis(pct,idx,axis=0),np.take_along_axis(period,idx,axis=0),new
def gate(x):
 since=np.array([bisect.bisect_left(ds,str(int(names[c][1][:4])+5)+names[c][1][4:]) for c in x['codes']])
 return ((np.arange(N)[:,None]>=since)&(x['turn']>0)&(x['turn']<300)&x['trad']&(x['ind']>0)&(x['gr']>0)&
         (x['fy']>=year[:,None]-2)&(x['dy']>.04)&(x['dy']<.10)&(x['streak']>=5))
def finish(base):
 base['pct'],base['period'],events=reports(base['codes'])
 base['daily']=gate(base)
 base['ok'] &= (base['dy']>.04)&(base['dy']<.10)&(base['streak']>=5)
 print('match event screen',np.sum(base['daily']&base['event']),base['ok'].sum(),np.sum((base['daily']&base['event'])!=base['ok']))
 print('pct vs direction',np.sum((base['gr']<0)&~(base['pct']<0)),np.sum((base['gr']>0)&~(base['pct']>0)))
 for i,j in np.argwhere((base['daily']&base['event'])!=base['ok'])[:10]:print(ds[i],base['codes'][j],base['ok'][i,j])
finish(base)
if implementation:
 base['legacy']=np.ones(len(base['codes']),bool)
 base['names']=np.asarray([names[c][0] for c in base['codes']])
 np.savez_compressed('impl.npz',**base)
 sys.exit()
# Additional securities. Five positive dividend years somewhere in history is a necessary
# condition only. The actual daily test below enforces the as-of disclosure date.
pays=collections.defaultdict(list);zero=collections.defaultdict(dict);years=collections.defaultdict(set)
for r in read('RPT_SHAREBONUS_DET'):
 c=r['SECURITY_CODE'];p=r['REPORT_DATE'][:10];y=int(p[:4])
 if c not in names or c in original:continue
 plan=(r['PLAN_NOTICE_DATE'] or r['NOTICE_DATE'])[:10]
 amount=(r['PRETAX_BONUS_RMB'] or 0)/10
 if amount>0:years[c].add(y)
 pays[c].append((plan,p,amount,(r['EX_DIVIDEND_DATE'] or '9999-12-31')[:10],1+(r['BONUS_IT_RATIO'] or 0)/10))
for r in read('RPT_LICO_FN_CPD'):
 if r['NOTICE_DATE'] and r['ASSIGNDSCRPT'] and '不分' in r['ASSIGNDSCRPT']:
  zero[r['SECURITY_CODE']][int(r['REPORTDATE'][:4])]=r['NOTICE_DATE'][:10]
codes=sorted(c for c,ys in years.items() if names[c][1]<='2021-12-10' and any(all(y-k in ys for k in range(5)) for y in ys))
print('supplementary pool before daily gates',len(codes),flush=True)
lookup={c:j for j,c in enumerate(codes)}
shape=N,len(codes)
def blank(t):return np.zeros(shape,t)
op,cl,trad,ind,fac,fy,dps,streak=map(blank,['f','f',bool,'i2','f','i2','d','i1'])
qry=" where stock_code in ("+','.join("'"+c+"'" for c in codes)+")"
def load_panel(f,fields):
 cur=db.execute("select stock_code,date,"+fields+" from 'cache/"+f+".parquet'"+qry)
 while True:
  b=cur.fetch_df_chunk(64)
  if b.empty:return
  i=dates.get_indexer(b.date);j=b.stock_code.map(lookup).to_numpy()
  assert i.min()>=0
  yield b,i,j
for b,i,j in load_panel('daily','open,close,volume'):
 op[i,j]=b.open;cl[i,j]=b.close;trad[i,j]=(b.volume>0)&(b.close>0)
one=blank('f')
for b,i,j in load_panel('valuation','turn'):one[i,j]=b.turn.fillna(0)
cs=np.vstack([np.zeros(len(codes)),one.cumsum(axis=0,dtype='d')])
turn=cs[1:]-cs[dates.searchsorted(dates-pd.DateOffset(years=1),side='right')]
del one,cs
fac.fill(1.)
for c,d,v in query("select stock_code,cast(ex_date as date),back_factor from 'cache/adj_factor.parquet'"+qry+" order by ex_date"):
 fac[bisect.bisect_left(ds,str(d)):,lookup[c]]=v
import zipfile
sw=zipfile.ZipFile('cache/shenwan_industry.zip')
for k in ['industry_initial','industry_changes','industry_catalog']:
 Path('cache/'+k+'.parquet').write_bytes(sw.read('shenwan_industry/'+k+'.parquet'))
ids={k:indnames.index(v) for k,v in query("select industry_code,industry_name from 'cache/industry_catalog.parquet' where level=1")}
for c,k in query("select left(symbol,6),industry_code from 'cache/industry_initial.parquet' where level=1"):
 if c in lookup:ind[:,lookup[c]]=ids[k]
for c,k,d,act in query("select left(symbol,6),industry_code,date,action from 'cache/industry_changes.parquet' where level=1 order by date,action desc"):
 if c in lookup:ind[bisect.bisect_left(ds,str(d)):,lookup[c]]=ids[k] if act=='ADD' else 0
for j,c in enumerate(codes):
 events=collections.defaultdict(list)
 for plan,p,v,ex,f in pays[c]:
  y=int(p[:4]);a=bisect.bisect_right(ds,plan);b=bisect.bisect_left(ds,ex)
  events[a].append(('pay',y,v,p.endswith('12-31')))
  if f!=1:events[b].append(('split',y,f,False))
 for y,d in zero[c].items():events[bisect.bisect_right(ds,d)].append(('pay',y,0,True))
 totals=collections.defaultdict(float);last=0
 ix=sorted(set(events)|{N})
 for a,b in zip(ix,ix[1:]):
  for typ,y,v,annual in sorted(events[a]):
   if typ=='pay':
    totals[y]+=v
    if annual:last=max(last,y)
   else:
    for yr in totals:totals[yr]/=v
  n=0
  while n<5 and totals[last-n]>0:n+=1
  fy[a:b,j]=last;streak[a:b,j]=n;dps[a:b,j]=totals[last] if last else np.nan
dy=dps/np.where(cl>0,np.round(cl.astype('d'),2),np.nan)
pct,period,event=reports(codes)
gr=np.sign(np.nan_to_num(pct)).astype('i1')
ext=dict(codes=np.array(codes),op=op,cl=cl,trad=trad,fac=fac,ind=ind,gr=gr,dy=dy,fy=fy,streak=streak,turn=turn,event=event,pct=pct,period=period)
ext['daily']=gate(ext);ext['ok']=ext['daily']&event
keep=ext['daily'].any(axis=0)
print('eligible extra names',sum(keep),'event signals',ext['ok'].sum())
for i,j in np.argwhere(ext['ok'])[:10]:print(ds[i],codes[j],dy[i,j])
full=np.r_[base['codes'],ext['codes'][keep]]
order=np.argsort(full)
out={'codes':full[order],'dates':base['dates'],'legacy':np.isin(full[order],base['codes'])}
for key in ['op','cl','trad','fac','ind','gr','dy','fy','streak','turn','event','pct','period','daily','ok']:
 out[key]=np.c_[base[key],ext[key][:,keep]][:,order]
out['names']=np.asarray([names[c][0] for c in out['codes']])
np.savez_compressed('signals.npz',**out)
print('ready',len(full),flush=True)
