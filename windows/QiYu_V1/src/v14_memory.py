"""On-device retrieval. Only user-authored, shared data may enter the index."""
import hashlib, http.client, json, math, os, re, shutil, sqlite3, struct, subprocess, threading, time
from datetime import datetime, timedelta, timezone
from pathlib import Path

LOCAL=timezone(timedelta(hours=8))
ROOT=Path(__file__).resolve().parents[1]
MODEL="qwen3-embedding:0.6b"
DLL=ROOT/"runtime"/"vec0.dll"
HASH="74e63ab75299804773676a5c757372472e797e03e02a2d8ff5fd91730dbd7531"

def schema(d):
    d.executescript("""
      CREATE TABLE IF NOT EXISTS memories(
        src INTEGER PRIMARY KEY REFERENCES messages(id) ON DELETE CASCADE,
        topic TEXT NOT NULL, text TEXT NOT NULL, status TEXT DEFAULT 'active',
        until TEXT, revision INTEGER DEFAULT 0, vector BLOB);
      CREATE INDEX IF NOT EXISTS by_shared ON messages(actor,shared,role,id);
      CREATE INDEX IF NOT EXISTS by_state ON memories(status,topic,src);
    """)

    fields={r["name"] for r in d.execute("PRAGMA table_info(memories)")}
    for name in ("slot","subject","event_day","prior"):
        if name not in fields:d.execute("ALTER TABLE memories ADD COLUMN "+name+" TEXT")
    d.execute("CREATE INDEX IF NOT EXISTS by_slot ON memories(slot,src)")

def useful(text):
    return text.strip(" ！。!?？~").lower() not in {"","你好","hi","hello","嗨","在吗","嗯","好的","谢谢"}

def classify(body,ts):
    text=body.strip(" 。！~")
    if re.search(r"[?？吗]|假如|如果|比如|例如|假设|[「“]|是不是|要不要|想象|据说|测试一下",text):
        return "原话","未确认",None,None,None
    subject="本人"
    if re.match(r"^(我们|我俩|咱俩|咱们)",text):subject="共同"
    elif re.match(r"^(她|他|对方|我对象|我女朋友|我男朋友)",text):subject="转述"
    day=datetime.fromisoformat(ts).astimezone(LOCAL).date()
    match=re.search(r"(大后天|后天|明天|今天|昨天|下周[一二三四五六日天]|20\d\d-\d\d-\d\d)",text)
    if match:
        key=match[0]
        if key.startswith("下周"):
            day+=timedelta(days=7-day.weekday()+"一二三四五六日".index(key[-1].replace("天","日")))
        elif key.startswith("20"):
            try:day=datetime.fromisoformat(key).date()
            except ValueError:return "原话",subject,None,None,None
        else:day+=timedelta(days={"大后天":3,"后天":2,"明天":1,"今天":0,"昨天":-1}[key])
        until=datetime.combine(day+timedelta(days=1),datetime.min.time(),LOCAL)
        return "日程",subject,None,day.isoformat(),until.isoformat()
    if subject!="本人":return ("共同经历" if subject=="共同" else "转述"),subject,None,None,None
    pref=re.fullmatch(r"我(?:现在|最近|一直|平时|特别|很|比较|更|已经|最|真的)*(不再喜欢|不怎么喜欢|不喜欢|喜欢|不爱|爱|讨厌|偏爱)(?:吃|喝)?(.{1,40}?)了?",text)
    if pref:
        obj=pref[2]
        slot=None if re.search("[，,。；但或和]",obj) else "偏好/"+(obj.split("是",1)[0] if obj.startswith("的") else obj)
        return "偏好",subject,slot,None,None
    info=re.match(r"^我(?:现在|目前)?(叫|住在|从事|正在学|在学|的专业是)",text)
    if info:return "个人信息",subject,info[1] if info[1] not in ("在学","正在学") else None,None,None
    return "原话",subject,None,None,None

