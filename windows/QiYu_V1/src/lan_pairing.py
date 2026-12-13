from __future__ import annotations
import argparse, hashlib, hmac, html, ipaddress, json, os, re, secrets, socket, subprocess, threading, time, webbrowser
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import assistant
from qr_pairing import MODEL, NETWORKS, find_engine, stop

ROOT=Path(__file__).resolve().parent.parent
UDP_PORT=18772
NONCE=re.compile(r"[A-Za-z0-9_-]{25,64}")
TOKEN=re.compile(r"[A-Za-z0-9_-]{32,128}")

class LanHandler(assistant.Handler):
    def do_POST(self):
        if self.path not in ("/api/auto/request","/api/auto/poll"):
            if self.path=="/api/login":
                if self.trusted(post=True):
                    return self.respond(403,{"error":"此启动模式在电脑页面确认配对，无需配对码。"})
                return
            return super().do_POST()
        if not self.trusted(post=True):
            return
        payload=self.body()
        if payload is None:
            return
        a=self.server
        with a.lock:
            if a.pending and time.monotonic()>a.pending["until"]:
                a.pending=None
            if self.path=="/api/auto/request":
                if a.device:
                    return self.respond(409,{"error":"电脑已有配对设备。要换设备，请先在电脑解除原配对。"})
                if a.pending:
                    return self.respond(429,{"error":"电脑正在处理另一条配对申请。"})
                label=payload.get("name","安卓设备")
                if not isinstance(label,str):label="安卓设备"
                label="".join(c for c in label if c.isprintable())[:50].strip() or "安卓设备"
                a.pending={"label":label,"ticket":secrets.token_urlsafe(24),"approval":secrets.token_urlsafe(19),"ip":self.client_address[0],"until":time.monotonic()+90,"approved":False}
                return self.respond(200,{"ticket":a.pending["ticket"]})
            p=a.pending
            token=payload.get("ticket")
            if not p or not isinstance(token,str) or len(token)>64 or p["ip"]!=self.client_address[0] or not hmac.compare_digest(token.encode(),p["ticket"].encode()):
                return self.respond(404,{"error":"申请不存在或已超时，请重新自动查找。"})
            if not p["approved"]:
                return self.respond(200,{"state":"waiting"})
            a.save(p["label"],p["new_session"])
            a.pending=None
            return self.respond(200,{"state":"ready"},[("Set-Cookie",f"qiyu={a.session}; Path=/; HttpOnly; SameSite=Strict")])

class LanApp(assistant.App):
    def __init__(self,bind,port,engine,network,state):
        self.network=network;self.lock=threading.RLock();self.pending=None
        self.device="";self.state=Path(state)
        super().__init__(bind,port,MODEL,engine,{bind})
        self.RequestHandlerClass=LanHandler
        if self.state.exists():
            value=json.loads(self.state.read_text(encoding="utf-8"))
            if not (isinstance(value.get("device"),str) and TOKEN.fullmatch(value.get("session",""))):
                raise ValueError("已保存的配对凭据格式不正确。")
            self.device,self.session=value["device"],value["session"]
        self.computer=socket.gethostname()[:48]
    def verify_request(self,request,client_address):
        return ipaddress.ip_address(client_address[0]) in self.network
    def save(self,device,session):
        p=self.state.with_suffix(".writing")
        with p.open("w",encoding="utf-8") as f:
            json.dump({"device":device,"session":session},f,ensure_ascii=False)
        p.replace(self.state)
        self.device,self.session=device,session
    def approval(self,kind,index):
        with self.lock:
            if kind=="revoke" and secrets.compare_digest(index,self.revoke_code):
                self.save("",secrets.token_urlsafe(35));self.pending=None;return True
            p=self.pending
            if not p or time.monotonic()>p["until"] or p["approved"] or not secrets.compare_digest(index,p["ticket"]):
                return False
            if kind=="approve":
                p["new_session"]=secrets.token_urlsafe(35);p["approved"]=True
                print("DEVICE_APPROVED",flush=True);return True
            if kind=="deny":
                self.pending=None;return True
            return False

