"use strict";
const $ = (id) => document.getElementById(id);
let messages = [], mode = "talk", current = null, ready = false, signed = false;
const hints = {talk:"输入消息…",rewrite:"贴上要润色的文字…",learn:"输入想弄懂的概念…"};
function sync() {
  $("pair").hidden = signed;
  $("welcome").hidden = !signed || !$("thread").hidden;
  for (const id of ["reset","logout","footer"]) $(id).hidden = !signed;
  $("send").hidden = !!current;
  $("send").disabled = !ready || !!current;
  $("stop").hidden = !current;
}
async function status() {
  try {
    const r = await fetch("/api/status", {cache:"no-store"});
    if (r.status === 401) { signed=false; ready=false; sync(); return; }
    if (!r.ok) throw new Error();
    const data=await r.json();
    signed=true; ready=data.ready; $("status").textContent=data.message; sync();
  } catch {
    ready=false;
    if (!signed) $("login-error").textContent="没连上电脑，请确认启动窗口还开着。";
    else $("status").textContent="连接断开，请检查电脑和 Wi-Fi。";
    sync();
  }
}
async function post(path,data,signal) {
  return fetch(path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data),signal});
}
$("login").addEventListener("submit",async e=>{
  e.preventDefault(); $("login-error").textContent="";
  const pin=$("pin").value.trim();
  try {
    const r=await post("/api/login",{pin});
    if (!r.ok) throw new Error((await r.json()).error);
    $("pin").value=""; signed=true; sync(); await status(); $("input").focus();
  } catch(err) { $("login-error").textContent=err.message==="Failed to fetch"?"没连上电脑。":err.message; }
});
$("check").onclick=status;
function reset(){
  const active=current; current=null; active?.abort();
  messages=[]; mode="talk"; $("thread").replaceChildren(); $("thread").hidden=true;
  $("chat-error").textContent=""; $("input").value=""; select("talk"); sync();
}
$("reset").onclick=()=>{reset(); $("input").focus();};
$("logout").onclick=async()=>{
  reset(); try {const r=await post("/api/logout",{}); if (!r.ok && r.status!==401) throw new Error(); } catch { $("chat-error").textContent="尚未退出，电脑连接中断。"; return; }
  signed=false; ready=false; sync();
};
function select(m) {
  mode=m; $("input").placeholder=hints[m];
  document.querySelectorAll("[data-mode]").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.mode===m)));
}
document.querySelectorAll("[data-mode]").forEach(b=>b.onclick=()=>{select(b.dataset.mode); $("input").focus();});
function bubble(role, message) {
  const box = document.createElement("article"), name=document.createElement("div"), body=document.createElement("div");
  box.className="bubble "+role; name.className="who";
  name.textContent=role==="user"?"你":"栖语"; body.textContent=message; box.append(name,body); $("thread").append(box); return {box,body};
}
function scroll(){window.scrollTo(0,document.documentElement.scrollHeight);}
$("stop").onclick=()=>current?.abort();
$("chat").addEventListener("submit",async e=>{
  e.preventDefault();
  const value=$("input").value.trim();
  if (!ready || current || !value) return;
  const next=[...messages,{role:"user",content:value}];
  if(next.length>21||next.reduce((n,m)=>n+m.content.length,0)>7500){
    $("chat-error").textContent="本次对话太长，请点「新对话」。"; return;
  }
  const controller=new AbortController(); current=controller;
  $("chat-error").textContent=""; $("input").value=""; $("thread").hidden=false;
  const user=bubble("user",value), bot=bubble("assistant","正在想…");
  let answer="",done=false, buffer="";
  sync(); scroll();
  try {
    const r=await post("/api/chat",{mode,messages:next},controller.signal);
    if (!r.ok) throw new Error((await r.json()).error);
    const reader=r.body.getReader(),decoder=new TextDecoder();
    for(;;) {
      const chunk=await reader.read();
      if (chunk.done) break;
      if (current!==controller) return;
      buffer+=decoder.decode(chunk.value,{stream:true});
      const lines=buffer.split("\n"); buffer=lines.pop();
      for(const line of lines.filter(Boolean)){
        const part=JSON.parse(line);
        if(part.error) throw new Error(part.error);
        if(part.text) {answer+=part.text;bot.body.textContent=answer;scroll();}
        if(part.done) done=true;
      }
      if(done) break;
    }
    if (!done || !answer.trim()) throw new Error("模型没有返回完整回复，请重试。");
    if (current===controller) messages=[...next,{role:"assistant",content:answer.slice(0,2500)}];
  } catch(err) {
    if(current!==controller) return;
    if(err.name==="AbortError") {
      if(answer.trim()) {
        bot.body.textContent=answer+"\n\n（已停止）";
        messages=[...next,{role:"assistant",content:answer.slice(0,2500)}];
      } else {user.box.remove();bot.box.remove(); if(!$("input").value) $("input").value=value;}
    } else {
      user.box.remove();bot.box.remove(); if(!$("input").value) $("input").value=value;
      $("chat-error").textContent=err.message==="Failed to fetch"?"连接掉线，请检查电脑和 Wi-Fi。":(err.message||"没收到回复，请重试。");
    }
    if(!$("thread").childElementCount) $("thread").hidden=true;
  } finally {
    if(current===controller){current=null;sync();}
  }
});
$("input").addEventListener("keydown",e=>{
  if(e.key==="Enter"&&!e.shiftKey&&!e.isComposing&&e.keyCode!==229){
    e.preventDefault(); if(!current&&ready&&$("input").value.trim())$("chat").requestSubmit();
  }
});
window.addEventListener("pageshow", e=>{if(e.persisted) reset();});
sync(); status();
