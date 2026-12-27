"""Public end-of-day data, separate from the local account. No trading API."""
from datetime import datetime, date, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from collections import defaultdict
from decimal import Decimal as D
import requests, json, time, os, tempfile

HERE = Path(__file__).resolve().parent
HOME = Path(os.getenv('V5_HOME', HERE.parent/'.v5_local'))
CN = timezone(timedelta(hours=8))
EM = 'https://datacenter-web.eastmoney.com/api/data/v1/get'
BASE = json.loads((HERE/'universe.json').read_text('utf8'))
def now():
    return datetime.now(CN)

def read(path, default=None):
    return json.loads(path.read_text('utf-8-sig')) if path.exists() else default

def write(path, obj):
    path.parent.mkdir(exist_ok=True,parents=True)
    with tempfile.NamedTemporaryFile('w',encoding='utf8',dir=path.parent,delete=False) as f:
        json.dump(obj,f,ensure_ascii=False,allow_nan=False)
    os.replace(f.name,path)

def get(url,params=None,attempts=3):
    for i in range(attempts):
        try:
            r=requests.get(url,params=params,timeout=(5,12))
            r.raise_for_status()
            return r
        except requests.RequestException:
            if i+1==attempts: raise
            time.sleep(.5*(i+1))

def report(name,fields,fil,period='REPORT_DATE'):
    def page(n):
        query=dict(reportName=name,columns=fields,pageSize=500,pageNumber=n,
                   sortColumns='SECURITY_CODE,'+period,sortTypes='1,1',filter=fil)
        for _ in range(3):
            try:
                result=get(EM,query).json().get('result')
                if result and result.get('data'): return result
            except ValueError: pass
            time.sleep(1)
        raise ValueError('东方财富未返回完整数据 '+name)
    first=page(1)
    out=list(first['data'])
    with ThreadPoolExecutor(3) as pool:
        for obj in pool.map(page,range(2,int(first['pages'])+1)): out.extend(obj['data'])
    if len(out)!=first['count']: raise ValueError('分页数据变化，请稍后重试')
    return out

def trading_days():
    clock=now()
    last=clock.date()-timedelta(days=int(clock.hour<15 or (clock.hour==15 and clock.minute<10)))
    url='https://web.ifzq.gtimg.cn/appstock/app/fqkline/get'
    data=get(url,dict(param=f'sh000001,day,{last-timedelta(days=400)},{last},350,')).json()
    days=sorted({x[0] for x in data['data']['sh000001']['day'] if x[0]<=str(last) and float(x[5])>0})
    if len(days)<200: raise ValueError('上证指数交易日历不完整')
    return days

def last_due(day):
    y=int(day[:4])
    if day[5:]>'10-31':return f'{y}-09-30'
    if day[5:]>'08-31':return f'{y}-06-30'
    if day[5:]>'04-30':return f'{y}-03-31'
    return f'{y-1}-09-30'

def prev_year(day):
    return str(int(day[:4])-1)+('-02-28' if day.endswith('02-29') else day[4:])

def market_data(day,log):
    # Completed historical financial years are cached. Annual and interim events
    # remain editable through the data-import view when the vendor revises them.
    y=int(day[:4])
    due=last_due(day)
    log('更新累计扣非归母净利润与上年同期数')
    cols='SECURITY_CODE,SECURITY_NAME_ABBR,REPORT_DATE,NOTICE_DATE,DEDUCT_PARENT_NETPROFIT,DPN_RATIO'
    income=report('RPT_DMSK_FN_INCOME',cols,f"(REPORT_DATE>='{prev_year(due)}')")
    if len({x['SECURITY_CODE'] for x in income if x['REPORT_DATE'][:10]==due})<4000:
        raise ValueError('最近完整报告期覆盖不足，未替换已有行情')
    log('核对年度分红方案与不分配公告')
    annual=report('RPT_LICO_FN_CPD','SECURITY_CODE,REPORTDATE,NOTICE_DATE,ASSIGNDSCRPT',
        f'''(DATEMMDD="年报")(REPORTDATE>='{y-2}-01-01')(SECURITY_TYPE_CODE="058001001")''','REPORTDATE')
    log('合并中期、年末分红及送转信息')
    fields='SECURITY_CODE,REPORT_DATE,NOTICE_DATE,EX_DIVIDEND_DATE,PRETAX_BONUS_RMB,BONUS_IT_RATIO,PLAN_NOTICE_DATE,ASSIGN_PROGRESS,IMPL_PLAN_PROFILE'
    archive=HOME/f'dividends-{y}.json'
    hist=read(archive)
    if not hist:
        hist=report('RPT_SHAREBONUS_DET',fields,f"(REPORT_DATE>='{y-6}-01-01')(REPORT_DATE<'{y-2}-01-01')")
        write(archive,hist)
    div=hist+report('RPT_SHAREBONUS_DET',fields,f"(REPORT_DATE>='{y-2}-01-01')")
    return fundamentals(day,income,annual,div)

