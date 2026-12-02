"""Bounded source validation. Primary-source facts are not predictions."""
import json,re,os,urllib.parse,urllib.request
from datetime import datetime,timedelta,timezone
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from decision import classify

def norm(s):return re.sub(r'[^a-z0-9]+',' ',s.lower()).strip()
def read_config():
    try:return json.loads(Path('sources_config.json').read_text())
    except (OSError,ValueError):return {}
def primary(get,feed,now):
    cfg=read_config(); out={}; health={}; names={}; ciks={}
    def run(name,fn):
        try:
            result=fn();health[name]={'status':'success','count':len(result),'last_success':now.isoformat()};return result
        except Exception as e:health[name]={'status':'unavailable','error':str(e)};return []
    rows=run('SEC company directory',lambda:list(json.loads(get('https://www.sec.gov/files/company_tickers.json')).values()))
    for r in rows:
        t=r['ticker'];ciks[t]=str(r['cik_str']).zfill(10);name=norm(r['title']);name=re.sub(r'\b(inc|corp|corporation|ltd|limited|plc|co|holdings)\b','',name).strip();name=' '.join(name.split())
        if len(name)>=3:names.setdefault(name,set()).add(t)
    for t,x in cfg.get('issuers',{}).items():
        for n in x.get('aliases',[]):names.setdefault(norm(n),set()).add(t)
    def match(s):
        s=' '+norm(s)+' ';return {next(iter(ts)) for n,ts in names.items() if len(n)>=6 and len(ts)==1 and ' '+n+' ' in s}
    def add(t,h):out.setdefault(t,[]).append(h)
    broad=run('Broad news leads',lambda:feed('Broad news','https://news.google.com/rss/search?q='+urllib.parse.quote('(FDA approval OR wins contract OR acquisition OR earnings guidance OR stock offering) when:1d')+'&hl=en-US&gl=US&ceid=US:en'))
    for h in broad:
        for t in match(h['title']):add(t,dict(h,ticker=t,primary=False))
    sec=run('SEC current filings',lambda:feed('SEC EDGAR','https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&owner=include&count=100&output=atom'))
    for h in sec:
        for t in match(h['title']):add(t,dict(h,ticker=t,primary=True,kind='filing',direction='neutral',impact=0))
    # FDA approval records identify sponsor, not necessarily the listed parent. Exact unique mapping only.
    date=(now-timedelta(days=7)).strftime('%Y%m%d')
    fda=run('FDA approval records',lambda:json.loads(get('https://api.fda.gov/drug/drugsfda.json?search='+urllib.parse.quote('submissions.submission_status_date:['+date+' TO '+now.strftime('%Y%m%d')+']')+'&limit=100'))['results'])
    for r in fda:
        sponsor=norm(r.get('sponsor_name','')); sponsor=' '.join(re.sub(r'\b(inc|corp|corporation|ltd|limited|plc|co|holdings)\b','',sponsor).split()); ts=names.get(sponsor,set()) or match(r.get('sponsor_name',''))
        if len(ts)!=1:continue
        for s in r.get('submissions',[]):
            if s.get('submission_status')!='AP' or s.get('submission_type')!='ORIG' or s.get('submission_status_date','')<date:continue
            t=next(iter(ts)); app=r.get('application_number','');add(t,{'ticker':t,'title':'FDA original application approval: '+app+' — '+r.get('sponsor_name',''),'published':datetime.strptime(s['submission_status_date'],'%Y%m%d').replace(tzinfo=timezone.utc).isoformat(),'url':'https://www.accessdata.fda.gov/scripts/cder/daf/index.cfm?event=overview.process&ApplNo='+re.sub(r'\D','',app),'primary':True,'kind':'FDA approval','direction':'CALL','impact':30,'source':'FDA Drugs@FDA','reason':'Official approval; commercial materiality not established'})
    return out,health,ciks

def event_dates(title):
    out=re.findall(r'\b20\d{2}-\d{2}-\d{2}\b',title)
    for x in re.findall(r'\b(?:January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2},? 20\d{2}\b',title,re.I):
        try:out.append(datetime.strptime(x.replace(',',''),'%B %d %Y').date().isoformat())
        except ValueError:pass
    return out

