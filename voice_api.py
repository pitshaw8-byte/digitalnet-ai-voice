from contextlib import ExitStack
from html import escape
import asyncio, hashlib, hmac, json, os, re, secrets, shutil, sqlite3, time, unicodedata
import logging
from pathlib import Path
from aiohttp import web
from collections import defaultdict

DEFAULT_ORIGIN = 'http://localhost:8080'
ORIGIN = os.environ.get('DN_ORIGIN', DEFAULT_ORIGIN).rstrip('/')
if not re.fullmatch(r'https?://[A-Za-z0-9.-]+(?::[0-9]{1,5})?', ORIGIN):
    raise ValueError('Set DN_ORIGIN to an HTTP(S) origin without a path')
BASE = ORIGIN + '/api/v1'

def public_document(name):
    return Path(name).read_text(encoding='utf8').replace(DEFAULT_ORIGIN, ORIGIN)
ROOT = Path('/data')
OWNER = Path('/run/voice-owner').read_text().strip()
assert re.fullmatch('[a-f0-9]{64}',OWNER)
os.umask(0o077)
db=sqlite3.connect(ROOT/'queue.db',isolation_level=None)
db.row_factory=sqlite3.Row
db.executescript("""
PRAGMA secure_delete=ON;
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS keys(id TEXT PRIMARY KEY, name TEXT NOT NULL, digest TEXT UNIQUE, created INTEGER);
CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, owner TEXT, state TEXT, content TEXT, voice TEXT, rate INTEGER, pitch INTEGER,
 total INTEGER, done INTEGER, duration INTEGER, created INTEGER, expires INTEGER, idem TEXT, fingerprint TEXT, UNIQUE(owner,idem));
CREATE TABLE IF NOT EXISTS checkpoints(
 id TEXT PRIMARY KEY REFERENCES jobs(id) ON DELETE CASCADE,
 captions INTEGER NOT NULL, srt_bytes INTEGER NOT NULL, vtt_bytes INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS idx_expiry ON jobs(expires);
CREATE INDEX IF NOT EXISTS idx_queue ON jobs(state,created);
""")
limits=defaultdict(list)
sync_slots=asyncio.Semaphore(2)
upload_slots=asyncio.Semaphore(2)
logger=logging.getLogger('voice')
active={}
types={'mp3':'audio/mpeg','srt':'application/x-subrip','vtt':'text/vtt'}
def now(): return int(time.time())
def sha(s):return hashlib.sha256(s.encode()).hexdigest()
def one(q,*args):return db.execute(q,args).fetchone()
def fail(code,message):return web.json_response({'error':message},status=code)

@web.middleware
async def gateway(req,handler):
    if not req.path.startswith('/api/'): return await handler(req)
    try:
        if req.method=='OPTIONS':
            resp=web.Response(status=204)
        elif req.path in ('/api/','/api/openapi.json'):
            resp=await handler(req)
        else:
            token=req.headers.get('Authorization','')
            who=None
            if token[:7].lower()=='bearer ':
                digest=sha(token[7:])
                if hmac.compare_digest(digest,OWNER):who='owner'
                else:
                    k=one('SELECT id FROM keys WHERE digest=?',digest)
                    if k:who=k['id']
            if not who:resp=fail(401,'A valid Bearer key is required')
            elif req.path.startswith('/api/v1/keys') and who!='owner':resp=fail(403,'Owner key required')
            else:
                req['who']=who
                bucket=(who,req.method=='POST')
                ts=time.monotonic()
                ticks=limits[bucket]=[t for t in limits[bucket] if t>ts-60]
                if len(ticks)>=(20 if bucket[1] else 180):
                    resp=fail(429,'Rate limited')
                    resp.headers['Retry-After']=str(max(1,int(61+ticks[0]-ts)))
                else:
                    ticks.append(ts)
                    if req.method=='POST' and upload_slots.locked():
                        resp=fail(429,'Busy, retry shortly')
                    else:
                        resp=await handler(req.clone(client_max_size=8*1024*1024))
    except web.HTTPException as e:resp=fail(e.status,e.reason)
    except (ValueError,TypeError,UnicodeError,RecursionError,LookupError):resp=fail(400,'Invalid request or JSON body')
    except sqlite3.Error:resp=fail(503,'Storage temporarily unavailable')
    except Exception as exc:
        print('API error',type(exc).__name__,flush=True)
        resp=fail(500,'Internal service error')
    if resp.status in (429,503):resp.headers.setdefault('Retry-After','5')
    resp.headers.update({'Access-Control-Allow-Origin':'*','Access-Control-Allow-Headers':'Authorization, Content-Type, Idempotency-Key',
        'Access-Control-Allow-Methods':'GET, POST, DELETE, OPTIONS','Access-Control-Expose-Headers':'Retry-After, Location, X-Duration-Ms',
        'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'})
    return resp

