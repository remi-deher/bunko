import os,sys,json,re,sqlite3,threading,subprocess,queue,time,signal,hashlib,zipfile,io
import xml.etree.ElementTree as ET
from decimal import Decimal
from urllib.parse import urlparse,urlencode
from pathlib import Path
from contextlib import asynccontextmanager
from fastapi import FastAPI,HTTPException
from fastapi.responses import FileResponse,Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel,Field
from rayon.download import engine as core
from rayon import sources
ROOT=Path(__file__).resolve().parents[2]  # racine du projet (données, web/)
SRC=Path(__file__).resolve().parents[1]  # dossier à mettre dans PYTHONPATH pour les sous-processus
def child_env():
 env=os.environ.copy();env['PYTHONPATH']=os.pathsep.join(filter(None,[str(SRC),env.get('PYTHONPATH')]));return env
DATA=Path(os.environ.get('MANGA_DATA',ROOT/'data'));DATA.mkdir(parents=True,exist_ok=True)
DB=DATA/'bibliotheque.sqlite3'
os.environ['MANGA_LEGACY_LIBRARY']=str(DATA/'suivi-scripts.json')
q=queue.Queue();processes={};lock=threading.Lock()
def db():
 c=sqlite3.connect(DB,timeout=30);c.row_factory=sqlite3.Row;return c
def init():
 with db() as c:
  c.executescript('''CREATE TABLE IF NOT EXISTS series(url TEXT PRIMARY KEY,slug TEXT NOT NULL,title TEXT NOT NULL,chapters TEXT NOT NULL DEFAULT '[]',updated REAL NOT NULL);
  CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY AUTOINCREMENT,url TEXT NOT NULL,selection TEXT NOT NULL,format TEXT NOT NULL,lecture TEXT NOT NULL,grouping TEXT NOT NULL,size INTEGER,status TEXT NOT NULL,detail TEXT NOT NULL DEFAULT '',created REAL NOT NULL);
  CREATE TABLE IF NOT EXISTS series_groups(id INTEGER PRIMARY KEY AUTOINCREMENT,title TEXT NOT NULL DEFAULT '',preferred TEXT,created REAL NOT NULL);
  CREATE TABLE IF NOT EXISTS reading(url TEXT PRIMARY KEY,kind TEXT NOT NULL,name TEXT NOT NULL,chapter TEXT,title TEXT,page INTEGER NOT NULL DEFAULT 0,updated REAL NOT NULL);
  CREATE TABLE IF NOT EXISTS read_chapters(url TEXT NOT NULL,chapter TEXT NOT NULL,PRIMARY KEY(url,chapter));
  CREATE TABLE IF NOT EXISTS seen(url TEXT PRIMARY KEY,count INTEGER NOT NULL);
  CREATE TABLE IF NOT EXISTS prefs(url TEXT PRIMARY KEY,lecture TEXT NOT NULL,format TEXT NOT NULL,grouping TEXT NOT NULL,size INTEGER NOT NULL);
  CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
  UPDATE jobs SET status='interrompu',detail='Interrompu lors du redémarrage ; relancez la sélection.' WHERE status IN ('en attente','en cours');''')
  for table,col,ddl in (('series','cover','TEXT'),('series','chapter_urls',"TEXT NOT NULL DEFAULT '{}'"),('jobs','progress',"TEXT NOT NULL DEFAULT ''"),('series','group_id','INTEGER'),('jobs','batch','TEXT')):
   if col not in [r['name'] for r in c.execute(f'PRAGMA table_info({table})')]:c.execute(f'ALTER TABLE {table} ADD COLUMN {col} {ddl}')
  p=Path(os.environ.get('MANGA_IMPORT_LIBRARY', str(Path.home()/'.local/share/mangas-origines/bibliotheque.json')))
  if p.exists():
   try:
    for slug,x in json.loads(p.read_text()).items():
     if isinstance(x,dict) and x.get('url'):
      c.execute('INSERT OR IGNORE INTO series(url,slug,title,chapters,updated) VALUES(?,?,?,?,?)',(x['url'],slug,slug_title(slug),'[]',time.time()))
   except (ValueError,OSError):pass

def script_cmd():
 """Commande du téléchargeur : MANGA_SCRIPT (tests) ou le module rayon.download.engine."""
 s=os.environ.get('MANGA_SCRIPT');return [str(Path(s))] if s else ['-m','rayon.download.engine']
def lookup(kind,arg):
 try:r=subprocess.run([sys.executable,'-m','rayon.browser.worker',kind,arg],capture_output=True,text=True,timeout=180,cwd=ROOT,env=child_env())
 except subprocess.TimeoutExpired:raise HTTPException(504,'La recherche a dépassé le délai prévu.')
 line=next((x[7:] for x in reversed(r.stdout.splitlines()) if x.startswith('RESULT:')),None)
 if not line:raise HTTPException(502,'La source ne répond pas ou le navigateur hors écran a échoué.')
 data=json.loads(line)
 if data.get('error'):raise HTTPException(502,data['error'])
 return data


CH_RE=re.compile(r'^(chapitre-[\d.-]+) : lecture de ')
IMG_RE=re.compile(r'^\s+(\d+)/(\d+) : (enregistrée|déjà présente)')
def track(progress,line):
 """Met à jour la progression à partir d'une ligne du script, sans rien inventer."""
 m=CH_RE.match(line)
 if m:w,_,f=m.group(1).removeprefix('chapitre-').partition('-');progress['chapter']=(w.lstrip('0') or '0')+('.'+f if f else '');progress['started']=progress.get('started',0)+1;progress['image']=None;progress['images']=None
 m=IMG_RE.match(line)
 if m:progress['image']=int(m.group(1));progress['images']=int(m.group(2))
 return progress

def work():
 while True:
  job=q.get()
  try:
   with db() as c:
    row=c.execute('SELECT * FROM jobs WHERE id=?',(job,)).fetchone()
    if not row or row['status']!='en attente':continue
    c.execute("UPDATE jobs SET status='en cours' WHERE id=?",(job,))
   args=[sys.executable,'-u',*script_cmd(),row['url'],'--selection',row['selection'],'--format',row['format'],'--lecture',row['lecture'],'--regroupement',row['grouping']]
   if row['size']:args+=['--taille-lot',str(row['size'])]
   p=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,cwd=ROOT,env=child_env(),start_new_session=True)
   with lock:
    processes[job]=p
    with db() as c:current=c.execute('SELECT status FROM jobs WHERE id=?',(job,)).fetchone()['status']
    if current=='annulé':os.killpg(p.pid,signal.SIGTERM)
   lines=[];progress={}
   for line in p.stdout:
    line=line.rstrip();lines=(lines+[line])[-40:];track(progress,line)
    with db() as c:c.execute('UPDATE jobs SET detail=?,progress=? WHERE id=?',('\n'.join(lines),json.dumps(progress),job))
   code=p.wait()
   with db() as c:
    status=c.execute('SELECT status FROM jobs WHERE id=?',(job,)).fetchone()['status']
    if status!='annulé':c.execute('UPDATE jobs SET status=? WHERE id=?',('terminé' if code==0 else 'erreur',job))
  except Exception as e:
   with db() as c:c.execute("UPDATE jobs SET status='erreur',detail=? WHERE id=?",(str(e),job))
  finally:
   with lock:processes.pop(job,None)
   q.task_done()
