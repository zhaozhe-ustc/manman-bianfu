"""Offline regression checks for the official V5-C execution rules."""
import copy, unittest
from decimal import Decimal as D
from strategy import analyze, batch, inspect_stock, order, fill, parse_positions, LOW, DOWN, BOTH
from market import fundamentals

DAY='2026-05-07'
DAYS=['2026-04-29','2026-04-30','2026-05-06',DAY,'2026-05-08']
def ticker(c,**kw):
    return dict(dict(code=c,name=c,industry='银行',close=10,dps=.6,period='2026-03-31',
        growth=5,turn=100,fy=2025,streak=5,ipo='2015-05-06',trade=True,warn=[]),**kw)

def snapshot(rows,day=DAY):
    return dict(day=day,days=DAYS,rows={x['code']:x for x in rows},
        updated='t',quoteCount=len(rows),missed=[],turnMissing=[])

def account(**kw):
    return dict(dict(positions={},cash=200000,pending={},fills=[]),**kw)

class Rules(unittest.TestCase):
    def test_yield(self):
        for px,profit,reason in [(20,1,''),(20.01,1,LOW),(20,-1,DOWN),(21,-1,BOTH),(19,0,'')]:
            x=inspect_stock(ticker('000001',close=px,growth=profit),DAY)
            self.assertEqual(x['cause'],reason)
            self.assertEqual(x['trigger'],20.01)
        self.assertFalse(inspect_stock(ticker('000001',dps=None),DAY)['cause'])
        self.assertEqual(inspect_stock(ticker('000001',dps=0),DAY)['cause'],LOW)

    def test_calendar(self):
        self.assertFalse(batch('2026-05-06',DAYS))
        self.assertEqual(batch(DAY,DAYS),'2026-03-31')
        self.assertFalse(batch('2026-05-08',DAYS))
        self.assertEqual(batch('2026-09-02',['2026-08-31','2026-09-01','2026-09-02']),'2026-06-30')
        self.assertEqual(batch('2026-11-03',['2026-10-30','2026-11-02','2026-11-03']),'2026-09-30')

    def test_screen(self):
        bad=[dict(dps=.4),dict(dps=1),dict(growth=0),dict(growth=None),dict(turn=300),
             dict(turn=0),dict(fy=2023),dict(streak=4),dict(ipo='2021-05-08'),
             dict(period='2025-12-31'),dict(industry=''),dict(trade=False)]
        m=snapshot([ticker(f'{i:06}',**k) for i,k in enumerate(bad)]+[ticker('000200',ipo='2021-05-07')])
        self.assertEqual([x['code'] for x in analyze(account(),m)['ranked']],['000200'])
        self.assertFalse(analyze(account(cash=None),m)['plans'])

    def test_budget(self):
        self.assertEqual(order(D(200000),D(6400),D(10),'000001')[0]['qty'],600)
        self.assertIsNone(order(D(200000),D(6400),D(13),'000001'))
        self.assertIsNone(order(D(200000),D(6000),D(10),'000001'))
        self.assertIsNone(order(D(200000),D(200000),D(70),'688001'))
        self.assertEqual(order(D(200000),D(200000),D(60),'688001')[0]['qty'],217)
        m=snapshot([ticker(str(100000+i),industry=str(i)) for i in range(28)])
        v=analyze(account(),m)
        self.assertGreaterEqual(v['free'],0)
        self.assertTrue(all(6000<=x['amount']<=200000/15 for x in v['plans']))
        self.assertLessEqual(sum(x['reserve'] for x in v['plans']),200000)

    def test_limits(self):
        m=snapshot([ticker(str(100000+i),industry='a' if i<5 else str(i),dps=.8-i*.005) for i in range(26)])
        a=account(positions={'100000':100})
        p=analyze(a,m)
        self.assertEqual([x['rank'] for x in p['plans'][:3]],[2,3,6])
        a['positions']={str(100000+i):100 for i in range(21)}
        p=analyze(a,m)
        self.assertEqual((len(p['plans']),p['sellCount']),(0,0))

    def test_fill(self):
        universe={'000001':['甲'],'000002':['乙'],'000003':['丙']}
        day='2026-05-08'
        market=snapshot([ticker(k,period='2025-12-31') for k in universe],day)
        for reason in (LOW,DOWN,BOTH,'其他'):
            a=account(positions={'000001':100},pending={'000001':dict(day=DAY,reason=reason)})
            self.assertFalse(analyze(a,market)['plans'])
            fill(a,dict(day=day,reason=LOW,code='000001',side='卖',shares=100,cash=23000),day,universe)
            result=analyze(a,market)
            self.assertEqual(len(result['plans']),int(reason==LOW))
            self.assertFalse(analyze(a,dict(market,day='2026-05-11'))['plans'])
            self.assertEqual(a['cash'],23000)
            self.assertFalse(a['pending'])
        with self.assertRaises(ValueError):
            fill(account(positions={'000001':300}),dict(day=day,code='000001',side='卖',shares=100,cash=500),day,universe)

    def test_import(self):
        u={'000001':[]}
        self.assertEqual(parse_positions('代码,股数,名称\n000001,910,平安银行',u),{'000001':910})
        for bad in ['000001 -100','000001 0','000001 1.2','000001 100\n000001 100','000001 NaN','999999 12']:
            with self.assertRaises(ValueError):parse_positions(bad,u)

    def test_reporting(self):
        inc=[dict(SECURITY_CODE='000001',REPORT_DATE=f'{year}-03-31',NOTICE_DATE=f'{year}-04-28',
                  DEDUCT_PARENT_NETPROFIT=g) for year,g in [(2025,-100),(2026,-90)]]
        inc.append(dict(inc[-1],REPORT_DATE='2026-06-30',NOTICE_DATE='2026-08-20'))
        div=[dict(SECURITY_CODE='000001',REPORT_DATE='2025-06-30',PLAN_NOTICE_DATE='2025-08-15',
                  PRETAX_BONUS_RMB=2,EX_DIVIDEND_DATE='2025-09-01'),
             dict(SECURITY_CODE='000001',REPORT_DATE='2025-12-31',PLAN_NOTICE_DATE='2026-04-20',
                  PRETAX_BONUS_RMB=4,EX_DIVIDEND_DATE='2026-06-15',BONUS_IT_RATIO=2)]
        a=fundamentals('2026-08-20',inc,[],div+div)['000001']
        self.assertEqual((a['growth'],a['period'],a['dps']),(10,'2026-03-31',.5))

if __name__=='__main__':unittest.main()
