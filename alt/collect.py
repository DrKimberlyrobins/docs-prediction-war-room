import json,urllib.request,datetime as dt,concurrent.futures,time,re
from pathlib import Path
from zoneinfo import ZoneInfo
ct=ZoneInfo('America/Chicago')
def now():return dt.datetime.now(ct)
def read(p):return json.loads(p.read_text()) if p.exists() else {}
def save(p,d):p.write_text(json.dumps(d,separators=(',',':')))
def get(path):
 for attempt in range(2):
  try:
   url='https://eu.offering-api.kambicdn.com/offering/v2018/pivusmsrl-bil/'+path+'.json?lang=en_US&market=US-MS&client_id=200&channel_id=7&useCombined=true&useCombinedLive=true'
   with urllib.request.urlopen(urllib.request.Request(url,headers={'User-Agent':'Mozilla/5.0','Accept':'application/json'}),timeout=12) as f:return json.load(f)
  except Exception as e:
   if attempt: print(path,str(e)[:100]);return {}
   time.sleep(1)
def lines(offers):
 rows={}
 for b in offers:
  c=b.get('criterion',{})
  name=(c.get('englishLabel') or c.get('label','')).lower()
  if c.get('lifetime') not in ('FULL_TIME_OVERTIME','FULL_TIME',None) or ' by ' in name:continue
  typ=b.get('betOfferType',{}).get('englishName','').lower()
  if re.search(r'half|quarter|period|team|player|touchdown|field goal|first|second|regulation|excluding|[1-4][qh]|winning|race|minute|combined with',name):continue
  if not re.match(r'^(?:alternate |alternative |alt\.? )?(?:point spread|spread|handicap|total points|total match points|over/under|game total|total$)',name):continue
  for o in b.get('outcomes',[]):
   side=o.get('type','').replace('OT_','')
   if side not in ['ONE','TWO','OVER','UNDER'] or o.get('status','OPEN')!='OPEN':continue
   if o.get('line') is None or not o.get('oddsAmerican'):continue
   spread=side in ['ONE','TWO']
   line=o['line']/1000*(-1 if side=='TWO' else 1)
   k=('Spread' if spread else 'Total',line)
   r=rows.setdefault(k,[*k,None,None,False])
   r[2+int(side in ['TWO','UNDER'])]=str(o['oddsAmerican'])
   r[4]|=any('MAIN' in tag for tag in b.get('tags',[]))
 return sorted(rows.values(),key=lambda r:r[:2])
def collect(e):
 time.sleep(.35)
 b=get('betoffer/event/'+str(e['id']))
 t=now()
 if t>=e['startTime']:return
 offers=b.get('betOffers',[])
 rows=lines(offers)
 if not rows:print(e['id'],[x.get('criterion',{}).get('label') for x in offers[:8]])
 return [t.isoformat(timespec='seconds'),rows,'Checked' if offers else 'Feed unavailable']
def main():
 day=now().date().isoformat()
 p=Path(day+'.json')
 db=read(p)
 if db.get('schema')!=2:
  db=dict(schema=2,games={k:dict(g,history=[]) for k,g in db.get('games',{}).items() if '(W)' not in g['name']})
 for tmp in Path().glob('check*.json'):tmp.unlink()
 games=db['games']
 status={}
 todo={}
 for sport in ['american_football','basketball']:
  data=get('listView/'+sport+'/all/all/all/matches')
  status[sport]=len(data.get('events',[])) if 'events' in data else 'Unavailable'
  groups=set()
  for item in data.get('events',[]):
   e=item['event']
   if '(W)' in e['name']:continue
   group=' '.join(str(x.get('name',''))+' '+str(x.get('termKey','')) for x in e.get('path',[]))+' '+str(e.get('group',''))
   groups.add(e.get('group',''))
   if re.search(r'women|wnba|simulated|virtual|esports|ncaa_w|ncaa w\b|futures',group,re.I):continue
   if re.search(r'\bnfl\b|\bnba\b',group,re.I):league='NFL' if sport=='american_football' else 'NBA'
   elif re.search('ncaa|college|ncaab|ncaaf',group,re.I):league='CFB' if sport=='american_football' else 'NCAAB'
   else:continue
   start=dt.datetime.fromisoformat(e['start'].replace('Z','+00:00')).astimezone(ct)
   if start.date().isoformat()!=day or start<=now() or e.get('state','NOT_STARTED')!='NOT_STARTED':continue
   key=str(e['id'])
   g=games.setdefault(key,dict(history=[]))
   g.update(league=league,name=e['name'],start=start.isoformat(),teams=[e.get('homeName') or 'Team 1',e.get('awayName') or 'Team 2'])
   todo[key]=dict(e,startTime=start)
  print(sport,status,sorted(groups)[:60])
 for key,g in games.items():
  start=dt.datetime.fromisoformat(g['start'])
  if start>now() and status['american_football' if g['league'] in ['NFL','CFB'] else 'basketball']=='Unavailable':
   todo.setdefault(key,dict(id=key,startTime=start))
 with concurrent.futures.ThreadPoolExecutor(4) as pool:
  for key,s in zip(todo,pool.map(collect,todo.values())):
   if not s:continue
   g=games[key]
   g['checked']=s[0]
   if not g['history'] or g['history'][-1][1:]!=s[1:]:g['history'].append(s)
 db.update(status=status,updated=now().isoformat(timespec='seconds'))
 save(p,db)
 save(Path('dates.json'),sorted([x.stem for x in Path().glob('20??-??-??.json')],reverse=True))
 print('Pregame',len(todo),'with lines',sum(bool(g['history'] and g['history'][-1][1]) for g in games.values()))
if __name__=='__main__':main()