@asynccontextmanager
async def lifespan(app):
 init();threading.Thread(target=work,daemon=True).start();yield
 for w in WORKERS.values():w._kill()
app=FastAPI(lifespan=lifespan)
class Series(BaseModel):
 url:str;title:str|None=Field(default=None,max_length=200)
class Job(BaseModel):
 url:str|None=None;group:int|None=None;prefer:str|None=None;redo:list[str]=Field(default_factory=list,max_length=1000)
 chapters:list[str]=Field(min_length=1,max_length=1000);format:str='cbz';lecture:str='webtoon';grouping:str='chapitre';size:int|None=None

COVERS=DATA/'covers';IMG_EXT=('.jpg','.jpeg','.png','.webp','.gif','.avif')
MIME={'.jpg':'image/jpeg','.jpeg':'image/jpeg','.png':'image/png','.webp':'image/webp','.gif':'image/gif','.avif':'image/avif'}
def cache_cover(url,cover):
 """Copie la couverture dans data/covers (hors ligne, sans hotlink). Repli : adresse distante."""
 if not cover:return None
 try:
  data,_=core.fetch(cover,referer=url,retries=1)
  ext=core.image_extension(data)
  if not ext or len(data)>8_000_000:raise ValueError('image de couverture invalide')
  core.Image.open(io.BytesIO(data)).verify()
  name=hashlib.sha256(url.encode()).hexdigest()[:16]+ext;COVERS.mkdir(exist_ok=True)
  core.atomic_target(COVERS/name,lambda t:t.write_bytes(data));return 'local:'+name
 except Exception:return cover
def source_of(url):
 s=sources.for_url(url)
 if s is None:raise HTTPException(400,'Source inconnue pour cette adresse.')
 return s
def source_name(url):
 s=sources.for_url(url);return s.name if s else (urlparse(url).hostname or '?')
def slug_title(slug):
 """Titre de repli quand la source n'en a pas donné : sans le numéro interne de Mangas Origines (« 831-the-beginning… »)."""
 t=slug.split(':')[-1].replace('-',' ').title()
 return re.sub(r'^\d{3,}\s+','',t) or t
def legacy_slug_title(slug):return slug.split(':')[-1].replace('-',' ').title()
def clean_title(t):
 t=' '.join((t or '').split());return t[:200] or None
def num(x):
 try:return Decimal(x)
 except Exception:return Decimal(-1)

# --- Suivi : fichiers de suivi du script (lecture seule ici) -------------
def tracking(slug):
 """Entrées de suivi pour une série : (chapitres terminés, livres regroupés)."""
 done={};books={}
 for path in (DATA/'suivi-scripts.json',Path(os.environ.get('MANGA_IMPORT_LIBRARY',str(Path.home()/'.local/share/mangas-origines/bibliotheque.json')))):
  try:entry=json.loads(Path(path).read_text()).get(slug) or {}
  except (OSError,ValueError,AttributeError):continue
  if not isinstance(entry,dict):continue
  for k,v in (entry.get('completed') or {}).items():
   if isinstance(v,dict):done.setdefault(k,v)
  for k,v in (entry.get('books') or {}).items():
   if isinstance(v,dict):books.setdefault(k,v)
 return done,books

def chapter_states(url,chapters):
 """État de chaque chapitre : telecharge | en-cours | en-attente | erreur | interrompu | incertain.
 Un fichier seul ne suffit pas : il faut une trace de suivi qui le confirme."""
 _,slug=core.series_url_and_slug(url);directory=book_dir(url)
 done,books=tracking(slug);covered={};states={}
 for name,b in books.items():
  files=[directory/f'{name}.{f}' for f in b.get('formats',[])]
  ok=bool(files) and all(f.is_file() for f in files)
  for ch in b.get('chapters',[]):covered[str(ch)]=(ok,b.get('formats',[]),name)
 try:present={p.stem for p in directory.iterdir() if p.is_file() and p.suffix.lower() in ('.cbz','.pdf')}
 except OSError:present=set()
 with db() as c:jobs=[dict(x) for x in c.execute('SELECT id,selection,status FROM jobs WHERE url=? ORDER BY id',(url,))]
 last={}
 for j in jobs:
  for ch in j['selection'].split(','):last[ch]=j['status']
 for ch in chapters:
  label=core.chapter_label(num(ch));info={}
  if ch in done:
   fmts=done[ch].get('formats',[]);ok=all((directory/f'{label}.{f}').is_file() for f in fmts) and bool(fmts)
   info={'state':'telecharge' if ok else 'incertain','formats':fmts,'note':'' if ok else 'Suivi présent mais fichier introuvable.','book':label if label in present else None}
  elif ch in covered:
   ok,fmts,stem=covered[ch];info={'state':'telecharge' if ok else 'incertain','formats':fmts,'note':'Inclus dans un livre regroupé.' if ok else 'Livre regroupé introuvable.','book':stem if stem in present else None}
  elif label in present:
   info={'state':'incertain','formats':[],'note':'Fichier présent mais non confirmé par le suivi.','book':label}
  else:info={'state':'aucun','formats':[],'note':'','book':None}
  st=last.get(ch)
  if st in ('en attente','en cours'):info.update(state='en-attente' if st=='en attente' else 'en-cours',note='Dans une tâche active.')
  elif info['state'] not in ('telecharge',) and st in ('erreur','interrompu','annulé'):
   info.update(state='erreur' if st=='erreur' else 'interrompu',note='Dernière tâche en erreur.' if st=='erreur' else 'Dernière tâche interrompue.')
  states[ch]=info
 return states

def book_dir(url):
 try: _,slug=core.series_url_and_slug(url)
 except ValueError as e:raise HTTPException(400,str(e))
 return sources.for_slug(slug).books_dir(slug)

def list_books(url):
 """Livres regroupés par nom de base (CBZ et PDF ensemble)."""
 directory=book_dir(url);_,slug=core.series_url_and_slug(url)
 if not directory.is_dir():return []
 _,tracked=tracking(slug);groups={}
 for p in sorted(directory.iterdir()):
  if p.is_file() and not p.is_symlink() and p.suffix.lower() in ('.cbz','.pdf'):
   st=p.stat();g=groups.setdefault(p.stem,{'name':p.stem,'files':[],'size':0,'modified':st.st_mtime})
   g['files'].append({'name':p.name,'format':p.suffix[1:].lower(),'size':st.st_size});g['size']+=st.st_size;g['modified']=max(g['modified'],st.st_mtime)
 out=[]
 for stem,g in groups.items():
  m=re.fullmatch(r'chapitre-(\d+)(?:-(\d+))?',stem)
  if m:g.update(kind='chapitre',chapters=[m.group(1).lstrip('0') or '0' if not m.group(2) else f"{m.group(1).lstrip('0') or '0'}.{m.group(2)}"])
  elif stem in tracked:g.update(kind='regroupement',chapters=tracked[stem].get('chapters',[]))
  elif stem.startswith('livre-chapitres-'):g.update(kind='regroupement',chapters=[])
  else:g.update(kind='autre',chapters=[])
  out.append(g)
 return out

