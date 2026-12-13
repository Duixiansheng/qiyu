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

def useful(text):
    return text.strip(" ！。!?？~").lower() not in {"","你好","hi","hello","嗨","在吗","嗯","好的","谢谢"}

def extract(d, row):
    src,actor,body,ts=row
    if not useful(body):return
    # Never promote questions, quotations or inferred claims to personal facts.
    topic="原话"
    if not re.search(r"[?？吗]|假如|如果|比如|例如|假设|他说|她说|[「“]",body):
        if re.match(r"^我(?:现在|最近|一直|平时|最|特别|很|比较|更|已经|不再|不)*(?:喜欢|爱吃|爱喝|讨厌|偏爱|不吃|不喝)",body):
            topic="偏好"
        elif re.match(r"^我(?:叫|目前住在|住在|从事|正在学|在学|的专业是)",body):
            topic="个人信息"
    d.execute("INSERT OR IGNORE INTO memories(src,topic,text) VALUES(?,?,?)",(src,topic,body))

def init(archive):
    with archive.db() as d:
        schema(d)
        for row in d.execute("""SELECT id,actor,body,ts FROM messages WHERE role='user' AND shared=1
                AND kind='chat' AND id NOT IN(SELECT src FROM memories) ORDER BY id"""):
            if not archive.identity_question(row[2]):extract(d,row)

def enable(d):
    if not DLL.exists() or not hasattr(d,"enable_load_extension"):return False
    if hashlib.sha256(DLL.read_bytes()).hexdigest()!=HASH:return False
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
        if res.status!=200:raise OSError("Embedding service unavailable")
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
        threading.Thread(target=self.run,daemon=True,name="local-memory").start()
    def run(self):
        manifest=ROOT/"models/manifests/registry.ollama.ai/library/qwen3-embedding/0.6b"
        while not self.stop.is_set():
            try:
                if not self.ready:
                    try:embed(["准备"],30)
                    except ConnectionRefusedError:
                        exe=shutil.which("ollama.exe")
                        if not exe or not manifest.exists():raise
                        env=dict(os.environ,OLLAMA_HOST="127.0.0.1:11449",OLLAMA_NO_CLOUD="1",OLLAMA_MODELS=str(ROOT/"models"))
                        self.child=subprocess.Popen([exe,"serve"],env=env,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),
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

def grams(s):
    return set(t[i:i+2] for t in re.findall(r"[\w]+",s.lower()) for i in range(len(t)-1))

def retrieve(archive,actor,question):
    words=grams(question)
    now=datetime.now(LOCAL).isoformat()
    active=""" FROM memories f JOIN messages m ON f.src=m.id WHERE m.actor=? AND m.shared=1
           AND m.role='user' AND f.status='active' AND (f.until IS NULL OR f.until>?) """
    fields="SELECT src,ts,f.text AS body,topic"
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
            who="当前用户" if actor==person else "对方"
            for i in ids[:5]:
                row=pool[i];body=row["body"]
                if len(body)>300:
                    pos=max((body.lower().find(k) for k in words),default=-1)
                    start=max(0,pos-120);body=("…" if start else "")+body[start:start+300]+"…"
                when=datetime.fromisoformat(row["ts"]).astimezone(LOCAL).strftime("%Y-%m-%d %H:%M")
                if body.startswith("我") and not body.startswith("我们"):body=who+body[1:]
                picked.append((i,f"{when} {who}曾说（{row['topic']}）"+json.dumps(body,ensure_ascii=False)))
    return "\n".join(line for _,line in sorted(picked))
