from pathlib import Path
import requests,json,gzip,time,concurrent.futures
root=Path(__file__).resolve().parent/'cache'
url='https://datacenter-web.eastmoney.com/api/data/v1/get'
def fetch(mode):
 name,fields,fil,sort=mode
 if (root/(name+'.json.gz')).exists():return
 session=requests.Session()
 data=[]
 n=1
 while True:
  for j in range(5):
   try:
    r=session.get(url,params=dict(reportName=name,columns=fields,pageSize=500,pageNumber=n,sortColumns=sort,sortTypes='1,1',filter=fil),timeout=20)
    a=r.json()
    if not a.get('result'):raise ValueError(str(a)[:180])
    b=a['result']
    if n==1:print(name,b['count'],b['data'][0],flush=True)
    data.extend(b['data'])
    break
   except Exception as err:
    print(n,err,flush=True);time.sleep(2+j)
  else:raise RuntimeError(n)
  if n>=b['pages']:break
  n+=1
  time.sleep(.12)
 assert len(data)==b['count'] and len(data)>500
 with gzip.open(root/(name+'.json.gz'),'wt',encoding='utf8') as f: json.dump(data,f,ensure_ascii=False)
 print(name,'done',len(data),flush=True)
with concurrent.futures.ThreadPoolExecutor(2) as pool:list(pool.map(fetch,[
 ('RPT_SHAREBONUS_DET','SECURITY_CODE,REPORT_DATE,NOTICE_DATE,EX_DIVIDEND_DATE,PRETAX_BONUS_RMB,BONUS_IT_RATIO,PLAN_NOTICE_DATE',"(REPORT_DATE>='2005-01-01')",'SECURITY_CODE,REPORT_DATE'),
 ('RPT_LICO_FN_CPD','SECURITY_CODE,REPORTDATE,NOTICE_DATE,ASSIGNDSCRPT',"""(DATEMMDD="年报")(REPORTDATE>='2005-01-01')(SECURITY_TYPE_CODE="058001001")""",'SECURITY_CODE,REPORTDATE'),
 ('RPT_DMSK_FN_INCOME','SECURITY_CODE,REPORT_DATE,NOTICE_DATE,DEDUCT_PARENT_NETPROFIT',"""(REPORT_DATE>='2009-01-01')(REPORT_DATE<='2010-12-31')(SECURITY_TYPE_CODE="058001001")""",'SECURITY_CODE,REPORT_DATE')]))
