from __future__ import annotations
import base64, hmac, ipaddress, json, secrets, socket, subprocess, sys, threading, time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import assistant
from qi_yu_v5 import make_lan, discovery, GROUP, UDP_PORT
from lan_pairing import wifi_address
from qr_pairing import find_engine, has_model, stop, MODEL, NETWORKS, pair_payload, qr, png

ROOT=Path(__file__).resolve().parent.parent
EXIT=threading.Event()

class Office:
    def __init__(self):
        self.lock=threading.RLock()
        self.lan=None;self.udp=None;self.flag=None
        self.port=None;self.child=None
        self.qr_id=secrets.token_urlsafe(24)

    def engine(self):
        with self.lock:
            if self.port and has_model(self.port):return self.port
            if self.child:stop(self.child);self.child=None
            self.port,self.child=find_engine()
            if self.lan:self.lan.ollama_port=self.port
            return self.port

    def start_lan(self):
        with self.lock:
            if self.lan:return
            # No public bind and no changes to Windows firewall/network settings.
            addr,bits=wifi_address()
            network=ipaddress.ip_network(f"{addr}/{bits}",strict=False)
            if not any(network.subnet_of(n) for n in NETWORKS):raise ValueError("请选择可信的局域网。")
            try:
                l=make_lan(addr,8767,self.engine(),network,ROOT/"phone-pairing.json")
            except OSError:
                raise RuntimeError("旧版栖语可能还在运行手机服务。请先关闭旧版手机启动窗口，再点「开启平板连接」。")
            l.revoke_code=self.qr_id
            u=None
            try:
                u=socket.socket(socket.AF_INET,socket.SOCK_DGRAM)
                if hasattr(socket,"SO_EXCLUSIVEADDRUSE"):u.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
                u.bind(("0.0.0.0",UDP_PORT))
                try:u.setsockopt(socket.IPPROTO_IP,socket.IP_ADD_MEMBERSHIP,socket.inet_aton(GROUP)+socket.inet_aton(addr))
                except OSError:pass
            except OSError:
                if u:u.close()
                u=None
            self.lan=l;self.udp=u;self.flag=threading.Event()
            threading.Thread(target=l.serve_forever,daemon=True).start()
            if u:threading.Thread(target=discovery,args=(l,u,self.flag),daemon=True).start()

    def close_lan(self):
        with self.lock:
            l=self.lan
            if not l:return
            self.flag.set()
            if self.udp:self.udp.close()
            self.udp=None;self.lan=None
            l.shutdown();l.server_close()

    def status(self):
        # Status polling never starts an engine or blocks behind a long model request.
        lan=self.lan
        out={"model_ready":bool(self.port and has_model(self.port)),"model":"Qwen3.5 4B","lan_on":lan is not None}
        if lan:
            with lan.lock:
                p=lan.pending
                out.update(address=f"{lan.server_address[0]}:{lan.server_port}",discover=self.udp is not None,device=lan.device)
                if p and p["until"]>time.monotonic():
                    out.update(pending=p["label"],ticket=p["approval"],approved=p["approved"])
        return out

class NativeHandler(assistant.Handler):
    def trusted(self,post=False):
        if not super().trusted(post):return False
        if not hmac.compare_digest(self.headers.get("X-Qiyu-Desktop","").encode(),self.server.session.encode()):
            self.respond(403,{"error":"仅供栖语桌面程序使用。"});return False
        return True
    def do_GET(self):
        if not self.trusted():return
        if self.path=="/desktop/status":return self.respond(200,self.server.office.status())
        if self.path=="/desktop/qr":
            l=self.server.office.lan
            if not l:return self.respond(409,{"error":"先开启平板连接。"})
            with l.lock:
                if l.device:return self.respond(409,{"error":"已有配对设备，换设备前请先解除配对。"})
                if time.monotonic()>=l.qr_until:
                    l.pin=secrets.token_urlsafe(12);l.qr_until=time.monotonic()+600
                ip,port=l.server_address
                image=base64.b64encode(png(qr(pair_payload(ip,port,l.pin)))).decode("ascii")
            return self.respond(200,{"png":image})
        return self.respond(404,{"error":"接口不存在。"})
    def do_POST(self):
        if not self.path.startswith("/desktop/"):
            if self.path!="/api/chat":
                if self.trusted(post=True):self.respond(404,{"error":"接口不存在。"})
                return
            return super().do_POST()
        if not self.trusted(post=True):return
        data=self.body()
        if data is None:return
        a=self.server.office
        try:
            if self.path=="/desktop/engine":
                self.server.ollama_port=a.engine()
            elif self.path=="/desktop/lan-start":
                a.start_lan()
            elif self.path=="/desktop/lan-stop":
                a.close_lan()
            elif self.path in ("/desktop/approve","/desktop/deny","/desktop/revoke"):
                verb=self.path.rsplit("/",1)[-1]
                l=a.lan
                if not l:return self.respond(409,{"error":"平板服务已关闭。"})
                with l.lock:
                    if verb=="revoke":ok=l.approval("revoke",a.qr_id)
                    else:
                        p=l.pending;t=data.get("ticket")
                        ok=bool(p and isinstance(t,str) and hmac.compare_digest(t.encode(),p["approval"].encode()) and l.approval(verb,p["ticket"]))
                    if not ok:return self.respond(409,{"error":"配对申请已变化，请重试。"})
            else:return self.respond(404,{"error":"接口不存在。"})
            return self.respond(200,a.status())
        except (OSError,ValueError,RuntimeError,subprocess.SubprocessError) as e:
            return self.respond(503,{"error":str(e)[:260] or "操作没有完成，请重试。"})

def main():
    office=Office()
    app=assistant.App("127.0.0.1",0,MODEL,11442,{"127.0.0.1"})
    app.office=office
    app.RequestHandlerClass=NativeHandler
    th=threading.Thread(target=app.serve_forever,daemon=True);th.start()
    def wait_input():
        try:sys.stdin.read()
        finally:EXIT.set()
    threading.Thread(target=wait_input,daemon=True).start()
    print(json.dumps({"port":app.server_port,"token":app.session},separators=(",",":")),flush=True)
    try:EXIT.wait()
    except KeyboardInterrupt:pass
    finally:
        office.close_lan();app.shutdown();app.server_close()
        if office.child:stop(office.child)

if __name__=="__main__":main()
