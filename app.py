"""Listen Later v2: private listening logs and opt-in music-only profiles."""
import os, sqlite3, json, hashlib, secrets, hmac, time, re, threading, urllib.request, urllib.parse
from pathlib import Path
from datetime import datetime, timezone
from fastapi import FastAPI, Request, HTTPException, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent
DB = Path(os.getenv("LISTEN_LATER_DB", str(ROOT / "data" / "listenlater.sqlite3")))
DB.parent.mkdir(parents=True, exist_ok=True)
SECURE = os.getenv("LISTEN_LATER_SECURE_COOKIE", "0") == "1"
APP = FastAPI(title="Listen Later", docs_url=None, redoc_url=None)
def db():
    c=sqlite3.connect(DB, timeout=10); c.row_factory=sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON"); return c
with db() as c:
    c.executescript("""
    CREATE TABLE IF NOT EXISTS users(id TEXT PRIMARY KEY, handle TEXT UNIQUE COLLATE NOCASE, secret TEXT NOT NULL, shared INTEGER NOT NULL DEFAULT 0, weekly_goal INTEGER NOT NULL DEFAULT 3);
    CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, uid TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE, expires INTEGER NOT NULL);
    CREATE TABLE IF NOT EXISTS entries(uid TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE, id TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY(uid,id));
    CREATE TABLE IF NOT EXISTS projects(uid TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE, id TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY(uid,id));
    CREATE TABLE IF NOT EXISTS follows(uid TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE, target TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE, PRIMARY KEY(uid,target));
    """)
    c.execute("PRAGMA journal_mode=WAL")
def now(): return datetime.now(timezone.utc).isoformat()
def sid(): return secrets.token_hex(16)
def fail(msg, code=400): raise HTTPException(code,msg)
def pwd(password,salt):
    return hashlib.pbkdf2_hmac("sha256",password.encode(), bytes.fromhex(salt),600000).hex()
def secret(password):
    salt=secrets.token_hex(16); return salt+":"+pwd(password,salt)
def auth_verify(password, stored):
    salt,digest=stored.split(":"); return hmac.compare_digest(pwd(password,salt),digest)
def token_hash(token): return hashlib.sha256(token.encode()).hexdigest()
def sign_in(response,uid):
    token=secrets.token_urlsafe(32)
    with db() as c:
        c.execute("DELETE FROM sessions WHERE expires<?",(int(time.time()),))
        c.execute("INSERT INTO sessions VALUES (?,?,?)",(token_hash(token),uid,int(time.time())+86400*14))
    response.set_cookie("ll_session",token,httponly=True,samesite="strict",secure=SECURE,max_age=86400*14,path="/")
def user(req):
    token=req.cookies.get("ll_session","")
    if not token: fail("Sign in to continue.",401)
    with db() as c: row=c.execute("SELECT users.* FROM users JOIN sessions ON sessions.uid=users.id WHERE token=? AND expires>?",(token_hash(token),int(time.time()))).fetchone()
    if not row: fail("Your session expired. Sign in again.",401)
    return dict(row)
def public_user(u): return {"id":u["id"],"handle":u["handle"],"shared":bool(u["shared"]),"weekly_goal":u["weekly_goal"]}
attempts={}; locks=threading.Lock()
def limit(req, bucket, maximum=12, seconds=300):
    key=(req.client.host if req.client else "local",bucket); cutoff=time.time()-seconds
    with locks:
        if len(attempts)>10000: attempts.clear()
        a=[x for x in attempts.get(key,[]) if x>cutoff]
        if len(a)>=maximum: fail("Too many requests. Try again shortly.",429)
        attempts[key]=a+[time.time()]
@APP.middleware("http")
async def headers(req,call_next):
    if req.method not in ("GET","HEAD","OPTIONS") and req.url.path.startswith("/api/"):
        # Browser requests require an application-specific header; do not enable cross-origin requests.
        if req.headers.get("x-listen-later")!="1" or req.headers.get("sec-fetch-site")=="cross-site":
            return JSONResponse({"detail":"Request rejected."},403)
        length=req.headers.get("content-length")
        if length and length.isdigit() and int(length)>8_000_000: return JSONResponse({"detail":"File is too large."},413)
    res=await call_next(req)
    if req.url.path.startswith("/api/"): res.headers["Cache-Control"]="no-store"
    res.headers["X-Content-Type-Options"]="nosniff"
    res.headers["X-Frame-Options"]="DENY"
    res.headers["Referrer-Policy"]="no-referrer"
    res.headers["Content-Security-Policy"]="default-src 'self'; img-src 'self' https: data:; script-src 'self'; style-src 'self' 'unsafe-inline'; connect-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'"
    return res
