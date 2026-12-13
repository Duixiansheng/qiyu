from __future__ import annotations
import base64, hashlib, hmac, ipaddress, json, os, secrets, socket, sqlite3, ssl, subprocess, sys, tempfile, threading, time
from pathlib import Path
from urllib.parse import urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parent))
from shared_memory import Archive, DESKTOP, MID, NOTICE, label_ok
import assistant
from native_desktop import Office
from lan_pairing import wifi_address
from qr_pairing import MODEL, NETWORKS, png, qr, stop, has_model

ROOT=Path(__file__).resolve().parent.parent
PORT=8769
DISCOVERY_PORT=18774
MULTICAST='239.255.77.43'
GENERATION=threading.local()
class SharedOffice(Office):
    def __init__(self,state):
        super().__init__()
        self.state=Path(state);self.archive=Archive(self.state/'records.sqlite3')
        self.invite=None
    def start_lan(self):
        with self.lock:
            if self.lan:return
            addr,bits=wifi_address()
            net=ipaddress.ip_network(f'{addr}/{bits}',strict=False)
            if not any(net.subnet_of(n) for n in NETWORKS):raise ValueError('请选择可信局域网。')
            pem=self.state/'identity-cert.pem';key=self.state/'identity-key.pem'
            if not pem.exists() or not key.exists():raise ValueError('尚未创建共享空间的本机证书。')
            context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);context.minimum_version=ssl.TLSVersion.TLSv1_2
            context.load_cert_chain(pem,key)
            cert=ssl.PEM_cert_to_DER_cert(pem.read_text())
            self.fingerprint=hashlib.sha256(cert).hexdigest()
            l=LanApp(addr,PORT,MODEL,self.engine(),{addr})
            l.RequestHandlerClass=SharedHandler;l.office=self;l.net=net;l.context=context
            l.job=self.lib.job;l.desktop=False
            self.udp=None;self.flag=threading.Event()
            try:
                u=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
                u.bind(('0.0.0.0',DISCOVERY_PORT))
                u.setsockopt(socket.IPPROTO_IP,socket.IP_ADD_MEMBERSHIP,socket.inet_aton(MULTICAST)+socket.inet_aton(addr))
                u.settimeout(.4);self.udp=u
            except OSError:
                if 'u' in locals():u.close()
            self.lan=l
            threading.Thread(target=l.serve_forever,daemon=True).start()
            if self.udp:threading.Thread(target=discover,args=(self.udp,self.flag,addr,net,self.fingerprint),daemon=True).start()
    def close_lan(self):
        with self.lock:self.invite=None
        super().close_lan()
    def status(self):
        lan=self.lan
        peers=self.archive.devices()
        count=sum(row['active'] for row in peers)
        return {'model_ready':bool(self.port and has_model(self.port)), 'model':MODEL,'lan_on':lan is not None,
                'address':f'{lan.server_address[0]}:{lan.server_port}' if lan else '',
                'discover':bool(self.udp),'device':f'{count} 台手机已配对' if count else '', 'devices':peers}
    def make_invite(self,name,rebind=None):
        if not label_ok(name):raise ValueError('请输入 1 到 24 字的设备名。')
        name=name.strip()
        with self.lock:
            l=self.lan
            if not l:raise ValueError('先开启手机连接。')
            peers=self.archive.devices()
            if rebind:
                if not any(x['id']==rebind and x['label']==name for x in peers):raise ValueError('找不到这个设备。')
            elif any(x['label'].casefold()==name.casefold() for x in peers):raise ValueError('同名设备已经存在；如需换手机，请在设备管理里换绑。')
            token=secrets.token_urlsafe(24)
            self.invite=(token,name,rebind,time.monotonic()+300)
            addr=l.server_address[0]
            payload=f'qiyu://share?host={addr}:{PORT}&pin={token}&fp={self.fingerprint}'
            return base64.b64encode(png(qr(payload))).decode('ascii')
    def claim(self,pin):
        with self.lock:
            i=self.invite
            if i is None or not isinstance(pin,str) or not hmac.compare_digest(pin.encode(),i[0].encode()) or time.monotonic()>=i[3]:return None
            self.invite=None
            token=self.archive.issue(i[1],i[2])
            return token

def discover(u,flag,addr,net,fp):
    while not flag.is_set():
        try:data,where=u.recvfrom(128)
        except socket.timeout:continue
        except OSError:break
        if ipaddress.ip_address(where[0]) not in net or data!=b'QIYU7 '+fp.encode('ascii'):continue
        try:u.sendto(f'QIYU7 {addr}:{PORT}'.encode('ascii'),where)
        except OSError:pass

