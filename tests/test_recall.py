import sqlite3, tempfile, uuid
from contextlib import closing
from datetime import datetime
from pathlib import Path
from recall_query import parse,dates,Recall
from shared_memory import Archive,DESKTOP,CHINA
aliases=('电脑用户','测试手机')
def assert_when(text,who,when,term='',role='user'):
    expected=Recall(who,when,term,role)
    assert parse(text,aliases)==expected,(text,parse(text,aliases),expected)
assert_when('他今天和你说了什么？','他','今天')
assert_when('对方上周提过电影吗？','对方','上周','电影')
assert_when('帮我看看她昨天都和你聊了什么','她','昨天')
assert_when('你上周是怎么回复我对象的？','我对象','上周','','assistant')
assert_when('你昨天怎么回答他的「电影」？','他','昨天','电影','assistant')
assert_when('他昨天聊电影了吗','他','昨天','电影')
assert_when('查记忆 电脑用户 2026年12月13日 电影','电脑用户','2026年12月13日','电影')
assert_when('我们上周聊过哪些话题？','我们','上周')
assert parse('最近三体这本书怎么样？',aliases) is None
assert parse('我今天应该说什么？',aliases) is None
assert parse('今天吃什么？',aliases) is None
assert parse('她明天会不会说过这个？',aliases) is None
assert parse('帮我写一份周报',aliases) is None
now=datetime(2026,12,14,9,tzinfo=CHINA)
assert [d.strftime('%Y-%m-%d') for d in dates('上周',now)]==['2026-12-07','2026-12-14']
assert [d.strftime('%Y-%m-%d') for d in dates('上周末',now)]==['2026-12-12','2026-12-14']
assert dates('昨天',now)[0].isoformat()=='2026-12-13T00:00:00+08:00'
with tempfile.TemporaryDirectory() as d:
 p=Path(d)/'v8-legacy.sqlite3'
 # A SQLite transaction context alone leaves the file open on Windows.
 with closing(sqlite3.connect(p)) as c, c:
  c.executescript("""
  CREATE TABLE actors(id TEXT PRIMARY KEY,label TEXT NOT NULL UNIQUE COLLATE NOCASE);
  CREATE TABLE messages(id INTEGER PRIMARY KEY, actor TEXT NOT NULL REFERENCES actors(id),
   turn TEXT NOT NULL, role TEXT NOT NULL CHECK(role IN ('user','assistant')), ts TEXT NOT NULL, body TEXT NOT NULL, UNIQUE(actor,turn,role));
  CREATE VIRTUAL TABLE message_index USING fts5(body,content='messages',content_rowid='id',tokenize='trigram');
  CREATE TRIGGER msg_i AFTER INSERT ON messages BEGIN INSERT INTO message_index(rowid,body) VALUES(new.id,new.body); END;
  INSERT INTO actors VALUES('desktop','电脑用户');
  INSERT INTO messages VALUES(1,'desktop','0123456789abcdef','user','2026-12-13T09:00:00.000000+00:00','V8 保存的电影原话。');
  """)
 a=Archive(p)
 assert a.query(DESKTOP,term='电影')[0]['body']=='V8 保存的电影原话。'
 a.save(DESKTOP,uuid.uuid4().hex,'user','查记忆 电脑用户 昨天 电影',kind='recall')
 assert len(a.query(DESKTOP,term='电影'))==1
 a.save(DESKTOP,uuid.uuid4().hex,'assistant','栖语的电影回复')
 assert a.query(DESKTOP,term='电影',role='assistant')[0]['body']=='栖语的电影回复'
 assert Archive(p).query(DESKTOP,term='电影')
print('V9_NATURAL_DATES_BOTH_ROLES_AND_V8_ARCHIVE_MIGRATION_PASS')
