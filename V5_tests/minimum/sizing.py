"""V6-C sizing policy. Monetary inputs and outputs in RMB, floor_pct in percentage points."""
import math

DEFAULT_FLOOR_PCT = 3

def charge(value, lots):
    if not lots:
        return value*.0008
    return max(5.,value*.0003)+value*.0005

def order(nav,cash,price,code,floor_pct=DEFAULT_FLOOR_PCT,lots=True):
    """Return gross order value, entry shares, fees, skip reason. Caller handles ranking."""
    if not 0<=floor_pct<=100/15 or not nav>0 or not price>0:
        raise ValueError('Invalid NAV, quote or minimum percentage')
    minimum=nav*floor_pct/100
    target=nav/15
    budget=min(target,cash/1.0008)
    if lots:
        budget=min(budget,(cash-5)/1.0005)
    if budget<=0 or budget+1e-8<minimum:
        return 0.,0.,0.,'现金不足'
    if lots:
        # Buy orders only. Gross amount uses the actual two-decimal market quote.
        cents=round(price*100)
        shares=math.floor((budget+1e-8)*100/cents)
        if code.startswith('68'):
            shares=min(100000,shares) if shares>=200 else 0
        else:
            shares=min(1000000,(shares//100)*100)
        if not shares:
            return 0.,0.,0.,'不足起购股数'
        value=shares*cents/100
        if value+1e-8<minimum:
            return 0.,0.,0.,'取整不足下限'
    else:
        value=budget
        shares=value/price
    fee=charge(value,lots)
    assert minimum-1e-8<=value<=target+1e-8 and value+fee<=cash+1e-8
    return value,shares,fee,''

def test_orders():
    assert order(200000,6000,10,'600000',3)[3]=='现金不足'
    assert order(200000,6008,10,'600000',3)[:3]==(6000,600,8)
    assert order(200000,6400,13,'000001',3)[3]=='取整不足下限'
    assert order(200000,6400,10,'000001',3)[0]==6000
    assert order(200000,200000,140,'000001',0)[0]==0
    assert order(200000,200000,66,'688036',3)[1]==202
    assert order(200000,200000,67,'688036',3)[1]==0
    assert order(200000,200000,10,'600000',5)[0]==13000
    assert order(200000,200000,10,'600000',5,False)[0]==200000/15
    assert order(200000,0,10,'600000',0)[0]==0
    assert charge(20000,True)==16
if __name__=='__main__':
    test_orders()
    print('Sizing tests passed')
