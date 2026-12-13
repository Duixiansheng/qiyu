from __future__ import annotations
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib, re, secrets, sqlite3
from pathlib import Path
import recall_query

CHINA = timezone(timedelta(hours=8))
DESKTOP = 'desktop'
TOKEN = re.compile(r'[A-Za-z0-9_-]{43}')
MID = re.compile(r'[a-zA-Z0-9_-]{16,64}')
NOTICE = '普通聊天自动共享记忆，另一方可能通过回答了解你的发言。个人设定分开。'
COMMAND = re.compile(r'^(?:查记忆|查看记忆|查聊天记录|查记录)[：:，,\s]*')
NATURAL = re.compile(r'^(?:(?:你知道|你记得|请问)\s*)?(我|对方|他|她|电脑用户)(今天|昨天|昨日|前天|刚才|最近)?\s*(?:都|曾经|之前)?(?:跟你|和你|对你)?\s*(?:说了什么|说了啥|说过什么|聊了什么|聊了啥)[吗？?。！!\s]*$')
def digest(value):
    return hashlib.sha256(value.encode('ascii')).hexdigest()
def day_bounds(which, now=None):
    now=(now or datetime.now(CHINA)).astimezone(CHINA)
    if which in ('最近','刚才'):
        return now-timedelta(hours=1 if which=='刚才' else 24*7),now
    date=now.date()-timedelta(days={'昨天':1,'昨日':1,'前天':2}.get(which,0))
    lo=datetime(date.year,date.month,date.day,tzinfo=CHINA)
    return lo,lo+timedelta(days=1)