async def body(req):
    if req.content_type!='application/json':raise web.HTTPUnsupportedMediaType()
    async with upload_slots:
        try:
            async with asyncio.timeout(60):
                obj=await req.json()
        except TimeoutError:raise web.HTTPRequestTimeout()
    if not isinstance(obj,dict):raise ValueError
    return obj

async def keys(req):
    if req.method in ('GET','HEAD'):
        return web.json_response({'keys':[dict(r) for r in db.execute('SELECT id,name,created FROM keys ORDER BY created DESC')]})
    if req.method=='DELETE':
        k=req.match_info['kid']
        if not db.execute('DELETE FROM keys WHERE id=?',(k,)).rowcount:raise web.HTTPNotFound()
        for row in db.execute('SELECT id FROM jobs WHERE owner=?',(k,)).fetchall():remove(row['id'])
        for method in [True,False]:limits.pop((k,method),None)
        return web.Response(status=204)
    name=(await body(req)).get('name')
    if not isinstance(name,str) or not 1<=len(name.strip())<=80:return fail(400,'Provide an app name (1-80 characters)')
    kid=secrets.token_hex(10)
    token='dn_live_'+secrets.token_urlsafe(32)
    db.execute('INSERT INTO keys VALUES(?,?,?,?)',(kid,name.strip(),sha(token),now()))
    return web.json_response({'id':kid,'name':name.strip(),'key':token},status=201)

def split(text):
    pos=0
    while pos<len(text):
        end=min(pos+900,len(text))
        if end<len(text):
            seg=text[pos:end]
            for pattern in (r'[။。！？!?…\n]+|[.](?=\s)',r'[၊,;，；\s]'):
                cut=max((m.end() for m in re.finditer(pattern,seg)),default=0)
                if cut>=480:
                    end=pos+cut
                    break
            else:
                while end>pos+480 and (unicodedata.category(text[end]).startswith('M') or text[end-1] in '\u1039\u200d'):end-=1
        part=text[pos:end].strip()
        if part:yield part
        pos=end

def stamp(ms,vtt):
    seconds,f=divmod(ms,1000)
    minutes,s=divmod(seconds,60)
    h,m=divmod(minutes,60)
    return f'{h:02}:{m:02}:{s:02}'+('.' if vtt else ',')+f'{f:03}'

async def render_part(text,voice,rate,pitch):
    for delay in (0,2,5):
        if delay:await asyncio.sleep(delay)
        try:return await synth(text,voice,rate,pitch)
        except web.HTTPBadGateway:
            if delay==5:raise

def purge_outputs(jid):
    for ext in types:
        (ROOT/(jid+'.'+ext)).unlink(missing_ok=True)

def remove(jid):
    task=active.get(jid)
    if task:task.cancel()
    purge_outputs(jid)
    db.execute('DELETE FROM jobs WHERE id=?',(jid,))

def restore(row):
    """Only trust a checkpoint after every corresponding file was flushed."""
    jid=row['id']
    saved=one('SELECT * FROM checkpoints WHERE id=?',jid)
    if row['done'] and saved:
        sizes=(row['duration']*6,saved['srt_bytes'],saved['vtt_bytes'])
        if all((ROOT/(jid+'.'+ext)).is_file() and (ROOT/(jid+'.'+ext)).stat().st_size>=size
               for ext,size in zip(types,sizes)):
            return row['done'],row['duration'],saved['captions'],sizes
    return 0,0,0,(0,0,0)

def commit_part(jid,files,num,total,counter):
    for f in files:
        f.flush()
        os.fsync(f.fileno())
    db.execute('BEGIN IMMEDIATE')
    try:
        db.execute('INSERT OR REPLACE INTO checkpoints VALUES(?,?,?,?)',
                   (jid,counter,files[1].tell(),files[2].tell()))
        db.execute('UPDATE jobs SET done=?,duration=? WHERE id=?',(num,total,jid))
        db.execute('COMMIT')
    except Exception:
        db.execute('ROLLBACK')
        raise

def write_captions(srt,vtt,cues,part,duration,total,counter):
    valid=[]
    for a,b,t in cues:
        t=' '.join(t.splitlines()).strip()
        if 0<=a<duration and b>a and t:
            if valid and a<=valid[-1][0]:valid[-1][2]+=' '+t
            else:valid.append([a,min(duration,b),t])
    valid=valid or [[0,duration,' '.join(part.splitlines())]]
    for i,(a,b,t) in enumerate(valid):
        if i+1<len(valid):b=min(b,valid[i+1][0])
        counter+=1
        srt.write(f'{counter}\n'.encode())
        for stream,v in [(srt,False),(vtt,True)]:
            payload=escape(t,quote=False) if v else t
            stream.write(f'{stamp(total+a,v)} --> {stamp(total+b,v)}\n{payload}\n\n'.encode())
    return counter