@APP.post("/api/register")
async def register(req:Request,response:Response):
    limit(req,"auth"); d=await req.json(); handle=str(d.get("handle","")).strip(); password=str(d.get("password",""))
    if not re.fullmatch(r"[A-Za-z0-9_]{3,24}",handle): fail("Choose a 3–24 character username using letters, numbers or underscores.")
    if not 10<=len(password)<=128: fail("Use a password of 10–128 characters.")
    uid=sid()
    try:
        with db() as c: c.execute("INSERT INTO users(id,handle,secret) VALUES (?,?,?)",(uid,handle,secret(password)))
    except sqlite3.IntegrityError: fail("That username is taken.",409)
    sign_in(response,uid); return {"id":uid,"handle":handle,"shared":False,"weekly_goal":3}
@APP.post("/api/login")
async def login(req:Request,response:Response):
    limit(req,"auth"); d=await req.json(); handle=str(d.get("handle",""))[:64]; password=str(d.get("password",""))[:128]
    with db() as c: u=c.execute("SELECT * FROM users WHERE handle=?",(handle,)).fetchone()
    if not u or not auth_verify(password,u["secret"]): fail("Incorrect username or password.",401)
    sign_in(response,u["id"]); return public_user(dict(u))
@APP.post("/api/logout")
def logout(req:Request,response:Response):
    with db() as c: c.execute("DELETE FROM sessions WHERE token=?",(token_hash(req.cookies.get("ll_session","")),))
    response.delete_cookie("ll_session",path="/"); return {"ok":True}
@APP.get("/api/me")
def me(req:Request): return public_user(user(req))
@APP.patch("/api/me")
async def settings(req:Request):
    u=user(req); d=await req.json()
    shared=int(bool(d.get("shared",u["shared"])))
    try: goal=max(1,min(100,int(d.get("weekly_goal",u["weekly_goal"]))))
    except: fail("Invalid weekly goal.")
    with db() as c: c.execute("UPDATE users SET shared=?,weekly_goal=? WHERE id=?",(shared,goal,u["id"]))
    return {"id":u["id"],"handle":u["handle"],"shared":bool(shared),"weekly_goal":goal}
FIELDS={"title":200,"artist":240,"kind":30,"status":30,"priority":30,"url":2000,"image":2000,"notes":5000,"genre":80,"subgenre":120,"mood":240,"tags":300,"sound":250,"release":20,"scheduled":20,"listened":40,"added":40,"favorites":1000,"producers":500,"collaborators":500,"source":120,"edition":80,"catalog_id":120,"catalog_artist":200,"feature_artist":200,"related":300,"region":80}
KINDS=["Album","EP","Single","Mixtape","Feature","Compilation","Live","Remix","Other"]
STATUSES=["To Listen","Listening","Listened","Revisit","Skipped"]
def clean(d):
    if not isinstance(d,dict): fail("Invalid release.")
    e={"id":str(d.get("id") or sid())[:128]}
    for k,n in FIELDS.items(): e[k]=str(d.get(k) or "")[:n]
    if not e["title"].strip() or not e["artist"].strip(): fail("Artist and title are required.")
    e["kind"]=e["kind"] if e["kind"] in KINDS else "Other"
    e["status"]=e["status"] if e["status"] in STATUSES else "To Listen"
    e["priority"]=e["priority"] if e["priority"] in ("High priority","Normal priority","Low priority") else "Normal priority"
    for k in ["url","image"]:
        if e[k] and not e[k].startswith("https://"): e[k]=""
    for k,cap in [("rating",10),("duration",10000),("progress",100)]:
        try: e[k]=max(0,min(cap,float(d.get(k) or 0)))
        except: e[k]=0
    if e["status"]=="Listened": e["progress"]=100; e["listened"]=e["listened"] or now()
    e["added"]=e["added"] or now()
    return e
def all_data(c,table,uid): return [json.loads(x["data"]) for x in c.execute(f"SELECT data FROM {table} WHERE uid=?",(uid,))]
def put(c,table,uid,e):
    c.execute(f"INSERT INTO {table}(uid,id,data) VALUES (?,?,?) ON CONFLICT(uid,id) DO UPDATE SET data=excluded.data",(uid,e["id"],json.dumps(e,ensure_ascii=False)))
@APP.get("/api/library")
def entries(req:Request):
    with db() as c: return all_data(c,"entries",user(req)["id"])
