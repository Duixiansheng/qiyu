"""Optional real-model check. Only synthetic prompts and a temporary database."""
import http.client, json, tempfile, threading, uuid
from pathlib import Path
from shared_desktop import SharedOffice, DesktopApp, SharedHandler, MODEL, stop

with tempfile.TemporaryDirectory() as td:
    office=SharedOffice(Path(td))
    mobile=office.archive.identify(office.archive.issue("手机"))
    office.archive.finish(mobile,uuid.uuid4().hex,"我最喜欢的水果是草莓","测试回复不可分享")
    office.archive.set_profile(mobile,{"nickname":"不该出现在电脑的称呼"})
    office.archive.set_profile("desktop",{"nickname":"小北"})
    server=DesktopApp("127.0.0.1",0,MODEL,office.engine(),{"127.0.0.1"})
    server.RequestHandlerClass=SharedHandler
    server.office=office
    server.desktop=True
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:
        client=http.client.HTTPConnection("127.0.0.1",server.server_port,timeout=150)
        headers={"X-Qiyu-Desktop":server.session,"Cookie":"qiyu="+server.session,"Content-Type":"application/json"}
        payload={"messages":[{"role":"user","content":"请叫我的昵称，并告诉我对方最喜欢哪种水果，回答一句话。"}],"turn_id":uuid.uuid4().hex}
        client.request("POST","/api/chat",json.dumps(payload),headers)
        response=client.getresponse()
        parts=[json.loads(x) for x in response]
        answer="".join(p.get("text","") for p in parts)
        print(answer)
        assert parts[-1].get("done") and "草莓" in answer and "小北" in answer and not any(word in answer for word in ("不该出现在电脑的称呼","不","没","猜","可能","也许","未提","无法"))
    finally:
        server.shutdown()
        server.server_close()
        if office.child:stop(office.child)
