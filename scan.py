import json, urllib.request, urllib.parse, xml.etree.ElementTree as ET, statistics, time, os
from datetime import datetime, timezone
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime
NOW=datetime.now(timezone.utc); stamp=NOW.isoformat(); path=Path('data/market.json')
try: old=json.loads(path.read_text())
except (OSError,ValueError): old={}
TICKERS='NVDA AMD SMCI INTC INFQ SOUN BBAI QBTS RGTI IONQ CAPR FLGT VERU MDWD CHPT PLUG HUT SMR OKLO VSNT NIO BULL SOFI RKLB'.split()
def get(url):
    req=urllib.request.Request(url,headers={'User-Agent':'StockRadar Research '+(os.getenv('SEC_CONTACT') or 'https://github.com/abarell1/stockradar-ai'),'Accept':'*/*'})
    with urllib.request.urlopen(req,timeout=15) as r: return r.read()
def ema(a,n):
    if len(a)<n:return []
    out=[sum(a[:n])/n]; k=2/(n+1)
    for v in a[n:]:out.append(v*k+out[-1]*(1-k))
    return out
def indicators(c,v):
    d=[b-a for a,b in zip(c,c[1:])]; rsi=None
    if len(d)>=14:
        g=sum(max(x,0) for x in d[:14])/14; l=sum(max(-x,0) for x in d[:14])/14
        for x in d[14:]:g=(13*g+max(x,0))/14;l=(13*l+max(-x,0))/14
        rsi=100-100/(1+g/l) if l else (100 if g else 50)
    a,b=ema(c,12),ema(c,26); mac=[x-y for x,y in zip(a[-len(b):],b)] if b else []; sig=ema(mac,9)
    return {'rsi':rsi,'macd':mac[-1] if mac else None,'signal':sig[-1] if sig else None,**{f'sma{n}':statistics.mean(c[-n:]) if len(c)>=n else None for n in (20,50,200)},'relative_volume':v[-1]/statistics.mean(v[-21:-1]) if len(v)>=21 and statistics.mean(v[-21:-1])>0 else None}
def quote(t):
    try:
        url='https://query1.finance.yahoo.com/v8/finance/chart/'+urllib.parse.quote(t)+'?range=1y&interval=1d'
        z=json.loads(get(url))['chart']['result'][0]; q=z['indicators']['quote'][0]; m=z['meta']; rows=[(ts,c,v) for ts,c,v in zip(z['timestamp'],q['close'],q['volume']) if c is not None and v is not None and c>0]; c=[x[1] for x in rows];v=[x[2] for x in rows]; assert len(c)>=2
        # Exclude current session from indicators to avoid partial daily volume comparisons.
        from zoneinfo import ZoneInfo
        local=NOW.astimezone(ZoneInfo('America/New_York')); last=datetime.fromtimestamp(rows[-1][0],timezone.utc).astimezone(ZoneInfo('America/New_York'))
        from evidence_engine import session
        live, completed=session(NOW)
        partial=completed is None or last.date()>completed
        ind=indicators(c[:-1] if partial else c,v[:-1] if partial else v)
        price=m.get('regularMarketPrice'); ts=m.get('regularMarketTime'); assert isinstance(price,(float,int)) and price>0 and ts
        # Previous completed close relative to quote session, not chart range start.
        qday=datetime.fromtimestamp(ts,timezone.utc).astimezone(ZoneInfo('America/New_York')).date(); prior=[x[1] for x in rows if datetime.fromtimestamp(x[0],timezone.utc).astimezone(ZoneInfo('America/New_York')).date()<qday]; prev=prior[-1] if prior else None
        age=(NOW-datetime.fromtimestamp(ts,timezone.utc)).total_seconds(); stale=age>72*3600 or age< -300
        return {'ticker':t,'price':price,'quote_time':datetime.fromtimestamp(ts,timezone.utc).isoformat(),'change_pct':(price/prev-1)*100 if prev else None,'previous_close':prev,'volume':m.get('regularMarketVolume'),'indicators':ind,'indicator_session':datetime.fromtimestamp(rows[-2 if partial else -1][0],timezone.utc).isoformat(),'status':'stale' if stale else 'success','source':'Yahoo Finance (unofficial endpoint; delay unknown)','currency':m.get('currency'),'exchange':m.get('fullExchangeName'),'score':None,'qualified':False}
    except Exception as e:return {'ticker':t,'status':'unavailable','error':str(e),'score':None,'qualified':False}
def feed(name,url,ticker=None):
    root=ET.fromstring(get(url)); ns={'a':'http://www.w3.org/2005/Atom'}; items=[]
    for x in root.findall('.//item'):
        items.append({'title':x.findtext('title',''),'published':x.findtext('pubDate',''),'url':x.findtext('link',''),'source':x.findtext('source',name),'feed':name,'ticker':ticker,'verification':'Official feed' if name=='FDA' else 'Headline only; verify publisher'})
    for x in root.findall('a:entry',ns):
        l=x.find('a:link',ns);items.append({'title':x.findtext('a:title','',ns),'published':x.findtext('a:updated','',ns),'url':l.get('href','') if l is not None else '', 'source':name,'feed':name,'ticker':ticker,'verification':'Official filing index'})
    if not items:raise ValueError('Empty feed')
    return items
sources={};results={}
def collect(name,url,ticker=None):
    try:
        items=feed(name,url,ticker);return name,items,{'status':'success','count':len(items),'last_success':stamp}
    except Exception as e:
        items=old.get('results',{}).get(name,[]);return name,items,{'status':'unavailable','error':str(e),'cached':bool(items),'last_success':old.get('sources',{}).get(name,{}).get('last_success')}