@APP.post("/api/library")
async def add(req:Request):
    u=user(req); e=clean(await req.json())
    with db() as c: put(c,"entries",u["id"],e)
    return e
@APP.delete("/api/library/{entry_id}")
def delete(req:Request,entry_id:str):
    with db() as c: c.execute("DELETE FROM entries WHERE uid=? AND id=?",(user(req)["id"],entry_id))
    return {"ok":True}
@APP.post("/api/import")
async def import_data(req:Request):
    u=user(req); d=await req.json(); items=d if isinstance(d,list) else d.get("entries",[])
    if not isinstance(items,list) or len(items)>10000: fail("Import must contain a list of up to 10,000 releases.")
    added=0; skipped=0
    with db() as c:
        existing=all_data(c,"entries",u["id"])
        def key(x): return (x.get("artist","").casefold().strip(),x.get("title","").casefold().strip(),x.get("kind","").casefold())
        keys={key(x) for x in existing}; urls={x.get("url","").split("?")[0] for x in existing if x.get("url")}; catalog={x.get("catalog_id") for x in existing if x.get("catalog_id")}
        for item in items:
            e=clean(item); k=key(e); url=e["url"].split("?")[0]
            if k in keys or (url and url in urls) or (e["catalog_id"] and e["catalog_id"] in catalog):
                skipped+=1; continue
            # Never replace an existing record just because imported IDs collide.
            e["id"]=sid(); put(c,"entries",u["id"],e); keys.add(k)
            if url: urls.add(url)
            if e["catalog_id"]: catalog.add(e["catalog_id"])
            added+=1
    return {"added":added,"skipped":skipped}
@APP.get("/api/projects")
def projects(req:Request):
    with db() as c: return all_data(c,"projects",user(req)["id"])
@APP.post("/api/projects")
async def project(req:Request):
    u=user(req); d=await req.json()
    try: goal=max(1,min(10000,int(d.get("goal") or 1)))
    except (ValueError,TypeError): fail("Invalid project goal.")
    e={"id":str(d.get("id") or sid())[:128],"title":str(d.get("title",""))[:200],"type":str(d.get("type","Artist"))[:30],"target":str(d.get("target",""))[:200],"goal":goal}
    if not e["title"] or not e["target"]: fail("A project title and target are required.")
    if e["type"] not in ["Artist","Genre","Producer","Era","Region","Mood"]: fail("Invalid project type.")
    with db() as c: put(c,"projects",u["id"],e)
    return e
@APP.delete("/api/projects/{pid}")
def delete_project(req:Request,pid:str):
    with db() as c: c.execute("DELETE FROM projects WHERE uid=? AND id=?",(user(req)["id"],pid))
    return {"ok":True}
@APP.get("/api/people")
def people(req:Request,q:str=""):
    u=user(req)
    with db() as c: rows=c.execute("SELECT id,handle,EXISTS(SELECT 1 FROM follows WHERE uid=? AND target=users.id) as following FROM users WHERE shared=1 AND id!=? AND handle LIKE ? ORDER BY handle LIMIT 100",(u["id"],u["id"],"%"+q[:30]+"%")).fetchall()
    return [dict(r) for r in rows]
@APP.get("/api/people/{target}")
def profile(req:Request,target:str):
    u=user(req)
    with db() as c:
        t=c.execute("SELECT id,handle,shared FROM users WHERE id=?",(target,)).fetchone()
        if not t or (not t["shared"] and target!=u["id"]): fail("Profile is private or unavailable.",404)
        items=all_data(c,"entries",target); completed=[e for e in items if e["status"]=="Listened"]
    # Never expose private notes, favorite track notes, exact listening dates, or account details.
    favorites=[]
    for e in sorted(completed,key=lambda x:x["rating"],reverse=True)[:12]:
        if e["rating"]<8: continue
        f={k:e[k] for k in ("title","artist","rating","genre","image","kind")}
        # Avoid automatically loading arbitrary user-supplied tracking URLs on shared profiles.
        if urllib.parse.urlparse(f["image"]).hostname not in {"image-cdn-ak.spotifycdn.com","image-cdn-fa.spotifycdn.com","i.scdn.co"}: f["image"]=""
        favorites.append(f)
    return {"handle":t["handle"],"completed":len(completed),"artists":len(set(e["artist"] for e in completed)),"favorites":favorites}