def extract(d,row):
    src,actor,body,ts=row
    if not useful(body):return
    topic,subject,slot,day,until=classify(body,ts)
    d.execute("INSERT OR IGNORE INTO memories(src,topic,text) VALUES(?,?,?)",(src,topic,body))
    d.execute("UPDATE memories SET topic=?,subject=?,slot=?,event_day=?,until=? WHERE src=?",
              (topic,subject,slot,day,until,src))
    if slot:
        d.execute("""UPDATE memories SET status='superseded' WHERE slot=? AND status='active'
            AND src IN (SELECT id FROM messages WHERE actor=?) AND src<?""",(slot,actor,src))
        if d.execute("""SELECT 1 FROM memories JOIN messages ON messages.id=src
               WHERE actor=? AND slot=? AND status='active' AND src>?""",(actor,slot,src)).fetchone():
            d.execute("UPDATE memories SET status='superseded' WHERE src=?",(src,))

def init(archive):
    with archive.db() as d:
        schema(d)
        for row in d.execute("""SELECT id,actor,body,ts FROM messages WHERE role='user' AND shared=1
                AND kind='chat' AND id NOT IN(SELECT src FROM memories WHERE subject IS NOT NULL OR status!='active') ORDER BY id"""):
            if not archive.identity_question(row[2]):extract(d,row)

from functools import lru_cache

@lru_cache(maxsize=1)
def verified_dll(mtime):
    return hashlib.sha256(DLL.read_bytes()).hexdigest()==HASH

def enable(d):
    if not DLL.exists() or not hasattr(d,"enable_load_extension"):return False
    if not verified_dll(DLL.stat().st_mtime_ns):return False
    try:
        d.enable_load_extension(True)
        d.load_extension(str(DLL))
        return True
    except (sqlite3.Error,OSError):return False
    finally:d.enable_load_extension(False)

def embed(texts,timeout=12):
    conn=http.client.HTTPConnection("127.0.0.1",11449,timeout=timeout)
    try:
        body=json.dumps({"model":MODEL,"input":texts,"keep_alive":"10m","options":{"num_ctx":2048}})
        conn.request("POST","/api/embed",body,{"Content-Type":"application/json"})
        res=conn.getresponse()
        if res.status!=200:raise OSError("Embedding service unavailable: "+str(res.status))
        vectors=json.load(res)["embeddings"]
        if len(vectors)!=len(texts):raise ValueError("missing vector")
        return [struct.pack("<%df"%len(v),*v) for v in vectors]
    finally:conn.close()

class Index:
    def __init__(self,archive):
        self.archive=archive
        self.wake=threading.Event()
        self.stop=threading.Event()
        self.ready=False
        self.child=None
        self.error=""
    def start(self):
        self.worker=threading.Thread(target=self.run,daemon=True,name="local-memory")
        self.worker.start()
    def run(self):
        manifest=ROOT/"models/manifests/registry.ollama.ai/library/qwen3-embedding/0.6b"
        while not self.stop.is_set():
            try:
                if not self.ready:
                    try:embed(["准备"],30)
                    except ConnectionRefusedError:
                        exe=shutil.which("ollama.exe")
                        if not exe:
                            local=Path(os.environ.get("LOCALAPPDATA",""))/"Programs/Ollama/ollama.exe"
                            if local.exists():exe=str(local)
                        if not exe or not manifest.exists():raise
                        if self.child and self.child.poll() is None:raise
                        env=dict(os.environ,OLLAMA_HOST="127.0.0.1:11449",OLLAMA_NO_CLOUD="1",OLLAMA_MODELS="models")
                        self.child=subprocess.Popen([exe,"serve"],cwd=ROOT,env=env,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),
                            stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                        self.stop.wait(2)
                        continue
                    self.ready=True
                with self.archive.db() as d:
                    rows=d.execute("SELECT src,text,revision FROM memories WHERE status='active' AND vector IS NULL ORDER BY src DESC LIMIT 12").fetchall()
                if rows:
                    vectors=embed([r[1][:1400] for r in rows],60)
                    with self.archive.db() as d:
                        for (src,text,rev),v in zip(rows,vectors):
                            d.execute("UPDATE memories SET vector=? WHERE src=? AND text=? AND revision=? AND status='active'",(v,src,text,rev))
                    continue
                self.error=""
                self.wake.wait(20);self.wake.clear()
            except Exception as ex:
                self.error=type(ex).__name__
                self.ready=False
                self.stop.wait(12)
    def close(self):
        self.stop.set();self.wake.set()
        if self.child and self.child.poll() is None:self.child.terminate()
        if hasattr(self,"worker"):self.worker.join(timeout=2)