def series_row(row):
 d=dict(row);d['chapters']=json.loads(d['chapters']);d['source']=source_name(d['url'])
 try:d['urls']=json.loads(d.pop('chapter_urls','{}') or '{}')
 except ValueError:d['urls']={}
 c=d.get('cover') or ''
 d['cover']=('/api/covers/'+c[6:]) if c.startswith('local:') else (c or None)
 b=list_books(d['url']);d['book_count']=len(b);d['book_size']=sum(x['size'] for x in b);return d

@app.get('/api/search')
def search(q:str):
 if not 2<=len(q.strip())<=100:raise HTTPException(400,'Saisissez au moins deux caractères.')
 data=lookup('search',q.strip())
 data.setdefault('sources',[]);return data
@app.get('/api/series')
def series():
 with db() as c:
  rows=[series_row(x) for x in c.execute('SELECT * FROM series ORDER BY updated DESC')]
  groups={g['id']:g for g in c.execute('SELECT * FROM series_groups')}
 for r in rows:
  r.pop('urls',None);g=groups.get(r.get('group_id'))
  if g:r['group_title']=g['title'];r['group_preferred']=g['preferred']
 return rows
@app.get('/api/series/detail')
def series_detail(url:str):
 """Fiche d'une série déjà enregistrée, sans interroger la source."""
 try:u,_=core.series_url_and_slug(url)
 except ValueError as e:raise HTTPException(400,str(e))
 with db() as c:row=c.execute('SELECT * FROM series WHERE url=?',(u,)).fetchone()
 if not row:raise HTTPException(404,'Série non enregistrée.')
 d=series_row(row);d['states']=chapter_states(u,d['chapters']);d['books']=list_books(u);return d
def save_series(url,slug,title_in,data):
 """Enregistre une liste de chapitres, sans jamais remplacer une liste existante par une liste vide ou incomplète."""
 chapters=data.get('chapters') or []
 if not chapters:raise ValueError('La source a renvoyé une liste vide ; la liste précédente est conservée.')
 cover=cache_cover(url,data.get('cover'))
 with db() as c:
  old=c.execute('SELECT title,chapters FROM series WHERE url=?',(url,)).fetchone()
  before=len(json.loads(old['chapters'])) if old else 0
  if before>=10 and len(chapters)<0.8*before:
   raise ValueError(f'La nouvelle liste semble incomplète ({len(chapters)} chapitres au lieu de {before}) ; la liste précédente est conservée.')
  # Un titre choisi (recherche, saisie) ou lu sur la page est conservé ; un titre jamais choisi, reconstruit à partir de
  # l'adresse par une ancienne version, est remplacé par le titre de la page (ou, à défaut, par un repli plus propre).
  auto=bool(old) and old['title'] in (legacy_slug_title(slug),slug_title(slug))
  if clean_title(title_in):title=clean_title(title_in)
  elif old and not auto:title=old['title']
  else:title=clean_title(data.get('title')) or (slug_title(slug) if auto or not old else old['title'])
  urls=data.get('urls') or None
  c.execute('INSERT INTO series(url,slug,title,chapters,updated,cover,chapter_urls) VALUES(?,?,?,?,?,?,?) ON CONFLICT(url) DO UPDATE SET chapters=excluded.chapters,updated=excluded.updated,title=excluded.title,cover=COALESCE(excluded.cover,series.cover),chapter_urls=CASE WHEN ?=\'{}\' THEN series.chapter_urls ELSE excluded.chapter_urls END',(url,slug,title,json.dumps(chapters),time.time(),cover,json.dumps(urls or {}),json.dumps(urls or {})))

@app.post('/api/series')
def add(body:Series):
 """Actualisation synchrone (conservée) ; l'interface utilise /api/series/refresh."""
 try:url,slug=core.series_url_and_slug(body.url)
 except ValueError as e:raise HTTPException(400,str(e))
 data=lookup('chapters',url)
 try:save_series(url,slug,body.title,data)
 except ValueError as e:raise HTTPException(409,str(e))
 return series_detail(url)

# --- Actualisation asynchrone : états intermédiaires, annulation, réessai limité ---
LOOKUP=Path(os.environ['MANGA_LOOKUP']) if os.environ.get('MANGA_LOOKUP') else None  # None : module rayon.browser.worker
REFRESH={};FAILS={};rlock=threading.Lock();TOTAL_TIMEOUT=240
def cooldown(url):
 """Secondes à patienter avant un nouvel essai après des échecs (sources qui l'imposent)."""
 n,last=FAILS.get(url,(0,0))
 src=sources.for_url(url)
 if not (src and src.failure_cooldown) or not n:return 0
 return max(0,int((30 if n<3 else 300)-(time.time()-last)))
def refresh_view(st):
 now=time.time();elapsed=int((st['ended'] or now)-st['started']);ph=st['progress'].get('phase')
 msg={'challenge':f'Vérification de sécurité en cours — {elapsed} seconde{"s" if elapsed>1 else ""} écoulée{"s" if elapsed>1 else ""}','pages':f"Chargement des chapitres… ({st['progress'].get('found',0)} trouvés)"}.get(ph)
 if not msg:msg='Ouverture de la série…' if ph in (None,'open') else 'Chargement des chapitres…'
 if st['status']=='running' and ph=='loading':msg=f'Chargement des chapitres… {elapsed} seconde{"s" if elapsed>1 else ""} écoulée{"s" if elapsed>1 else ""}'
 return {'id':st['id'],'url':st['url'],'status':st['status'],'phase':ph,'message':msg if st['status']=='running' else '','elapsed':elapsed,'error':st['error'],
  'retry_after':cooldown(st['url']) if st['status']=='error' else 0,'failures':FAILS.get(st['url'],(0,0))[0]}