async def produce(jid):
    row=one('SELECT * FROM jobs WHERE id=?',jid)
    if not row:return
    try:
        done,total,counter,sizes=restore(row)
        db.execute("UPDATE jobs SET state='running',done=?,duration=? WHERE id=?",(done,total,jid))
        with ExitStack() as ctx:
            files=[]
            for ext,size in zip(types,sizes):
                stream=ctx.enter_context((ROOT/(jid+'.'+ext)).open('r+b' if size else 'wb'))
                stream.seek(size)
                stream.truncate()
                files.append(stream)
            mp3,srt,vtt=files
            if not done:vtt.write(b'WEBVTT\n\n')
            for num,part in enumerate(split(row['content']),1):
                if num<=done:continue
                if shutil.disk_usage(ROOT).free<2*1024**3:raise OSError('Storage low')
                data,cues,duration=await render_part(part,row['voice'],row['rate'],row['pitch'])
                mp3.write(data)
                counter=write_captions(srt,vtt,cues,part,duration,total,counter)
                total+=duration
                commit_part(jid,files,num,total,counter)
            if not total or mp3.tell()!=total*6:raise OSError('Audio duration mismatch')
        db.execute("UPDATE jobs SET state='completed',content=NULL,expires=? WHERE id=?",(now()+86400,jid))
    except asyncio.CancelledError:
        # A deleted job no longer matches this update. A shutdown preserves progress.
        db.execute("UPDATE jobs SET state='queued' WHERE id=? AND state='running'",(jid,))
        raise
    except Exception as exc:
        logger.error('Job failed (%s)',type(exc).__name__)
        db.execute("UPDATE jobs SET state='failed',content=NULL,expires=? WHERE id=?",(now()+86400,jid))
        purge_outputs(jid)

def dispatch():
    for jid,task in list(active.items()):
        if task.done():
            if not task.cancelled() and task.exception():
                logger.error('Worker stopped (%s)',type(task.exception()).__name__)
                db.execute("UPDATE jobs SET state='queued' WHERE id=? AND state='running'",(jid,))
            active.pop(jid)
    rows=db.execute("SELECT id FROM jobs WHERE state='queued' ORDER BY created,rowid LIMIT ?",(2-len(active),)).fetchall()
    for row in rows:
        jid=row['id']
        if jid not in active:active[jid]=asyncio.create_task(produce(jid))

def cleanup():
    for row in db.execute('SELECT id FROM jobs WHERE expires<=? LIMIT 100',(now(),)).fetchall():
        try:remove(row['id'])
        except OSError:logger.warning('File cleanup will retry')
    for bucket,ticks in list(limits.items()):
        if not ticks or ticks[-1]<time.monotonic()-60:limits.pop(bucket,None)

worker_key=web.AppKey('worker',asyncio.Task)
async def health(req):
    try:
        if req.app[worker_key].done() or not os.access(ROOT,os.W_OK) or shutil.disk_usage(ROOT).free<2*1024**3:
            raise OSError()
        one('SELECT count(*) FROM jobs WHERE state=?','running')
    except (OSError,sqlite3.Error):return fail(503,'Service unavailable')
    return web.json_response({'status':'ok'},headers={'Cache-Control':'no-store'})

async def supervisor(app):
    db.execute("UPDATE jobs SET state='queued' WHERE state='running'")
    async def run():
        deadline=0
        while True:
            try:
                if time.monotonic()>=deadline:
                    cleanup()
                    deadline=time.monotonic()+30
                dispatch()
            except Exception as exc:
                logger.error('Queue retry (%s)',type(exc).__name__)
                await asyncio.sleep(3)
            await asyncio.sleep(.5 if active else 1)
    task=app[worker_key]=asyncio.create_task(run())
    yield
    task.cancel()
    await asyncio.gather(task,return_exceptions=True)
    pending=list(active.values())
    for t in pending:t.cancel()
    await asyncio.gather(*pending,return_exceptions=True)
    db.close()


def describe(r):
    url=BASE+'/jobs/'+r['id']
    d={'id':r['id'],'status':r['state'],'url':url,'parts_done':r['done'],'parts_total':r['total'],'duration_ms':r['duration'],'expires_at':r['expires']}
    if r['state']=='completed':d['files']={k:url+'/'+k for k in types}
    if r['state']=='failed':d['error']='Audio generation failed. Check voice and text, then submit a new job.'
    return d

