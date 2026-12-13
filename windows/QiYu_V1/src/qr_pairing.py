from __future__ import annotations
import argparse, hmac, html, http.client, ipaddress, json, os, secrets, shutil, struct, subprocess, threading, time, webbrowser, zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
import assistant
from qrcodegen import QrCode

ROOT = Path(__file__).resolve().parent.parent
MODEL = "qwen3.5:4b"
NETWORKS = tuple(ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
PINS = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-")

def pair_payload(addr: str, port: int, pin: str) -> str:
    ip = ipaddress.IPv4Address(addr)
    if not any(ip in n for n in NETWORKS) or not 1 <= port <= 65535:
        raise ValueError("必须用可信局域网的私网 IPv4 地址。")
    if not 8 <= len(pin) <= 64 or not set(pin) <= PINS:
        raise ValueError("无效配对码。")
    return f"qiyu://pair?host={addr}:{port}&pin={pin}"

def qr(text):
    return QrCode.encode_text(text, QrCode.Ecc.MEDIUM)

def svg(code):
    size=code.get_size()
    squares="".join(f"M{x+4},{y+4}h1v1h-1z" for y in range(size) for x in range(size) if code.get_module(x,y))
    return f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {size+8} {size+8}' shape-rendering='crispEdges'><path fill='white' d='M0,0h{size+8}v{size+8}h-{size+8}z'/><path fill='#142626' d='{squares}'/></svg>"

def png(code,scale=8):
    size=code.get_size(); w=(size+8)*scale
    payload=[]
    for y in range(-4,size+4):
        row=b'\0'+bytes(0 if 0<=x<size and 0<=y<size and code.get_module(x,y) else 255 for x in range(-4,size+4) for _ in range(scale))
        payload.extend([row]*scale)
    def chunk(tag,data):
        return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data)&0xffffffff)
    return (b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",w,w,8,0,0,0,0))
            +chunk(b"IDAT",zlib.compress(b"".join(payload)))+chunk(b"IEND",b""))

class OnePairHandler(assistant.Handler):
    def do_POST(self):
        if self.path!="/api/login":
            return super().do_POST()
        if not self.trusted(post=True):
            return
        request=self.body()
        if request is None:
            return
        v=request.get("pin","")
        with self.server.pair_lock:
            if self.server.used or time.monotonic()>=self.server.expires:
                return self.respond(401,{"error":"这个二维码已使用或过期，请在电脑重新打开「扫码连接」。"})
            if not isinstance(v,str) or not hmac.compare_digest(v.encode(),self.server.pin.encode()):
                return self.respond(401,{"error":"配对码不正确。"})
            self.server.used=True
        self.respond(200,{"ok":True},[("Set-Cookie",f"qiyu={self.server.session}; Path=/; HttpOnly; SameSite=Strict")])
        print("PAIR_OK",flush=True)

class OnePairApp(assistant.App):
    def __init__(self,bind,port,engine):
        self.pair_lock=threading.Lock()
        self.expires=time.monotonic()+600
        self.used=False
        # Use the normal QiYu transport for chat, the only specialized route is one-time pairing.
        super().__init__(bind,port,MODEL,engine,{bind})
        self.RequestHandlerClass=OnePairHandler

def local_page(app, public):
    body=f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>栖语 · 扫码连接电脑</title><style>