def issuer_details(t,cik,get,feed,now):
    cfg=read_config().get('issuers',{}).get(t,{});news=[];events=[];errors={}
    if cik:
        try:
            r=json.loads(get('https://data.sec.gov/submissions/CIK'+cik+'.json'))['filings']['recent']
            for form,date,acc,doc in zip(r['form'],r['filingDate'],r['accessionNumber'],r['primaryDocument']):
                if date<(now-timedelta(days=7)).date().isoformat() or form not in ('8-K','6-K','4','10-Q','10-K','S-3','424B5'):continue
                news.append({'ticker':t,'title':form+' filing — '+t,'published':date+'T00:00:00+00:00','url':f'https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace("-", "")}/{doc}','primary':True,'kind':'filing','direction':'neutral','impact':0,'source':'SEC submissions','reason':'Filing existence confirmed; content and direction not established'})
        except Exception as e:errors['SEC submissions']=str(e)
    for url in cfg.get('official_rss',[]):
        try:
            if not url.startswith('https://'):raise ValueError('HTTPS required')
            for h in feed('Issuer IR '+t,url,t):
                x=classify(t,h)
                if x:news.append(dict(x,primary=True,source='Configured issuer IR feed',reason='Issuer headline; directional interpretation is heuristic'))
        except Exception as e:errors['issuer RSS']=str(e)
    # Accept only explicit ISO event dates in configured official issuer headlines; no guessed dates.
    for h in news:
        if h.get('source')!='Configured issuer IR feed':continue
        if not re.search(r'conference|earnings|results|investor day',h['title'],re.I):continue
        for day in event_dates(h['title']):
            try:
                if 0<=(datetime.fromisoformat(day).date()-now.date()).days<=30:events.append(dict(date=day,type=h['title'],url=h['url'],verified=True,impact=15 if re.search(r'earnings|results',h['title'],re.I) else 10))
            except ValueError:pass
    from financials import fetch
    financial=None
    try:financial=fetch(cik,get,now)
    except Exception as e:errors['SEC companyfacts']=str(e)
    return news,events,errors,financial

def apply(q,a,d,now,market):
    parts=a['components']; research=a['discovery_components']; validated=a.get('provider_validated_components',{}); provenance={}
    for k,v in validated.items():parts[k]=v;provenance[k]='Validated completed-session provider data; not independently cross-checked'
    # Primary event facts only. Do not assign directional points to filing existence or ambiguous headlines.
    hits=[h for h in d.get('news',[]) if h.get('primary') and h.get('kind')=='FDA approval' and h.get('direction')==a['direction']]
    if hits:
        parts['news']=max(h['impact'] for h in hits);research['news']=max(research.get('news') or 0,parts['news']);provenance['news']='Official FDA approval; impact is heuristic'
    if d.get('sec_financials'):
        from financials import score
        parts['fundamentals']=score(d['sec_financials'],a['direction']);provenance['fundamentals']=d['sec_financials']
    if any(e.get('verified') for e in d.get('events',[])):
        parts['catalyst']=max(e.get('impact',5) for e in d['events'] if e.get('verified'));research['catalyst']=max(research.get('catalyst') or 0,parts['catalyst']);provenance['catalyst']='Official dated event; direction unknown'
    if market[0] and validated:
        a['contracts']=[]
        cs=[]
        for c in d.get('broker_contracts',[]):
            if c['type']!=a['direction']:continue
            p=q['price']; sign=1 if c['type']=='CALL' else -1
            if c['ask']+.02<max(0,(p-c['strike'])*sign) or (c['break_even']/p-1)*sign>.15:continue
            cs.append(c)
        if cs:
            a['contracts']=cs;parts['options']=10;provenance['options']='Timestamped production broker bid/ask; confirm entitlement and deliverable'
    a['validated_components']=provenance;a['score']=sum(v for v in parts.values() if v is not None);caps={'news':30,'technical':20,'volume':15,'catalyst':15,'options':10,'fundamentals':10};a['coverage']=sum(caps[k] for k,v in parts.items() if v is not None);a['discovery_score']=sum(v for v in research.values() if v is not None)
    # Preserve existing strict broker-confirmed qualification; provider data is not a substitute for live quotes.
    a['decision_reasons']=['Market closed — next-session research only.'] if not market[0] else []
    missing=[k for k,v in parts.items() if v is None];a['decision_reasons']+=['Unvalidated: '+', '.join(missing)] if missing else []
    if a['score']<80:a['decision_reasons'].append('Validated score below 80.')
    if not a.get('contracts'):a['decision_reasons'].append('No timestamped broker-confirmed contract.')
    a['qualified']=bool(market[0] and validated and not missing and a['score']>=80 and a.get('contracts') and 1<=q.get('price',0)<=50)
    if a['qualified']:a['label']=('STRONG BUY' if a['score']>=90 else 'BUY') if a['direction']=='CALL' else ('STRONG PUT' if a['score']>=90 else 'PUT')
    else:a['contracts']=[]
    return a
