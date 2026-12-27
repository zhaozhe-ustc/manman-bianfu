"""Pure V5-C calculations. No I/O, no order submission."""
from collections import Counter
from decimal import Decimal as D
from datetime import date
import re

LOW='仅股息率低于3%'
DOWN='扣非同比下降'
BOTH='低息及扣非下降'
REASONS=[LOW,DOWN,BOTH,'其他']
def dec(x):
    return D(str(x))

def money(x):
    return float(round(x,2))

def fee(v):
    return max(D(5),v*D('.0003'))+v*D('.0005')

def order(nav,balance,price,code):
    limit=(price*102//1)/100
    maximum=min(nav/15,balance/D('1.0008'),(balance-5)/D('1.0005'))
    n=max(0,int(maximum/limit))
    if code.startswith('68'):
        n=min(100000,n) if n>=200 else 0
    else:
        n=min(1000000,n//100*100)
    if n==0 or price*n<nav*D('.03'):return None
    cost=n*limit
    return dict(qty=n,limit=float(limit),amount=money(n*price),reserve=money(cost+fee(cost))),cost+fee(cost)

def batch(day,days):
    for cutoff,report in [('04-30','03-31'),('08-31','06-30'),('10-31','09-30')]:
        stop=day[:5]+cutoff
        if days and min(days)<=stop and len([x for x in days if stop<x<=day])==2:
            return day[:5]+report
    return ''

def inspect_stock(x,day):
    row=dict(x)
    px=dec(x['close']) if x.get('close') else None
    div=dec(x['dps']) if x.get('dps') is not None else None
    rate=div/px if px and div is not None else None
    low=rate is not None and rate<D('.03') and (x.get('fy') or 0)>=int(day[:4])-2
    fall=x.get('growth') is not None and x['growth']<0 and '缺本轮财报' not in x.get('warn',[])
    cause=BOTH if low and fall else LOW if low else DOWN if fall else ''
    row.update(rate=float(rate*100) if rate is not None else None,
        trigger=float((div*100/D('.03')//1+1)/100) if div is not None else None,
        cause=cause)
    return row

def analyze(account,market):
    day=market['day'];days=market['days']
    rows=market['rows'];positions=account['positions'];cash=account['cash']
    pending=account.get('pending',{})
    sold=[f for f in account.get('fills',[]) if f['day']==day and f['side']=='卖' and f['reason']==LOW]
    report=batch(day,days)
    extra=len(sold)
    slots=max(0,20-len(positions))
    quota=slots if report else min(extra,slots)
    available=dec(cash or 0)
    values=D(0);missing=[];hold=[];sales=D(0)
    count=Counter()
    for c,n in positions.items():
        x=inspect_stock(rows.get(c,dict(code=c,name=c,industry='',warn=['缺少行情'])),day)
        locked=pending.get(c)
        if locked:x.update(cause=locked['reason'],locked=locked['day'])
        px=x.get('close')
        if not px: missing.append(c)
        mv=dec(px or 0)*n
        values+=mv
        count[x.get('industry') or '未知']+=1
        if x.get('cause'):sales+=mv
        issues=list(x.get('warn',[]))
        if not px:issues.append('缺收盘价')
        if x.get('dps') is None:issues.append('分红未知')
        if x.get('growth') is None:issues.append('同比不可比')
        if not x.get('trade'):issues.append('缺交易或停牌，勿假设成交')
        if not x.get('industry'):issues.append('行业未知')
        x.update(shares=n,value=money(mv) if px else None,issues=issues,
            action='清仓' if x['cause'] else '待核对' if issues else '持有')
        hold.append(x)
    hold.sort(key=lambda x:(['清仓','待核对','持有'].index(x['action']),x['code']))
    nav=values+available if not missing and cash is not None else None
    for x in hold:x['weight']=round(x['value']/float(nav)*100,3) if nav else None
    ranked=[];uncertain=[]
    for c,x in rows.items():
        if not x.get('close') or not x.get('trade') or x.get('dps') is None:continue
        rate=dec(x['dps'])/dec(x['close'])
        if not D('.04')<rate<D('.10'):continue
        if not x.get('period') or (report and x['period']!=report):continue
        if not x.get('growth') or x['growth']<=0 or (x.get('fy') or 0)<int(day[:4])-2:continue
        if (x.get('streak') or 0)<5 or not x.get('ipo'):continue
        ipo=x['ipo']
        if f'{int(ipo[:4])+5}{ipo[4:]}' > day:continue
        if not x.get('industry') or x.get('turn') is None or x.get('warn'):
            uncertain.append(dict(inspect_stock(x,day),why='、'.join(x.get('warn',[])) or ('缺换手率' if x.get('turn') is None else '缺行业')))
            continue
        if not 0<x['turn']<300:continue
        ranked.append((-rate,c))
    plans=[];candidates=[]
    for rank,(_,c) in enumerate(sorted(ranked),1):
        x=inspect_stock(rows[c],day);x.update(rank=rank)
        ind=x['industry']
        if c in positions:why='已持有'
        elif count[ind]>=3:why='同行业已满'
        elif not (report or extra):why='未到买入日'
        elif not slots:why='没有空位'
        elif len(plans)>=quota:why='本次名额用完'
        elif '未知' in count:why='先核对持仓行业'
        elif nav is None:why='先补齐现金或估值'
        elif available<nav*D('.03')+fee(nav*D('.03')):why='可用余额不足'
        else:
            pair=order(nav,available,dec(x['close']),c)
            if pair:
                details,cost=pair
                x.update(details)
                plans.append(x)
                count[ind]+=1
                available-=cost
                why='计划买入'
            else:why='取整后不足下限'
        x['why']=why;candidates.append(x)
    return dict(day=day,updated=market['updated'],held=hold,plans=plans,ranked=candidates,
        uncertain=uncertain,report=report,extra=extra,quota=quota,slots=slots,
        sellCount=sum(x['action']=='清仓' for x in hold),sellValue=money(sales),
        missing=missing,marketValue=money(values) if not missing else None,
        nav=money(nav) if nav is not None else None,industry=dict(Counter(x.get('industry') or '未知' for x in hold)),
        target=money(nav/15) if nav is not None else None,minimum=money(nav*D('.03')) if nav is not None else None,
        free=money(available) if cash is not None else None,
        universe=len(rows),quotes=market['quoteCount'],missed=market['missed'],
        turnoverMissing=market['turnMissing'])

def number(x,integer=False):
    try:v=dec(x)
    except Exception:raise ValueError('请填写有效数字')
    if not v.is_finite() or v<0 or v>10**12 or (integer and (v!=int(v) or not v)):
        raise ValueError('金额须非负，股数须为正整数')
    return int(v) if integer else money(v)

def parse_positions(text,universe):
    result={}
    for l in text.lstrip('\ufeff').splitlines():
        if not l.strip():continue
        z=re.split(r'[\s,，;]+',l.strip())
        if z[0] in ('代码','证券代码','股票代码','code'):continue
        if not re.fullmatch(r'\d{6}',z[0]) or len(z)<2 or z[0] not in universe:
            raise ValueError('请核对六位沪深股票代码，每行填写代码、股数。错误行 '+l[:28])
        if z[0] in result: raise ValueError(z[0]+' 重复，请合并股数')
        result[z[0]]=number(z[1],True)
    return result

def fill(a,params,day,universe):
    c=params['code'];side=params['side'];reason=params.get('reason','其他')
    if c not in universe or side not in ('买','卖') or reason not in REASONS:raise ValueError('请核对成交信息')
    if date.fromisoformat(params['day'])>date.fromisoformat(day):raise ValueError('请先更新至成交日收盘行情')
    if a['fills'] and params['day']<a['fills'][-1]['day']:raise ValueError('请按成交时间顺序登记')
    if any(f['code']==c and f['day']==params['day'] for f in a['fills']):
        raise ValueError('这只股票当日已有登记，请核对后再操作')
    n=number(params['shares'],True)
    old=a['positions'].get(c,0)
    if side=='卖' and old!=n:raise ValueError('卖出登记用于整只清仓。部分成交请在账户里修改剩余股数，等清仓后再登记')
    if side=='买' and old:raise ValueError('V5 不追加已有持仓，账户校正请使用编辑持仓')
    lock=a['pending'].get(c)
    if lock and side=='卖':
        if params['day']<=lock['day']:raise ValueError('成交日期必须晚于原清仓信号')
        reason=lock['reason']
    a['cash']=number(params['cash'])
    if side=='卖':
        del a['positions'][c]
        a['pending'].pop(c,None)
    else:a['positions'][c]=n
    a['fills'].append(dict(day=params['day'],side=side,reason=reason if side=='卖' else '新建仓',
                           code=c,shares=n,cash=a['cash'],name=universe[c][0]))
