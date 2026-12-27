"""Local-only V5 desk. Run with python app.py or the double-click launcher."""
import argparse, copy, json, threading, webbrowser, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from datetime import date, timedelta
from market import HOME, HERE, BASE, now, read, write, refresh
from strategy import analyze, parse_positions, fill, number, REASONS

account_file=HOME/'account.json'
cache_file=HOME/'market.json'
mutex=threading.RLock()
job=dict(busy=False,message='',error='')
def seed():
    src=HERE.parent/'V5_tests/holdings_20261225/positions.txt'
    positions=parse_positions(src.read_text('utf-8-sig'),BASE) if src.is_file() else {}
    return dict(positions=positions,cash=None,pending={},fills=[],revision=0,changes=[],
                note='已载入 2026-12-25 持仓快照，请核对股数并补充当前现金。' if positions else '请先录入账户。')

def account():
    if not account_file.exists():write(account_file,seed())
    return read(account_file)

def check_time(day):
    n=now()
    expected=n.date()-timedelta(days=int((n.hour,n.minute)<(15,10)))
    while expected.weekday()>=5:expected-=timedelta(days=1)
    return str(expected)>day

def view(a,m):
    result=analyze(a,m) if m else None
    stale=bool(m and check_time(m['day']))
    if result:
        result['stale']=stale
        result['reviews']=[c for c in a['pending'] if c in a['positions']]
        result['days']=m['days']
    return dict(account=a,analysis=result,job=job.copy(),undo=(HOME/'undo.json').exists(),
                today=str(now().date()),reasons=REASONS)

def run_refresh(codes):
    try:
        def note(s):job.update(message=s)
        fresh=refresh(codes,note)
        with mutex:
            old=read(cache_file)
            if old and fresh['day']<old['day']:raise ValueError('行情源日期回退，已保留较新快照')
            write(cache_file,fresh)
            job.update(message='更新完成 · '+fresh['day'],error='')
    except Exception as e:
        reason=str(e)[:100] if type(e)==ValueError else '请检查网络或稍后再试（'+type(e).__name__+'）'
        job.update(error='刷新失败，未替换已有快照。'+reason,message='')
    finally:job.update(busy=False)

def command(op,p):
    with mutex:
        a=account()
        if op=='status':return job.copy()
        if op=='refresh':
            if not job['busy']:
                job.update(busy=True,message='连接数据源',error='')
                threading.Thread(target=run_refresh,args=(list(a['positions']),),daemon=True).start()
            return job.copy()
        m=read(cache_file)
        if op=='view':return view(a,m)
        if p.get('revision')!=a['revision'] or p.get('snapshot')!=(m or {}).get('updated'):
            raise ValueError('账户或行情已变化，请刷新页面后重试')
        before=copy.deepcopy(a)
        if op=='edit':
            positions=parse_positions(p['text'],BASE)
            if a['positions'] and not positions and not p.get('clear'):raise ValueError('如需清空持仓，请先勾选确认')
            a['positions']=positions
            a['pending']={c:k for c,k in a['pending'].items() if c in positions}
            a['cash']=number(p['cash']) if p['cash']!='' else None
            a['note']=''
            label='核对账户与现金'
        elif op=='fill':
            if not m or p['day'] not in m['days']:raise ValueError('请先更新收盘数据，并选择已收盘的交易日')
            fill(a,p,m['day'],BASE)
            a['note']=''
            label='登记卖出' if p['side']=='卖' else '登记买入'
            label+=' '+p['code']
        elif op=='review':
            if not m or check_time(m['day']):raise ValueError('请先更新收盘数据')
            result=analyze(a,m)
            for h in result['held']:
                if h['cause'] and not h.get('locked') and not h['issues']:
                    a['pending'][h['code']]=dict(day=m['day'],reason=h['cause'])
            record=dict(day=m['day'],saved=now().strftime('%Y-%m-%d %H:%M'),
                        nav=result['nav'],cash=a['cash'],slots=result['slots'],
                        sells=[dict(code=h['code'],name=h['name'],shares=h['shares'],reason=h['cause'])
                               for h in result['held'] if h['code'] in a['pending']],
                        buys=[{k:x[k] for k in ['code','name','qty','limit','reserve','rank']} for x in result['plans']])
            a['reviews']=([record]+a.get('reviews',[]))[:100]
            label='保存复核计划并保留清仓信号'
        elif op=='unlock':
            del a['pending'][p['code']]
            label='纠正未成交标记 '+p['code']
        elif op=='undo':
            a=read(HOME/'undo.json')
            if not a:raise ValueError('没有可撤销的账户操作')
            label='撤销上次账户操作'
        else:raise ValueError('未知操作')
        a['revision']=before['revision']+1
        a['changes']=([dict(at=now().strftime('%Y-%m-%d %H:%M'),label=label)]+a['changes'])[:80]
        res=view(a,m)
        if op!='undo':write(HOME/'undo.json',before)
        write(account_file,a)
        if op=='undo':(HOME/'undo.json').unlink(missing_ok=True)
        res['undo']=op!='undo'
        return res

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def send_body(self,body,mime='application/json',code=200):
        b=body.encode('utf8')
        self.send_response(code)
        self.send_header('Content-Type',mime+'; charset=utf-8')
        self.send_header('Content-Length',str(len(b)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Content-Security-Policy',"default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.end_headers();self.wfile.write(b)
    def allowed(self):
        return self.headers.get('Host')==self.server.address
    def do_GET(self):
        if not self.allowed():return self.send_error(403)
        assets={'/':('index.html','text/html'),'/ui.js':('ui.js','text/javascript'),'/style.css':('style.css','text/css'),
                '/rules':('../Dividend_V5.md','text/plain')}
        if self.path=='/ping':return self.send_body('v5-desk-local','text/plain')
        if self.path not in assets:return self.send_error(404)
        f,mime=assets[self.path]
        self.send_body((HERE/f).read_text('utf8'),mime)
    def do_POST(self):
        if not self.allowed() or self.headers.get('Origin')!='http://'+self.server.address or self.headers.get_content_type()!='application/json':
            return self.send_error(403)
        try:
            size=int(self.headers.get('Content-Length',0))
            if not 0<size<=500000:raise ValueError('请求长度无效')
            data=json.loads(self.rfile.read(size))
            if self.path=='/stop':
                if job['busy']:raise ValueError('行情仍在更新，请完成后再退出')
                self.send_body('{}')
                threading.Thread(target=self.server.shutdown,daemon=True).start()
                return
            result=command(self.path.removeprefix('/'),data)
            self.send_body(json.dumps(result,ensure_ascii=False,allow_nan=False))
        except (ValueError,KeyError,TypeError) as e:self.send_body(json.dumps({'error':str(e)}),code=400)
        except Exception as e:self.send_body(json.dumps({'error':'本地数据处理失败 '+type(e).__name__}),code=500)

def serve(port,open_ui=True):
    address=f'127.0.0.1:{port}';url='http://'+address+'/'
    try: server=ThreadingHTTPServer(('127.0.0.1',port),Handler)
    except OSError:
        if urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url+'ping',timeout=2).read()!=b'v5-desk-local':raise
        if open_ui:webbrowser.open(url)
        return
    server.address=address
    print('V5 本机复核工具  '+url,flush=True)
    print('使用时保持本窗口打开。按 Ctrl+C 或关闭窗口即可退出。',flush=True)
    if open_ui:threading.Timer(.35,lambda:webbrowser.open(url)).start()
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()

if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('--port',type=int,default=18765)
    cli.add_argument('--no-browser',action='store_true')
    args=cli.parse_args()
    serve(args.port,not args.no_browser)
