from __future__ import annotations
import argparse, hashlib, hmac, html, ipaddress, json, secrets, socket, subprocess, sys, threading, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
sys.path.insert(0,str(Path(__file__).resolve().parent))
import assistant
from lan_pairing import LanApp, LanHandler, NONCE, wifi_address
from qr_pairing import MODEL, NETWORKS, find_engine, stop, pair_payload, qr, svg

UDP_PORT=18773
GROUP="239.255.77.42"
PC_COOKIE="qiyu_pc_v5"
ROOT=Path(__file__).resolve().parent.parent

def descriptor(app,challenge):
    ip,port=app.server_address
    proof=hmac.new(app.session.encode(),f"{challenge}|{ip}|{port}".encode(),"sha256").hexdigest()
    return {"v":5,"nonce":challenge,"name":app.computer,"port":port,"proof":proof}

class V5LanHandler(LanHandler):
    def do_GET(self):
        parts=urlsplit(self.path)
        if parts.path!="/api/local-info":return super().do_GET()
        if not self.trusted():return
        try:nonce=parse_qs(parts.query,max_num_fields=1).get("n",[""])[0]
        except ValueError:nonce=""
        if not NONCE.fullmatch(nonce):return self.respond(400,{"error":"Invalid request"})
        return self.respond(200,descriptor(self.server,nonce))
    def do_POST(self):
        if self.path!="/api/login":return super().do_POST()
        if not self.trusted(post=True):return
        data=self.body()
        if data is None:return
        app=self.server; pin=data.get("pin")
        with app.lock:
            if app.device or time.monotonic()>=app.qr_until or not isinstance(pin,str) or not hmac.compare_digest(pin.encode(),app.pin.encode()):
                return self.respond(401,{"error":"二维码已使用、过期，或电脑已有配对设备。"})
            app.save("扫码设备",secrets.token_urlsafe(35));app.pending=None
            return self.respond(200,{"ok":True},[("Set-Cookie",f"qiyu={app.session}; Path=/; HttpOnly; SameSite=Strict")])

def make_lan(ip,port,engine,net,state):
    app=LanApp(ip,port,engine,net,state)
    app.qr_until=time.monotonic()+600
    app.RequestHandlerClass=V5LanHandler
    return app

def discovery(app,sock,done):
    sock.settimeout(.5)
    while not done.is_set():
        try:
            raw,peer=sock.recvfrom(512)
            if ipaddress.ip_address(peer[0]) not in app.network or not raw.startswith(b"QIYU5 ") or len(raw)>105:continue
            try:challenge=raw[6:].decode("ascii")
            except UnicodeDecodeError:continue
            if not NONCE.fullmatch(challenge):continue
            reply=json.dumps(descriptor(app,challenge),ensure_ascii=True,separators=(",",":")).encode()
            sock.sendto(reply,peer)
        except (TimeoutError,OSError):pass

class PcHandler(assistant.Handler):
    def authenticated(self):
        return any(hmac.compare_digest(x.strip().encode(),(PC_COOKIE+"="+self.server.session).encode()) for x in self.headers.get("Cookie","").split(";"))
    def do_GET(self):
        if not self.trusted():return
        if self.path==self.server.login_path:
            self.send_response(303);self.send_header("Location","/");self.send_header("Cache-Control","no-store")
            self.send_header("Set-Cookie",f"{PC_COOKIE}={self.server.session}; Path=/; HttpOnly; SameSite=Strict")
            self.end_headers();return
        if self.path in assistant.ASSETS:
            name,mime=assistant.ASSETS[self.path]
            data=(Path(__file__).resolve().parent/"web_v5"/name).read_bytes()
            self.response_headers(200,mime,len(data));self.wfile.write(data);return
        return super().do_GET()
    def do_POST(self):
        if self.path=="/api/logout":
            if not self.trusted(post=True):return
            return self.respond(200,{"ok":True},[("Set-Cookie",f"{PC_COOKIE}=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0")])
        if self.path=="/api/login":
            if not self.trusted(post=True):return
            return self.respond(403,{"error":"请在栖语 V5 控制台点「打开聊天」。"})
        return super().do_POST()

def make_pc(engine):
    pc=assistant.App("127.0.0.1",0,MODEL,engine,{"127.0.0.1"})
    pc.RequestHandlerClass=PcHandler
    pc.login_path="/start/"+secrets.token_urlsafe(24)
    return pc,f"http://127.0.0.1:{pc.server_port}{pc.login_path}"