def discovery_answer(app,raw):
    if len(raw)>105 or not raw.startswith(b"QIYU4 "):
        return None
    nonce=raw[6:].decode("ascii",errors="ignore")
    if not NONCE.fullmatch(nonce):
        return None
    b,p=app.server_address
    proof=hmac.new(app.session.encode(),f"{nonce}|{b}|{p}".encode(),"sha256").hexdigest()
    return json.dumps({"v":4,"nonce":nonce,"port":p,"name":app.computer,"proof":proof},ensure_ascii=True,separators=(",",":")).encode()

def run_udp(app, sock, quit_event):
    sock.settimeout(.5)
    while not quit_event.is_set():
        try:data,addr=sock.recvfrom(600)
        except (TimeoutError,OSError):continue
        if ipaddress.ip_address(addr[0]) not in app.network:continue
        out=discovery_answer(app,data)
        if out:
            try:sock.sendto(out,addr)
            except OSError:pass

def admin(app):
    path="/"+secrets.token_urlsafe(24)+"/"
    app.revoke_code=secrets.token_urlsafe(16)
    class Page(BaseHTTPRequestHandler):
        def log_message(self,*_):pass
        def allowed(self):
            return self.path==path and self.headers.get("Host")==f"127.0.0.1:{self.server.server_port}"
        def send_doc(self,status,body,headers=()):
            self.send_response(status)
            for name,value in headers:self.send_header(name,value)
            self.send_header("Content-Type","text/html; charset=utf-8");self.send_header("Cache-Control","no-store")
            self.send_header("Content-Security-Policy","default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'")
            self.send_header("X-Frame-Options","DENY");self.send_header("Referrer-Policy","same-origin")
            self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)
        def do_GET(self):
            if not self.allowed():return self.send_doc(404,b"Not found")
            with app.lock:
                pending=app.pending
                if pending and time.monotonic()<pending["until"] and not pending["approved"]:
                    # The approval guard does not reuse the tablet's ticket in the page.
                    ident=html.escape(pending["approval"],quote=True)
                    device=html.escape(pending["label"])
                    section=f'<h2>配对申请：{device}</h2><p>只允许你正在操作的设备。</p><form method="post"><button name="approve" value="{ident}">允许连接</button> <button class="quiet" name="deny" value="{ident}">拒绝</button></form>'
                elif pending and time.monotonic()<pending["until"] and pending["approved"]:
                    section='<h2>已允许</h2><p>正在等平板完成连接。</p>'
                elif app.device:
                    section=f'<h2>已配对：{html.escape(app.device)}</h2><p>下次打开栖语会自动找回此电脑。</p><form method="post"><button class="quiet" name="revoke" value="{app.revoke_code}">解除配对</button></form>'
                else:
                    section='<h2>等平板来连接</h2><p>手机和平板连到同一个可信 Wi‑Fi，打开栖语 V4，它会自动找到这台电脑。</p>'
            content=f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><meta http-equiv="refresh" content="3">
