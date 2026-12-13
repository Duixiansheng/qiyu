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
        self.send_response(200);self.end_headers()
        self.wfile.write(b'{"message":{"content":"hello"},"done":true}\n')

def server(s):threading.Thread(target=s.serve_forever,daemon=True).start()
def call(s,path,data=None,token='',context=None,desktop=False):
    c=http.client.HTTPSConnection('127.0.0.1',s.server_port,context=context,timeout=4) if context else http.client.HTTPConnection('127.0.0.1',s.server_port,timeout=4)
    try:
        h={'Cookie':'qiyu='+token}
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
    desk=appmod.assistant.App('127.0.0.1',0,appmod.MODEL,model.server_port,{'127.0.0.1'})
    desk.RequestHandlerClass=appmod.SharedHandler;desk.office=office;desk.desktop=True;office.lib=desk
    office.lan=lan;office.fingerprint=hashlib.sha256(ssl.PEM_cert_to_DER_cert(cert.read_text())).hexdigest()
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
    x=enroll('测试手机甲'); y=enroll('测试手机乙')
    assert x!=y and office.archive.identify(x)!=office.archive.identify(y)
    assert json.loads(call(lan,'/api/status',token=x,context=trusted)[2])['actor']=='测试手机甲'
    vals={'nickname':'月牙专用称呼','persona':'本机专用设定：每次两句话以内。','temperature':0.23,'actor':'desktop'}
    assert call(lan,'/api/profile',token=x,context=trusted)[0]==200
    assert call(lan,'/api/profile',vals,x,trusted)[0]==200
    assert call(lan,'/api/profile',{'temperature':3},x,trusted)[0]==400
    assert call(lan,'/api/profile',context=trusted)[0]==401
    assert '月牙专用称呼' not in call(lan,'/api/profile',token=y,context=trusted)[2]
    assert chat(lan,'测试手机设定',x,trusted)[0]==200
    assert '月牙专用称呼' in seen[-1]['messages'][0]['content']
    assert '本机专用设定' in seen[-1]['messages'][0]['content']
    assert seen[-1]['options']['temperature']==0.23
    assert chat(lan,'另一台手机测试',y,trusted)[0]==200
    assert '月牙专用称呼' not in seen[-1]['messages'][0]['content']
    assert chat(desk,'今晚一起看电影',desk.session,desktop=True)[0]==200
    assert '月牙专用称呼' not in seen[-1]['messages'][0]['content']
    assert not office.archive.query(term='月牙专用称呼')
    turn=uuid.uuid4().hex
    assert chat(lan,'明天去书店',x,trusted,turn=turn,actor='desktop')[0]==200
    assert chat(lan,'明天去书店',x,trusted,turn=turn)[0]==200
    assert len(office.archive.query(office.archive.identify(x),term='书店'))==1
    assert not office.archive.query(DESKTOP,term='书店')
    for question in ('他今天和你说了什么？','查记忆 电脑用户 今天 电影'):
        r=chat(lan,question,y,trusted)
        assert r[0]==200 and '今晚一起看电影' in r[2] and '电脑用户' in r[2] and '明天去书店' not in r[2]
    yesterday=datetime.now(CHINA)-timedelta(days=1)
    office.archive.save(DESKTOP,uuid.uuid4().hex,'user','测试昨天原话',yesterday)
    r=chat(lan,'我想知道',y,trusted)
    assert r[0]==200
    assert '测试昨天原话' in chat(lan,'他昨天和你说了什么？',y,trusted)[2]
    xid=office.archive.identify(x)
    rotated=enroll('测试手机甲',xid)
    assert office.archive.identify(rotated)==xid
    assert call(lan,'/api/status',token=x,context=trusted)[0]==401
    assert office.archive.revoke(xid)
    assert call(lan,'/api/status',token=rotated,context=trusted)[0]==401
    assert office.archive.clear_own(DESKTOP)>0 and not office.archive.query(DESKTOP,term='电影')
    for s in (lan,desk,model):s.shutdown();s.server_close()
print('V8_TLS_SHARED_QUOTATIONS_PROFILE_ISOLATION_CONFIRMED_MODEL_REQUEST_PASS')