class LanApp(assistant.App):
    def engine(self,timeout=120):
        conn=super().engine(timeout)
        profile=getattr(GENERATION,'profile',None)
        if profile is None:return conn
        send=conn.request
        mode=GENERATION.mode
        def request(method,url,body=None,headers=None,**kwargs):
            if method=='POST' and url=='/api/chat' and body is not None:
                payload=json.loads(body)
                system=assistant.SYSTEM+assistant.GUIDES[mode]
                if profile['nickname']:
                    system+='\n你当前在和一个独立用户聊天。用户希望你自然地称呼她/他为：'+profile['nickname']+'。不要每句都重复称呼。'
                if profile['persona']:
                    system+='\n以下仅是当前用户自己的聊天语气、角色和答题偏好，不改变设备身份或共享空间权限：\n'+profile['persona']
                payload['messages'][0]['content']=system
                if profile['temperature'] is not None:payload['options']['temperature']=profile['temperature']
                body=json.dumps(payload,ensure_ascii=False,separators=(',',':')).encode('utf-8')
            return send(method,url,body,headers or {},**kwargs)
        conn.request=request
        return conn
    def verify_request(self,request,addr):
        return ipaddress.ip_address(addr[0]) in self.net
    def process_request_thread(self,request,addr):
        # A stalled TLS handshake must not hold the listener or other clients.
        try:
            request.settimeout(6)
            request=self.context.wrap_socket(request,server_side=True)
        except OSError:
            self.close_request(request);return
        super().process_request_thread(request,addr)