async def submit(req):
    d=await body(req)
    text=d.get('text')
    voice=d.get('voice','my-MM-ThihaNeural')
    rate=d.get('rate',100)
    pitch=d.get('pitch',0)
    if set(d)-{'text','voice','rate','pitch'}:return fail(400,'Supported fields: text, voice, rate, pitch')
    if not isinstance(text,str) or not text.strip():return fail(400,'Text is required')
    if type(rate)!=int or type(pitch)!=int or not 50<=rate<=300 or not -50<=pitch<=50:return fail(400,'Integer rate 50-300 and pitch -50 to 50 required')
    if not isinstance(voice,str):return fail(400,'Invalid voice')
    if voice not in voices:await catalog(req)
    if voice not in voices:return fail(400,'Unknown voice. Use GET /api/v1/voices')
    text=text.strip()
    if req['who']!='owner' and not one('SELECT id FROM keys WHERE id=?',req['who']):
        return fail(401,'Key revoked')
    if not text.isprintable() and any(ord(ch)<32 and ch not in '\r\n\t' for ch in text):
        return fail(400,'Invalid control characters')
    text.encode('utf8')
    parts=split(text)
    if req.path.endswith('/speech'):
        if sync_slots.locked():return fail(429,'Sync busy. Use /jobs')
        async with sync_slots:
            try:
                async with asyncio.timeout(85):
                    data=bytearray()
                    for part in parts:
                        audio,_,_=await render_part(part,voice,rate,pitch)
                        data.extend(audio)
                return web.Response(body=bytes(data),content_type='audio/mpeg',headers={'X-Duration-Ms':str(len(data)//6)})
            except TimeoutError:return fail(504,'Use POST /api/v1/jobs for long scripts')
    who=req['who']
    idem=req.headers.get('Idempotency-Key') or None
    fingerprint=sha(json.dumps([text,voice,rate,pitch],ensure_ascii=False))
    if idem:
        if len(idem)>128:return fail(400,'Idempotency-Key too long')
        old=one('SELECT * FROM jobs WHERE owner=? AND idem=?',who,idem)
        if old and old["expires"] is not None and old["expires"]<=now():
            remove(old["id"])
            old=None
        if old:
            if old['fingerprint']!=fingerprint:return fail(409,'Idempotency-Key in use for different input')
            return web.json_response(describe(old))
    if one("SELECT count(*) FROM jobs WHERE owner=? AND state IN ('queued','running')",who)[0]>=5:return fail(429,'Five active jobs per key')
    if one("SELECT count(*) FROM jobs WHERE state IN ('queued','running')")[0]>=24:return fail(429,'Queue busy')
    if shutil.disk_usage(ROOT).free<2*1024**3:return fail(503,'Storage temporarily unavailable')
    jid=secrets.token_hex(16)
    db.execute("INSERT INTO jobs VALUES(?,?,'queued',?,?,?,?,?,0,0,?,NULL,?,?)",(jid,who,text,voice,rate,pitch,sum(1 for _ in parts),now(),idem,fingerprint))
    info=describe(one('SELECT * FROM jobs WHERE id=?',jid))
    return web.json_response(info,status=202,headers={'Location':info['url']})

async def job(req):
    jid=req.match_info['jid']
    r=one('SELECT id,state,done,total,duration,expires FROM jobs WHERE id=? AND owner=?',jid,req['who'])
    if not r or (r['expires'] is not None and r['expires']<=now()):raise web.HTTPNotFound()
    if req.method=='DELETE':
        remove(jid)
        return web.Response(status=204)
    ext=req.match_info.get('ext')
    if not ext:return web.json_response(describe(r))
    if ext not in types:raise web.HTTPNotFound()
    if r['state']!='completed':return fail(409,'Job is not completed')
    dest=ROOT/(jid+'.'+ext)
    if not dest.is_file():return fail(410,'Result no longer available')
    return web.FileResponse(dest,headers={'Content-Type':types[ext],'Content-Disposition':f'attachment; filename="DigitalNet-{jid}.{ext}"'})

async def documentation(req):
    return web.Response(text=public_document('api.html'),content_type='text/html',headers={'Referrer-Policy':'no-referrer','Cache-Control':'no-store','Content-Security-Policy':"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; media-src blob:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"})

async def schema(req):
    return web.Response(text=public_document('openapi.json'),content_type='application/json')

def install(app,render,getvoices,choices):
    global synth,catalog,voices
    synth,catalog,voices=render,getvoices,choices
    app.cleanup_ctx.append(supervisor)
    app.add_routes([web.get('/healthz',health),web.get('/api',documentation),web.get('/api/',documentation),web.get('/api/openapi.json',schema),
        web.get('/api/v1/voices',catalog),web.post('/api/v1/speech',submit),web.post('/api/v1/jobs',submit),
        web.get('/api/v1/jobs/{jid}',job),web.delete('/api/v1/jobs/{jid}',job),web.get('/api/v1/jobs/{jid}/{ext}',job),
        web.get('/api/v1/keys',keys),web.post('/api/v1/keys',keys),web.delete('/api/v1/keys/{kid}',keys)])