def stamp(dt=None):
    return (dt or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat(timespec='microseconds')
def label_ok(name):
    return isinstance(name,str) and 1<=len(name.strip())<=24 and not any(ord(c)<32 or ord(c)==127 for c in name)

class Archive:
    def __init__(self,path):
        self.testing=False
        self.path=Path(path)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.db() as d:
            d.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS actors(id TEXT PRIMARY KEY,label TEXT NOT NULL UNIQUE COLLATE NOCASE);
                CREATE TABLE IF NOT EXISTS credentials(hash TEXT PRIMARY KEY, actor TEXT NOT NULL REFERENCES actors(id), created TEXT NOT NULL, revoked TEXT);
                CREATE UNIQUE INDEX IF NOT EXISTS one_active_device ON credentials(actor) WHERE revoked IS NULL;
                CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY AUTOINCREMENT,
                    actor TEXT NOT NULL REFERENCES actors(id), body TEXT NOT NULL, UNIQUE(actor,body));
                CREATE TABLE IF NOT EXISTS profiles(actor TEXT PRIMARY KEY REFERENCES actors(id),
                    nickname TEXT NOT NULL, persona TEXT NOT NULL, temperature REAL);
                CREATE TABLE IF NOT EXISTS messages(id INTEGER PRIMARY KEY, actor TEXT NOT NULL REFERENCES actors(id),
                    turn TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('user','assistant')), ts TEXT NOT NULL, body TEXT NOT NULL,
                    kind TEXT NOT NULL DEFAULT 'chat', UNIQUE(actor,turn,role));
                CREATE INDEX IF NOT EXISTS by_actor_time ON messages(actor,ts);
                CREATE VIRTUAL TABLE IF NOT EXISTS message_index USING fts5(body,content='messages',content_rowid='id',tokenize='trigram');
                CREATE TRIGGER IF NOT EXISTS msg_i AFTER INSERT ON messages BEGIN
                  INSERT INTO message_index(rowid,body) VALUES(new.id,new.body);
                END;
                CREATE TRIGGER IF NOT EXISTS msg_d AFTER DELETE ON messages BEGIN
                  INSERT INTO message_index(message_index,rowid,body) VALUES('delete',old.id,old.body);
                END;
                INSERT OR IGNORE INTO actors VALUES ('desktop','电脑用户');
                INSERT OR IGNORE INTO actors VALUES ('assistant_reserved','栖语');
            """)
            d.execute('BEGIN IMMEDIATE')
            columns={c['name'] for c in d.execute('PRAGMA table_info(messages)')}
            if 'shared' not in columns:
                d.execute("ALTER TABLE messages ADD COLUMN shared INTEGER NOT NULL DEFAULT 0")
            if 'kind' not in columns:d.execute("ALTER TABLE messages ADD COLUMN kind TEXT NOT NULL DEFAULT 'chat'")
    @contextmanager
    def db(self):
        d=sqlite3.connect(self.path,timeout=4)
        d.row_factory=sqlite3.Row
        d.execute('PRAGMA foreign_keys=ON')
        d.execute('PRAGMA secure_delete=ON')
        try:
            with d:yield d
        finally:d.close()
    def devices(self):
        with self.db() as d:
            return [dict(row) for row in d.execute(
              "SELECT id,label,EXISTS(SELECT 1 FROM credentials c WHERE c.actor=actors.id AND c.revoked IS NULL) AS active FROM actors WHERE id NOT IN ('desktop','assistant_reserved') ORDER BY label")]
    def issue(self,name,rebind=None):
        if not label_ok(name):raise ValueError('给手机起一个 1 到 24 字的名字。')
        name=name.strip()
        if name in {'我','他','她','对方','电脑用户','栖语'}:raise ValueError('这个名字是保留称呼，请为手机换个名字。')
        key=secrets.token_urlsafe(32)
        with self.db() as d:
            d.execute('BEGIN IMMEDIATE')
            if rebind:
                if rebind in (DESKTOP,'assistant_reserved') or not d.execute("SELECT 1 FROM actors WHERE id=? AND label=?",(rebind,name)).fetchone():
                    raise ValueError('找不到要换绑的设备。')
                d.execute('UPDATE credentials SET revoked=? WHERE actor=? AND revoked IS NULL',(stamp(),rebind))
                actor=rebind
            else:
                actor=secrets.token_hex(16)
                try:d.execute('INSERT INTO actors VALUES(?,?)',(actor,name))
                except sqlite3.IntegrityError:raise ValueError('这个名字已有设备；请在设备管理里换绑。')
            d.execute('INSERT INTO credentials(hash,actor,created) VALUES(?,?,?)',(digest(key),actor,stamp()))
        return key
    def identify(self,key):
        if not TOKEN.fullmatch(key or ''):return None
        with self.db() as d:
            row=d.execute('SELECT actor FROM credentials WHERE hash=? AND revoked IS NULL',(digest(key),)).fetchone()
            return row[0] if row else None
    def revoke(self,actor):
        with self.db() as d:return bool(d.execute('UPDATE credentials SET revoked=? WHERE actor=? AND revoked IS NULL',(stamp(),actor)).rowcount)
    def save(self,actor,turn,role,body,when=None,kind="chat"):
        if kind not in ("chat","recall") or not MID.fullmatch(turn) or role not in ('user','assistant') or not isinstance(body,str) or not 0<len(body.strip())<=24000:raise ValueError('消息无效。')
        with self.db() as d:
            d.execute('INSERT OR IGNORE INTO messages(actor,turn,role,ts,body,kind) VALUES(?,?,?,?,?,?)',(actor,turn,role,stamp(when),body,kind))
            row=d.execute('SELECT body FROM messages WHERE actor=? AND turn=? AND role=?',(actor,turn,role)).fetchone()
            if row[0]!=body:raise ValueError('消息编号已被使用。')
    def query(self,who=None,start=None,end=None,term='',limit=8,role='user',offset=0):
        sql='SELECT m.id,m.role,m.ts,m.body,a.label FROM messages m JOIN actors a ON a.id=m.actor'
        filters=['m.role=?',"m.kind='chat'"];args=[role]
        if who:filters.append('m.actor=?');args.append(who)
        if start:filters.append('m.ts>=?');args.append(stamp(start))
        if end:filters.append('m.ts<?');args.append(stamp(end))
        if term:
            filters.append('instr(m.body,?)>0');args.append(term)
            if len(term)>=3 and '\x00' not in term:
                filters.append('m.id IN (SELECT rowid FROM message_index WHERE message_index MATCH ?)')
                args.append('"'+term.replace('"','""')+'"')
        with self.db() as d:
            rows=d.execute(sql+' WHERE '+' AND '.join(filters)+' ORDER BY m.ts DESC,m.id DESC LIMIT ? OFFSET ?',(*args,min(limit,20),offset)).fetchall()
        return [dict(r) for r in rows]
    def profile(self,actor):
        with self.db() as d:
            row=d.execute('SELECT nickname,persona,temperature FROM profiles WHERE actor=?',(actor,)).fetchone()
            return dict(row) if row else {'nickname':'','persona':'','temperature':None}
    def set_profile(self,actor,value):
        nick,persona,temp=(value.get('nickname',''),value.get('persona',''),value.get('temperature'))
        if not isinstance(nick,str) or not isinstance(persona,str) or len(nick)>24 or len(persona)>1400 or (
           nick.strip() and not label_ok(nick)) or any(ord(c)<32 and c not in '\r\n\t' for c in persona):
            raise ValueError('称呼最多 24 字，设定最多 1400 字。')
        if temp is not None and (type(temp) not in (int,float) or not 0<=temp<=1.5):
            raise ValueError('温度限 0 到 1.5；留空即用默认。')
        with self.db() as d:
            d.execute('INSERT INTO profiles VALUES(?,?,?,?) ON CONFLICT(actor) DO UPDATE SET nickname=excluded.nickname,persona=excluded.persona,temperature=excluded.temperature',
                (actor,nick.strip(),persona.strip(),temp))
        return self.profile(actor)
    def clear_own(self,actor):
        with self.db() as d:return d.execute('DELETE FROM messages WHERE actor=?',(actor,)).rowcount
    def name(self,actor):
        with self.db() as d:
            row=d.execute('SELECT label FROM actors WHERE id=?',(actor,)).fetchone()
            return row[0] if row else ''
    def target(self,value,actor):
        if not value or value in ('大家','我们','两个人'):return None
        if value=='我':return actor
        if value in ('他','她','对方','我对象','我老婆','我女朋友','我男朋友','老婆','女朋友','男朋友'):
            if actor!=DESKTOP:return DESKTOP
            other=[d['id'] for d in self.devices() if d['active']]
            if len(other)==1:return other[0]
            raise ValueError('没找到可用的对方身份，只能查询自己的原话')
        if value in ("电脑用户",):return DESKTOP
        with self.db() as d:
            row=d.execute("SELECT id FROM actors WHERE label=? COLLATE NOCASE AND id!='assistant_reserved'",(value,)).fetchone()
            if not row:raise ValueError('没找到这个身份；请用配对时显示的名字。')
            return row[0]
    def recent(self,actor):
        with self.db() as d:
            rows=d.execute("""SELECT u.body AS q,a.body AS r FROM messages u JOIN messages a
              ON a.actor=u.actor AND a.turn=u.turn AND a.role='assistant'
              WHERE u.actor=? AND u.role='user' AND u.kind='chat' ORDER BY u.id DESC LIMIT 10""",(actor,)).fetchall()
        return [{"role":role,"content":row[col]} for row in reversed(rows)
                for role,col in (("user","q"),("assistant","r"))]

    def finish(self,actor,turn,question,answer):
        if not answer.strip() or len(answer)>24000:
            raise ValueError("回复为空或太长。")
        with self.db() as d:
            for role,body in (("user",question),("assistant",answer)):
                d.execute("INSERT INTO messages(actor,turn,role,ts,body,kind,shared) VALUES(?,?,?,?,?,'chat',?)",
                          (actor,turn,role,stamp(),body,int(role=='user')))

    def replay(self,actor,turn,question):
        with self.db() as d:
            rows=dict(d.execute("SELECT role,body FROM messages WHERE actor=? AND turn=?",(actor,turn)))
        if rows and rows.get("user")!=question:
            raise ValueError("该消息编号已使用。")
        return rows.get("assistant")

    def notes(self,actor):
        with self.db() as d:
            return [dict(r) for r in d.execute("""SELECT id,body,actor=? AS mine FROM notes
                ORDER BY id DESC""",(actor,))]

    @staticmethod
    def identity_question(text):
        compact=re.sub(r"[\s，。？！,.!?～~]+","",text).lower()
        if compact in {"我是谁","我叫什么","我叫什么名字","你知道我是谁吗","你还记得我是谁吗","你记得我叫什么吗","你怎么称呼我","你叫我什么","我的昵称是什么"}:
            return "user"
        if compact in {"你是谁","你叫什么","你叫什么名字","你叫什么呀","你是哪个","你是栖语吗"}:
            return "assistant"
        return None

    def ordinary(self,actor,question):
        """Return recent and topic-matched user messages, balanced across both speakers."""
        import json
        def terms(s):
            return {word[i:i+2] for word in re.findall(r'[\w]+',s.lower())
                    for i in range(len(word)-1)}
        keys=terms(question)
        selected=[]
        with self.db() as d:
            for person in (DESKTOP, *(p["id"] for p in self.devices() if p["active"])):
                rows=d.execute("""SELECT id,ts,body FROM messages
                    WHERE actor=? AND shared=1 AND role='user' AND kind='chat'
                    ORDER BY id DESC LIMIT 400""",(person,)).fetchall()
                rows=[r for r in rows if not self.identity_question(r["body"])
                      and r["body"].strip(" ！。!?？~").lower() not in {"你好","hi","hello","嗨","在吗","嗯","好的","谢谢"}]
                recent=rows[:2]
                ranked=sorted(((len(keys & terms(r["body"])),r["id"],r)
                               for r in rows[2:]),reverse=True)
                recent.extend(r for score,_,r in ranked[:3] if score)
                who="当前用户" if person==actor else "对方"
                for row in recent:
                    body=row["body"]
                    if body.startswith("我") and not body.startswith("我们"):
                        body=who+body[1:]
                    if len(body)>300:
                        pos=max((body.lower().find(k) for k in keys),default=-1)
                        start=max(0,pos-120)
                        body=("…" if start else "")+body[start:start+300]+"…"
                    when=datetime.fromisoformat(row["ts"]).astimezone(CHINA).strftime("%Y-%m-%d %H:%M")
                    selected.append((row["id"],f"{when} {who}曾说："+json.dumps(body,ensure_ascii=False)))
        return "\n".join(line for _,line in sorted(selected))

    def context(self,actor,question=""):
        # Store facts separately from transcripts. Never include either user's settings here.
        import json
        facts=[]
        for n in self.notes(actor):
            who="当前用户" if n["mine"] else "对方"
            body=n["body"]
            if body.startswith("我") and not body.startswith("我们"):
                body=who+body[1:]
            facts.append(who+"分享的事实："+json.dumps(body,ensure_ascii=False))
        if question:
            history=self.ordinary(actor,question)
            if history:facts.append("普通对话摘录（北京时间，从旧到新）\n"+history)
        return "\n".join(facts) or "暂无共同记忆。"

    def recall(self,text,actor):
        text=text.strip()
        if self.testing:
            names=["平板","测试机","测试平板"]
            names.extend(self.profile(x["id"])["nickname"] for x in self.devices() if x["active"])
            if any(n and text.startswith(n) and text[len(n):].rstrip("？?。") in
                   ("是谁","是我对象吗","是我女朋友吗","是什么身份") for n in names):
                return "这是测试平板上的配置名，不代表现实中的人。"
        identity=self.identity_question(text)
        if identity=="user":
            nick=self.profile(actor)["nickname"]
            if self.testing and actor!=DESKTOP:return f"你正在用测试平板，当前昵称是「{nick or self.name(actor)}」。"
            if nick:return f"你是{nick}呀。"
            return "你正在用电脑和我聊天。你想让我怎么称呼你？" if actor==DESKTOP else f"我这里的配对名是「{self.name(actor)}」。你想让我怎么称呼你？"
        if identity=="assistant":
            return "我是栖语呀。现在是测试空间，电脑和平板可以一起试聊。" if self.testing else "我是栖语，平时可以陪你们聊天、一起想办法。"
        if text.startswith("共同记住"):
            body=text[4:].lstrip(" ：:，,").strip()
            if not 1<=len(body)<=120:
                return "请在「共同记住」后写 1 到 120 字。"
            with self.db() as d:
                d.execute("BEGIN IMMEDIATE")
                if d.execute("SELECT 1 FROM notes WHERE actor=? AND body=?",(actor,body)).fetchone():
                    return "这条已经记下了。"
                if d.execute("SELECT count(*) FROM notes WHERE actor=?",(actor,)).fetchone()[0]>=8:
                    return "每人可写 8 条，请先查看共同记忆，忘掉过期的内容。"
                number=d.execute("INSERT INTO notes(actor,body) VALUES(?,?)",(actor,body)).lastrowid
            return f"已写入共同记忆 #{number}，双方都可查看。"
        if text.startswith("忘掉共同记忆"):
            key=text[6:].strip(" #：:")
            if not re.fullmatch("[0-9]{1,15}",key):
                return "例如「忘掉共同记忆 3」，只能删除自己写的条目。"
            with self.db() as d:
                ok=d.execute("DELETE FROM notes WHERE actor=? AND id=?",(actor,int(key))).rowcount
            return "已删除。之前对话中提到的内容仍可能保留，请新建对话。" if ok else "没有这条记忆，或它由对方添加。"
        if text in ("共同记忆","查看共同记忆","我们的记忆"):
            lines=[f"#{n['id']} · {'我' if n['mine'] else '对方'}：{n['body']}" for n in self.notes(actor)]
            with self.db() as d:
                counts=dict(d.execute("""SELECT actor,count(*) FROM messages WHERE role='user'
                  AND shared=1 AND kind='chat' AND (actor='desktop' OR actor IN
                  (SELECT actor FROM credentials WHERE revoked IS NULL)) GROUP BY actor"""))
            mine=counts.get(actor,0)
            status=f"自动记忆已开启 · 可参考的普通发言\n我 {mine} 条，对方 {sum(counts.values())-mine} 条。\n直接问「对方最近聊了什么？」就可以。"
            return status+"\n\n置顶记忆\n"+("\n".join(lines) if lines else "还没有置顶内容。普通聊天无需置顶。")

        if text.startswith("查看原文 "):
            key=text.split()[-1]
            if not re.fullmatch("[0-9]{1,15}",key):return "例如「查看原文 3」。"
            with self.db() as d:
                row=d.execute("SELECT body FROM messages WHERE actor=? AND id=? AND kind='chat'",(actor,int(key))).fetchone()
            return row[0] if row else "没有找到你的这条原文。"
        page=1
        match=re.fullmatch(r"(查记忆.*?)\s+第(\d{1,6})页",text)
        if match:
            text=match[1];page=max(1,int(match[2]))
        spec=recall_query.parse(text,(self.name(DESKTOP),*(d['label'] for d in self.devices())))
        if spec is None:return None
        if spec.help:return '试试问「我昨天和你说了什么？」或「查记忆 我 上周 电影」。'
        try:
            selected=self.target(spec.actor,actor)
            if selected is not None and selected!=actor:
                if not text.startswith(("查记忆","查聊天记录","查记录","查看记忆")):
                    return None
                return "原文列表只显示本人记录。可以直接问我对方聊过的内容。"
            selected=actor
            lo,hi=recall_query.dates(spec.date,datetime.now(CHINA))
            if len(spec.term)>120:return '请把检索关键词缩短到 120 字以内。'
            hits=self.query(selected,lo,hi,spec.term,9,role=spec.role,offset=(page-1)*8)
        except ValueError as ex:
            return str(ex) if str(ex).startswith(('有多','没找到','日期格式')) else '日期不对，请换一个有效日期。'
        if not hits:return '共享记录里没有找到符合条件的原话。试试换个日期或关键词。'
        lines=[f'我的记录 · 第{page}页（北京时间） · 查看原文 编号']
        if len(hits)>8:lines.append(f'下一页：{text} 第{page+1}页')
        hits=hits[:8]
        for r in hits:
            time=datetime.fromisoformat(r['ts']).astimezone(CHINA).strftime('%m-%d %H:%M')
            quote=r['body']
            if len(quote)>360:quote=quote[:360]+'…（节选）'
            label=r['label'] if spec.role=='user' else '栖语回复给'+r['label']
            lines.append(f"#{r['id']}【{label} · {time}】「{quote}」")
        return '\n\n'.join(lines)