def run_refresh(st):
 url=st['url']
 try:
  proc=subprocess.Popen([sys.executable,'-u',*(['-m','rayon.browser.worker'] if LOOKUP is None else [str(LOOKUP)]),'chapters',url],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,cwd=ROOT,env=child_env(),start_new_session=True)
  st['proc']=proc
  if st['cancelled']:stop_proc(proc)
  watchdog=threading.Timer(TOTAL_TIMEOUT,lambda:(st.update(timeout=True),stop_proc(proc)));watchdog.start()
  result=None
  try:
   for line in proc.stdout:
    if line.startswith('PROGRESS:'):
     try:st['progress']=json.loads(line[9:])
     except ValueError:pass
    elif line.startswith('RESULT:'):
     try:result=json.loads(line[7:])
     except ValueError:pass
   proc.wait()
  finally:watchdog.cancel()
  if st['cancelled']:return
  if st.get('timeout'):raise RuntimeError(f'La source n’a pas répondu en {TOTAL_TIMEOUT} secondes.')
  if result is None:raise RuntimeError('La source ne répond pas ou le navigateur hors écran a échoué.')
  if result.get('error'):raise RuntimeError(result['error'])
  _,slug=core.series_url_and_slug(url)
  save_series(url,slug,st['title'],result)
  FAILS.pop(url,None);st['status']='done'
 except Exception as e:
  if not st['cancelled']:
   st['status']='error';st['error']=str(e)
   n,_=FAILS.get(url,(0,0));FAILS[url]=(n+1,time.time())
 finally:
  st['ended']=time.time();st['alive']=False
def stop_proc(proc):
 """Arrêt propre (SIGTERM : le navigateur est fermé par le script), puis forcé après 8 s."""
 try:proc.terminate()
 except OSError:return
 def force():
  try:proc.wait(timeout=8)
  except subprocess.TimeoutExpired:
   try:os.killpg(proc.pid,signal.SIGKILL)
   except OSError:pass
 threading.Thread(target=force,daemon=True).start()
@app.post('/api/series/refresh')
def refresh_start(body:Series):
 try:url,_=core.series_url_and_slug(body.url)
 except ValueError as e:raise HTTPException(400,str(e))
 with rlock:
  for old in [k for k,v in REFRESH.items() if not v['alive'] and time.time()-(v['ended'] or 0)>3600]:REFRESH.pop(old)
  running=next((v for v in REFRESH.values() if v['alive']),None)
  if running:
   if running['url']==url and not running['cancelled']:return refresh_view(running)
   raise HTTPException(409,'Une actualisation est déjà en cours ; annulez-la ou attendez sa fin.')
  wait=cooldown(url)
  if wait:raise HTTPException(429,f'Plusieurs essais ont échoué : patientez {wait} secondes avant de réessayer.')
  rid=max(REFRESH,default=0)+1
  st=REFRESH[rid]={'id':rid,'url':url,'title':body.title,'status':'running','progress':{},'error':None,'started':time.time(),'ended':None,'cancelled':False,'alive':True,'proc':None}
  threading.Thread(target=run_refresh,args=(st,),daemon=True).start()
 return refresh_view(st)
@app.get('/api/series/refresh/{rid}')
def refresh_state(rid:int):
 st=REFRESH.get(rid)
 if not st:raise HTTPException(404,'Actualisation introuvable.')
 return refresh_view(st)
@app.post('/api/series/refresh/{rid}/cancel')
def refresh_cancel(rid:int):
 st=REFRESH.get(rid)
 if not st:raise HTTPException(404,'Actualisation introuvable.')
 if st['status']=='running':
  st['cancelled']=True;st['status']='cancelled';st['ended']=time.time()
  if st['proc']:stop_proc(st['proc'])
 return refresh_view(st)
@app.post('/api/jobs')
def add_job(b:Job):
 if b.format not in ('cbz','pdf','les-deux') or b.lecture not in ('manga','webtoon') or b.grouping not in ('chapitre','ensemble','lots') or (b.grouping=='lots' and (b.size is None or not 1<=b.size<=1000)):
  raise HTTPException(400,'Options invalides.')
 if any(not re.fullmatch(r'\d+(?:\.\d+)?',x) for x in b.chapters+b.redo):raise HTTPException(400,'Numéro de chapitre invalide.')
 if b.group is not None:return add_group_jobs(b)
 if not b.url:raise HTTPException(400,'Indiquez une série ou un groupe.')
 try:url,_=core.series_url_and_slug(b.url)
 except ValueError as e:raise HTTPException(400,str(e))
 with db() as c:
  row=c.execute('SELECT chapters FROM series WHERE url=?',(url,)).fetchone()
  if not row or not set(b.chapters).issubset(set(json.loads(row['chapters']))):raise HTTPException(400,'Actualisez la liste des chapitres avant de télécharger.')
  chapters=sorted(dict.fromkeys(b.chapters),key=num)
  cur=c.execute('INSERT INTO jobs(url,selection,format,lecture,grouping,size,status,created) VALUES(?,?,?,?,?,?,?,?)',(url,','.join(chapters),b.format,b.lecture,b.grouping,b.size if b.grouping=='lots' else None,'en attente',time.time()));job=cur.lastrowid
 q.put(job);return {'id':job}
def plan_group_download(gid,chapters,prefer,redo):
 """Répartit les chapitres entre les sources d'un groupe : source préférée d'abord, repli sur l'autre.
 Un chapitre déjà téléchargé (quelle que soit la source) est ignoré, sauf s'il est demandé en `redo` : il est alors
 pris sur une source qui ne l'a pas encore. Un chapitre déjà dans une tâche active est toujours ignoré."""
 d=group_detail(gid)
 lists={m['url']:set(m['chapter_list']) for m in d['members']};src={m['url']:m['source'] for m in d['members']}
 if prefer is not None and prefer not in lists:raise HTTPException(400,'Cette source ne fait pas partie du groupe.')
 first=prefer or d['preferred'];order=[first]+[u for u in lists if u!=first]
 union=set(d['chapters']);redo=set(redo);plan={};skipped=[]
 for ch in sorted(set(chapters),key=num):
  if ch not in union:raise HTTPException(400,'Actualisez la liste des chapitres avant de télécharger.')
  st=d['states'][ch];cands=[u for u in order if ch in lists[u]]
  if st['state'] in ('en-cours','en-attente'):skipped.append({'chapter':ch,'reason':'déjà dans une tâche active'});continue
  if st['state']=='telecharge':
   if ch not in redo:skipped.append({'chapter':ch,'reason':f"déjà téléchargé ({st['source']})"});continue
   cands=[u for u in cands if st['per_source'].get(src[u])!='telecharge']
   if not cands:skipped.append({'chapter':ch,'reason':'déjà téléchargé, aucune autre source'});continue
  plan.setdefault(cands[0],[]).append(ch)
 return plan,skipped,order
def add_group_jobs(b):
 plan,skipped,order=plan_group_download(b.group,b.chapters,canon(b.prefer) if b.prefer else None,b.redo)
 if not plan:raise HTTPException(409,'Rien à télécharger : les chapitres sélectionnés sont déjà téléchargés ou dans une tâche active.')
 batch=os.urandom(4).hex();ids=[]
 with db() as c:
  for u in order:  # un job par source ; les jobs d'un même lot partagent `batch`
   if u in plan:ids.append(c.execute('INSERT INTO jobs(url,selection,format,lecture,grouping,size,status,created,batch) VALUES(?,?,?,?,?,?,?,?,?)',(u,','.join(sorted(plan[u],key=num)),b.format,b.lecture,b.grouping,b.size if b.grouping=='lots' else None,'en attente',time.time(),batch)).lastrowid)
 for i in ids:q.put(i)
 return {'id':ids[0],'ids':ids,'batch':batch,'plan':{u:sorted(plan[u],key=num) for u in order if u in plan},'skipped':skipped}