*{{box-sizing:border-box}} body{{margin:0;padding:26px;background:#f1f2ec;color:#203a33;font:17px system-ui,"Microsoft YaHei UI",sans-serif}}
main{{width:min(480px,100%);margin:7vh auto;background:#fffef9;border:1px solid #d6e1d9;border-radius:24px;text-align:center;padding:28px}}
h1{{margin:12px 0 0;font-size:30px}} .tag{{font-size:13px;letter-spacing:2px;color:#527365;font-weight:bold}}
img{{display:block;width:min(280px,100%);margin:12px auto;border:1px solid #d6e1d9;border-radius:15px}}
p{{line-height:1.6}} small{{color:#52675e}} a{{color:#245443}} code{{color:#22463c}}
</style><main><div class="tag">QIYU · 局域网</div><h1>扫码连接电脑</h1>
<p>手机打开栖语 V3，点「扫码连接电脑」，对准下面的二维码。</p><img src="qr.svg" alt="栖语配对二维码">
<p><small>两台设备要连同一个可信 Wi‑Fi。二维码一次有效，10 分钟内使用；不要转发。</small></p>
<details><summary>手动连接（备用）</summary><p>电脑地址：<code>{html.escape(public)}</code><br>配对码：<code>{html.escape(app.pin)}</code></p></details></main></html>""".encode("utf-8")
    code=qr(pair_payload(app.server_address[0],app.server_port,app.pin))
    svg_data=svg(code).encode("utf-8")
    token=secrets.token_urlsafe(18)
    class Page(BaseHTTPRequestHandler):
        def log_message(self,*_):pass
        def do_GET(self):
            if self.headers.get("Host")!=f"127.0.0.1:{self.server.server_port}" or self.path not in (f"/{token}/",f"/{token}/qr.svg"):
                self.send_error(404);return
            if app.used or time.monotonic()>=app.expires:
                content="二维码已使用或过期。需要重新配对时，请关闭扫码启动窗口后重新打开。".encode()
                kind="text/plain; charset=utf-8"
            else:
                content,kind=(svg_data,"image/svg+xml") if self.path.endswith(".svg") else (body,"text/html; charset=utf-8")
            self.send_response(200);self.send_header("Content-Type",kind);self.send_header("Content-Length",str(len(content)))
            self.send_header("Cache-Control","no-store");self.send_header("Referrer-Policy","no-referrer")
            self.send_header("Content-Security-Policy","default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; frame-ancestors 'none'")
            self.end_headers();self.wfile.write(content)
    page=ThreadingHTTPServer(("127.0.0.1",0),Page)
    return page,f"http://127.0.0.1:{page.server_port}/{token}/",png(code)

def has_model(port):
    c=http.client.HTTPConnection("127.0.0.1",port,timeout=1)
    try:
        c.request("GET","/api/tags")
        r=c.getresponse()
        return r.status==200 and any(MODEL in (m.get("name"),m.get("model")) for m in json.load(r)["models"])
    except (OSError,ValueError,KeyError,TypeError,http.client.HTTPException):
        return False
    finally:c.close()

def find_engine():
    for port in (11439,11441,11442):
        if has_model(port):return port,None
    port=11442
    exe=shutil.which("ollama.exe") or str(Path(os.environ.get("LOCALAPPDATA",""))/"Programs"/"Ollama"/"ollama.exe")
    env=dict(os.environ,OLLAMA_HOST=f"127.0.0.1:{port}",OLLAMA_MODELS="models",OLLAMA_NO_CLOUD="1",OLLAMA_NUM_PARALLEL="1",OLLAMA_MAX_LOADED_MODELS="1")
    proc=subprocess.Popen([exe,"serve"],cwd=ROOT,env=env,creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            if proc.poll() is not None:break
            if has_model(port):return port,proc
            time.sleep(.5)
        raise RuntimeError("没有启动本机 Qwen3.5 4B，请确认模型已下载。")
    except BaseException:
        stop(proc);raise

def stop(proc):
    if proc and proc.poll() is None:
        proc.terminate()
        try:proc.wait(timeout=5)
        except subprocess.TimeoutExpired:proc.kill();proc.wait()

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--ip");parser.add_argument("--port",type=int,default=8766)
    parser.add_argument("--no-open",action="store_true")
    args=parser.parse_args()
    bind=args.ip
    if not bind:
        available=assistant.addresses()
        if len(available)!=1:parser.error("不止一个局域网地址，请用 --ip 指定电脑连接可信 Wi-Fi 的地址。")
        bind=available[0]
    pair_payload(bind,args.port,"validPin")
    owned=None;app=None;page=None;pt=None
    try:
        engine,owned=find_engine()
        app=OnePairApp(bind,args.port,engine)
        page,url,_=local_page(app,f"{bind}:{args.port}")
        pt=threading.Thread(target=page.serve_forever,daemon=True);pt.start()
        print(f"电脑扫码页面：{url}\n扫码配对成功后请保持窗口开启。关闭窗口或 Ctrl+C 可停止。",flush=True)
        if not args.no_open:
            threading.Timer(.25,lambda:webbrowser.open_new_tab(url)).start()
        app.serve_forever()
    except KeyboardInterrupt:
        return 0
    finally:
        if app:app.server_close()
        if page:
            if pt:page.shutdown()
            page.server_close()
        stop(owned)

if __name__=="__main__":
    raise SystemExit(main())