CSS="""
*{box-sizing:border-box}body{background:#eff4f1;color:#18362b;font:16px system-ui,'Microsoft YaHei UI',sans-serif;margin:0}
main{width:min(940px,100%);margin:auto;padding:44px 22px}header{display:flex;justify-content:space-between;align-items:center;gap:12px}.brand{font-size:16px;font-weight:800;letter-spacing:2px}#health,.status{font-size:13px;background:#d9eee1;color:#165746;border-radius:99px;padding:6px 11px;display:inline-block}
.status.amber{background:#f7ebce;color:#775325}h1{font-size:clamp(30px,5vw,47px);margin:24px 0 6px;letter-spacing:-1px}h2{font-size:24px;margin:13px 0 4px}p{line-height:1.63;color:#426357}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,310px),1fr));gap:17px;margin:24px 0}article{padding:23px;background:#fcfefa;border:1px solid #cfdfd6;border-radius:22px}
a,button{font:inherit}.primary,button{display:inline-block;padding:11px 15px;text-decoration:none;border:1px solid #185645;border-radius:11px;background:#185645;color:white;cursor:pointer}
.quiet{background:white;color:#185645}details{margin:16px 0 0}summary{cursor:pointer;color:#185645}img{display:block;margin:12px 0;border-radius:10px;border:1px solid #cfdfd6}small{color:#426357}a:focus-visible,button:focus-visible,summary:focus-visible{outline:3px solid #a2732d;outline-offset:3px}
"""
JS="""const old=document.documentElement.dataset.state;setInterval(async()=>{try{const r=await fetch('state',{cache:'no-store'});const n=await r.text();if(r.ok&&n!==old)location.reload();}catch{document.getElementById('health').textContent='服务未连上';}},1500);""".encode()