def fundamentals(day,income,annual,div):
    fin=defaultdict(dict)
    for r in income:
        when=(r['NOTICE_DATE'] or '')[:10]
        if when and when<day:
            fin[r['SECURITY_CODE']][r['REPORT_DATE'][:10]]=r
    complete=defaultdict(set)
    zeros=set()
    annual_dates={}
    for r in annual:
        when=(r['NOTICE_DATE'] or '')[:10]
        annual_dates[r['SECURITY_CODE'],r['REPORTDATE'][:10]]=when
        if when and when<day and '不分' in (r['ASSIGNDSCRPT'] or ''):
            c=r['SECURITY_CODE']; y=int(r['REPORTDATE'][:4])
            complete[c].add(y);zeros.add((c,y))
    events=defaultdict(dict)
    for r in div:
        n=(r.get('PLAN_NOTICE_DATE') or r.get('NOTICE_DATE') or '')[:10]
        if not n or n>=day:continue
        c=r['SECURITY_CODE'];period=r['REPORT_DATE'][:10]
        if n<period:
            n=annual_dates.get((c,period)) or (r.get('NOTICE_DATE') or '')[:10]
            if not n or n<period or n>=day: continue
        if any(k in (r.get('ASSIGN_PROGRESS') or '') for k in ['取消','终止','不通过','撤销']):continue
        if period.endswith('12-31') and r.get('PRETAX_BONUS_RMB') is not None:
            complete[c].add(int(period[:4]))
        key=(period,n)
        events[c][key]=r
    rows={}
    for c,(name,ipo,industry) in BASE.items():
        p=max(fin[c],default='')
        last=fin[c].get(p,{})
        current=last.get('DEDUCT_PARENT_NETPROFIT')
        prev=fin[c].get(prev_year(p),{}).get('DEDUCT_PARENT_NETPROFIT') if p else None
        growth=None
        if current is not None and prev:
            growth=100*(current-prev)/abs(prev)
        warn=[]
        if growth is not None and last.get('DPN_RATIO') is not None and abs(growth-last['DPN_RATIO'])>.05:
            warn.append('同比与供应商口径不同，核对重述')
        if not p or p<last_due(day):warn.append('缺本轮财报')
        fy=max(complete[c],default=0)
        totals=defaultdict(D)
        splits=[]
        for r in events[c].values():
            ex=(r.get('EX_DIVIDEND_DATE') or '')[:10]
            if ex and ex<=day and r.get('BONUS_IT_RATIO'):
                splits.append((ex,1+D(str(r['BONUS_IT_RATIO']))/10))
        notes=[]
        for (period,n),r in sorted(events[c].items()):
            yr=int(period[:4])
            if not r.get('PRETAX_BONUS_RMB'):continue
            if any(k in (r.get('IMPL_PLAN_PROFILE') or '') for k in ['特别','特殊','一次性']):
                if yr==fy:warn.append('含特别分红，已排除整笔，请核对')
                continue
            cash=D(str(r['PRETAX_BONUS_RMB']))/10
            ex=(r.get('EX_DIVIDEND_DATE') or '9999')[:10]
            for dt,factor in splits:
                if dt>=ex:cash/=factor
            totals[yr]+=cash
            if yr==fy:notes.append(f'{period} 每股 {float(cash):.6g} 元（公告 {n}）')
        streak=0
        while totals[fy-streak]>0:streak+=1
        dps=float(totals[fy]) if fy and (totals[fy]>0 or (c,fy) in zeros) else None
        if fy<int(day[:4])-2:warn.append('完整分红年度过旧')
        rows[c]=dict(code=c,name=last.get('SECURITY_NAME_ABBR') or name,ipo=ipo,industry=industry,
          fy=fy or None,streak=streak,dps=dps,period=p,notice=(last.get('NOTICE_DATE') or '')[:10],
          profit=current,prior=prev,growth=growth,parts=notes,warn=warn,close=None,turn=None,trade=False)
    return rows

def symbol(c):
    return ('sh' if c.startswith('6') else 'sz')+c