def job_view(x):
 d=dict(x);d['source']=source_name(d['url']);d['chapter_count']=len(d['selection'].split(','))
 try:d['progress']=json.loads(d['progress']) if d['progress'] else {}
 except ValueError:d['progress']={}
 return d
@app.get('/api/jobs')
def jobs():
 with db() as c:
  titles={r['url']:r['title'] for r in c.execute('SELECT url,title FROM series')}
  out=[job_view(x) for x in c.execute('SELECT * FROM jobs ORDER BY id DESC LIMIT 100')]
 for d in out:d['title']=titles.get(d['url']) or d['url']
 return out
@app.post('/api/jobs/{job}/cancel')
def cancel(job:int):
 with db() as c:
  cur=c.execute("UPDATE jobs SET status='annulé' WHERE id=? AND status IN ('en attente','en cours')",(job,))
  if not cur.rowcount:raise HTTPException(404,'Tâche non active.')
 with lock:
  if job in processes:os.killpg(processes[job].pid,signal.SIGTERM)
 return {'status':'annulé'}
@app.post('/api/jobs/{job}/retry')
def retry(job:int):
 """Relance une tâche interrompue, annulée ou en erreur : nouvelle tâche, mêmes options.
 Les images déjà enregistrées sont reprises par le script."""
 with db() as c:
  row=c.execute('SELECT * FROM jobs WHERE id=?',(job,)).fetchone()
  if not row:raise HTTPException(404,'Tâche introuvable.')
  if row['status'] not in ('interrompu','annulé','erreur'):raise HTTPException(409,'Cette tâche ne peut pas être relancée.')
  cur=c.execute('INSERT INTO jobs(url,selection,format,lecture,grouping,size,status,created) VALUES(?,?,?,?,?,?,?,?)',(row['url'],row['selection'],row['format'],row['lecture'],row['grouping'],row['size'],'en attente',time.time()));new=cur.lastrowid
 q.put(new);return {'id':new}
@app.get('/api/books')
def books(url:str):
 return list_books(url)
@app.get('/api/books/download')
def book_download(url:str,name:str,inline:bool=False):
 if Path(name).name!=name or Path(name).suffix.lower() not in ('.cbz','.pdf'):raise HTTPException(400,'Nom de fichier invalide.')
 directory=book_dir(url);p=directory/name
 if p.is_symlink() or not p.is_file():raise HTTPException(404,'Livre introuvable.')
 if inline and p.suffix.lower()=='.pdf':return FileResponse(p,media_type='application/pdf',content_disposition_type='inline',filename=name)
 return FileResponse(p,filename=name)
@app.get('/api/covers/{name}')
def cover_file(name:str):
 if not re.fullmatch(r'[0-9a-f]{16}\.(?:jpg|png|webp|gif|avif)',name):raise HTTPException(404,'Couverture introuvable.')
 p=COVERS/name
 if p.is_symlink() or not p.is_file():raise HTTPException(404,'Couverture introuvable.')
 return FileResponse(p,media_type=MIME['.'+name.rsplit('.',1)[1]],headers={'Cache-Control':'private, max-age=86400'})

# --- Visionneuse -----------------------------------------------------------
def images_dir(url):
 _,slug=core.series_url_and_slug(url)
 return sources.for_slug(slug).images_dir(slug)
def natural(name):return [int(t) if t.isdigit() else t for t in re.split(r'(\d+)',name)]
def cbz_info(path):
 with zipfile.ZipFile(path) as z:
  names=sorted((i.filename for i in z.infolist() if not i.is_dir() and Path(i.filename).suffix.lower() in IMG_EXT),key=natural)
  rtl=False;marks=[]
  if 'ComicInfo.xml' in z.namelist() and z.getinfo('ComicInfo.xml').file_size<1_000_000:
   try:
    root=ET.fromstring(z.read('ComicInfo.xml'));rtl=(root.findtext('Manga') or '')=='YesAndRightToLeft'
    marks=[{'page':int(x.get('Image')),'title':x.get('Bookmark')} for x in root.iter('Page') if x.get('Bookmark') and (x.get('Image') or '').isdigit()]
   except ET.ParseError:pass
 return names,rtl,marks
PREVIEW={}
def preview_pages(url,chapter):
 """Adresses d'images d'un chapitre non téléchargé (Mangas Origines seulement)."""
 src=source_of(url)
 if not src.can_preview:raise HTTPException(501,f"L'aperçu n'est pas disponible pour {src.name} : ouvrez le chapitre sur le site source.")
 with db() as c:row=c.execute('SELECT chapter_urls FROM series WHERE url=?',(url,)).fetchone()
 page=(json.loads(row['chapter_urls'] or '{}') if row else {}).get(chapter)
 if not page:raise HTTPException(404,'Adresse du chapitre inconnue : actualisez la liste des chapitres.')
 hit=PREVIEW.get((url,chapter))
 if hit and time.time()-hit[0]<900:return page,hit[1]
 try:
  images=src.preview_images(page)
 except RuntimeError as e:raise HTTPException(502,str(e))
 if not images:raise HTTPException(502,'Aucune image trouvée sur la page du chapitre.')
 if len(PREVIEW)>20:PREVIEW.clear()
 PREVIEW[(url,chapter)]=(time.time(),images);return page,images
def reader_target(url,kind,name):
 try:u,_=core.series_url_and_slug(url)
 except ValueError as e:raise HTTPException(400,str(e))
 if kind=='book':
  if not re.fullmatch(r'[\w.-]{1,200}',name):raise HTTPException(400,'Nom invalide.')
  return u,kind,name
 if kind in ('images','preview') and re.fullmatch(r'\d+(?:\.\d+)?',name):return u,kind,name
 raise HTTPException(400,'Paramètres invalides.')
@app.get('/api/reader/info')
def reader_info(url:str,kind:str,name:str):
 u,kind,name=reader_target(url,kind,name);out={'kind':kind,'name':name,'pages':0,'rtl':False,'bookmarks':[],'pdf':None,'partial':False,'source_url':None}
 if kind=='book':
  d=book_dir(u);cbz,pdf=d/f'{name}.cbz',d/f'{name}.pdf'
  if pdf.is_file() and not pdf.is_symlink():out['pdf']='/api/books/download?'+urlencode({'url':u,'name':pdf.name,'inline':'true'})
  if cbz.is_file() and not cbz.is_symlink():
   try:names,out['rtl'],out['bookmarks']=cbz_info(cbz);out['pages']=len(names)
   except (zipfile.BadZipFile,OSError):raise HTTPException(500,'Ce fichier CBZ est illisible.')
  elif not out['pdf']:raise HTTPException(404,'Livre introuvable.')
 elif kind=='images':
  d=images_dir(u)/core.chapter_label(Decimal(name))
  if not d.is_dir():raise HTTPException(404,'Images du chapitre introuvables.')
  out['pages']=len([p for p in d.iterdir() if p.suffix.lower() in IMG_EXT and p.is_file() and not p.is_symlink()]);out['partial']=True
 else:
  page,imgs=preview_pages(u,name);out['pages']=len(imgs);out['source_url']=page
 if kind!='preview':
  with db() as c:row=c.execute('SELECT chapter_urls FROM series WHERE url=?',(u,)).fetchone()
  if row and kind=='images':out['source_url']=json.loads(row['chapter_urls'] or '{}').get(name)
 return out
