package com.qiyu.lan;

import org.json.*;
import java.io.*;
import java.net.*;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.security.cert.CertificateException;
import java.security.cert.X509Certificate;
import java.util.UUID;
import javax.net.ssl.*;
import java.nio.charset.StandardCharsets;
import java.util.regex.*;

final class Wire {
    private static final Pattern ENDPOINT = Pattern.compile("(?:http://)?([0-9]{1,3})\\.([0-9]{1,3})\\.([0-9]{1,3})\\.([0-9]{1,3})(?::([0-9]{1,5}))?/?", Pattern.CASE_INSENSITIVE);
    private static final Pattern TOKEN = Pattern.compile("qiyu=[A-Za-z0-9_-]{32,128}");
    interface Listener { void delta(String text) throws IOException; }
    static final class HttpFailure extends IOException {
        final int code;
        HttpFailure(int code,String msg) {super(msg);this.code=code;}
    }
    static final class StreamFailure extends IOException {
        StreamFailure(String msg) {super(msg==null||msg.isEmpty() ? "模型没有给出回复，请重试。" : msg.substring(0,Math.min(msg.length(),200)));}
    }
    final String base;
    private final SSLContext secure;
    private volatile HttpURLConnection current;
    private volatile boolean cancelled;
    Wire(String input) { this(input,""); }
    Wire(String input,String fp) {
        String endpoint=normalize(input);
        if(fp==null||fp.isEmpty()){base=endpoint;secure=null;return;}
        if(!fp.matches("[0-9a-f]{64}"))throw new IllegalArgumentException("共享空间证书无效。");
        base="https"+endpoint.substring(4);
        final byte[] pin=new byte[32];
        for(int i=0;i<32;i++)pin[i]=(byte)Integer.parseInt(fp.substring(i*2,i*2+2),16);
        try{
            secure=SSLContext.getInstance("TLS");
            secure.init(null,new TrustManager[]{new X509TrustManager(){
                public X509Certificate[] getAcceptedIssuers(){return new X509Certificate[0];}
                public void checkClientTrusted(X509Certificate[] chain,String usage)throws CertificateException{throw new CertificateException();}
                public void checkServerTrusted(X509Certificate[] chain,String usage)throws CertificateException{
                    if(chain==null||chain.length==0)throw new CertificateException("No certificate");
                    chain[0].checkValidity();
                    try{
                        if(!MessageDigest.isEqual(pin,MessageDigest.getInstance("SHA-256").digest(chain[0].getEncoded())))
                            throw new CertificateException("Certificate does not match the invitation");
                    }catch(java.security.GeneralSecurityException e){throw new CertificateException(e);}
                }
            }},new SecureRandom());
        }catch(java.security.GeneralSecurityException e){throw new IllegalArgumentException("无法初始化加密连接。",e);}
    }
    static String normalize(String input) {
        Matcher m=ENDPOINT.matcher(input==null?"":input.trim());
        if(!m.matches()) throw new IllegalArgumentException("请填电脑窗口显示的局域网地址，例如 192.168.1.23:8765。");
        int a=Integer.parseInt(m.group(1)),b=Integer.parseInt(m.group(2)),c=Integer.parseInt(m.group(3)),d=Integer.parseInt(m.group(4));
        int port=m.group(5)==null?8765:Integer.parseInt(m.group(5));
        if(!(a==10||a==172&&b>=16&&b<=31||a==192&&b==168)||b>255||c>255||d>255||port<1||port>65535)
            throw new IllegalArgumentException("只允许连接可信 Wi-Fi 上电脑的私网 IPv4 地址。");
        return "http://"+a+"."+b+"."+c+"."+d+":"+port;
    }
    static boolean validToken(String cookie) {return cookie!=null&&TOKEN.matcher(cookie).matches();}
    private HttpURLConnection open(String route, String cookie, JSONObject body) throws IOException {
        if(cancelled)throw new InterruptedIOException();
        HttpURLConnection c=(HttpURLConnection)new URL(base+route).openConnection(Proxy.NO_PROXY);
        current=c;
        if(secure!=null){
            HttpsURLConnection tls=(HttpsURLConnection)c;
            tls.setSSLSocketFactory(secure.getSocketFactory());
            // The invitation pins the exact server certificate; its private IP may change.
            tls.setHostnameVerifier((name,session)->true);
        }
        if(cancelled){c.disconnect();throw new InterruptedIOException();}
        c.setInstanceFollowRedirects(false);c.setUseCaches(false);
        c.setConnectTimeout(5500);c.setReadTimeout("/api/chat".equals(route)?205000:12000);
        if(secure!=null)c.setRequestProperty("X-Qiyu-Memory","auto");
        c.setRequestProperty("Accept","application/json, application/x-ndjson");
        if(validToken(cookie))c.setRequestProperty("Cookie",cookie);
        if(body!=null){
            byte[] bytes=body.toString().getBytes(StandardCharsets.UTF_8);
            c.setRequestMethod("POST");c.setDoOutput(true);c.setFixedLengthStreamingMode(bytes.length);
            c.setRequestProperty("Content-Type","application/json");
            try(OutputStream out=c.getOutputStream()){out.write(bytes);}
        }
        int code=c.getResponseCode();
        if(code!=200){
            String msg=code==401?"配对已失效，请重新输入电脑窗口里的配对码。":"电脑端暂时无法处理请求。";
            try(InputStream in=c.getErrorStream()){
                if(in!=null)msg=new JSONObject(readLimited(in)).optString("error",msg);
            }catch(Exception ignored){}
            throw new HttpFailure(code,msg);
        }
        return c;
    }
    private static String readLimited(InputStream in)throws IOException {
        ByteArrayOutputStream b=new ByteArrayOutputStream();
        byte[] buf=new byte[4096];
        int n; while((n=in.read(buf))!=-1){
            if(b.size()+n>2000000)throw new IOException("电脑返回的数据太长。");
            b.write(buf,0,n);
        }
        return new String(b.toByteArray(),StandardCharsets.UTF_8);
    }
    private void close() {HttpURLConnection c=current;current=null;if(c!=null)c.disconnect();}
    void cancel(){cancelled=true;close();}
    String login(String pin)throws Exception{
        try {
            HttpURLConnection c=open("/api/login",null,new JSONObject().put("pin",pin).put("shared_notice",secure!=null));
            try(InputStream in=c.getInputStream()){readLimited(in);}
            String header=c.getHeaderField("Set-Cookie");
            String token=header==null?"":header.split(";",2)[0].trim();
            if(!validToken(token))throw new IOException("电脑没有返回有效配对凭据。");
            return token;
        }finally{close();}
    }
    String requestLink(String name)throws Exception{
        try(InputStream in=open("/api/auto/request",null,new JSONObject().put("name",name)).getInputStream()){
            String ticket=new JSONObject(readLimited(in)).optString("ticket","");
            if(!ticket.matches("[A-Za-z0-9_-]{32}"))throw new IOException("电脑没有返回配对申请。");
            return ticket;
        }finally{close();}
    }
    String pollLink(String ticket)throws Exception{
        try{
            HttpURLConnection c=open("/api/auto/poll",null,new JSONObject().put("ticket",ticket));
            try(InputStream in=c.getInputStream()){
                JSONObject info=new JSONObject(readLimited(in));
                if("waiting".equals(info.optString("state")))return null;
            }
            String h=c.getHeaderField("Set-Cookie");
            String value=h==null?"":h.split(";",2)[0].trim();
            if(!validToken(value))throw new IOException("电脑没有返回有效配对凭据。");
            return value;
        }finally{close();}
    }
    JSONObject status(String cookie)throws Exception{
        try(InputStream in=open("/api/status",cookie,null).getInputStream()){
            JSONObject result=new JSONObject(readLimited(in));
            if(secure!=null && result.optInt("protocol")!=1301)
                throw new IOException("请先开启电脑端栖语 V13 自动共享版。");
            return result;
        }finally{close();}
    }
    JSONObject history(String cookie,boolean clear)throws Exception{
        try(InputStream in=open("/api/history",cookie,clear?new JSONObject().put("confirm","clear-own"):null).getInputStream()){
            return new JSONObject(readLimited(in));
        }finally{close();}
    }
    JSONObject memory(String cookie,JSONObject values)throws Exception{
        if(secure==null)throw new IllegalStateException("请先扫码配对");
        try(InputStream in=open("/api/memory",cookie,values).getInputStream()){
            return new JSONObject(readLimited(in));
        }finally{close();}
    }
    JSONObject profile(String cookie,JSONObject values)throws Exception{
        if(secure==null)throw new IllegalStateException("请先加入共享空间。");
        try(InputStream in=open("/api/profile",cookie,values).getInputStream()){
            return new JSONObject(readLimited(in));
        }finally{close();}
    }
    void logout(String cookie)throws Exception {
        try(InputStream in=open("/api/logout",cookie,new JSONObject()).getInputStream()){readLimited(in);}finally{close();}
    }
    void chat(String cookie,String mode,JSONArray history,String turn,String summary,Listener listener)throws Exception{
        StringBuilder line=new StringBuilder();
        try(Reader in=new InputStreamReader(open("/api/chat",cookie,new JSONObject().put("mode",mode).put("messages",history).put("turn_id",turn).put("summary",summary)).getInputStream(),StandardCharsets.UTF_8)){
            char[] buf=new char[2048];
            int len;
            while(!cancelled&&(len=in.read(buf))!=-1){
                for(int i=0;i<len;i++){
                    char ch=buf[i];
                    if(ch=='\n'){
                        if(line.length()==0)continue;
                        JSONObject j=new JSONObject(line.toString());line.setLength(0);
                        if(j.has("error"))throw new StreamFailure(j.optString("error"));
                        String t=j.optString("text");
                        if(!t.isEmpty())listener.delta(t);
                        if(j.optBoolean("done"))return;
                    } else {
                        if(line.length()>=160000)throw new IOException("电脑回复格式异常。");
                        line.append(ch);
                    }
                }
            }
            if(cancelled)throw new InterruptedIOException();
            throw new IOException("回复连接提前结束，请重试。");
        }finally{close();}
    }
}
