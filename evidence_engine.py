"""Session-aware provider evidence. Provider validation is not independent verification."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import math
CAPS={'news':30,'technical':20,'volume':15,'catalyst':15,'options':10,'fundamentals':10}
def session(now):
    import exchange_calendars as xc
    import pandas as pd
    cal=xc.get_calendar('XNYS'); t=pd.Timestamp(now); day=t.tz_convert('America/New_York').date(); dates=cal.sessions_in_range(str(day-timedelta(days=14)),str(day))
    last=None; live=False
    for d in dates:
        op,cl=cal.session_open(d),cal.session_close(d)
        if op<=t<cl:live=True
        if cl<=t:last=d.date()
    return live,last

def integrate(q,a,now,market):
    live,last=market; parts=a['components']; research=a['discovery_components']; validated={}; reasons=[]
    try:
        qt=datetime.fromisoformat(q['quote_time']); bar=datetime.fromisoformat(q['indicator_session']); age=(now-qt).total_seconds(); day=bar.astimezone(ZoneInfo('America/New_York')).date(); qday=qt.astimezone(ZoneInfo('America/New_York')).date()
        valid=q.get('status') in ('success','stale') and q.get('currency')=='USD' and day==last and 0<=age and qday>=last and (not live or age<=3600)
    except (KeyError,ValueError,TypeError):valid=False
    if valid:
        for k in ('technical','volume'):
            v=research.get(k)
            if isinstance(v,(int,float)) and math.isfinite(v) and 0<=v<=CAPS[k]:validated[k]=v
    # Keep reviewed evidence separate; do not promote provider data to verified.
    a['provider_validated_components']=validated
    a['provider_coverage']=sum(CAPS[k] for k in validated)
    a['market_mode']='Regular session' if live else 'Closed / next-session research'
    if not live:reasons.append('Market closed: research for next session, not an executable signal.')
    if not valid:reasons.append('Latest completed-session data or quote freshness could not be validated.')
    missing=[k for k in CAPS if parts.get(k) is None]
    if missing:reasons.append('Independent evidence missing: '+', '.join(missing)+'.')
    if not a.get('coverage'):reasons.append('No independently reviewed components.')
    elif a['score']<80:reasons.append('Verified points below 80.')
    a['qualified']=bool(a['qualified'] and live and valid)
    if not a['qualified']:a['contracts']=[]
    a['decision_reasons']=reasons
    return a
