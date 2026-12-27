import requests,hashlib,concurrent.futures,json
from pathlib import Path
base=Path(__file__).resolve().parent/'cache'
base.mkdir(exist_ok=True)
A='qinglengfengbao/ashare-market-base'
B='kinokokkaa/ashare-shsz-market-data'
rev='9000debd4042a5438a97e1b3a323156407213b55'
def get(item):
 repo,version,x=item
 p=base/Path(x['path']).name
 url=f"https://huggingface.co/datasets/{repo}/resolve/{version}/{x['path']}"
 for i in range(3):
  try:
   if not p.exists() or p.stat().st_size!=x['size']:
    with requests.get(url,stream=True,timeout=80) as r:
     r.raise_for_status()
     with p.open('wb') as f:
      for b in r.iter_content(1024*512):f.write(b)
   assert hashlib.sha256(p.read_bytes()).hexdigest()==x['lfs']['oid']
   print(p.name,p.stat().st_size,flush=True)
   return
  except Exception as exc:print(p.name,str(exc)[:100],flush=True)
 raise ValueError(p)
items=[]
for repo,ver,d in [(A,rev,'base'),(B,'b6743cfbd45a92fa17c55e542c9a028688d4ecd1','data/sources')]:
 for x in requests.get(f'https://huggingface.co/api/datasets/{repo}/tree/{ver}/{d}',timeout=30).json():
  if Path(x['path']).stem in ['fundamentals','daily','adj_factor','stock_basic','valuation','shenwan_industry']:items.append((repo,ver,x))
(base/'sources.json').write_text(json.dumps(items,indent=2))
with concurrent.futures.ThreadPoolExecutor(4) as pool:list(pool.map(get,items))