def grams(s):
    return set(t[i:i+2] for t in re.findall(r"[\w]+",s.lower()) for i in range(len(t)-1))

def retrieve(archive,actor,question):
    words=grams(question)
    now=datetime.now(LOCAL).isoformat()
    active=""" FROM memories f JOIN messages m ON f.src=m.id WHERE m.actor=? AND m.shared=1
           AND m.role='user' AND f.status='active' AND (f.until IS NULL OR f.until>?) """
    fields="SELECT src,ts,f.text AS body,topic,subject,event_day"
    picked=[]
    query=None
    if archive.index.ready and useful(question):
        try:query=embed([question[:1000]],2)[0]
        except Exception:archive.index.ready=False;archive.index.wake.set()
    with archive.db() as d:
        native=query is not None and enable(d)
        for person in ("desktop",*(x["id"] for x in archive.devices() if x["active"])):
            bind=(person,now)
            recent=d.execute(fields+active+"ORDER BY src DESC LIMIT 2",bind).fetchall()
            pool={r["src"]:r for r in recent}
            scores={}
            for r in d.execute(fields+active+" AND topic='日程' ORDER BY event_day,src DESC LIMIT 3",bind):
                pool[r["src"]]=r
                scores[r["src"]]=0.6
            if words:
                tokens=sorted(words)[:16]
                sql=fields+active+" AND ("+" OR ".join(["instr(lower(f.text),?)>0"]*len(tokens))+") ORDER BY src DESC LIMIT 50"
                for r in d.execute(sql,(*bind,*tokens)):
                    pool[r["src"]]=r
                    scores[r["src"]]=len(grams(r["body"])&words)
            if native:
                sql=fields+", 1-vec_distance_cosine(f.vector,?) AS similarity"+active+" AND length(vector)=? ORDER BY similarity DESC LIMIT 12"
                for r in d.execute(sql,(query,*bind,len(query))):
                    if (r["similarity"] or 0)<0.45:continue
                    pool[r["src"]]=r
                    scores[r["src"]]=scores.get(r["src"],0)+2*r["similarity"]
            ids=[r["src"] for r in recent]
            ids.extend(i for i in sorted(scores,key=lambda x:(scores[x],x),reverse=True) if i not in ids)
            who="当前用户" if actor==person else ("另一测试端" if archive.testing else "对方")
            for i in ids[:5]:
                row=pool[i];body=row["body"]
                if len(body)>300:
                    pos=max((body.lower().find(k) for k in words),default=-1)
                    start=max(0,pos-120);body=("…" if start else "")+body[start:start+300]+"…"
                when=datetime.fromisoformat(row["ts"]).astimezone(LOCAL).strftime("%Y-%m-%d %H:%M")
                if body.startswith("我") and not body.startswith("我们"):body=who+body[1:]
                date=("，日期"+row["event_day"]) if row["event_day"] else ""
                picked.append((i,f"{when} {who}曾说（{row['subject']}，{row['topic']}{date}）"+json.dumps(body,ensure_ascii=False)))
    return "\n".join(line for _,line in sorted(picked))