def make_desk(app,chat,lan_on):
    key="/"+secrets.token_urlsafe(24)+"/"
    app.revoke_code=secrets.token_urlsafe(16)
    class Desk(BaseHTTPRequestHandler):
        def log_message(self,*_):pass
        def ownhost(self):
            return self.headers.get("Host")==f"127.0.0.1:{self.server.server_port}"
        def out(self,code,data,kind="text/html; charset=utf-8",headers=()):
            self.send_response(code)
            for k,v in headers:self.send_header(k,v)
            self.send_header("Content-Type",kind);self.send_header("Cache-Control","no-store")
            self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; script-src 'self'; connect-src 'self'; img-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
            self.send_header("X-Frame-Options","DENY");self.send_header("Referrer-Policy","same-origin")
            self.send_header("Content-Length",str(len(data)));self.end_headers();self.wfile.write(data)
        def state(self):
            p=app.pending
            if p and time.monotonic()<p["until"]:
                return "approved" if p["approved"] else "pending:"+p["approval"]
            return "paired" if app.device else ("waiting" if lan_on else "no-wifi")
        def do_GET(self):
            if not self.ownhost() or self.path not in (key,key+"watch.js",key+"state",key+"qr.svg"):
                return self.out(404,b"Not found")
            if self.path==key+"watch.js":return self.out(200,JS,"application/javascript")
            with app.lock:
                state=self.state()
                if self.path==key+"state":return self.out(200,state.encode(),"text/plain")
                if self.path==key+"qr.svg":
                    if app.device or not lan_on or time.monotonic()>=app.qr_until:return self.out(404,b"Unavailable")
                    b,p=app.server_address
                    return self.out(200,svg(qr(pair_payload(b,p,app.pin))).encode(),"image/svg+xml")
                if state.startswith("pending:"):
                    p=app.pending; ident=html.escape(p["approval"],quote=True); device=html.escape(p["label"])
                    part=f'<span class="status amber">等待确认</span><h2>{device} 想连接</h2><p>请确认是你正在操作的设备。</p><form method="post"><button name="approve" value="{ident}">允许连接</button> <button class="quiet" name="deny" value="{ident}">拒绝</button></form>'
                elif state=="approved":
                    part='<span class="status">已允许</span><h2>等设备完成连接</h2><p>保持平板栖语打开。</p>'
                elif state=="paired":
                    part=f'<span class="status">已信任</span><h2>{html.escape(app.device)}</h2><p>打开 App 会验证并连接这台电脑。</p><details><summary>管理设备</summary><form method="post"><button class="quiet" name="revoke" value="{app.revoke_code}">解除这台设备的配对</button></form></details>'
                elif state=="no-wifi":
                    part='<span class="status amber">未找到唯一 Wi-Fi</span><h2>先在电脑上聊</h2><p>连上可信 Wi-Fi 后，重新启动栖语可开启设备连接。</p>'
                else:
                    b,p=app.server_address; endpoint=html.escape(f"{b}:{p}")
                    part=f'<span class="status">等设备</span><h2>在平板上打开栖语</h2><p>同一 Wi-Fi 下，设备申请会出现在这里。</p><details><summary>找不到？显示二维码或地址</summary><img width="184" src="qr.svg" alt="栖语配对码"><p><code>{endpoint}</code></p><p>也可在 App 选「其他连接方式」，输入地址后到电脑确认。</p></details>'
            doc=f"""<!doctype html><html lang="zh-CN" data-state="{html.escape(state,quote=True)}"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>栖语 V5 · 控制台</title><script src="watch.js" defer></script><style>{CSS}</style><main><header><div class="brand">栖语 / QIYU</div><div id="health">电脑服务已运行</div></header><h1>你的本地 AI</h1><p>在电脑直接聊，也可以让同一 Wi-Fi 的手机或平板连过来。</p>
<div class="grid"><article><span class="status">Qwen3.5 4B</span><h2>电脑聊天</h2><p>在这台电脑上打开，不用配对。改角色和参数请打开项目目录里的「栖语模型配置」。</p><a class="primary" href="{html.escape(chat,quote=True)}">打开聊天</a></article><article>{part}</article></div><small>只用于可信局域网；不保存聊天原文。</small></main></html>""".encode()
            self.out(200,doc)
        def do_POST(self):
            local=f"http://127.0.0.1:{self.server.server_port}"
            origin=self.headers.get("Origin")
            same=(origin==local or (origin in (None,"null") and self.headers.get("Sec-Fetch-Site")=="same-origin" and self.headers.get("Referer")==local+key))
            if not self.ownhost() or self.path!=key or not same:return self.out(403,b"Forbidden")
            try:
                n=int(self.headers.get("Content-Length",0))
                if not 1<=n<=300:raise ValueError()
                kind,val=next(iter(parse_qs(self.rfile.read(n).decode("ascii"),max_num_fields=1).items()))
                if kind not in ("approve","deny","revoke") or len(val)!=1:raise ValueError()
            except (ValueError,StopIteration):return self.out(400,b"Invalid")
            with app.lock:
                if kind=="revoke":
                    if app.approval(kind,val[0]):app.pin=secrets.token_urlsafe(12);app.qr_until=time.monotonic()+600
                elif app.pending and secrets.compare_digest(val[0],app.pending["approval"]):
                    app.approval(kind,app.pending["ticket"])
            self.out(303,b"",headers=(("Location",key),))
    page=ThreadingHTTPServer(("127.0.0.1",0),Desk)
    return page,f"http://127.0.0.1:{page.server_port}{key}"

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--ip");p.add_argument("--prefix",type=int);p.add_argument("--port",type=int,default=8767);p.add_argument("--no-open",action="store_true")
    v=p.parse_args()
    lan=True
    if v.ip is None and v.prefix is None:
        try:v.ip,v.prefix=wifi_address()
        except (ValueError,OSError,subprocess.SubprocessError):lan=False
    if lan:
        if v.ip is None or v.prefix is None:p.error("须同时提供 --ip 和 --prefix。")
        addr=ipaddress.IPv4Address(v.ip);n=ipaddress.ip_network(f"{addr}/{v.prefix}",strict=False)
        if not 8<=v.prefix<=30 or not any(n.subnet_of(net) for net in NETWORKS):p.error("请选择可信 Wi-Fi 的私网接口。")
    else:addr="127.0.0.1";n=ipaddress.ip_network("127.0.0.0/8")
    closed=threading.Event(); owned=None;udp=None;running=[]
    try:
        engine,owned=find_engine()
        l=make_lan(str(addr),v.port if lan else 0,engine,n,ROOT/"phone-pairing.json")
        pc,entry=make_pc(engine); desk,url=make_desk(l,entry,lan)
        if lan:
            try:
                udp=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
                if hasattr(socket,"SO_EXCLUSIVEADDRUSE"):udp.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
                udp.bind(("0.0.0.0",UDP_PORT))
                try:udp.setsockopt(socket.IPPROTO_IP,socket.IP_ADD_MEMBERSHIP,socket.inet_aton(GROUP)+socket.inet_aton(str(addr)))
                except OSError:print("组播不可用，保留广播和按地址连接。",flush=True)
                threading.Thread(target=discovery,args=(l,udp,closed),daemon=True).start()
            except OSError:print("自动广播暂不可用，仍可通过二维码或地址连接。",flush=True)
        for server in (l,pc,desk):
            threading.Thread(target=server.serve_forever,daemon=True).start();running.append(server)
        print(f"栖语 V5 电脑控制台：{url}",flush=True)
        if not v.no_open:threading.Timer(.25,lambda:webbrowser.open_new_tab(url)).start()
        while True:time.sleep(10)
    except KeyboardInterrupt:return 0
    finally:
        closed.set()
        if udp:udp.close()
        for s in running:s.shutdown();s.server_close()
        stop(owned)

if __name__=="__main__":raise SystemExit(main())
