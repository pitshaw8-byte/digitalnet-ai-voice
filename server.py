import asyncio, time, base64, json
from pathlib import Path
from aiohttp import web
import edge_tts
from html import unescape
from collections import defaultdict
import voice_api

html = Path("index.html").read_text(encoding="utf8")
voices = {f"my-MM-{v}Neural":g for v,g in [('Thiha','Male'),('Nilar','Female')]}
cache_path = voice_api.ROOT / 'voice-catalog.json'
def valid_catalog(items):
    return (isinstance(items,dict) and len(items)>2 and
            all(isinstance(k,str) and k.endswith('Neural') and k.count('-')>=2
                and g in ('Male','Female') for k,g in items.items()))

expires = 0
try:
    saved=json.loads(cache_path.read_text(encoding='utf8'))
    if valid_catalog(saved):
        voices.clear()
        voices.update(saved)
        expires=min(time.time(),cache_path.stat().st_mtime)+21600
except (OSError,ValueError):
    pass
lock = asyncio.Lock()
slots = asyncio.Semaphore(5)
requests = defaultdict(list)

async def home(req):
    return web.Response(text=html,content_type='text/html',headers={'Cache-Control':'no-cache'})

async def catalog(req):
    global expires
    async with lock:
        if time.time()>expires:
            try:
                data=await asyncio.wait_for(edge_tts.list_voices(),8)
                fresh={v['ShortName']:v['Gender'] for v in data}
                if not valid_catalog(fresh):raise ValueError('Incomplete voice catalog')
                voices.clear()
                voices.update(fresh)
                expires=time.time()+21600
                try:
                    tmp=cache_path.with_suffix('.tmp')
                    tmp.write_text(json.dumps(fresh),encoding='utf8')
                    tmp.replace(cache_path)
                except OSError:
                    pass
            except Exception:
                expires=time.time()+(10 if len(voices)<=2 else 45)
    return web.json_response(voices,headers={'Cache-Control':'no-store'})

def myanmar_captions(text, words, duration):
    # Use source punctuation and spacing with the voice's word timestamps.
    starts=[]
    cursor=0
    for start,end,word in words:
        word=unescape(word).strip()
        index=text.find(word,cursor) if word else -1
        if index<0: continue
        starts.append((index,start))
        cursor=index+len(word)
    if not starts: return [[0,duration,text]]
    cues=[]
    pos,begin=0,starts[0][1]
    for index,ts in starts[1:]:
        line=text[pos:index].strip()
        if ts>begin and (line.endswith(('။','?','!')) or len(line)>=55 or ts-begin>=4500):
            cues.append([begin,ts,line])
            pos,begin=index,ts
    cues.append([begin,duration,text[pos:].strip()])
    return cues

async def generate(req):
    if req.content_type!='application/json' or req.headers.get('Sec-Fetch-Site','same-origin')=='cross-site':
        raise web.HTTPForbidden()
    try:
        async with asyncio.timeout(30):
            d=await req.json()
        text=d['text'].strip()
        voice=d['voice']
        rate=d['rate']
        pitch=d['pitch']
        if not (isinstance(voice,str) and text and type(rate)==int and type(pitch)==int
                and 50<=rate<=300 and -50<=pitch<=50):raise ValueError
        text.encode('utf8')
    except web.HTTPException:raise
    except TimeoutError:raise web.HTTPRequestTimeout()
    except (AttributeError,TypeError,ValueError,LookupError,RecursionError):
        raise web.HTTPBadRequest()
    now=time.monotonic()
    ip=req.headers.get('X-Real-IP',req.remote)
    for key in list(requests):
        if not requests[key] or requests[key][-1]<now-60: del requests[key]
    recent=[t for t in requests[ip] if t>now-60]
    if len(recent)>=30 or slots.locked():
        raise web.HTTPTooManyRequests(headers={'Retry-After':str(max(2,int(recent[0]+61-now)) if len(recent)>=30 else 3)})
    requests[ip]=recent+[now]
    if voice not in voices:await catalog(req)
    if voice not in voices:raise web.HTTPBadRequest()
    audio,cues,duration=await render(text,voice,rate,pitch)
    return web.json_response(dict(audio=base64.b64encode(audio).decode(),cues=cues,duration=duration),headers={'Cache-Control':'no-store'})

async def render(text,voice,rate,pitch):
    audio=bytearray()
    cues=[]
    async with slots:
        try:
            async with asyncio.timeout(150):
                boundary='WordBoundary' if voice.startswith('my-MM-') else 'SentenceBoundary'
                speech=edge_tts.Communicate(text,voice,rate=f'{rate-100:+d}%',pitch=f'{pitch:+d}Hz',boundary=boundary)
                async for part in speech.stream():
                    if part['type']=='audio':
                        audio.extend(part['data'])
                    elif part['type']==boundary:
                        start=part['offset']//10000
                        cues.append([start,start+part['duration']//10000,part['text']])
                # 24 kHz mono, MPEG-2 Layer III at 48 kbps, 24 ms per frame.
                if not audio or len(audio)%144 or audio[:3]!=b'\xff\xf3\x64':
                    raise ValueError('Unexpected MP3 stream')
        except Exception as exc:
            print(type(exc).__name__,flush=True)
            raise web.HTTPBadGateway()
    duration=len(audio)//144*24
    if boundary=='WordBoundary':
        cues=myanmar_captions(text,cues,duration)
    if not cues:cues=[[0,duration,text]]
    return bytes(audio),cues,duration

app=web.Application(client_max_size=65536,middlewares=[voice_api.gateway])
app.add_routes([web.get('/',home),web.get('/voices',catalog),web.post('/speak',generate)])
voice_api.install(app,render,catalog,voices)
web.run_app(app,port=8080,access_log=None)