<title>栖语 · 自动连接</title><style>
*{{box-sizing:border-box}}body{{background:#eef2eb;color:#203a33;font:17px system-ui,"Microsoft YaHei UI",sans-serif;margin:0;padding:22px}}
main{{width:min(510px,100%);margin:8vh auto;padding:30px;background:#fffef8;border:1px solid #d6e1d9;border-radius:22px}}
small{{color:#426556;letter-spacing:1px}}h1{{font-size:29px}}h2{{font-size:21px}}p{{line-height:1.6}}
button{{padding:12px 18px;font:inherit;border:1px solid #275549;border-radius:10px;background:#275549;color:white;cursor:pointer}}
button.quiet{{background:#fffef8;color:#275549}}</style><main><small>QIYU / 本地 AI</small><h1>栖语 · 自动连接</h1>{section}<p><small>仅限你选的局域网。电脑要保持开机；请不要对外开放端口。</small></p></main>""".encode()
            self.send_doc(200,content)
        def do_POST(self):
            origin=f"http://127.0.0.1:{self.server.server_port}"
            sent=self.headers.get("Origin")
            same_origin=(sent==origin or (
                sent in (None,"null") and self.headers.get("Sec-Fetch-Site")=="same-origin"
                and self.headers.get("Referer")==origin+path))
            if not self.allowed() or not same_origin:
                return self.send_doc(403,b"Forbidden")
            try:
                n=int(self.headers.get("Content-Length",0))
                if not 1<=n<=300:raise ValueError()
                from urllib.parse import parse_qs
                pairs=parse_qs(self.rfile.read(n).decode("ascii"),max_num_fields=1)
                kind,val=next(iter(pairs.items()))
                if kind not in {"approve","deny","revoke"} or len(val)!=1:raise ValueError()
            except (ValueError,StopIteration):return self.send_doc(400,b"Invalid")
            if kind=="revoke":
                app.approval(kind,val[0])
            else:
                with app.lock:
                    if app.pending and secrets.compare_digest(val[0],app.pending["approval"]):
                        app.approval(kind,app.pending["ticket"])
            self.send_doc(303,b"",(("Location",path),))
    page=ThreadingHTTPServer(("127.0.0.1",0),Page)
    return page,f"http://127.0.0.1:{page.server_port}{path}"

def wifi_address():
    if os.name!="nt":raise ValueError("非 Windows 环境请明确指定 --ip 和 --prefix。")
    command=r"""$items=@(Get-NetIPConfiguration | Where-Object {$_.NetAdapter.Status -eq 'Up' -and $_.InterfaceAlias -match '^(WLAN|Wi-Fi|WiFi|无线网络连接)( |$)'} | ForEach-Object {$_.IPv4Address} | ForEach-Object {[pscustomobject]@{ip=$_.IPAddress;prefix=$_.PrefixLength}}); ConvertTo-Json -InputObject $items -Compress"""
    p=subprocess.run(["powershell.exe","-NoProfile","-Command",command],capture_output=True,text=True,timeout=12,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
    pairs=json.loads(p.stdout.strip())
    valid=[]
    for item in pairs:
        try:
            addr,prefix=item["ip"],int(item["prefix"])
            n=ipaddress.ip_network(f"{addr}/{prefix}",strict=False)
            if n.version==4 and 8<=prefix<=30 and any(n.subnet_of(x) for x in NETWORKS):
                valid.append((addr,prefix))
        except (KeyError,TypeError,ValueError):pass
    if len(valid)!=1:raise ValueError("未找到唯一的可信 Wi-Fi 地址，请用 --ip 和 --prefix 指定。")
    return valid[0]

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--ip");parser.add_argument("--prefix",type=int)
    parser.add_argument("--port",type=int,default=8767);parser.add_argument("--no-open",action="store_true")
    v=parser.parse_args()
    if v.ip is None and v.prefix is None:
        try:v.ip,v.prefix=wifi_address()
        except (ValueError,OSError,subprocess.SubprocessError) as e:parser.error(str(e))
    if v.ip is None or v.prefix is None:parser.error("--ip 与 --prefix 应同时提供。")
    addr=ipaddress.IPv4Address(v.ip);network=ipaddress.ip_network(f"{addr}/{v.prefix}",strict=False)
    if not 8<=v.prefix<=30 or not any(network.subnet_of(n) for n in NETWORKS) or not 1<=v.port<=65535:
        parser.error("请选择可信 Wi-Fi 对应的私网 IPv4 和掩码。")
    stop_udp=threading.Event(); owned=None; app=None; udp=None; page=None; pt=None
    try:
        engine,owned=find_engine()
        app=LanApp(str(addr),v.port,engine,network,ROOT/"phone-pairing.json")
        udp=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
        if hasattr(socket,"SO_EXCLUSIVEADDRUSE"):
            udp.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        udp.bind(("0.0.0.0",UDP_PORT))
        threading.Thread(target=run_udp,args=(app,udp,stop_udp),daemon=True).start()
        page,url=admin(app)
        pt=threading.Thread(target=page.serve_forever,daemon=True);pt.start()
        print(f"电脑确认页：{url}\n保持这个窗口打开，不会公开 Ollama。",flush=True)
        if not v.no_open:threading.Timer(.2,lambda:webbrowser.open_new_tab(url)).start()
        app.serve_forever()
    except KeyboardInterrupt:return 0
    finally:
        stop_udp.set()
        if udp:udp.close()
        if app:app.server_close()
        if page:
            if pt:page.shutdown()
            page.server_close()
        stop(owned)

if __name__=="__main__":
    raise SystemExit(main())
