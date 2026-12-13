import base64, http.client, hashlib, ipaddress, json, os, ssl, subprocess, tempfile, threading, uuid
from pathlib import Path
import shared_desktop as appmod
from shared_memory import *
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer

seen=[]
class Model(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def do_POST(self):
        payload=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        assert payload.get('messages',[])[-1]['role']=='user'
        seen.append(payload)
        if payload['messages'][-1]['content']=='失败测试':
            self.send_response(503);self.end_headers();return
        self.send_response(200);self.end_headers()
        self.wfile.write(b'{"message":{"content":"hello"},"done":true}\n')

def server(s):threading.Thread(target=s.serve_forever,daemon=True).start()
def call(s,path,data=None,token='',context=None,desktop=False):
    c=http.client.HTTPSConnection('127.0.0.1',s.server_port,context=context,timeout=4) if context else http.client.HTTPConnection('127.0.0.1',s.server_port,timeout=4)
    try:
        h={'Cookie':'qiyu='+token,'X-Qiyu-Memory':'auto'}
        if desktop:h['X-Qiyu-Desktop']=token
        if data is not None:h['Content-Type']='application/json'
        c.request('GET' if data is None else 'POST',path,None if data is None else json.dumps(data),h)
        r=c.getresponse()
        return r.status,r.getheader('Set-Cookie') or '',r.read().decode()
    finally:c.close()
def chat(s,body,token,context=None,desktop=False,turn=None,actor=None):
    data={'mode':'talk','messages':[{'role':'user','content':body}],'turn_id':turn or uuid.uuid4().hex}
    if actor:data['actor']=actor
    return call(s,'/api/chat',data,token,context,desktop)

with tempfile.TemporaryDirectory() as td:
    td=Path(td)
    cert=td/'cert.pem';key=td/'key.pem'
    subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','2','-subj','/CN=127.0.0.1','-addext','subjectAltName=IP:127.0.0.1','-keyout',str(key),'-out',str(cert)],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(cert,key)
    trusted=ssl.create_default_context(cafile=str(cert))
    office=appmod.SharedOffice(td/'state')
    model=ThreadingHTTPServer(('127.0.0.1',0),Model);server(model)
    lan=appmod.LanApp('127.0.0.1',0,appmod.MODEL,model.server_port,{'127.0.0.1'})
    lan.RequestHandlerClass=appmod.SharedHandler;lan.office=office;lan.net=ipaddress.ip_network('127.0.0.0/8');lan.context=ctx;lan.desktop=False
    desk=appmod.DesktopApp('127.0.0.1',0,appmod.MODEL,model.server_port,{'127.0.0.1'})
    desk.RequestHandlerClass=appmod.SharedHandler;desk.office=office;desk.desktop=True;office.lib=desk
    office.lan=lan;office.fingerprint=hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert.read_text())).hexdigest()
    lan.job=desk.job
    server(lan);server(desk)
    assert call(lan,'/api/status',context=trusted)[0]==401
    assert call(desk,'/desktop/status')[0]==403
    try:call(lan,'/api/status')
    except (http.client.RemoteDisconnected,ConnectionResetError):pass
    else:raise AssertionError('LAN accepted plaintext')
    def enroll(label,device=None):
        assert base64.b64decode(office.make_invite(label,device)).startswith(bytes.fromhex('89504e47'))
        invite=office.invite[0]
        assert call(lan,'/api/login',{'pin':invite},context=trusted)[0]==400
        status,cookie,_=call(lan,'/api/login',{'pin':invite,'shared_notice':True},context=trusted)
        assert status==200 and 'Secure' in cookie
        assert call(lan,'/api/login',{'pin':invite,'shared_notice':True},context=trusted)[0]==401
        return cookie.split(';')[0][5:]
    x=enroll('测试手机甲')
    try:office.make_invite("另一台")
    except ValueError:pass
    else:raise AssertionError("third member")
    assert call(desk,'/api/profile',{'nickname':'电脑昵称','persona':'电脑角色'},desk.session,desktop=True)[0]==200
    assert json.loads(call(lan,'/api/status',token=x,context=trusted)[2])['actor']=='测试手机甲'
    vals={'nickname':'月牙专用称呼','persona':'本机专用设定：每次两句话以内。','temperature':0.23,'actor':'desktop'}
    assert call(lan,'/api/profile',token=x,context=trusted)[0]==200
    assert call(lan,'/api/profile',vals,x,trusted)[0]==200
    assert call(lan,'/api/profile',{'temperature':3},x,trusted)[0]==400
    assert call(lan,'/api/profile',context=trusted)[0]==401
    assert '电脑角色' not in call(lan,'/api/profile',token=x,context=trusted)[2]
    assert "月牙专用称呼" in chat(lan,"我是谁？",x,trusted)[2]
    assert "电脑昵称" in chat(desk,"我叫什么名字",desk.session,desktop=True)[2]
    assert "我是栖语" in chat(lan,"你是谁",x,trusted)[2]
    assert "自动记忆已开启" in chat(lan,"查看共同记忆",x,trusted)[2]
    assert chat(lan,"临时聊 测试临时内容",x,trusted)[0]==200
    assert not office.archive.query(term="测试临时内容")
    assert chat(lan,'测试手机设定'  ,x,trusted)[0]==200
    assert '月牙专用称呼' in seen[-1]['messages'][0]['content']
    assert '本机专用设定' in seen[-1]['messages'][0]['content']
    assert seen[-1]['options']['temperature']==0.23
    assert '电脑角色' not in str(seen[-1])
    assert chat(desk,'今晚一起看电影',desk.session,desktop=True)[0]==200
    assert '月牙专用称呼' not in seen[-1]['messages'][0]['content']
    assert '电脑角色' in str(seen[-1])
    assert not office.archive.query(term='月牙专用称呼')
    turn=uuid.uuid4().hex
    assert chat(lan,'明天去书店',x,trusted,turn=turn,actor='desktop')[0]==200
    assert chat(lan,'明天去书店',x,trusted,turn=turn)[0]==200
    assert len(office.archive.query(office.archive.identify(x),term='书店'))==1
    assert not office.archive.query(DESKTOP,term='书店')
    assert '今晚一起看电影' in str(seen[-1]) and '电脑角色' not in str(seen[-1])
    assert '今晚一起看电影' not in chat(lan,'查记忆 电脑用户 今天 电影',x,trusted)[2]
    assert '明天去书店' not in chat(desk,'查记忆 最近',desk.session,desktop=True)[2]
    assert '明天去书店' in chat(lan,'查记忆 我 今天',x,trusted)[2]
    assert '已写入' in chat(lan,'共同记住 我喜欢草莓',x,trusted)[2]
    assert '对方' in chat(desk,'查看共同记忆',desk.session,desktop=True)[2]
    assert '没有这条' in chat(desk,'忘掉共同记忆 1',desk.session,desktop=True)[2]
    chat(desk,'给她买什么水果',desk.session,desktop=True)
    assert '草莓' in str(seen[-1]) and '书店' in str(seen[-1])
    assert '已删除' in chat(lan,'忘掉共同记忆 1',x,trusted)[2]
    assert '草莓' not in office.archive.context(DESKTOP)
    assert chat(lan,'失败测试',x,trusted)[0]==502 and not office.archive.query(term='失败测试')
    before=len(seen)
    turn=uuid.uuid4().hex
    chat(lan,'重试验证',x,trusted,turn=turn)
    chat(lan,'重试验证',x,trusted,turn=turn)
    assert len(seen)==before+1
    desk.job.acquire()
    from concurrent.futures import ThreadPoolExecutor
    import time
    with ThreadPoolExecutor(2) as pool:
        tasks=[pool.submit(chat,lan,'排队甲',x,trusted),pool.submit(chat,desk,'排队乙',desk.session,None,True)]
        time.sleep(.15)
        desk.job.release()
        assert all(t.result()[0]==200 for t in tasks)
    assert '排队甲' in call(lan,'/api/history',token=x,context=trusted)[2]
    assert '排队乙' not in call(lan,'/api/history',token=x,context=trusted)[2]
    assert call(lan,'/api/history',{'confirm':'clear-own'},x,trusted)[0]==200
    assert '书店' not in office.archive.context(DESKTOP,'书店')
    assert not office.archive.recent(office.archive.identify(x)) and office.archive.recent(DESKTOP)
    for i in range(12):office.archive.finish(DESKTOP,uuid.uuid4().hex,'分页样本'+str(i),'a'*4000)
    assert '分页样本0' not in office.archive.recall('查记忆 我 分页样本',DESKTOP)
    assert '分页样本0' in office.archive.recall('查记忆 我 分页样本 第2页',DESKTOP)
    long_message='头'+('长'*3998)+'尾'
    data={'mode':'talk','messages':[{'role':'user','content':'文章'},{'role':'assistant','content':long_message},{'role':'user','content':'续写'}],'turn_id':uuid.uuid4().hex}
    assert call(lan,'/api/chat',data,x,trusted)[0]==200 and seen[-1]['messages'][2]['content']==long_message
    row=office.archive.query(DESKTOP,role='assistant')[0]
    assert len(office.archive.recall('查看原文 '+str(row['id']),DESKTOP))==4000
    assert len(office.archive.recent(DESKTOP))==20
    assert '今晚一起看电影' in office.archive.context(office.archive.identify(x),'电影')
    assert '今晚一起看电影' not in office.archive.context(office.archive.identify(x),'散步')
    xid=office.archive.identify(x)
    rotated=enroll('测试手机甲',xid)
    assert office.archive.identify(rotated)==xid
    assert call(lan,'/api/status',token=x,context=trusted)[0]==401
    assert office.archive.revoke(xid)
    assert call(lan,'/api/status',token=rotated,context=trusted)[0]==401
    assert office.archive.clear_own(DESKTOP)>0 and not office.archive.query(DESKTOP,term='电影')
    for s in (lan,desk,model):s.shutdown();s.server_close()
print('V13_TLS_PAIR_PROFILE_MEMORY_RETRY_QUEUE_HISTORY_PASS')
