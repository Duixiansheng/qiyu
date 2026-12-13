"""Deliberately deterministic retrieval; never asks the language model to invent quotes."""
from dataclasses import dataclass
from datetime import datetime, timedelta
import re, unicodedata

PUNCT=' ，。？?、!！：:；;'
DATES=r'\d{4}-\d{2}-\d{2}|\d{4}年\d{1,2}月\d{1,2}[日号]|今天|昨天|昨日|前天|刚才|最近(?:[1-9]|1[0-4])天|近(?:[1-9]|1[0-4])天|最近|过去(?:[1-9]|1[0-4])天|这个星期|这个礼拜|本周|这周|上个星期|上个礼拜|上周末|上周|上星期'
DATE=re.compile(DATES)
CMD=re.compile(r'^(?:查记忆|查看记忆|查聊天记录|查询聊天记录|查记录)[：:，,\s]*')
LEAD=re.compile(r'^(?:(?:你知道|你记不记得|你还记得|你记得|请问|麻烦你|帮我看看|帮我查一下|帮我查查|帮我找找|查一下|能不能告诉我|告诉我|看看|找找|请|帮我)\s*)+')
KEYWORD=re.compile(r'[「“"]([^」”"]{1,120})[」”"]')
TAIL=r'(?:都|还|曾经|之前|以前|有没有|有没|有|是否|是不是|能不能|已经|刚刚|跟你|和你|对你|跟栖语|和栖语|对栖语|向你|向栖语|提到过|提过|提了|说过|聊过|提到|提及|聊起|说起|聊到|说到|说了|聊了|说|聊|的原话|原话|的记录|记录|了吗|了没有|过没有|一下|的话题|有关的|相关的|有关|相关|的事|吗|了|呢|的)'
REPLY=re.compile(r'(?:怎么|如何|是怎么)?\s*(?:回复|回答|回)(?:了)?')
ALIASES=('对方','我对象','我老婆','我女朋友','我男朋友','她','他','老婆','女朋友','男朋友','我','我们','大家','两个人','电脑用户')

@dataclass(frozen=True)
class Recall:
    actor:str|None=None
    date:str|None=None
    term:str=''
    role:str='user'
    help:bool=False

def dates(term,now):
    if term is None:return None,None
    if term in ('刚才','最近'):
        return now-timedelta(hours=1 if term=='刚才' else 24*7),now
    m=re.fullmatch(r'(?:近|最近|过去)(\d{1,2})天',term)
    if m:return now-timedelta(days=int(m[1])),now
    local=now.replace(hour=0,minute=0,second=0,microsecond=0)
    if term in ('本周','这周','这个星期','这个礼拜','上周','上星期','上个星期','上个礼拜','上周末'):
        this=local-timedelta(days=local.weekday())
        if term in ('本周','这周','这个星期','这个礼拜'):return this,now
        if term=='上周末':return this-timedelta(days=2),this
        return this-timedelta(days=7),this
    if re.match(r'\d{4}',term):
        chars=re.findall(r'\d+',term)
        if len(chars)!=3:raise ValueError('日期格式请用 2026-12-13。')
        start=local.replace(year=int(chars[0]),month=int(chars[1]),day=int(chars[2]))
    else:start=local-timedelta(days={'昨天':1,'昨日':1,'前天':2}.get(term,0))
    return start,start+timedelta(days=1)

def _take_actor(s,actors):
    extras=sorted(set(actors)|set(ALIASES),key=lambda a:-len(a))
    for actor in extras:
        if s.startswith(actor):
            if actor=='我' and len(s)>1 and s[1] in '觉得想要们':continue
            return actor,s[len(actor):].lstrip(PUNCT)
    return None,s

def _topic(text,role):
    m=KEYWORD.search(text)
    if m:return m[1].strip()
    text=text.strip(PUNCT)
    if role=='assistant':text=REPLY.sub('',text)
    text=re.sub(r'^(?:跟|给|对|向|在)?(?:栖语|你)(?:怎么|如何)?','',text)
    text=re.sub(r'^(?:关于|有关|与|跟)','',text)
    for _ in range(20):
        next_=re.sub('^'+TAIL,'',text).strip(PUNCT)
        next_=re.sub(TAIL+'$','',next_).strip(PUNCT)
        if next_==text:break
        text=next_
    if text in ('什么','啥','些什么','哪些','东西','内容','事情','什么话','怎么样','是怎样','怎么说','全文','原文','什么话题','哪些话题','什么内容','什么事','哪些事','哪几件事'):return ''
    return text

def parse(text,actors=()):
    if not isinstance(text,str) or not 0<len(text)<=420:return None
    raw=unicodedata.normalize('NFKC',text).strip(PUNCT)
    explicit=CMD.match(raw)
    work=raw[explicit.end():] if explicit else LEAD.sub('',raw)
    work=work.strip(PUNCT)
    if not work:return Recall(help=True) if explicit else None
    if re.search(r'\b(?:ignore|system)\b',work,re.I) and not explicit:
        return None
    date=None
    lead=DATE.match(work)
    if lead:
        date=lead[0];work=work[lead.end():].strip(PUNCT)
    if work.startswith(('你','栖语')) and REPLY.search(work):
        work=work.removeprefix('栖语').removeprefix('你').lstrip(PUNCT)
        match=DATE.match(work)
        if not date and match:date=match[0];work=work[match.end():].strip(PUNCT)
        work=re.sub(r'^(?:是)?(?:怎么|如何)?\s*(?:回复|回答|回)(?:了)?','',work)
        work=re.sub(r'^(?:给|了)','',work)
        actor,rest=_take_actor(work,actors)
        if actor and (date or explicit):return Recall(actor,date,_topic(rest,'assistant'),'assistant')
    actor,rest=_take_actor(work,actors)
    if not actor and explicit:
        tokens=work.split(maxsplit=1)
        if len(tokens)>1 and (DATE.match(tokens[1]) or tokens[0] in actors):actor=tokens[0];rest=tokens[1]
        elif DATE.fullmatch(work):return Recall(None,work)
        else:return Recall(None,date,_topic(work,'user'))
    if not actor:return None
    if not date:
        m=DATE.match(rest)
        if m:date=m[0];rest=rest[m.end():].strip(PUNCT)
        else:
            m=DATE.match(re.sub(r'^(?:跟你|和你|对你)\s*','',rest))
            if m:
                date=m[0];rest=re.sub(r'^(?:跟你|和你|对你)\s*','',rest)[m.end():].strip(PUNCT)
    if not explicit and not re.search(r'(?:说了|聊了|聊过|说过|提到|提过|聊起|说起|原话|聊天记录|回复|回答|聊到|说到|聊什么|说什么|说的|聊的|提了|(?:聊|提|说).{1,85}(?:了吗|过吗))',rest):
        return None
    if not explicit and not date and not re.search(r'(?:说过|聊过|提到过|提过|原话|记录|以前|之前|跟你|和你|回复|回答)',rest):
        return None
    if not explicit and re.search(r'(?:应该|打算|将来|未来|怎么才能|会不会)',rest):
        return None
    role='assistant' if REPLY.search(rest) and re.search(r'(?:你|栖语|回复了|回答了|怎么回复|如何回复)',rest) else 'user'
    return Recall(actor,date,_topic(rest,role),role)
