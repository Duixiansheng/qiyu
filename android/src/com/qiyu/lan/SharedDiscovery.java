package com.qiyu.lan;

import java.net.*;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.Enumeration;
import android.os.SystemClock;

final class SharedDiscovery {
    private static final int PORT=18774;
    static String locate(String fingerprint){
        if(fingerprint==null||(!fingerprint.isEmpty()&&!fingerprint.matches("[0-9a-f]{64}")))return null;
        String prefix=fingerprint.isEmpty()?"QIYU14 ":"QIYU7 ";
        byte[] request=(fingerprint.isEmpty()?"QIYU14?":"QIYU7 "+fingerprint).getBytes(StandardCharsets.US_ASCII);
        try(DatagramSocket s=new DatagramSocket()){
            s.setBroadcast(true);s.setSoTimeout(250);
            send(s,request,InetAddress.getByName("255.255.255.255"));
            send(s,request,InetAddress.getByName("239.255.77.43"));
            Enumeration<NetworkInterface> all=NetworkInterface.getNetworkInterfaces();
            while(all!=null&&all.hasMoreElements()){
                NetworkInterface n=all.nextElement();if(!n.isUp()||n.isLoopback())continue;
                for(InterfaceAddress a:n.getInterfaceAddresses())if(a.getBroadcast()!=null)send(s,request,a.getBroadcast());
            }
            long until=SystemClock.elapsedRealtime()+1700;
            while(SystemClock.elapsedRealtime()<until){
                DatagramPacket m=new DatagramPacket(new byte[128],128);
                try{s.receive(m);}catch(SocketTimeoutException e){continue;}
                String value=new String(m.getData(),0,m.getLength(),StandardCharsets.US_ASCII);
                if(!value.startsWith(prefix))continue;
                try {
                    String host=Wire.normalize(value.substring(prefix.length()));
                    if(host.equals("http://"+m.getAddress().getHostAddress()+":8769"))return host;
                }catch(IllegalArgumentException ignored){}
            }
        }catch(IOException|SecurityException ignored){}
        return null;
    }
    private static void send(DatagramSocket s,byte[] data,InetAddress addr){
        try{s.send(new DatagramPacket(data,data.length,addr,PORT));}catch(IOException ignored){}
    }
}