@app.get('/api/reader/page')
def reader_page(url:str,kind:str,name:str,i:int):
 u,kind,name=reader_target(url,kind,name)
 if i<0:raise HTTPException(404,'Page introuvable.')
 hdr={'Cache-Control':'private, max-age=600'}
 if kind=='book':
  p=book_dir(u)/f'{name}.cbz'
  if p.is_symlink() or not p.is_file():raise HTTPException(404,'Livre introuvable.')
  try:
   names,_,_=cbz_info(p)
   if i>=len(names):raise HTTPException(404,'Page introuvable.')
   with zipfile.ZipFile(p) as z:
    if z.getinfo(names[i]).file_size>60_000_000:raise HTTPException(413,'Image trop volumineuse.')
    data=z.read(names[i])
  except (zipfile.BadZipFile,OSError,KeyError):raise HTTPException(500,'Ce fichier CBZ est illisible.')
  return Response(data,media_type=MIME.get(Path(names[i]).suffix.lower(),'application/octet-stream'),headers=hdr)
 if kind=='images':
  d=images_dir(u)/core.chapter_label(Decimal(name))
  files=sorted((x for x in d.iterdir() if x.suffix.lower() in IMG_EXT and x.is_file() and not x.is_symlink()),key=lambda x:natural(x.name)) if d.is_dir() else []
  if i>=len(files):raise HTTPException(404,'Page introuvable.')
  return FileResponse(files[i],media_type=MIME[files[i].suffix.lower()],headers=hdr)
 page,imgs=preview_pages(u,name)
 if i>=len(imgs):raise HTTPException(404,'Page introuvable.')
 try:data,_=core.fetch(imgs[i],referer=page)
 except RuntimeError as e:raise HTTPException(502,str(e))
 ext=core.image_extension(data)
 if not ext:raise HTTPException(502,"La source n'a pas renvoyé une image.")
 return Response(data,media_type=MIME[ext],headers=hdr)
# ---- Groupes : une même série présente sur plusieurs sources (liaison, pas fusion)
# Chaque fiche garde son URL, ses chapitres, ses fichiers et ses jobs ; le groupe ne fait que les relier.
class GroupIn(BaseModel):
 urls:list[str]=Field(min_length=2,max_length=20);title:str|None=Field(default=None,max_length=200)
class Preferred(BaseModel):
 url:str
class Member(BaseModel):
 url:str
def canon(url):
 try:return core.series_url_and_slug(url)[0]
 except ValueError as e:raise HTTPException(400,str(e))
@app.post('/api/groups')
def create_group(b:GroupIn):
 """Relie 2 fiches ou plus, au plus une par source."""
 urls=[canon(u) for u in b.urls]
 if len(set(urls))!=len(urls):raise HTTPException(400,'Choisissez des fiches différentes.')
 with db() as c:
  rows=[c.execute('SELECT url,title,group_id FROM series WHERE url=?',(u,)).fetchone() for u in urls]
  if not all(rows):raise HTTPException(404,'Une des séries n’est pas enregistrée.')
  names=[source_name(u) for u in urls]
  if len(set(names))!=len(names):raise HTTPException(409,'Deux fiches viennent de la même source.')
  if any(r['group_id'] for r in rows):raise HTTPException(409,'Une de ces fiches fait déjà partie d’un groupe.')
  gid=c.execute('INSERT INTO series_groups(title,preferred,created) VALUES(?,?,?)',(clean_title(b.title) or rows[0]['title'],urls[0],time.time())).lastrowid
  c.execute(f"UPDATE series SET group_id=? WHERE url IN ({','.join('?'*len(urls))})",(gid,*urls))
 return {'id':gid}
@app.post('/api/groups/{gid}/members')
def add_member(gid:int,b:Member):
 """Ajoute une fiche (d'une source encore absente du groupe) à un groupe existant."""
 u=canon(b.url)
 with db() as c:
  if not c.execute('SELECT 1 FROM series_groups WHERE id=?',(gid,)).fetchone():raise HTTPException(404,'Groupe introuvable.')
  row=c.execute('SELECT group_id FROM series WHERE url=?',(u,)).fetchone()
  if not row:raise HTTPException(404,'Cette série n’est pas enregistrée.')
  if row['group_id']:raise HTTPException(409,'Cette fiche fait déjà partie d’un groupe.')
  if source_name(u) in {source_name(r['url']) for r in c.execute('SELECT url FROM series WHERE group_id=?',(gid,))}:raise HTTPException(409,'Le groupe contient déjà une fiche de cette source.')
  c.execute('UPDATE series SET group_id=? WHERE url=?',(gid,u))
 return {'ok':True}
@app.delete('/api/groups/{gid}/members')
def remove_member(gid:int,url:str):
 """Retire une fiche d'un groupe de 3 fiches ou plus (à deux, on dissocie le groupe). Rien n'est supprimé."""
 u=canon(url)
 with db() as c:
  if not c.execute('SELECT 1 FROM series_groups WHERE id=?',(gid,)).fetchone():raise HTTPException(404,'Groupe introuvable.')
  urls=[r['url'] for r in c.execute('SELECT url FROM series WHERE group_id=?',(gid,))]
  if u not in urls:raise HTTPException(400,'Cette fiche ne fait pas partie du groupe.')
  if len(urls)<=2:raise HTTPException(409,'Un groupe garde au moins deux fiches : dissociez-le plutôt.')
  c.execute('UPDATE series SET group_id=NULL WHERE url=?',(u,))
  c.execute('UPDATE series_groups SET preferred=? WHERE id=? AND preferred=?',(next(x for x in urls if x!=u),gid,u))
 return {'ok':True}
@app.delete('/api/groups/{gid}')
def delete_group(gid:int):
 """Dissocie les fiches : ni les fiches, ni les fichiers, ni les tâches ne sont touchés."""
 with db() as c:
  if not c.execute('SELECT 1 FROM series_groups WHERE id=?',(gid,)).fetchone():raise HTTPException(404,'Groupe introuvable.')
  c.execute('UPDATE series SET group_id=NULL WHERE group_id=?',(gid,));c.execute('DELETE FROM series_groups WHERE id=?',(gid,))
 return {'ok':True}