if __name__=='__main__':
    from market_discovery import universe
    core=TICKERS[:]; TICKERS, universe_status=universe(get,core,NOW)
    from autonomous import primary, issuer_details, apply
    primary_news, primary_health, ciks=primary(get,feed,NOW)
    leads=sorted(primary_news,key=lambda t:any(h.get('primary') for h in primary_news[t]),reverse=True)[:16]
    TICKERS=list(dict.fromkeys(core+leads+TICKERS))
    jobs=[('FDA','https://www.fda.gov/about-fda/contact-fda/stay-informed/rss-feeds/press-releases/rss.xml',None),('SEC EDGAR','https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=8-K&owner=include&count=100&output=atom',None)]
    for t in TICKERS:jobs.append(('News '+t,'https://feeds.finance.yahoo.com/rss/2.0/headline?s='+t+'&region=US&lang=en-US',t))
    with ThreadPoolExecutor(max_workers=3) as pool:
        for name,items,status in pool.map(lambda j:collect(*j),jobs):results[name]=items;sources[name]=status
        quotes=list(pool.map(quote,TICKERS))
    quotes=[q for q in quotes if q['ticker'] in core or (q.get('currency')=='USD' and 1<= (q.get('price') or 0)<=50)]
    # Partial technical score only: missing components remain null, not zero evidence.
    for q in quotes:
        if q['status']!='success' or q.get('currency')!='USD':continue
        i=q['indicators']; p=q['price']; r=i['rsi']; parts={ 'news':None,'technical':None,'volume':None,'catalyst':None,'options':None,'fundamentals':None}
        if all(i.get(k) is not None for k in ('rsi','macd','signal','sma20','sma50','sma200')):
            parts['technical']=sum([5 if 50<=r<=70 else 0,5 if i['macd']>i['signal'] else 0,5 if p>i['sma20']>i['sma50'] else 0,5 if p>i['sma200'] else 0])
        if i['relative_volume'] is not None:parts['volume']=min(15,round(max(0,i['relative_volume']-1)*10))
        q['components']=parts;q['score']=sum(x for x in parts.values() if x is not None) if any(x is not None for x in parts.values()) else None
    count=sum(q['status']=='success' for q in quotes);sources['Market quotes']={'status':'success' if count==len(quotes) else 'partial' if count else 'unavailable','count':count,'last_success':stamp if count else old.get('sources',{}).get('Market quotes',{}).get('last_success')}
    status='success' if all(s['status']=='success' for s in sources.values()) else 'partial' if count or any(s['status']=='success' for s in sources.values()) else 'unavailable'
    data={'last_scan':stamp,'status':status,'sources':sources,'results':results,'quotes':quotes,'qualified_alerts':0,'live_prices':False,'options_available':False,'mode':'Watchlist research; provisional technical scores only'}
    from signals import assess
    try: evidence=json.loads(Path('evidence.json').read_text())
    except (OSError,ValueError): evidence={}
    from intelligence import collect_all
    data['discovery']=collect_all(quotes,results,sources,datetime.now(timezone.utc))
    
    sources.update(primary_health)
    def official(q):
        t=q['ticker']; return t,issuer_details(t,ciks.get(t),get,feed,NOW)
    with ThreadPoolExecutor(max_workers=2) as pool:
        for t,(news,events,errors,financial) in pool.map(official,quotes):
            d=data['discovery'][t]; d['news'].extend(primary_news.get(t,[])+news); d['events'].extend(events); d['errors'].update(errors); d['sec_financials']=financial
    from broker import chain
    if os.getenv('TRADIER_TOKEN'):
        for t,d in data['discovery'].items():
            d['broker_contracts']=[]
            for exp in d.get('expiries_checked',[])[:1]:
                try:d['broker_contracts'].extend(chain(t,exp,datetime.now(timezone.utc)))
                except Exception as e:d['errors']['broker']=type(e).__name__
    data['universe']=universe_status; data['version']='2.0'; data['signals']=[a for q in quotes for a in assess(q,evidence,datetime.now(timezone.utc))]; data['qualified_alerts']=sum(a['qualified'] for a in data['signals']); data['options_available']=any(a['contracts'] for a in data['signals']); data['mode']='Automated discovery; qualification requires verified evidence'
    for a in data['signals']:
        from decision import enrich
        enrich(next(q for q in quotes if q['ticker']==a['ticker']),data['discovery'].get(a['ticker'],{}),a,datetime.now(timezone.utc))
    from evidence_engine import session, integrate
    market=session(datetime.now(timezone.utc))
    for a in data['signals']:
        integrate(next(q for q in quotes if q['ticker']==a['ticker']),a,datetime.now(timezone.utc),market)
    for a in data['signals']:
        apply(next(q for q in quotes if q['ticker']==a['ticker']),a,data['discovery'].get(a['ticker'],{}),datetime.now(timezone.utc),market)
    data['qualified_alerts']=sum(a['qualified'] for a in data['signals'])
    data['options_available']=any(a['contracts'] for a in data['signals'])
    data['mode']='Regular session' if market[0] else 'Closed / next-session research'
    print('V2.0 |',data['mode'],'| universe',universe_status)
    print('Sources:',{k:v['status'] for k,v in sources.items() if not k.startswith('News ')})
    for t,d in data['discovery'].items():print(t,'news',len(d['news']),'events',len(d['events']),'contracts',len(d['contracts']),'errors',d['errors'])
    print('Provider coverage:',sum(a['provider_coverage']>0 for a in data['signals']),'of',len(data['signals']),'| qualified',data['qualified_alerts'])
    path.parent.mkdir(exist_ok=True);path.write_text(json.dumps(data,indent=2,allow_nan=False));print('Quote successes:',count,'of',len(quotes),'|',status)
