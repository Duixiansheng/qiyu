package com.qiyu.lan;

import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.MulticastSocket;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.InterfaceAddress;
import java.net.NetworkInterface;
import java.net.SocketTimeoutException;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.*;
import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;
import org.json.JSONObject;

final class LanFinder {
    static final int PORT=18773;
    static final String GROUP="239.255.77.42";
    static final class Peer {
        final String host,name;
        Peer(String host,String name){this.host=host;this.name=name;}
    }
    static String hex(byte[] data){
        StringBuilder b=new StringBuilder(data.length*2);
        for(byte v:data){b.append("0123456789abcdef".charAt((v>>4)&15));b.append("0123456789abcdef".charAt(v&15));}
        return b.toString();
    }
    static String proof(String cookie,String nonce,String source,int port)throws Exception{
        Mac h=Mac.getInstance("HmacSHA256");
        h.init(new SecretKeySpec(cookie.substring(5).getBytes(StandardCharsets.US_ASCII),"HmacSHA256"));
        return hex(h.doFinal((nonce+"|"+source+"|"+port).getBytes(StandardCharsets.US_ASCII)));
    }
    static boolean sameNet(InetAddress left,InetAddress right,int count){
        if(!(left instanceof Inet4Address)||!(right instanceof Inet4Address)||count<8||count>30)return false;
        byte[] a=left.getAddress(),b=right.getAddress();
        for(int i=0;i<4&&count>0;i++){
            int n=Math.min(count,8);int mask=(255<<(8-n))&255;
            if((a[i]&mask)!=(b[i]&mask))return false;
            count-=n;
        }
        return true;
    }
    static Peer accept(byte[] packet,int length,String nonce,InetAddress sender,int sp,InterfaceAddress local,String cookie){
        try{
            if(sp!=PORT||length>420||!sameNet(sender,local.getAddress(),local.getNetworkPrefixLength()))return null;
            JSONObject v=new JSONObject(new String(packet,0,length,StandardCharsets.UTF_8));
            if(v.optInt("v")!=5||!nonce.equals(v.optString("nonce")))return null;
            int port=v.getInt("port");String ip=sender.getHostAddress();
            if(Wire.validToken(cookie)&&!MessageDigest.isEqual(
                    proof(cookie,nonce,ip,port).getBytes(StandardCharsets.US_ASCII),v.optString("proof").getBytes(StandardCharsets.US_ASCII)))return null;
            String name=v.optString("name","栖语电脑");
            return new Peer(Wire.normalize(ip+":"+port),name.substring(0,Math.min(48,name.length())));
        }catch(Exception e){return null;}
    }
        static String nonce(){
        byte[] rnd=new byte[18];new SecureRandom().nextBytes(rnd);return hex(rnd);
    }
    static Peer direct(String cookie,String previous)throws Exception{
        if(!Wire.validToken(cookie)||previous==null||previous.isEmpty())return null;
        java.net.URI uri=new java.net.URI(Wire.normalize(previous));
        InetAddress peer=InetAddress.getByName(uri.getHost());
        Enumeration<NetworkInterface> all=NetworkInterface.getNetworkInterfaces();
        if(all==null)return null;
        boolean local=false;
        while(all.hasMoreElements()){
            NetworkInterface nic=all.nextElement();
            if(nic.getName().startsWith("wlan")&&nic.isUp()) for(InterfaceAddress a:nic.getInterfaceAddresses())
               if(sameNet(a.getAddress(),peer,a.getNetworkPrefixLength()))local=true;
        }
        if(!local)return null;
        String challenge=nonce();
        java.net.HttpURLConnection conn=(java.net.HttpURLConnection)new java.net.URL(uri.toString()+"/api/local-info?n="+challenge).openConnection(java.net.Proxy.NO_PROXY);
        conn.setConnectTimeout(900);conn.setReadTimeout(1000);conn.setInstanceFollowRedirects(false);conn.setUseCaches(false);
        try{
            if(conn.getResponseCode()!=200)return null;
            byte[] buf=new byte[513];int off=0,n;
            try(java.io.InputStream in=conn.getInputStream()){
                while(off<buf.length&&(n=in.read(buf,off,buf.length-off))>0)off+=n;
            }
            if(off>512)return null;
            JSONObject v=new JSONObject(new String(buf,0,off,StandardCharsets.UTF_8));
            if(v.optInt("v")!=5||!challenge.equals(v.optString("nonce"))||v.optInt("port")!=uri.getPort())return null;
            if(!MessageDigest.isEqual(proof(cookie,challenge,uri.getHost(),uri.getPort()).getBytes(StandardCharsets.US_ASCII),
                v.optString("proof").getBytes(StandardCharsets.US_ASCII)))return null;
            return new Peer(uri.toString(),v.optString("name","栖语电脑"));
        }finally{conn.disconnect();}
    }
    static List<Peer> find(String cookie)throws Exception{
        Map<String,Peer> peers=new LinkedHashMap<>();
        Enumeration<NetworkInterface> all=NetworkInterface.getNetworkInterfaces();
        if(all==null)return new ArrayList<>();
        while(all.hasMoreElements()){
            NetworkInterface nic=all.nextElement();
            if(!nic.getName().startsWith("wlan")||!nic.isUp())continue;
            for(InterfaceAddress local:nic.getInterfaceAddresses()){
                InetAddress broadcast=local.getBroadcast();
                if(!(local.getAddress() instanceof Inet4Address)||broadcast==null||!sameNet(local.getAddress(),broadcast,local.getNetworkPrefixLength()))continue;
                try{Wire.normalize(local.getAddress().getHostAddress());}catch(IllegalArgumentException e){continue;}
                String nonce=nonce();
                byte[] data=("QIYU5 "+nonce).getBytes(StandardCharsets.US_ASCII);
                try(MulticastSocket sock=new MulticastSocket(new InetSocketAddress(local.getAddress(),0))){
                    sock.setBroadcast(true);sock.setTimeToLive(1);sock.setNetworkInterface(nic);sock.setSoTimeout(360);
                    long end=System.nanoTime()+1800000000L;
                    int tries=0;
                    while(System.nanoTime()<end){
                        if(tries<3){
                            sock.send(new DatagramPacket(data,data.length,broadcast,PORT));
                            try{sock.send(new DatagramPacket(data,data.length,InetAddress.getByName(GROUP),PORT));}catch(java.io.IOException ignored){}
                        }
                        tries++;
                        byte[] response=new byte[512];DatagramPacket p=new DatagramPacket(response,response.length);
                        try{
                            sock.receive(p);
                            Peer peer=accept(response,p.getLength(),nonce,p.getAddress(),p.getPort(),local,cookie);
                            if(peer!=null)peers.put(peer.host,peer);
                        }catch(SocketTimeoutException ignored){}
                    }
                }
            }
        }
        return new ArrayList<>(peers.values());
    }
}