def quotes(codes,day):
    out={}
    def chunk(batch):
        for _ in range(2):
            text=get('https://qt.gtimg.cn/q='+','.join(map(symbol,batch))).content.decode('gbk','replace')
            result={}
            for line in text.splitlines():
                z=line.split('~')
                if len(z)<39 or z[2] not in batch or not z[30].startswith(day.replace('-','')):continue
                if z[30][8:12]<'1500':continue
                if z[3] and float(z[3])>0:result[z[2]]=(float(z[3]),float(z[6] or 0)>0)
            if result:return result
        return {}
    with ThreadPoolExecutor(3) as pool:
        for result in pool.map(chunk,[codes[i:i+50] for i in range(0,len(codes),50)]):
            out.update(result)
    return out

def turnover(code,day,close):
    start=prev_year(day)
    for vendor in ['搜狐','东财','搜狐','搜狐']:
        time.sleep(.25)
        try:
            if vendor=='东财':
                res=get('https://push2his.eastmoney.com/api/qt/stock/kline/get',dict(
                    secid=str(int(code.startswith('6')))+'.'+code,fields1='f1,f2,f3',fields2='f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61',
                    klt=101,fqt=0,beg=start.replace('-',''),end=day.replace('-','')),1).json()['data']
                if res['code']!=code:continue
                records=[x.split(',') for x in res['klines']]
                col=10
            else:
                res=get('https://q.stock.sohu.com/hisHq',dict(code='cn_'+code,start=start.replace('-',''),end=day.replace('-',''),order='D',period='d',rt='json'),1).json()[0]
                if res.get('code')!='cn_'+code:continue
                records=res['hq'];col=9
            records=sorted(x for x in records if start<x[0]<=day)
            if not records or records[-1][0]!=day or abs(float(records[-1][2])-close)>.005:continue
            if (date.fromisoformat(records[0][0])-date.fromisoformat(start)).days>25:continue
            if len(set(x[0] for x in records))!=len(records):continue
            return round(sum(float(x[col].rstrip('%')) for x in records),5),vendor
        except (ValueError,KeyError,TypeError,IndexError,requests.RequestException):continue
    return None,'未核实'

def refresh(held,log=print):
    log('读取最近收盘日和交易日历')
    days=trading_days();day=days[-1]
    rows=market_data(day,log)
    # Price coverage includes every eligible stock, not just backtest constituents.
    codes=sorted(c for c,x in rows.items() if (x['streak']>=5 and (x['growth'] or 0)>0) or c in held)
    log(f'更新 {len(codes)} 只持仓及分红候选的未复权收盘价')
    px=quotes(codes,day)
    if len(codes)<150 or len(px)<.85*len(codes):raise ValueError('收盘报价覆盖不足，本次未覆盖原快照')
    shortlist=[]
    for c,(price,trade) in px.items():
        x=rows[c];x.update(close=price,trade=trade)
        if x['dps'] and .04<x['dps']/price<.1 and x['streak']>=5 and (x['growth'] or 0)>0 and trade:
            shortlist.append(c)
    log(f'核验 {len(shortlist)} 只候选的滚动一年换手率')
    saved=read(HOME/'market.json',{})
    known=saved.get('rows',{}) if saved.get('day')==day else {}
    for c in shortlist:
        if known.get(c,{}).get('close')==rows[c]['close'] and known[c].get('turn') is not None:
            rows[c].update(turn=known[c]['turn'],turnSource=known[c].get('turnSource'))
    with ThreadPoolExecutor(2) as pool:
        jobs={pool.submit(turnover,c,day,rows[c]['close']):c for c in shortlist if rows[c]['turn'] is None}
        for i,job in enumerate(as_completed(jobs),1):
            rows[jobs[job]]['turn'],rows[jobs[job]]['turnSource']=job.result()
            if not i%10:log(f'已核验换手率 {i} / {len(jobs)}')
    missed=[c for c in codes if c not in px]
    return dict(day=day,days=days,updated=now().isoformat(timespec='seconds'),rows=rows,
                quoteCount=len(px),missed=missed,turnMissing=[c for c in shortlist if rows[c]['turn'] is None])

if __name__=='__main__':
    pos=HERE.parent/'V5_tests/holdings_20261225/positions.txt'
    codes=[l.split()[0] for l in pos.read_text('utf-8-sig').splitlines() if l.strip()] if pos.exists() else []
    snapshot=refresh(codes,lambda msg:print(msg,flush=True))
    write(HOME/'market.json',snapshot)
    print(snapshot['day'],len(snapshot['missed']),snapshot['turnMissing'])