def manage(archive, actor, data):
    page=data.get('page',0)
    if type(page)!=int or not 0<=page<=1000000:raise ValueError("页码无效")
    with archive.db() as d:
        op=data.get("op","list")
        if op!="list":
            d.execute("BEGIN IMMEDIATE")
            src=data.get("src")
            if type(src)!=int or not 0<src<2**63:raise ValueError("编号无效")
            row=d.execute("""SELECT f.*, m.ts,m.turn FROM memories f JOIN messages m ON m.id=f.src
                 WHERE f.src=? AND m.actor=?""",(src,actor)).fetchone()
            if not row or row["revision"]!=data.get("revision") or row["turn"]!=data.get("turn"):
                raise ValueError("记录已变化，请刷新后重试。")
            if op=="hide" and row["status"]!="hidden":
                d.execute("UPDATE memories SET prior=status,status='hidden',revision=revision+1,vector=NULL WHERE src=?",(src,))
            elif op=="restore" and row["status"]=="hidden":
                d.execute("UPDATE memories SET status=prior,prior=NULL,revision=revision+1 WHERE src=?",(src,))
                if row["prior"]=="active":extract(d,(src,actor,row["text"],row["ts"]))
            elif op=="edit" and row["status"]!="hidden":
                text=data.get("text")
                if not isinstance(text,str) or not useful(text.strip()) or not 1<=len(text.strip())<=2500:
                    raise ValueError("请输入有效内容，最多 2500 字。")
                text=text.strip()
                d.execute("UPDATE memories SET text=?,vector=NULL,revision=revision+1,status='active' WHERE src=?",(text,src))
                extract(d,(src,actor,text,row["ts"]))
            else:raise ValueError("无法执行该操作。")
        rows=d.execute("""SELECT src,topic,text,subject,status,revision,until,ts,turn,body FROM memories f
            JOIN messages m ON f.src=m.id WHERE actor=? ORDER BY src DESC LIMIT 13 OFFSET ?""",
            (actor,page*12)).fetchall()
        items=[]
        for r in rows[:12]:
            state={"active":"生效","hidden":"已停用","superseded":"已更新"}[r["status"]]
            if state=="生效" and r["until"] and r["until"]<=datetime.now(LOCAL).isoformat():state="已过期"
            date=datetime.fromisoformat(r["ts"]).astimezone(LOCAL).strftime("%Y-%m-%d %H:%M")
            items.append(dict(r,heading=f"{date} · {r['topic']} · {state}"))
    if op!="list":archive.index.wake.set()
    return {"items":items,"more":len(rows)>12,"page":page,
            "mode":"语义 + 关键词" if archive.index.ready and DLL.exists() else "关键词",
            "space":"测试空间" if archive.testing else "双人空间"}


def backup(path,force=False):
    """One verified snapshot per day, rotating within this space only."""
    if not path.is_file():return
    folder=path.parent/"backups"/path.stem
    folder.mkdir(parents=True,exist_ok=True)
    name=folder/(datetime.now(LOCAL).strftime("%Y-%m-%d")+".sqlite3")
    if name.exists() and not force:return name
    import tempfile
    with tempfile.TemporaryDirectory(dir=folder) as td:
        partial=Path(td)/"snapshot.sqlite3"
        source=sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)
        dest=sqlite3.connect(partial)
        try:
            source.backup(dest,pages=512,sleep=.05)
            dest.execute("PRAGMA journal_mode=DELETE")
            if dest.execute("PRAGMA quick_check").fetchone()[0]!="ok":raise ValueError("备份校验失败")
        finally:
            dest.close()
            source.close()
        os.replace(partial,name)
    for old in sorted(folder.glob("????-??-??.sqlite3"))[:-7]:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}\.sqlite3",old.name) and not old.is_symlink():old.unlink()
    return name

def daily(archive,end):
    while not end.wait(900):
        try:backup(archive.path)
        except (OSError,ValueError,sqlite3.Error):pass