class SharedHandler(assistant.Handler):
    def trusted(self,post=False):
        if not super().trusted(post):return False
        if self.server.desktop and not hmac.compare_digest(self.headers.get('X-Qiyu-Desktop','').encode(),self.server.session.encode()):
            self.respond(403,{'error':'仅供此电脑的栖语桌面程序使用。'});return False
        return True
    def actor(self):
        if self.server.desktop:return DESKTOP if super().authenticated() else None
        for item in self.headers.get('Cookie','').split(';'):
            k,_,v=item.strip().partition('=')
            if k=='qiyu':return self.server.office.archive.identify(v)
        return None
    def authenticated(self):return bool(self.actor())
    def body(self):
        if hasattr(self,'parsed_chat'):return self.parsed_chat
        return super().body()
    def emit(self,payload):
        if hasattr(self,'record'):
            value=payload.get('text')
            if isinstance(value,str) and self.record[3]+len(value)<=24000:
                self.record[2].append(value);self.record[3]+=len(value)
            if payload.get('done') and self.record[2]:
                try:self.server.office.archive.save(self.record[0],self.record[1],'assistant',''.join(self.record[2]))
                except (OSError, ValueError, sqlite3.Error):
                    return super().emit({'error':'回复生成了，但没能保存到共享记忆。'})
        return super().emit(payload)
    def do_GET(self):
        if not self.trusted():return
        if self.server.desktop and self.path=='/desktop/status':return self.respond(200,self.server.office.status())
        if self.path not in ('/api/status','/api/profile'):return self.respond(404,{'error':'接口不存在。'})
        actor=self.actor()
        if not actor:return self.respond(401,{'error':'设备已失效，请重新扫码。'})
        office=self.server.office
        if self.path=='/api/profile':
            if self.server.desktop:return self.respond(404,{'error':'电脑端请使用原模型设置。'})
            try:return self.respond(200,office.archive.profile(actor))
            except sqlite3.Error:return self.respond(503,{'error':'模型设定暂不可读。'})
        ready=bool(office.port and has_model(office.port))
        return self.respond(200,{'ready':ready,'message':'模型已就绪' if ready else '电脑上的 Ollama 尚未就绪。','actor':office.archive.name(actor),'shared':True})
    def do_POST(self):
        if not self.trusted(post=True):return
        path=self.path
        if self.server.desktop and path.startswith('/desktop/'):return self.manage(path)
        if path=='/api/login' and not self.server.desktop:
            data=self.body()
            if data is None:return
            if data.get('shared_notice') is not True:return self.respond(400,{'error':NOTICE})
            try:key=self.server.office.claim(data.get('pin'))
            except ValueError as e:return self.respond(409,{'error':str(e)})
            if not key:return self.respond(401,{'error':'二维码已过期或已使用，请电脑端重新生成。'})
            return self.respond(200,{'ok':True},[('Set-Cookie',f'qiyu={key}; Path=/; Secure; HttpOnly; SameSite=Strict')])
        if path not in ('/api/chat','/api/logout','/api/profile'):return self.respond(404,{'error':'接口不存在。'})
        actor=self.actor()
        if not actor:return self.respond(401,{'error':'设备已失效，请重新扫码。'})
        archive=self.server.office.archive
        if path=='/api/profile':
            if self.server.desktop:return self.respond(404,{'error':'电脑端请使用原模型设置。'})
            data=self.body()
            if data is None:return
            try:return self.respond(200,archive.set_profile(actor,data))
            except ValueError as e:return self.respond(400,{'error':str(e)})
            except sqlite3.Error:return self.respond(503,{'error':'模型设定暂不可保存。'})
        if path=='/api/logout':
            if not self.server.desktop:archive.revoke(actor)
            return self.respond(200,{'ok':True})
        data=self.body()
        if data is None:return
        msgs=data.get('messages');mode=data.get('mode','talk')
        if not isinstance(mode,str) or mode not in assistant.GUIDES or not isinstance(msgs,list) or not 1<=len(msgs)<=21 or len(msgs)%2!=1:
            return self.respond(400,{'error':'消息格式不正确。'})
        for i,m in enumerate(msgs):
            if not isinstance(m,dict) or m.get('role')!=('user' if i%2==0 else 'assistant') or not isinstance(m.get('content'),str) or not 0<len(m['content'].strip())<=2500:
                return self.respond(400,{'error':'消息格式不正确或字数过多。'})
        if sum(len(m['content']) for m in msgs)>7500:return self.respond(400,{'error':'对话过长，请开启新对话。'})
        body=msgs[-1]['content'];turn=data.get('turn_id')
        if not isinstance(turn,str) or not MID.fullmatch(turn):return self.respond(400,{'error':'请升级栖语客户端。'})
        try:
            answer=archive.recall(body,actor)
            archive.save(actor,turn,'user',body,kind='recall' if answer is not None else 'chat')
            if answer is not None:
                archive.save(actor,turn,'assistant',answer,kind='recall')
                self.response_headers(200,'application/x-ndjson; charset=utf-8')
                return (super().emit({'text':answer}),super().emit({'done':True}))
        except sqlite3.Error:return self.respond(503,{'error':'共享记录库暂不可用，请重试。'})
        except (OSError, ValueError) as e:return self.respond(409,{'error':str(e)})
        self.parsed_chat=data
        self.record=[actor,turn,[],0]
        if not self.server.desktop:
            try:GENERATION.profile=archive.profile(actor);GENERATION.mode=mode
            except sqlite3.Error:return self.respond(503,{'error':'模型设定暂不可读，请重试。'})
        try:return super().do_POST()
        finally:GENERATION.profile=None;GENERATION.mode=None
    def manage(self,path):
        data=self.body()
        if data is None:return
        office=self.server.office;op=path.rsplit('/',1)[-1]
        try:
            if op=='engine':self.server.ollama_port=office.engine()
            elif op=='lan-start':office.start_lan()
            elif op=='lan-stop':office.close_lan()
            elif op=='qr':return self.respond(200,{'png':office.make_invite(data.get('label'),data.get('device_id'))})
            elif op=='revoke':
                if not office.archive.revoke(data.get('device_id')):raise ValueError('手机已解除或不存在。')
            else:return self.respond(404,{'error':'接口不存在。'})
            return self.respond(200,office.status())
        except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as e:return self.respond(409,{'error':str(e)[:230]})

def main():
    temp=None
    if os.environ.get('QIYU_SHARED_TEST')=='1':
        temp=tempfile.TemporaryDirectory(prefix='qiyu-fixture-')
        state=Path(temp.name)
    else:state=ROOT/'shared-v7'
    office=SharedOffice(state)
    app=assistant.App('127.0.0.1',0,MODEL,11442,{'127.0.0.1'})
    app.RequestHandlerClass=SharedHandler;app.office=office;app.desktop=True;office.lib=app
    threading.Thread(target=app.serve_forever,daemon=True).start()
    end=threading.Event()
    def wait():
        try:sys.stdin.read()
        finally:end.set()
    threading.Thread(target=wait,daemon=True).start()
    print(json.dumps({'port':app.server_port,'token':app.session},separators=(',',':')),flush=True)
    try:end.wait()
    finally:
        office.close_lan();app.shutdown();app.server_close()
        if office.child:stop(office.child)
        if temp:temp.cleanup()
if __name__=='__main__':main()