@app.post('/api/groups/{gid}/preferred')
def set_preferred(gid:int,b:Preferred):
 u=canon(b.url)
 with db() as c:
  if not c.execute('SELECT 1 FROM series WHERE url=? AND group_id=?',(u,gid)).fetchone():raise HTTPException(400,'Cette fiche ne fait pas partie du groupe.')
  c.execute('UPDATE series_groups SET preferred=? WHERE id=?',(u,gid))
 return {'ok':True}
STATE_RANK=['telecharge','en-cours','en-attente','incertain','erreur','interrompu','aucun']
@app.get('/api/group/detail')
def group_detail(id:int):
 """Fiche unifiée : même forme que /api/series/detail (chapitres = union, états agrégés, livres de tous les membres)."""
 with db() as c:
  g=c.execute('SELECT * FROM series_groups WHERE id=?',(id,)).fetchone()
  if not g:raise HTTPException(404,'Groupe introuvable.')
  urls=[r['url'] for r in c.execute('SELECT url FROM series WHERE group_id=? ORDER BY url',(id,))]
 members=[series_detail(u) for u in urls]
 if not members:raise HTTPException(404,'Groupe vide.')
 pref=g['preferred'] if g['preferred'] in urls else members[0]['url']
 members.sort(key=lambda m:m['url']!=pref)  # source préférée en premier
 chapters=sorted({ch for m in members for ch in m['chapters']},key=num)
 states={};by_source={};chapter_urls={}
 for ch in chapters:
  per={};owners=[]
  for m in members:
   if ch not in m['chapters']:continue
   st=m['states'].get(ch) or {'state':'aucun','formats':[],'note':'','book':None}
   per[m['source']]=st['state'];owners.append((STATE_RANK.index(st['state']) if st['state'] in STATE_RANK else len(STATE_RANK),len(owners),m,st))
   by_source.setdefault(ch,{})[m['source']]={'url':m['url'],'chapter_url':m['urls'].get(ch)}
   if ch not in chapter_urls and m['urls'].get(ch):chapter_urls[ch]=m['urls'][ch]
  _,_,m,st=min(owners,key=lambda x:(x[0],x[1]))  # meilleur état ; à égalité, la source préférée (déjà en tête)
  states[ch]={**st,'owner_url':m['url'],'source':m['source'],'per_source':per}
 books=[{**b,'url':m['url'],'source':m['source']} for m in members for b in m['books']]
 first=members[0]
 return {'group':True,'id':id,'title':clean_title(g['title']) or first['title'],'url':first['url'],'preferred':pref,
  'source':' + '.join(m['source'] for m in members),'cover':next((m['cover'] for m in members if m.get('cover')),None),
  'chapters':chapters,'urls':chapter_urls,'by_source':by_source,'states':states,'books':books,
  'book_count':len(books),'book_size':sum(b['size'] for b in books),'updated':max((m['updated'] or 0) for m in members),
  'members':[{'url':m['url'],'source':m['source'],'title':m['title'],'chapters':len(m['chapters']),'chapter_list':m['chapters'],'updated':m['updated']} for m in members]}

# ---- Recherche : sources indépendantes, navigateur persistant pour celles qui en ont besoin, cache court
class BrowserWorker:
 """Un sous-processus `rayon.browser.worker serve <source>` par source à navigateur : le navigateur reste chaud entre deux recherches
 (la vérification Cloudflare n'est passée qu'une fois) et se ferme seul après une période d'inactivité."""
 def __init__(s,source):s.source=source;s.p=None;s.lines=queue.Queue();s.lock=threading.Lock();s.n=0;s.last=0.0
 @staticmethod
 def _reader(p,out):
  for line in p.stdout:
   if line.startswith('RESULT:'):
    try:out.put(json.loads(line[7:]))
    except ValueError:pass
  out.put(None)
 def _start(s):
  s.p=subprocess.Popen([sys.executable,'-u','-m','rayon.browser.worker','serve',s.source.id],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,text=True,cwd=ROOT,env=child_env(),start_new_session=True)
  s.lines=queue.Queue();threading.Thread(target=s._reader,args=(s.p,s.lines),daemon=True).start()
 def _kill(s):
  p,s.p=s.p,None
  if p:stop_proc(p)
 def call(s,cmd,q='',timeout=75):
  with s.lock:
   if not s.p or s.p.poll() is not None:s._start()
   s.n+=1;rid=s.n
   try:s.p.stdin.write(json.dumps({'id':rid,'cmd':cmd,'q':q})+'\n');s.p.stdin.flush()
   except OSError:s._kill();raise RuntimeError('Le navigateur de recherche ne répond pas.')
   end=time.monotonic()+timeout
   while True:
    try:r=s.lines.get(timeout=max(.1,end-time.monotonic()))
    except queue.Empty:s._kill();raise RuntimeError(f'{s.source.name} n’a pas répondu à temps.')
    if r is None:s.p=None;raise RuntimeError('Le navigateur de recherche s’est arrêté.')
    if r.get('id')==rid:break  # ignore le message « prêt » et toute réponse périmée
   s.last=time.monotonic()
   if r.get('error'):raise RuntimeError(r['error'])
   return r['results']
 def warm(s):
  if s.lock.locked() or (s.p and s.p.poll() is None and time.monotonic()-s.last<120):return
  try:s.call('warm',timeout=60)
  except Exception:pass
WORKERS={x.id:BrowserWorker(x) for x in sources.all() if x.needs_browser}
SEARCH_CACHE={};SEARCH_TTL=300;cache_lock=threading.Lock()
def search_source(source,q,fresh=False):
 key=(source,q.casefold());now=time.monotonic()
 with cache_lock:hit=SEARCH_CACHE.get(key)
 if hit and not fresh and now-hit[0]<SEARCH_TTL:return hit[1],True
 src=sources.by_id(source)
 results=WORKERS[source].call('search',q) if source in WORKERS else src.search(q)
 with cache_lock:
  SEARCH_CACHE[key]=(time.monotonic(),results)
  for k in sorted(SEARCH_CACHE,key=lambda k:SEARCH_CACHE[k][0])[:max(0,len(SEARCH_CACHE)-200)]:SEARCH_CACHE.pop(k,None)
 return results,False
@app.get('/api/sources')
def list_sources():
 """Sources disponibles : l'interface construit colonnes de recherche, pastilles et aperçus à partir de cette liste."""
 return [{'id':x.id,'name':x.name,'short':x.short or x.name,'needs_browser':x.needs_browser,'can_preview':x.can_preview} for x in sources.all()]
@app.get('/api/search/{source}')
def search_one(source:str,q:str,fresh:bool=False):
 """Une source à la fois : l'interface affiche chaque colonne dès qu'elle est prête."""
 src=sources.by_id(source)
 if src is None:raise HTTPException(404,'Source inconnue.')
 if not 2<=len(q.strip())<=100:raise HTTPException(400,'Saisissez au moins deux caractères.')
 t=time.monotonic()
 try:results,cached=search_source(source,q.strip(),fresh)
 except Exception as e:return {'name':src.name,'ok':False,'count':0,'results':[],'error':str(e),'cached':False,'ms':int((time.monotonic()-t)*1000)}
 return {'name':src.name,'ok':True,'count':len(results),'results':results,'error':None,'cached':cached,'ms':int((time.monotonic()-t)*1000)}
