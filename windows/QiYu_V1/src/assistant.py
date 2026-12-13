from __future__ import annotations
import argparse, hmac, http.client, ipaddress, json, re, secrets, socket, threading, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent))
from model_settings import generation_options

BASE = Path(__file__).resolve().parent
SYSTEM = "你是一个中文助手。说话自然直接，不装熟。先回答重点，不确定就说明。除非用户主动要求，不要索取个人信息。"
GUIDES = {"talk":"", "rewrite":"帮用户润色文字，保留原意，直接给修改稿。如果没发原文，请对方贴上。", "learn":"先用通俗的话解释，再举一个例子。"}
ASSETS = {"/":("index.html","text/html; charset=utf-8"),"/app.js":("app.js","text/javascript; charset=utf-8"),"/style.css":("style.css","text/css; charset=utf-8"),"/icon.svg":("icon.svg","image/svg+xml")}

def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",",":")).encode("utf-8")

def addresses():
    found = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 80))
            found.add(s.getsockname()[0])
    except OSError:
        pass
    try:
        found.update(x[4][0] for x in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET))
    except OSError:
        pass
    private = [ipaddress.ip_network(x) for x in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
    usable = []
    for ip in sorted(found):
        if not any(ipaddress.ip_address(ip) in net for net in private):
            continue
        try:
            with socket.socket() as probe:
                probe.bind((ip, 0))
            usable.append(ip)
        except OSError:
            continue
    return usable

class App(ThreadingHTTPServer):
    daemon_threads = True
    def __init__(self, bind, port, model, ollama_port, allowed):
        self.model, self.ollama_port = model, ollama_port
        self.pin, self.session = secrets.token_urlsafe(12), secrets.token_urlsafe(32)
        self.allowed = set(allowed) | {"localhost","127.0.0.1"}
        self.job = threading.BoundedSemaphore(1)
        super().__init__((bind, port), Handler)
    def engine(self, timeout=120):
        return http.client.HTTPConnection("127.0.0.1", self.ollama_port, timeout=timeout)

class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass
    def setup(self):
        super().setup()
        self.connection.settimeout(150)
    def response_headers(self, status, mime, size=None, extra=()):
        self.send_response(status)
        self.send_header("Content-Type",mime)
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Content-Security-Policy","default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")
        if size is not None:
            self.send_header("Content-Length",str(size))
        for k,v in extra:
            self.send_header(k,v)
        self.end_headers()
    def respond(self, status, obj, extra=()):
        data = encode(obj)
        self.response_headers(status,"application/json; charset=utf-8",len(data),extra)
        self.wfile.write(data)
    def trusted(self, post=False):
        host = self.headers.get("Host","")
        if host not in {f"{h}:{self.server.server_port}" for h in self.server.allowed}:
            self.respond(403,{"error":"请使用启动窗口给出的地址。"})
            return False
        origin = self.headers.get("Origin")
        if post and (self.headers.get("Sec-Fetch-Site") == "cross-site" or (origin and origin != "http://"+host)):
            self.respond(403,{"error":"不接受跨站请求。"})
            return False
        return True
    def authenticated(self):
        return any(hmac.compare_digest(x.strip().encode(),("qiyu="+self.server.session).encode())
                   for x in self.headers.get("Cookie","").split(";"))
    def body(self):
        try:
            n = int(self.headers.get("Content-Length","0"))
            if not 0 < n <= (240000 if hasattr(self.server,"desktop") else 64000) or self.headers.get_content_type()!="application/json":
                raise ValueError
            value = json.loads(self.rfile.read(n))
            if not isinstance(value,dict):
                raise ValueError
            return value
        except (ValueError, OSError):
            self.respond(400,{"error":"请求格式不正确或输入过长。"})
            return None
    def do_GET(self):
        if not self.trusted():
            return
        path = urlsplit(self.path).path
        if path in ASSETS:
            name,mime=ASSETS[path]
            data=(BASE/"web"/name).read_bytes()
            self.response_headers(200,mime,len(data))
            self.wfile.write(data)
        elif path=="/api/status":
            if not self.authenticated():
                self.respond(401,{"error":"请输入配对码。"})
                return
            conn = self.server.engine(3)
            try:
                conn.request("GET","/api/tags")
                resp=conn.getresponse()
                models=json.loads(resp.read(2_000_000))["models"]
                ready=resp.status==200 and any(self.server.model in (v.get("name"),v.get("model")) for v in models)
                self.respond(200,{"ready":ready,"message":"模型已就绪" if ready else "尚未下载模型："+self.server.model})
            except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError):
                self.respond(200,{"ready":False,"message":"连不上 Ollama，请在电脑上打开它。"})
            finally:
                conn.close()
        else:
            self.respond(404,{"error":"页面不存在。"})
    def do_POST(self):
        if not self.trusted(post=True):
            return
        if self.path=="/api/login":
            req=self.body()
            if req is None:
                return
            pin=req.get("pin","")
            if not isinstance(pin,str) or not hmac.compare_digest(pin.encode(),self.server.pin.encode()):
                self.respond(401,{"error":"配对码不正确。"})
                return
            self.respond(200,{"ok":True},[("Set-Cookie",f"qiyu={self.server.session}; Path=/; HttpOnly; SameSite=Strict")])
            return
        if self.path not in ("/api/chat","/api/logout"):
            self.respond(404,{"error":"页面不存在。"})
            return
        if not self.authenticated():
            self.respond(401,{"error":"配对已失效，请刷新页面重新配对。"})
            return
        if self.path=="/api/logout":
            self.respond(200,{"ok":True},[("Set-Cookie","qiyu=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0")])
            return
        req=self.body()
        if req is None:
            return
        messages=req.get("messages")
        mode=req.get("mode","talk")
        if not isinstance(mode,str) or mode not in GUIDES or not isinstance(messages,list) or not 1 <= len(messages) <= 21:
            self.respond(400,{"error":"请求格式不正确。"})
            return
        clean=[]
        for i,m in enumerate(messages):
            role="user" if i%2==0 else "assistant"
            if not isinstance(m,dict) or m.get("role")!=role or not isinstance(m.get("content"),str) or not 0<len(m["content"].strip())<=(24000 if i%2 and getattr(self,"has_slot",False) else 2500):
                self.respond(400,{"error":"每条消息限 2500 字，请缩短内容或新建对话。"})
                return
            clean.append({"role":role,"content":m["content"]})
        if clean[-1]["role"]!="user" or sum(len(m["content"]) for m in clean)>(32000 if getattr(self,"has_slot",False) else 7500):
            self.respond(400,{"error":"本次对话太长，请新建对话。"})
            return
        if not getattr(self,"has_slot",False) and not self.server.job.acquire(blocking=False):
            self.respond(429,{"error":"电脑还在处理上一条，请稍后重试。"})
            return
        conn=self.server.engine()
        started=False
        try:
            system, options, thinking=generation_options(self.server.model,SYSTEM)
            payload={"model":self.server.model,"messages":[{"role":"system","content":system+GUIDES[mode]}]+clean,
                     "stream":True,"options":options}
            if self.server.model.lower().startswith(("qwen3:", "qwen3.5:")):
                payload["think"]=thinking
            conn.request("POST","/api/chat",encode(payload),{"Content-Type":"application/json"})
            res=conn.getresponse()
            if res.status!=200:
                self.respond(502,{"error":"Ollama 没有接受请求。请检查模型是否已下载并从电脑端重试。"})
                return
            self.response_headers(200,"application/x-ndjson; charset=utf-8")
            started=True
            for raw in iter(lambda: res.readline(1_048_576),b""):
                part=json.loads(raw)
                if part.get("error"):
                    self.emit({"error":"模型生成失败，请稍后重试。"})
                    return
                delta=part.get("message",{}).get("content","")
                if delta:
                    self.emit({"text":delta})
                if part.get("done"):
                    self.emit({"done":True})
                    return
            self.emit({"error":"模型连接提前结束，请重试。"})
        except (BrokenPipeError,ConnectionResetError):
            if not started:
                try:
                    self.respond(502,{"error":"连不上 Ollama，请在电脑上打开后重试。"})
                except OSError:
                    pass
        except (OSError,http.client.HTTPException,ValueError,TypeError,AttributeError):
            try:
                if started:
                    self.emit({"error":"模型连接中断，请重试。"})
                else:
                    self.respond(502,{"error":"连不上 Ollama，请在电脑上打开后重试。"})
            except OSError:
                pass
        finally:
            conn.close()
            if not getattr(self,"has_slot",False):self.server.job.release()
    def emit(self,obj):
        self.wfile.write(encode(obj)+b"\n")
        self.wfile.flush()

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--lan",action="store_true")
    p.add_argument("--ip",help="明确指定本机可信 Wi-Fi 的 IPv4")
    p.add_argument("--port",type=int,default=8765)
    p.add_argument("--ollama-port",type=int,default=11434)
    p.add_argument("--model",default="qwen2.5:1.5b")
    p.add_argument("--open",action="store_true")
    args=p.parse_args()
    local=addresses()
    bind="127.0.0.1"
    if args.lan:
        if not args.ip and len(local)!=1:
            p.error("找不到唯一的可信 Wi-Fi IP。请按使用说明指定 --ip；检测到："+", ".join(local))
        bind=args.ip or local[0]
        try:
            addr=ipaddress.IPv4Address(bind)
            if not any(addr in ipaddress.ip_network(x) for x in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")):
                raise ValueError
        except ValueError:
            p.error("--ip 必须是电脑的私网 IPv4 地址")
    if "cloud" in args.model.lower() or not re.fullmatch(r"[a-zA-Z0-9_./:-]{1,100}",args.model) or not 1<=args.ollama_port<=65535 or not 1<=args.port<=65535:
        p.error("模型名或端口无效")
    try:
        app=App(bind,args.port,args.model,args.ollama_port,{bind})
    except OSError as err:
        p.error(f"无法绑定 {bind}:{args.port}。请检查 Wi-Fi IPv4 或换端口：{err}")
    url=f"http://{bind}:{app.server_port}"
    print(f"\n栖语 · 本地 AI\n打开：{url}\n配对码：{app.pin}\n模型：{args.model}",flush=True)
    if args.lan:
        print("只在可信的同一 Wi-Fi 内使用。当前连接未加密；勿输入敏感信息、勿做端口转发。",flush=True)
    print("关闭本窗口即停止服务。重启后配对码会变化。",flush=True)
    if args.open:
        threading.Timer(.4,lambda:webbrowser.open(url)).start()
    try:
        app.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        app.server_close()

if __name__=="__main__":
    main()