@APP.post("/api/people/{target}/follow")
async def follow(req:Request,target:str):
    u=user(req); d=await req.json()
    with db() as c:
        if d.get("follow"):
            if not c.execute("SELECT id FROM users WHERE id=? AND shared=1",(target,)).fetchone() or target==u["id"]: fail("Profile is unavailable.",404)
            c.execute("INSERT OR IGNORE INTO follows VALUES (?,?)",(u["id"],target))
        else: c.execute("DELETE FROM follows WHERE uid=? AND target=?",(u["id"],target))
    return {"ok":True}

# Public catalog lookup, not a claim of an exhaustive catalog. Explicit selection avoids merging namesakes.
MB="https://musicbrainz.org/ws/2/"
mb_lock=threading.Lock(); mb_last=0; cache={}
def mb(entity,**params):
    global mb_last
    params["fmt"]="json"; url=MB+entity+"?"+urllib.parse.urlencode(params)
    with mb_lock:
        if url in cache and time.time()-cache[url][0]<3600: return cache[url][1]
        time.sleep(max(0,1.15-(time.monotonic()-mb_last)))
        try:
            req=urllib.request.Request(url,headers={"User-Agent":"ListenLater/2.0 (personal music diary; MusicBrainz lookup)","Accept":"application/json"})
            with urllib.request.urlopen(req,timeout=12) as r: result=json.load(r)
            if len(cache)>500: cache.clear()
            cache[url]=(time.time(),result); return result
        except Exception: fail("Music metadata provider is unavailable right now. Your manual library still works.",503)
        finally: mb_last=time.monotonic()
def lucene_quote(s): return '"'+s.replace('\\','\\\\').replace('"','\\"')+'"'
@APP.get("/api/catalog/artists")
def artists(req:Request,q:str):
    user(req); limit(req,"catalog",40,60)
    if len(q.strip())<2: return []
    d=mb("artist",query="artist:"+lucene_quote(q[:100]),limit=15)
    return [{ "id":a["id"],"name":a["name"],"description":a.get("disambiguation",""),"country":a.get("country","") } for a in d.get("artists",[])]
@APP.get("/api/catalog/{artist_id}")
def catalog_lookup(req:Request,artist_id:str,mode:str="releases",offset:int=0):
    user(req); limit(req,"catalog",40,60)
    if not re.fullmatch(r"[0-9a-fA-F-]{36}",artist_id): fail("Invalid artist identifier.")
    if offset<0 or offset>100000: fail("Invalid offset.")
    if mode not in ["releases","editions","appearances"]: fail("Invalid lookup mode.")
    entity={"releases":"release-group","editions":"release","appearances":"recording"}[mode]; key={"releases":"release-groups","editions":"releases","appearances":"recordings"}[mode]
    data=mb(entity,query="arid:"+artist_id,limit=100,offset=offset)
    results=[]
    for item in data.get(key,[]):
        credits=item.get("artist-credit",[]); names="".join(x.get("name",x.get("artist",{}).get("name",""))+x.get("joinphrase","") for x in credits if isinstance(x,dict))
        target=next((x.get("artist",{}).get("name",x.get("name","")) for x in credits if x.get("artist",{}).get("id")==artist_id),"")
        others=[x.get("name",x.get("artist",{}).get("name","")) for x in credits if x.get("artist",{}).get("id")!=artist_id]
        if mode=="appearances" and not others: continue
        group=item.get("release-group",{}) if mode=="editions" else item
        kind=group.get("primary-type","Other") if mode!="appearances" else "Feature"
        secondary=group.get("secondary-types",[])
        if "Mixtape/Street" in secondary: kind="Mixtape"
        elif "Compilation" in secondary: kind="Compilation"
        elif "Live" in secondary: kind="Live"
        elif "Remix" in secondary: kind="Remix"
        if kind not in KINDS: kind="Other"
        results.append({"title":item["title"],"artist":names or target,"kind":kind,"release":item.get("first-release-date",item.get("date","")),"edition":item.get("disambiguation","") if mode=="editions" else "","catalog_artist": target,"feature_artist":target if mode=="appearances" else "","collaborators":", ".join(others),"catalog_id":item["id"],"source":"MusicBrainz","duration":round((item.get("length") or 0)/60000,1),"url":"https://musicbrainz.org/"+entity+"/"+item["id"],"image":""})
    return {"items":results,"total":data.get("count",0),"next":offset+100 if offset+100<data.get("count",0) else None,"mode":mode}
@APP.get("/")
def index(): return FileResponse(ROOT/"static"/"index.html")
APP.mount("/static",StaticFiles(directory=ROOT/"static"),name="static")
