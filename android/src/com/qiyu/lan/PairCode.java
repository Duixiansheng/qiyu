package com.qiyu.lan;

import java.util.regex.Matcher;
import java.util.regex.Pattern;

final class PairCode {
    private static final Pattern FORMAT=Pattern.compile("qiyu://pair\\?host=([0-9.]{7,15}:[0-9]{1,5})&pin=([A-Za-z0-9_-]{8,64})");
    private static final Pattern SHARE=Pattern.compile("qiyu://share\\?host=([0-9.]{7,15}:[0-9]{1,5})&pin=([A-Za-z0-9_-]{32})&fp=([0-9a-f]{64})");
    final String host,pin,fingerprint;
    private PairCode(String host,String pin,String fingerprint){this.host=host;this.pin=pin;this.fingerprint=fingerprint;}
    static PairCode parse(String value){
        String clean=value==null?"":value.trim();
        Matcher a=SHARE.matcher(clean);
        if(a.matches())return new PairCode(Wire.normalize(a.group(1)),a.group(2),a.group(3));
        Matcher m=FORMAT.matcher(clean);
        if(!m.matches())throw new IllegalArgumentException("无效的栖语配对码");
        return new PairCode(Wire.normalize(m.group(1)),m.group(2),"");
    }
}
