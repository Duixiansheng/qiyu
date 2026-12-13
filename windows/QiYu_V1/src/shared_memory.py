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
NOTICE = '共享空间内的新聊天会保存在这台电脑，已配对成员均可查询。'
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
        self.path=Path(path)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        with self.db() as d:
            d.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS actors(id TEXT PRIMARY KEY,label TEXT NOT NULL UNIQUE COLLATE NOCASE);
                CREATE TABLE IF NOT EXISTS credentials(hash TEXT PRIMARY KEY, actor TEXT NOT NULL REFERENCES actors(id), created TEXT NOT NULL, revoked TEXT);
                CREATE UNIQUE INDEX IF NOT EXISTS one_active_device ON credentials(actor) WHERE revoked IS NULL;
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
    def query(self,who=None,start=None,end=None,term='',limit=8,role='user'):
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
            rows=d.execute(sql+' WHERE '+' AND '.join(filters)+' ORDER BY m.ts DESC,m.id DESC LIMIT ?',(*args,min(limit,20))).fetchall()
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
            raise ValueError('有多台手机，请告诉我设备名。例如：查记忆 手机 A 昨天')
        if value in ("电脑用户",):return DESKTOP
        with self.db() as d:
            row=d.execute("SELECT id FROM actors WHERE label=? COLLATE NOCASE AND id!='assistant_reserved'",(value,)).fetchone()
            if not row:raise ValueError('没找到这个身份；请用配对时显示的名字。')
            return row[0]
    def recall(self,text,actor):
        spec=recall_query.parse(text,(self.name(DESKTOP),*(d['label'] for d in self.devices())))
        if spec is None:return None
        if spec.help:return '试试问「他昨天和你说了什么？」或「查记忆 电脑用户 上周 电影」。'
        try:
            selected=self.target(spec.actor,actor)
            lo,hi=recall_query.dates(spec.date,datetime.now(CHINA))
            if len(spec.term)>120:return '请把检索关键词缩短到 120 字以内。'
            hits=self.query(selected,lo,hi,spec.term,8,role=spec.role)
        except ValueError as ex:
            return str(ex) if str(ex).startswith(('有多','没找到','日期格式')) else '日期不对，请换一个有效日期。'
        if not hits:return '共享记录里没有找到符合条件的原话。试试换个日期或关键词。'
        lines=['找到 '+str(len(hits))+' 条原话（北京时间，由新到旧）：']
        for r in hits:
            time=datetime.fromisoformat(r['ts']).astimezone(CHINA).strftime('%m-%d %H:%M')
            quote=r['body']
            if len(quote)>360:quote=quote[:360]+'…（节选）'
            label=r['label'] if spec.role=='user' else '栖语回复给'+r['label']
            lines.append(f"【{label} · {time}】「{quote}」")
        return '\n\n'.join(lines)