@app.post('/api/search/warmup')
def search_warmup():
 """Préchauffe les navigateurs des sources qui en ont besoin pendant que l'utilisateur saisit sa recherche."""
 for w in WORKERS.values():threading.Thread(target=w.warm,daemon=True).start()
 return {'ok':True}

# ---- État de l'interface (progression de lecture, chapitres lus, nouveautés, préréglages, réglages)
NUM_RE=r'\d+(?:\.\d+)?'
SETTINGS={'theme':('auto','light','dark'),'sort':('recent','az','unread','chapters'),'mode':('scroll','page','page-rtl')}
class Progress(BaseModel):
 url:str=Field(max_length=2000);kind:str;name:str=Field(max_length=300);chapter:str|None=Field(default=None,pattern=NUM_RE);title:str|None=Field(default=None,max_length=300);page:int=Field(default=0,ge=0,le=100000)
class SeenItems(BaseModel):
 items:dict[str,int]=Field(max_length=2000)
class Prefs(BaseModel):
 url:str=Field(max_length=2000);lecture:str;format:str;grouping:str;size:int=Field(default=10,ge=1,le=1000)
class Setting(BaseModel):
 key:str;value:str
def check_progress(b):
 if b.kind not in ('book','images','preview'):raise ValueError('Type de lecture invalide.')
def check_prefs(b):
 if b.format not in ('cbz','pdf','les-deux') or b.lecture not in ('manga','webtoon') or b.grouping not in ('chapitre','ensemble','lots'):raise ValueError('Réglages invalides.')
def put_progress(c,b,ts=None):
 c.execute('INSERT INTO reading(url,kind,name,chapter,title,page,updated) VALUES(?,?,?,?,?,?,?) ON CONFLICT(url) DO UPDATE SET kind=excluded.kind,name=excluded.name,chapter=excluded.chapter,title=excluded.title,page=excluded.page,updated=excluded.updated',(b.url,b.kind,b.name,b.chapter,b.title,b.page,ts or time.time()))
 if b.chapter:c.execute('INSERT OR IGNORE INTO read_chapters(url,chapter) VALUES(?,?)',(b.url,b.chapter))
def put_prefs(c,b):
 for u in (b.url,'*'):c.execute('INSERT INTO prefs(url,lecture,format,grouping,size) VALUES(?,?,?,?,?) ON CONFLICT(url) DO UPDATE SET lecture=excluded.lecture,format=excluded.format,grouping=excluded.grouping,size=excluded.size',(u,b.lecture,b.format,b.grouping,b.size))
def state_view():
 with db() as c:
  read={}
  for r in c.execute('SELECT url,chapter FROM read_chapters'):read.setdefault(r['url'],{})[r['chapter']]=1
  return {'progress':{r['url']:{'kind':r['kind'],'name':r['name'],'chapter':r['chapter'],'title':r['title'],'page':r['page'],'ts':int(r['updated']*1000)} for r in c.execute('SELECT * FROM reading')},
   'read':read,'seen':{r['url']:r['count'] for r in c.execute('SELECT url,count FROM seen')},
   'prefs':{r['url']:{'lecture':r['lecture'],'format':r['format'],'grouping':r['grouping'],'size':r['size']} for r in c.execute('SELECT * FROM prefs')},
   'settings':{r['key']:r['value'] for r in c.execute('SELECT key,value FROM settings') if r['key'] in SETTINGS}}
@app.get('/api/state')
def get_state():return state_view()
@app.post('/api/state/progress')
def set_progress(b:Progress):
 try:check_progress(b)
 except ValueError as e:raise HTTPException(400,str(e))
 with db() as c:put_progress(c,b)
 return {'ok':True}
@app.post('/api/state/seen')
def set_seen(b:SeenItems):
 if any(n<0 or n>100000 for n in b.items.values()):raise HTTPException(400,'Valeur invalide.')
 with db() as c:c.executemany('INSERT INTO seen(url,count) VALUES(?,?) ON CONFLICT(url) DO UPDATE SET count=excluded.count',list(b.items.items()))
 return {'ok':True}
@app.post('/api/state/prefs')
def set_prefs(b:Prefs):
 try:check_prefs(b)
 except ValueError as e:raise HTTPException(400,str(e))
 with db() as c:put_prefs(c,b)
 return {'ok':True}
@app.post('/api/state/settings')
def set_setting(b:Setting):
 if b.key not in SETTINGS or b.value not in SETTINGS[b.key]:raise HTTPException(400,'Réglage invalide.')
 with db() as c:c.execute('INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(b.key,b.value))
 return {'ok':True}
@app.post('/api/state/import')
def import_state(b:dict):
 """Migration unique des anciennes données du navigateur ; ne remplace jamais ce que la base contient déjà."""
 n=0
 with db() as c:
  for url,v in (b.get('progress') or {}).items():
   try:
    p=Progress(url=url,kind=v.get('kind'),name=v.get('name'),chapter=v.get('chapter'),title=v.get('title'),page=v.get('page') or 0);check_progress(p)
    if not c.execute('SELECT 1 FROM reading WHERE url=?',(url,)).fetchone():put_progress(c,p,(v.get('ts') or time.time()*1000)/1000);n+=1
   except (ValueError,AttributeError,TypeError):continue
  for url,chs in (b.get('read') or {}).items():
   for ch in (chs or {}) if isinstance(chs,dict) else ():
    if isinstance(ch,str) and re.fullmatch(NUM_RE,ch) and isinstance(url,str) and len(url)<=2000:c.execute('INSERT OR IGNORE INTO read_chapters(url,chapter) VALUES(?,?)',(url,ch))
  for url,cnt in (b.get('seen') or {}).items():
   if isinstance(cnt,int) and 0<=cnt<=100000 and isinstance(url,str) and len(url)<=2000:c.execute('INSERT OR IGNORE INTO seen(url,count) VALUES(?,?)',(url,cnt))
  for url,v in (b.get('prefs') or {}).items():
   try:
    p=Prefs(url=url,lecture=v.get('lecture'),format=v.get('format'),grouping=v.get('grouping'),size=v.get('size') or 10);check_prefs(p)
    c.execute('INSERT OR IGNORE INTO prefs(url,lecture,format,grouping,size) VALUES(?,?,?,?,?)',(url,p.lecture,p.format,p.grouping,p.size))
   except (ValueError,AttributeError,TypeError):continue
  for k,v in (b.get('settings') or {}).items():
   if k in SETTINGS and v in SETTINGS[k]:c.execute('INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)',(k,v))
 return {'ok':True,'progress':n}

app.mount('/',StaticFiles(directory=ROOT/'web',html=True),name='static')
