package com.qiyu.lan;

import android.app.Activity;
import android.os.Bundle;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.graphics.Insets;
import android.view.WindowInsets;
import android.content.SharedPreferences;
import android.content.Context;
import android.content.Intent;
import android.graphics.Color;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.ColorFilter;
import android.graphics.PixelFormat;
import android.graphics.drawable.Drawable;
import android.graphics.drawable.RippleDrawable;
import android.content.res.ColorStateList;
import android.content.ClipData;
import android.content.ClipboardManager;
import android.text.TextWatcher;
import android.text.Editable;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.text.InputFilter;
import android.text.InputType;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.inputmethod.InputMethodManager;
import android.widget.*;
import org.json.*;
import java.io.*;
import java.util.ArrayList;

public final class MainActivity extends Activity {
    private static final int PAPER=0xfff8f9f8, INK=0xff1c201e, SOFT=0xff56615b, GREEN=0xff245849,
            PALE=0xffedf1ee, WHITE=0xffffffff, LINE=0xffdce2de, RED=0xff9e3531, DARK=0xff20372f;
    private ImageButton sendIcon,stopIcon;
    private TextView modelLabel;
    private boolean followBottom=true;
    
    private SharedPreferences prefs;
    private LinearLayout root, bubbles, chatModes;
    private ScrollView scroll;
    private TextView status;
    private EditText address,pin,input;
    private Button connect,findButton;
    private String host="",cookie="",mode="talk",fingerprint="",actorName="";
    private String draftAddress="";
    private boolean ready=false,chatVisible=false,dead=false;
    private volatile Wire active;
    private int serial=0;
    private boolean foreground=false, searching=false, autoTrusted=false;
    private volatile int autoEpoch=0;
    private int retries=0;
    private final Handler ui=new Handler(Looper.getMainLooper());
    private final Runnable recheck=()->{if(autoTrusted)beginAuto(false);else check();};
    private final ArrayList<JSONObject> history=new ArrayList<>();
    private final String[] labels={"直接聊","改一段话","讲懂概念"};
    private final String[] values={"talk","rewrite","learn"};
    private final String[] hints={"输入消息…","贴上想润色的文字…","输入想弄懂的概念…"};

    @Override public void onCreate(Bundle b) {
        super.onCreate(b);
        prefs=getSharedPreferences("pairing",Context.MODE_PRIVATE);
        host=prefs.getString("host","");
        cookie=prefs.getString("session","");
        autoTrusted=prefs.getBoolean("autoTrusted",false);
        fingerprint=prefs.getString("shared_fp","");
        if(!fingerprint.isEmpty()){
            autoTrusted=false;
            try{cookie=SharedIdentity.decode(prefs.getString("shared_token",""));}
            catch(Exception e){cookie="";}
        }
        draftAddress=host;
        if(!fingerprint.isEmpty()&&Wire.validToken(cookie)&&host.isEmpty())showPair("正在恢复配对…");
        else if(host.isEmpty()||!Wire.validToken(cookie)||fingerprint.isEmpty())showPair("");
        else {showChat();if(!autoTrusted)check();}
    }
    @Override protected void onResume(){
        super.onResume(); foreground=true;
        if(chatVisible&&active==null&&pendingBot==null)manualCheck();
        else if(!chatVisible&&active==null&&!scanning)findSpace();
    }
    @Override protected void onPause(){
        foreground=false; cancelAuto();ui.removeCallbacks(recheck);
        super.onPause();
    }
    @Override protected void onDestroy(){
        ui.removeCallbacks(recheck);
        ui.removeCallbacks(rediscover);dead=true;serial++; Wire w=active; active=null;
        if(w!=null)new Thread(w::cancel).start();
        super.onDestroy();
    }
    private int dp(float n){return (int)(n*getResources().getDisplayMetrics().density+0.5f);}
    private GradientDrawable box(int color,int radius,int stroke){
        GradientDrawable d=new GradientDrawable();d.setColor(color);d.setCornerRadius(dp(radius));
        if(stroke!=0)d.setStroke(dp(1),stroke);return d;
    }
    private LinearLayout col(){LinearLayout v=new LinearLayout(this);v.setOrientation(LinearLayout.VERTICAL);return v;}
    private LinearLayout row(){LinearLayout v=new LinearLayout(this);v.setGravity(Gravity.CENTER_VERTICAL);return v;}
    private LinearLayout.LayoutParams lp(int w,int h){return new LinearLayout.LayoutParams(w<0?w:dp(w),h<0?h:dp(h));}
    private void gap(LinearLayout where,int h){where.addView(new View(this),lp(1,h));}
    private TextView text(String s,int sp,int color,boolean bold){
        TextView v=new TextView(this);v.setText(s);v.setTextSize(sp);v.setTextColor(color);v.setLineSpacing(dp(2),1f);
        if(bold)v.setTypeface(Typeface.DEFAULT,Typeface.BOLD);
        return v;
    }
    private Button button(String label,boolean primary,Runnable cb) {
        Button b=new Button(this);b.setText(label);b.setAllCaps(false);b.setTextColor(primary?Color.WHITE:GREEN);
        b.setTextSize(14);b.setMinWidth(0);b.setMinimumWidth(0);b.setMinHeight(dp(46));b.setMinimumHeight(dp(46));
        b.setPadding(dp(12),0,dp(12),0);b.setBackground(box(primary?GREEN:WHITE,12,primary?0:LINE));
        b.setOnClickListener(v->cb.run());return b;
    }
    private void gapButton(LinearLayout r,Button b){
        LinearLayout.LayoutParams p=lp(-2,-2);p.setMarginStart(dp(7));r.addView(b,p);
    }
    private EditText field(String hint,boolean multi,int max){
        EditText e=new EditText(this);e.setTextColor(INK);e.setHintTextColor(SOFT);e.setTextSize(16);
        e.setHint(hint);e.setFilters(new InputFilter[]{new InputFilter.LengthFilter(max)});
        e.setBackground(box(WHITE,13,LINE));e.setPadding(dp(13),dp(10),dp(13),dp(10));
        e.setSingleLine(!multi);e.setMinHeight(dp(47));
        return e;
    }
    private void base(){
        root=col();root.setBackgroundColor(PAPER);
        root.setPadding(dp(16),dp(12),dp(16),dp(12));
        root.setOnApplyWindowInsetsListener((v,in)->{
            if(Build.VERSION.SDK_INT>=35){
                Insets safe=in.getInsets(WindowInsets.Type.systemBars()|WindowInsets.Type.displayCutout());
                int side=dp(Math.max(16,(getResources().getConfiguration().screenWidthDp-(chatVisible?720:580))/2));
                Insets ime=in.getInsets(WindowInsets.Type.ime());
                v.setPadding(side+safe.left,dp(12)+safe.top,side+safe.right,dp(12)+Math.max(safe.bottom,ime.bottom));
            } else {
                int side=dp(Math.max(16,(getResources().getConfiguration().screenWidthDp-(chatVisible?720:580))/2));
                v.setPadding(side+in.getSystemWindowInsetLeft(),dp(12)+in.getSystemWindowInsetTop(),
                    side+in.getSystemWindowInsetRight(),dp(12)+in.getSystemWindowInsetBottom());
            }
            return in;
        });
        setContentView(root); root.requestApplyInsets();
    }
    private void header(boolean actions){
        LinearLayout r=row();
        ImageView im=new ImageView(this);im.setImageResource(R.drawable.qiyu);
        r.addView(im,lp(43,43));
        LinearLayout title=col();title.setPadding(dp(10),0,0,0);
        title.addView(text("栖语",21,INK,true));title.addView(text("连接中心",12,SOFT,false));
        r.addView(title,new LinearLayout.LayoutParams(0,-2,1f));
        if(actions){gapButton(r,button("新对话",false,this::resetChat));gapButton(r,button("设置",false,this::settings));}
        root.addView(r,lp(-1,-2));gap(root,12);
    }
    private boolean scanning;
    private final Runnable rediscover=()->{
        if(foreground&&!dead&&!chatVisible&&!searching&&!scanning&&active==null)findSpace();
    };
    private LinearLayout offlineBar;
    private void scanShared(){
        if(active!=null&&!chatVisible){say("正在配对，请稍候。",false);return;}
        if(pendingBot!=null){say("请等当前回复结束再扫码。",true);return;}
        if(chatVisible && input!=null && input.length()>0){say("请先处理输入框里的草稿。",true);return;}
        ui.removeCallbacks(recheck);cancelAuto();stopWire();scanning=true;
        if(chatVisible)showPair("");
        startActivityForResult(new Intent(this,ScanActivity.class),83);
    }
    private void findSpace(){
        if(active!=null||chatVisible||scanning)return;
        cancelAuto();
        final int ticket=++autoEpoch;
        final String fp=fingerprint;
        final boolean bound=!fp.isEmpty()&&Wire.validToken(cookie);
        say(bound?"正在寻找已配对的电脑…":"正在附近查找栖语共享版…",false);
        new Thread(()->{
            String endpoint=SharedDiscovery.locate(bound?fp:"");
            runOnUiThread(()->{
                if(dead||ticket!=autoEpoch||chatVisible||active!=null||scanning)return;
                if(bound && (endpoint!=null||!host.isEmpty())){
                    if(endpoint!=null)host=endpoint;
                    showChat();manualCheck();return;
                }
                if(endpoint==null){
                    say("还没发现电脑，正在自动重试。请打开电脑共享版，确认两端连着同一网络。",false);
                    if(foreground)ui.postDelayed(rediscover,5000);
                }else{
                    say("已找到电脑  ·  "+endpoint.replace("http://","")+"\n还未配对。请点上方「扫码连接」确认身份。",false);
                }
            });
        },"qiyu-find-space").start();
    }
    private void showPair(String msg){
        ui.removeCallbacks(recheck);retries=0;chatVisible=false;ready=false;base();header(false);
        ScrollView outer=new ScrollView(this);root.addView(outer,lp(-1,-1));
        LinearLayout c=col();
        int width=Math.min(dp(600),getResources().getDisplayMetrics().widthPixels-dp(44));
        outer.addView(c,new android.widget.FrameLayout.LayoutParams(width,-2,Gravity.CENTER_HORIZONTAL));
        gap(c,12);
        LinearLayout card=col();card.setPadding(dp(18),dp(17),dp(18),dp(17));
        card.setBackground(box(WHITE,22,LINE));c.addView(card,lp(-1,-2));
        card.addView(text("连接电脑",25,INK,true));gap(card,6);
        card.addView(text("首次或换绑需扫码一次，以后打开栖语会自动重连。",15,SOFT,false));gap(card,13);
        Button camera=button("扫码连接  ·  打开相机",true,this::scanShared);
        camera.setTextSize(18);camera.setMinimumHeight(dp(56));
        card.addView(camera,lp(-1,-2));gap(card,10);
        status=text(msg.isEmpty()?"连接同一 Wi-Fi 或电脑热点，首次使用需扫码。":msg,14,msg.isEmpty()?SOFT:RED,false);
        status.setPadding(dp(12),dp(9),dp(12),dp(9));status.setBackground(box(PALE,12,0));
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        card.addView(status,lp(-1,-2));gap(card,13);
        findButton=button("查找旧版电脑",false,()->{
            if(searching){cancelAuto();say("已取消查找。点「查找电脑」可以重试。",false);}
            else beginAuto(true);
        });
        card.addView(text("电脑上的二维码在哪里？",17,INK,true));gap(card,8);
        card.addView(text("打开「栖语共享版」，看左侧「手机与平板」。",15,INK,false));gap(card,9);
        card.addView(text("已有设备档案",14,GREEN,true));
        card.addView(text("点「重新扫码 / 换绑」，选自己的设备，点「生成换绑二维码」。原来的设定和记忆会保留。",15,SOFT,false));gap(card,9);
        card.addView(text("第一次添加设备",14,GREEN,true));
        card.addView(text("点「显示配对二维码」，输入设备名。用上方相机扫电脑屏幕，在平板点「加入」。",15,SOFT,false));gap(card,12);
        card.addView(button("重新查找电脑",false,this::findSpace),lp(-1,-2));
        gap(c,14);
        LinearLayout backup=col();
        backup.setVisibility(View.GONE);
        Button more=button("旧版连接（不共享记忆）",false,()->backup.setVisibility(backup.getVisibility()==View.VISIBLE?View.GONE:View.VISIBLE));
        backup.addView(findButton,lp(-1,-2));gap(backup,8);
        c.addView(more,lp(-1,-2));c.addView(backup,lp(-1,-2));gap(backup,8);
        backup.addView(button("扫描电脑二维码",false,()->startActivityForResult(new Intent(this,ScanActivity.class),83)),lp(-1,-2));gap(backup,12);
        address=field("电脑地址，例如 192.168.1.23:8767",false,80);address.setText(draftAddress);backup.addView(address,lp(-1,-2));gap(backup,7);
        pin=field("旧版配对码（可留空）",false,64);pin.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_VARIATION_PASSWORD);
        backup.addView(pin,lp(-1,-2));gap(backup,8);
        connect=button("按地址连接",false,this::pair);backup.addView(connect,lp(-1,-2));gap(backup,12);
        if(!fingerprint.isEmpty()&&!host.isEmpty()&&Wire.validToken(cookie)){gap(c,8);c.addView(button("返回已连接的聊天",false,()->{showChat();manualCheck();}),lp(-1,-2));}
        gap(c,12);c.addView(text("双人空间会在电脑保存聊天。双方的普通发言可供栖语回答时参考。",13,SOFT,false));
    }
    private void say(String msg,boolean error){if(status!=null){status.setText(msg);status.setTextColor(error?RED:SOFT); status.setVisibility(chatVisible&&ready&&!error&&(msg.equals("模型已就绪")||msg.equals("正在等待或生成回复…"))?View.GONE:View.VISIBLE);}
        if(findButton!=null&&!chatVisible)findButton.setText(searching?"取消查找":"查找旧版电脑");
    }
    private void keyboardOff(){View v=getCurrentFocus(); if(v!=null)((InputMethodManager)getSystemService(INPUT_METHOD_SERVICE)).hideSoftInputFromWindow(v.getWindowToken(),0);}
    private void remember(){ prefs.edit().putString("host",host).putString("session",cookie).putBoolean("autoTrusted",autoTrusted).apply(); }
    private void forget(){fingerprint="";actorName="";prefs.edit().remove("shared_fp").remove("shared_token").apply();cookie="";autoTrusted=false;history.clear();retryText="";prefs.edit().remove("session").remove("autoTrusted").apply();}
    private boolean validView(int n){return !dead&&serial==n;}
    private String err(Exception e){
        if(e instanceof Wire.HttpFailure||e instanceof Wire.StreamFailure||e instanceof IllegalArgumentException)return e.getMessage();
        if(e instanceof java.net.SocketTimeoutException)return "连接超时。检查电脑是否还开着、是不是连同一个 Wi‑Fi。";
        if(e instanceof java.net.ConnectException||e instanceof java.net.NoRouteToHostException
            ||e instanceof java.net.UnknownHostException)return "连不上电脑。检查电脑地址、Wi‑Fi 和栖语启动窗口。";
        return "连接或回复中断，请重试。";
    }
    @Override protected void onActivityResult(int request,int result,Intent data){
        super.onActivityResult(request,result,data);
        if(request==83)scanning=false;
        if(request!=83||result!=RESULT_OK||data==null||chatVisible||active!=null)return;
        try{
            PairCode code=PairCode.parse(data.getStringExtra(ScanActivity.RESULT));
            if(!code.fingerprint.isEmpty()){
                new android.app.AlertDialog.Builder(this).setTitle("加入栖语共享空间")
                    .setMessage("普通聊天会自动成为双方的记忆，对方可通过栖语的回答了解你说过的话。对话窗口和个人设定各自独立。记录保存在电脑，电脑管理员可读取。")
                    .setNegativeButton("取消",null).setPositiveButton("加入",(dlg,which)->joinShared(code)).show();
            } else if(fingerprint.isEmpty()){address.setText(code.host);pin.setText(code.pin);pair();}
            else say("当前已绑定共享空间。若要返回旧版连接，请先解除配对。",true);
        }catch(IllegalArgumentException e){say("二维码无法使用，请重新扫描电脑屏幕。",true);}
    }
    private Wire currentWire(){return new Wire(host,fingerprint);}
    private void joinShared(PairCode code){
        cancelAuto();stopWire();
        final int n=++serial;final Wire w=new Wire(code.host,code.fingerprint);active=w;
        final String previousHost=host,previousCookie=cookie,previousFp=fingerprint;
        // Confirm local key storage works before consuming the single-use invitation.
        say("正在安全连接共享空间…",false);
        new Thread(()->{
            try{
                SharedIdentity.encode("readiness-check");
                String address=code.host;
                String received;
                try{received=w.login(code.pin);}
                catch(java.io.IOException error){
                    if(error instanceof Wire.HttpFailure)throw error;
                    String changed=SharedDiscovery.locate(code.fingerprint);
                    if(changed==null||changed.equals(address))throw error;
                    address=changed;
                    received=new Wire(address,code.fingerprint).login(code.pin);
                }
                final String pairedAddress=address,pairedCookie=received;
                String crypt=SharedIdentity.encode(pairedCookie);
                // Persist the single-use exchange before any further network request.
                if(!prefs.edit().putString("host",pairedAddress).putString("shared_fp",code.fingerprint)
                    .putString("shared_token",crypt).remove("session").remove("autoTrusted").commit())
                    throw new IllegalArgumentException("无法保存配对，请检查平板存储空间后重新扫码。");
                runOnUiThread(()->{
                    if(!validView(n))return;
                    active=null;host=pairedAddress;cookie=pairedCookie;fingerprint=code.fingerprint;autoTrusted=false;
                    history.clear();retryText="";actorName="";showChat();manualCheck();
                });
            }catch(Exception e){runOnUiThread(()->{
                if(!validView(n))return;
                active=null;host=previousHost;cookie=previousCookie;fingerprint=previousFp;
                say(e instanceof javax.net.ssl.SSLException?"未通过电脑证书验证，请重新扫码。":err(e),true);
            });}
        },"qiyu-share-join").start();
    }
    private void cancelAuto(){ui.removeCallbacks(rediscover);autoEpoch++;searching=false;}
    private void beginAuto(boolean allowNew){
        if(searching||!foreground||active!=null||dead||!fingerprint.isEmpty())return;
        final String saved=allowNew?"":cookie;
        if(!allowNew&&!Wire.validToken(saved))return;
        final int epoch=++autoEpoch;searching=true;
        if(allowNew)say("正在查找同一 Wi-Fi 上的栖语电脑…",false);
        new Thread(()->{
            try{
                java.util.List<LanFinder.Peer> peers=null;
                if(Wire.validToken(saved)){
                    try{LanFinder.Peer known=LanFinder.direct(saved,host);if(known!=null)peers=java.util.Collections.singletonList(known);}
                    catch(Exception ignored){}
                }
                if(peers==null)peers=LanFinder.find(saved);
                if(epoch!=autoEpoch)return;
                if(peers.isEmpty()){
                    runOnUiThread(()->{if(epoch!=autoEpoch)return;searching=false;if(!chatVisible||autoTrusted&&!ready)
                        say("没找到电脑。确认电脑运行栖语 V5、两台设备在同一个 Wi-Fi，或展开其他连接方式。",true);});
                    return;
                }
                if(peers.size()>1&&!Wire.validToken(saved)){
                    final java.util.List<LanFinder.Peer> options=peers;
                    runOnUiThread(()->{if(epoch!=autoEpoch)return;searching=false;say("找到 "+options.size()+" 台电脑，请选择。",false);
                        String[] names=new String[options.size()];for(int i=0;i<names.length;i++)names[i]=options.get(i).name;
                        new android.app.AlertDialog.Builder(this).setTitle("选择要连接的电脑").setItems(names,(d,i)->requestByAddress(options.get(i).host,options.get(i).name)).setNegativeButton("返回",null).show();
                    });return;
                }
                LanFinder.Peer pc=peers.get(0);
                if(Wire.validToken(saved)){
                    runOnUiThread(()->{if(epoch!=autoEpoch)return;searching=false;if(!ready&&active==null){host=pc.host;remember();check();}});return;
                }
                waitForApproval(pc.host,pc.name,epoch);
            }catch(Exception e){autoFailed(epoch,e);}
        },"qiyu-lan-discovery").start();
    }
    private void autoFailed(int epoch,Exception e){
        runOnUiThread(()->{if(epoch!=autoEpoch)return;searching=false;if(!chatVisible)
            say(e instanceof Wire.HttpFailure?err(e):(e instanceof IllegalArgumentException?err(e):"连接未完成。请确认电脑已开启，再试一次。"),true);});
    }
    private void requestByAddress(String where,String name){
        if(active!=null)return;
        cancelAuto();final int epoch=++autoEpoch;searching=true;
        say("正在请求电脑配对…",false);
        new Thread(()->{try{waitForApproval(where,name,epoch);}catch(Exception e){autoFailed(epoch,e);}},"qiyu-direct-pair").start();
    }
    private void waitForApproval(String where,String name,int epoch)throws Exception{
                Wire w=new Wire(where);
                String ticket=w.requestLink(android.os.Build.MODEL);
                runOnUiThread(()->{if(epoch==autoEpoch&&!chatVisible)say("在电脑上允许连接 · "+name,false);});
                long expiry=android.os.SystemClock.elapsedRealtime()+85000L;
                while(epoch==autoEpoch&&android.os.SystemClock.elapsedRealtime()<expiry){
                    Thread.sleep(1200L);
                    if(epoch!=autoEpoch)return;
                    String token=w.pollLink(ticket);
                    if(token!=null){
                        runOnUiThread(()->{if(epoch!=autoEpoch||chatVisible||active!=null)return;
                            searching=false;host=w.base;draftAddress=host;cookie=token;autoTrusted=true;history.clear();retryText="";remember();showChat();check();});
                        return;
                    }
                }
                if(epoch==autoEpoch)throw new IOException("电脑确认超时，请重新查找。");
    }
    private void pair(){
        if(!fingerprint.isEmpty()){say("已有共享身份，请先解除配对。",true);return;}
        cancelAuto();
        final String addr=address.getText().toString().trim(),code=pin.getText().toString().trim();
        if(code.isEmpty()){requestByAddress(addr,"电脑");return;}
        final Wire w;
        try{w=new Wire(addr);}catch(IllegalArgumentException e){say(err(e),true);return;}
        connect.setEnabled(false);keyboardOff(); say("正在连接…",false);
        final int n=++serial; active=w;
        new Thread(()->{
            try {
                String token=w.login(code);
                boolean confirmed=false;
                try{confirmed=LanFinder.direct(token,w.base)!=null;}catch(Exception ignored){}
                final boolean freshV5=confirmed;
                runOnUiThread(()->{if(!validView(n))return;active=null;host=w.base;cookie=token;autoTrusted=freshV5;draftAddress=host;history.clear();retryText="";remember();showChat();check();});
            }catch(Exception e){runOnUiThread(()->{if(!validView(n))return;active=null;connect.setEnabled(true);say(err(e),true);});}
        },"qiyu-pair").start();
    }
    private final class Glyph extends Drawable {
        final String key; final int ink; final Paint paint=new Paint(Paint.ANTI_ALIAS_FLAG);
        Glyph(String key,int ink){this.key=key;this.ink=ink;}
        @Override public void draw(Canvas c){
            android.graphics.Rect b=getBounds();c.save();c.translate(b.left,b.top);
            c.scale(b.width()/24f,b.height()/24f);
            paint.setColor(ink);paint.setStrokeWidth(1.9f);paint.setStrokeCap(Paint.Cap.ROUND);
            paint.setStrokeJoin(Paint.Join.ROUND);paint.setStyle(Paint.Style.STROKE);
            if("menu".equals(key)){c.drawLine(5,8,19,8,paint);c.drawLine(5,15,15,15,paint);}
            else if("new".equals(key)){c.drawRoundRect(4,6,17,20,3,3,paint);c.drawLine(10,14,20,4,paint);c.drawLine(16,4,20,4,paint);c.drawLine(20,4,20,8,paint);}
            else if("send".equals(key)){c.drawLine(12,19,12,5,paint);c.drawLine(6,11,12,5,paint);c.drawLine(12,5,18,11,paint);}
            else if("stop".equals(key)){paint.setStyle(Paint.Style.FILL);c.drawRoundRect(6.5f,6.5f,17.5f,17.5f,2.3f,2.3f,paint);}
            else if("down".equals(key)){c.drawLine(12,5,12,19,paint);c.drawLine(6,13,12,19,paint);c.drawLine(12,19,18,13,paint);}
            else if("copy".equals(key)){c.drawRoundRect(8,8,19,20,2,2,paint);c.drawLine(5,15,5,6,paint);c.drawLine(5,6,15,6,paint);}
            c.restore();
        }
        @Override public void setAlpha(int a){}
        @Override public void setColorFilter(ColorFilter f){}
        @Override public int getOpacity(){return PixelFormat.TRANSLUCENT;}
        @Override public int getIntrinsicWidth(){return dp(21);}
        @Override public int getIntrinsicHeight(){return dp(21);}
    }
    private ImageButton icon(String glyph,String label,boolean primary,Runnable work){
        ImageButton v=new ImageButton(this);
        int bg=primary?DARK:WHITE;
        v.setBackground(new RippleDrawable(ColorStateList.valueOf(primary?0x33ffffff:0x18245849),box(bg,24,primary?0:LINE),null));
        v.setImageDrawable(new Glyph(glyph,primary?WHITE:INK));v.setScaleType(ImageView.ScaleType.CENTER);
        v.setContentDescription(label);v.setFocusable(true);v.setOnClickListener(x->work.run());
        return v;
    }
    private void openChatMenu(View anchor){
        PopupMenu menu=new PopupMenu(this,anchor);
        menu.getMenu().add("聊天方式").setOnMenuItemClickListener(i->{pickMode();return true;});
        menu.getMenu().add("检查电脑连接").setOnMenuItemClickListener(i->{
            if(pendingBot!=null){Toast.makeText(this,"正在回复，请稍后检查连接",Toast.LENGTH_SHORT).show();return true;}
            manualCheck();return true;});
        menu.getMenu().add("扫描共享空间二维码").setOnMenuItemClickListener(i->{
            if(pendingBot!=null){Toast.makeText(this,"正在回复，请稍后扫码",Toast.LENGTH_SHORT).show();return true;}
            draftAddress=host;scanShared();return true;});
        if(!fingerprint.isEmpty())menu.getMenu().add("我的记忆 · 管理").setOnMenuItemClickListener(i->{memoryPage(0,null,"list","");return true;});
        if(!fingerprint.isEmpty())menu.getMenu().add("双人记忆与我的记录").setOnMenuItemClickListener(i->{openRecall();return true;});
        if(!fingerprint.isEmpty()){
            menu.getMenu().add("恢复我的最近 10 轮").setOnMenuItemClickListener(i->{ownHistory(false);return true;});
            menu.getMenu().add("清空我的聊天记录").setOnMenuItemClickListener(i->{
                new android.app.AlertDialog.Builder(this).setTitle("永久删除我的聊天记录？")
                    .setMessage("你的发言将退出自动记忆。置顶内容和对方已有的记录仍会保留。").setNegativeButton("取消",null)
                    .setPositiveButton("确认清空",(d,k)->ownHistory(true)).show();return true;});
        }
        if(!fingerprint.isEmpty())menu.getMenu().add("模型设定").setOnMenuItemClickListener(i->{openProfile();return true;});
        menu.getMenu().add("连接设置").setOnMenuItemClickListener(i->{settings();return true;});
        menu.show();
    }
    private void ownHistory(boolean clear){
        if(active!=null||input.length()>0){say("请先处理当前消息。",true);return;}
        final String saved=cookie,url=host,fp=fingerprint;
        final int epoch=serial;
        new Thread(()->{
            try{
                JSONObject result=new Wire(url,fp).history(saved,clear);
                JSONArray rows=clear?new JSONArray():result.getJSONArray("messages");
                ArrayList<JSONObject> list=new ArrayList<>();
                for(int i=0;i<rows.length();i++)list.add(rows.getJSONObject(i));
                runOnUiThread(()->{
                    if(!validView(epoch)||!cookie.equals(saved)||input.length()>0)return;
                    history.clear();retryText="";history.addAll(list);showChat();check();
                });
            }catch(Exception e){runOnUiThread(()->{if(!dead&&cookie.equals(saved))say(err(e),true);});}
        },"qiyu-history").start();
    }
    private void memoryPage(int page,JSONObject item,String op,String change){
        if(active!=null){say("请等待当前请求完成。",true);return;}
        final String saved=cookie,url=host,fp=fingerprint;
        new Thread(()->{
            try{
                JSONObject req=new JSONObject().put("page",page).put("op",op);
                if(item!=null){
                    for(String k:new String[]{"src","turn","revision"})req.put(k,item.get(k));
                    req.put("text",change);
                }
                JSONObject result=new Wire(url,fp).memory(saved,req);
                JSONArray rows=result.getJSONArray("items");
                String[] titles=new String[rows.length()];
                for(int j=0;j<titles.length;j++){
                    JSONObject row=rows.getJSONObject(j);String body=row.optString("text");
                    titles[j]=row.optString("heading")+"  "+body.substring(0,Math.min(24,body.length()));
                }
                runOnUiThread(()->{
                    if(dead||!chatVisible||!cookie.equals(saved))return;
                    android.app.AlertDialog.Builder view=new android.app.AlertDialog.Builder(this)
                       .setTitle(result.optString("space")+" · "+result.optString("mode")+" · "+(page+1))
                       .setNegativeButton("关闭",null);
                    if(titles.length==0)view.setMessage("暂无可管理的记忆。");
                    else view.setItems(titles,(d,i)->memoryEditor(page,rows.optJSONObject(i)));
                    if(page>0)view.setNeutralButton("上一页",(d,i)->memoryPage(page-1,null,"list",""));
                    if(result.optBoolean("more"))view.setPositiveButton("下一页",(d,i)->memoryPage(page+1,null,"list",""));
                    view.show();
                });
            }catch(Exception e){runOnUiThread(()->{if(!dead&&cookie.equals(saved))say(err(e),true);});}
        },"qiyu-memory").start();
    }
    private void memoryEditor(int page,JSONObject item){
        boolean hidden="hidden".equals(item.optString("status"));
        ScrollView scroll=new ScrollView(this);
        LinearLayout body=col();scroll.addView(body);body.setPadding(dp(20),dp(8),dp(20),dp(8));
        body.addView(text("原文 #"+item.optString("src")+" · "+item.optString("body"),14,INK,false));gap(body,12);
        EditText edit=field("更正后的记忆",true,2500);edit.setText(item.optString("text"));edit.setEnabled(!hidden);
        body.addView(edit);
        body.addView(text("停用或纠正只影响以后的自动引用。已有对话仍保留，建议新建对话。",13,SOFT,false));
        android.app.AlertDialog.Builder dialog=new android.app.AlertDialog.Builder(this)
            .setTitle(item.optString("heading")).setView(scroll)
            .setNegativeButton("返回",(d,i)->memoryPage(page,null,"list",""))
            .setNeutralButton(hidden?"恢复":"停用",(d,i)->memoryPage(page,item,hidden?"restore":"hide",""));
        if(!hidden)dialog.setPositiveButton("保存纠正",(d,i)->memoryPage(page,item,"edit",edit.getText().toString()));
        dialog.show();
    }
    private void openRecall(){
        final String[] questions={"查看共同记忆","共同记住 ","忘掉共同记忆 ","我最近和你聊了什么？","临时聊 ","查我的原话"};
        new android.app.AlertDialog.Builder(this).setTitle("双人记忆与我的记录").setItems(questions,(d,i)->{
            if(input==null)return;
            if(input.length()>0){Toast.makeText(this,"先发送或清空现有草稿，再填入记忆问题。",Toast.LENGTH_SHORT).show();return;}
            input.setText(i<5?questions[i]:"查记忆 我 ");input.setSelection(input.length());input.requestFocus();
            final EditText composer=input;
            composer.post(()->{if(composer==input&&composer.hasFocus())
                ((InputMethodManager)getSystemService(INPUT_METHOD_SERVICE)).showSoftInput(composer,InputMethodManager.SHOW_IMPLICIT);});
        }).setNegativeButton("取消",null).show();
    }
    private void openProfile(){
        if(fingerprint.isEmpty())return;
        final String saved=cookie,url=host,fp=fingerprint;
        say("正在读取模型设定…",false);
        new Thread(()->{
            try{
                JSONObject data=new Wire(url,fp).profile(saved,null);
                runOnUiThread(()->{if(!dead&&chatVisible&&cookie.equals(saved)){say("模型已就绪",false);profileEditor(data,saved,url,fp);}});
            }catch(Exception e){runOnUiThread(()->{if(!dead&&cookie.equals(saved))say(err(e),true);});}
        },"qiyu-load-profile").start();
    }
    private void profileEditor(JSONObject value,String saved,String url,String fp){
        ScrollView sc=new ScrollView(this);LinearLayout body=col();body.setPadding(dp(22),dp(4),dp(22),dp(10));
        sc.addView(body);
        body.addView(text("称呼是栖语叫你的名字，配对名用于识别设备。设定仅对你生效。",13,SOFT,false),lp(-1,-2));gap(body,12);
        body.addView(text("希望栖语怎么称呼你",14,INK,true),lp(-1,-2));gap(body,5);
        EditText nickname=field("可以留空",false,24);
        nickname.setText(value.optString("nickname",""));body.addView(nickname,lp(-1,-2));gap(body,12);
        body.addView(text("角色和说话方式",14,INK,true),lp(-1,-2));gap(body,5);
        EditText persona=field("例如：中文回复自然直接；我只是倾诉时，先听我说完。",true,1400);
        persona.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_FLAG_MULTI_LINE|InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        persona.setMinLines(4);persona.setMaxLines(7);persona.setGravity(Gravity.TOP|Gravity.START);
        persona.setText(value.optString("persona",""));body.addView(persona,lp(-1,-2));gap(body,12);
        body.addView(text("回复的随机程度（温度，选填）",14,INK,true),lp(-1,-2));gap(body,5);
        EditText temp=field("留空使用默认值，或填 0–1.5",false,7);
        temp.setInputType(InputType.TYPE_CLASS_NUMBER|InputType.TYPE_NUMBER_FLAG_DECIMAL);
        if(!value.isNull("temperature"))temp.setText(value.optString("temperature",""));
        body.addView(temp,lp(-1,-2));
        TextView warning=text("",13,RED,false);body.addView(warning,lp(-1,-2));
        android.app.AlertDialog dialog=new android.app.AlertDialog.Builder(this).setTitle("模型设定")
            .setView(sc).setNegativeButton("取消",null).setPositiveButton("保存",null).create();
        dialog.show();
        Button save=dialog.getButton(android.app.AlertDialog.BUTTON_POSITIVE);
        save.setOnClickListener(v->{
            JSONObject payload=new JSONObject();
            try{
                String raw=temp.getText().toString().trim().replace(',','.');
                Double adjusted=raw.isEmpty()?null:Double.valueOf(raw);
                if(adjusted!=null&&(adjusted.isNaN()||adjusted.isInfinite()||adjusted<0||adjusted>1.5))throw new NumberFormatException();
                payload.put("nickname",nickname.getText().toString()).put("persona",persona.getText().toString())
                       .put("temperature",adjusted==null?JSONObject.NULL:adjusted);
            }catch(Exception e){warning.setText("温度请留空，或填 0 到 1.5 之间的数字。");return;}
            save.setEnabled(false);warning.setText("正在保存…");
            new Thread(()->{
                try{
                    new Wire(url,fp).profile(saved,payload);
                    runOnUiThread(()->{if(!dead&&dialog.isShowing()){
                        dialog.dismiss();Toast.makeText(this,"已保存，下一条起生效",Toast.LENGTH_SHORT).show();
                    }});
                }catch(Exception e){runOnUiThread(()->{if(!dead&&dialog.isShowing()){warning.setText(err(e));save.setEnabled(true);}});}
            },"qiyu-save-profile").start();
        });
    }
    private void pickMode(){
        int initial=0;for(int i=0;i<values.length;i++)if(values[i].equals(mode))initial=i;
        new android.app.AlertDialog.Builder(this).setTitle("聊天方式")
            .setSingleChoiceItems(labels,initial,(dialog,idx)->{selectMode(idx);dialog.dismiss();})
            .setNegativeButton("取消",null).show();
    }
    private void showChat(){
        chatVisible=true;ready=false;base();root.setBackgroundColor(WHITE);root.setFocusableInTouchMode(true);
        input=null;chatModes=null;followBottom=true;
        LinearLayout top=row();
        ImageButton menu=icon("menu","聊天菜单",false,()->{});
        menu.setOnClickListener(this::openChatMenu);top.addView(menu,lp(46,46));
        LinearLayout title=col();title.setGravity(Gravity.CENTER_HORIZONTAL);
        TextView name=text("栖语",19,INK,true);name.setGravity(Gravity.CENTER);title.addView(name,lp(-1,-2));
        modelLabel=text(fingerprint.isEmpty()?"本地模型":(actorName.isEmpty()?"共享空间":(testSpace?"测试平板 · ":"已配对 · ")+actorName),12,SOFT,false);modelLabel.setGravity(Gravity.CENTER);title.addView(modelLabel,lp(-1,-2));
        title.setContentDescription("聊天方式");title.setOnClickListener(v->pickMode());title.setFocusable(true);
        top.addView(title,new LinearLayout.LayoutParams(0,-2,1f));
        top.addView(icon("new","新对话",false,this::requestNewChat),lp(46,46));
        top.addView(button("扫码",false,this::scanShared),lp(-2,44));
        root.addView(top,lp(-1,54));
        offlineBar=row();offlineBar.setGravity(Gravity.CENTER);
        offlineBar.addView(button("立即重连",true,()->{stopWire();manualCheck();}));
        gapButton(offlineBar,button("扫码配对",false,this::scanShared));
        root.addView(offlineBar,lp(-1,-2));offlineBar.setVisibility(View.GONE);
        status=text("",12,SOFT,false);status.setGravity(Gravity.CENTER);status.setPadding(dp(8),dp(2),dp(8),dp(2));
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        root.addView(status,lp(-1,-2));status.setVisibility(View.GONE);
        FrameLayout conversation=new FrameLayout(this);
        scroll=new ScrollView(this);scroll.setFillViewport(true);scroll.setClipToPadding(false);
        scroll.setVerticalScrollBarEnabled(false);scroll.setOverScrollMode(View.OVER_SCROLL_IF_CONTENT_SCROLLS);
        final ScrollView sc=scroll;conversation.addView(sc,new FrameLayout.LayoutParams(-1,-1));
        ImageButton bottom=icon("down","跳到最新消息",false,()->{followBottom=true;scrollEnd();});
        FrameLayout.LayoutParams bottomPos=new FrameLayout.LayoutParams(dp(46),dp(46),Gravity.BOTTOM|Gravity.CENTER_HORIZONTAL);
        bottomPos.bottomMargin=dp(12);conversation.addView(bottom,bottomPos);bottom.setVisibility(View.GONE);
        sc.setOnScrollChangeListener((v,x,y,oldX,oldY)->{
            if(sc!=scroll||sc.getChildCount()==0)return;
            int remaining=Math.max(0,sc.getChildAt(0).getHeight()-sc.getHeight()-y);
            if(y<oldY&&remaining>dp(100))followBottom=false;
            if(remaining<dp(60))followBottom=true;
            bottom.setVisibility(followBottom?View.GONE:View.VISIBLE);
        });
        bubbles=col();bubbles.setPadding(dp(4),dp(10),dp(4),dp(14));
        sc.addView(bubbles,new ScrollView.LayoutParams(-1,-2));root.addView(conversation,new LinearLayout.LayoutParams(-1,0,1));
        if(history.isEmpty())welcome();
        else for(JSONObject m:history){
            String role=m.optString("role"),body=m.optString("content");
            TextView view=bubble(role,body);if("assistant".equals(role))answerActions(view);
        }
        LinearLayout composer=row();composer.setGravity(Gravity.CENTER_VERTICAL);
        composer.setPadding(dp(9),dp(5),dp(6),dp(5));composer.setBackground(box(PAPER,28,LINE));
        input=field(hints[modeIndex()],true,2500);
        input.setContentDescription("消息");
        input.setInputType(InputType.TYPE_CLASS_TEXT|InputType.TYPE_TEXT_FLAG_MULTI_LINE|InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        input.setBackgroundColor(Color.TRANSPARENT);input.setPadding(dp(9),dp(7),dp(9),dp(7));
        input.setMaxLines(5);input.setMinHeight(dp(46));
        composer.addView(input,new LinearLayout.LayoutParams(0,-2,1f));
        sendIcon=icon("send","发送",true,this::startChat);
        stopIcon=icon("stop","停止生成",true,this::stopChat);
        composer.addView(sendIcon,lp(46,46));composer.addView(stopIcon,lp(46,46));
        input.addTextChangedListener(new TextWatcher(){
            public void beforeTextChanged(CharSequence s,int start,int count,int after){}
            public void onTextChanged(CharSequence s,int start,int before,int count){showButtons(pendingBot!=null);}
            public void afterTextChanged(Editable s){}
        });
        root.addView(composer,lp(-1,-2));
        TextView privacy=text(fingerprint.isEmpty()?"仅本次聊天 · 退出后不留历史":"独立对话 · 普通聊天自动共享记忆",11,SOFT,false);privacy.setGravity(Gravity.CENTER);
        privacy.setPadding(0,dp(6),0,0);root.addView(privacy,lp(-1,-2));root.requestFocus();
        showButtons(false);scrollEnd();
    }
    private void requestNewChat(){
        if(history.isEmpty()&&pendingBot==null&&(input==null||input.length()==0)){resetChat();return;}
        new android.app.AlertDialog.Builder(this).setTitle("新对话")
            .setMessage("当前聊天不会保存。").setNegativeButton("取消",null)
            .setPositiveButton("新对话",(d,w)->resetChat()).show();
    }
    private int modeIndex(){for(int i=0;i<values.length;i++)if(mode.equals(values[i]))return i;return 0;}
    private void seed(int idx,String prefix){
        selectMode(idx);if(input==null)return;
        if(input.length()==0){input.setText(prefix);input.setSelection(input.length());}
        input.requestFocus();input.post(()->{
            if(input!=null&&input.hasFocus())((InputMethodManager)getSystemService(INPUT_METHOD_SERVICE)).showSoftInput(input,InputMethodManager.SHOW_IMPLICIT);
        });
    }
    private void welcome(){
        LinearLayout intro=col();intro.setTag("welcome");intro.setGravity(Gravity.CENTER_HORIZONTAL);
        final int padding=getResources().getConfiguration().screenHeightDp>700?65:34;
        gap(intro,padding);
        ImageView mark=new ImageView(this);mark.setImageResource(R.drawable.qiyu);mark.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        intro.addView(mark,lp(42,42));gap(intro,16);
        TextView heading=text("今天想聊什么？",27,INK,true);heading.setGravity(Gravity.CENTER);intro.addView(heading,lp(-1,-2));
        gap(intro,10);TextView prompt=text("打个招呼，或者从这里开始。",14,SOFT,false);
        prompt.setGravity(Gravity.CENTER);intro.addView(prompt,lp(-1,-2));gap(intro,20);
        HorizontalScrollView h=new HorizontalScrollView(this);h.setHorizontalScrollBarEnabled(false);
        chatModes=row();chatModes.setGravity(Gravity.CENTER);chatModes.setPadding(dp(4),0,dp(4),0);
        String[] titles={"随便聊聊","帮我润色","解释概念"};
        String[] seeds={"","帮我润色这段话：\n","帮我解释一下："};
        for(int i=0;i<values.length;i++){
            final int idx=i;Button b=button(titles[i],false,()->seed(idx,seeds[idx]));b.setTag(values[i]);
            b.setTextColor(INK);b.setBackground(box(WHITE,24,LINE));gapButton(chatModes,b);
        }
        h.addView(chatModes);intro.addView(h,lp(-2,-2));bubbles.addView(intro,lp(-1,-2));
    }
    private void selectMode(int i){
        mode=values[i];if(input!=null)input.setHint(hints[i]);
        if(modelLabel!=null)modelLabel.setText(!fingerprint.isEmpty()?(actorName.isEmpty()?"共享空间":(testSpace?"测试平板 · ":"已配对 · ")+actorName):i==0?"本地模型":labels[i]);
        if(chatModes!=null)for(int k=0;k<chatModes.getChildCount();k++){
            View b=chatModes.getChildAt(k);
            b.setBackground(box(values[i].equals(b.getTag())?PALE:WHITE,24,LINE));
            b.setSelected(values[i].equals(b.getTag()));
        }
    }
    private void scrollEnd(){
        final ScrollView sc=scroll;
        if(sc!=null&&followBottom)sc.post(()->{if(sc==scroll&&followBottom&&sc.getChildCount()>0)
            sc.scrollTo(0,Math.max(0,sc.getChildAt(0).getHeight()-sc.getHeight()));});
    }
    private TextView bubble(String role,String value) {
        boolean user="user".equals(role);LinearLayout wrapper=col();
        wrapper.setPadding(dp(user?15:0),dp(10),dp(user?15:0),dp(12));
        if(user)wrapper.setBackground(box(PALE,21,0));
        TextView body=text(value,16,INK,false);body.setLineSpacing(dp(4),1.05f);
        body.setTextIsSelectable(true);wrapper.addView(body,lp(-2,-2));
        LinearLayout.LayoutParams p=lp(user?-2:-1,-2);p.gravity=user?Gravity.END:Gravity.START;
        p.topMargin=dp(8);p.bottomMargin=dp(2);if(user)p.setMarginStart(dp(40));
        bubbles.addView(wrapper,p);return body;
    }
    private void answerActions(TextView body){
        LinearLayout wrap=(LinearLayout)body.getParent();
        if(wrap==null||wrap.getChildCount()>1)return;
        ImageButton copy=icon("copy","复制回复",false,()->{
            ClipboardManager clipboard=(ClipboardManager)getSystemService(CLIPBOARD_SERVICE);
            if(clipboard==null)return;
            clipboard.setPrimaryClip(ClipData.newPlainText("栖语回复",body.getText()));
            if(Build.VERSION.SDK_INT<33)Toast.makeText(this,"已复制",Toast.LENGTH_SHORT).show();
        });
        LinearLayout.LayoutParams controls=lp(46,46);controls.topMargin=dp(6);wrap.addView(copy,controls);
    }
    private void showButtons(boolean generating){
        if(offlineBar!=null)offlineBar.setVisibility(ready||generating?View.GONE:View.VISIBLE);
        if(sendIcon==null||stopIcon==null)return;
        boolean available=ready&&!generating&&input!=null&&!input.getText().toString().trim().isEmpty();
        sendIcon.setVisibility(generating?View.GONE:View.VISIBLE);
        sendIcon.setEnabled(available);sendIcon.setAlpha(available?1f:0.45f);
        stopIcon.setVisibility(generating?View.VISIBLE:View.GONE);
    }
    private void stopWire(){
        Wire w=active;active=null;serial++;
        if(w!=null)new Thread(w::cancel,"qiyu-stop").start();
    }
    private void resetChat(){
        stopWire();history.clear();retryText="";pendingUser=pendingBot=null;keyboardOff();showChat();check();
    }
    private void settings(){
        if(pendingBot!=null)stopChat();else stopWire();
        new android.app.AlertDialog.Builder(this).setTitle("连接设置").setMessage("更换连接或解除本机配对。解除配对不会删除电脑上的历史。")
            .setPositiveButton("更换地址",(dialog,which)->{draftAddress=host;showPair("");})
            .setNeutralButton("解除配对",(dialog,which)->{
                final String b=host,c=cookie,pairFp=fingerprint;
                forget();draftAddress=b;showPair("已解除配对。");
                if(!b.isEmpty())new Thread(()->{try{new Wire(b,pairFp).logout(c);}catch(Exception ignored){}}).start();
            })
            .setNegativeButton("返回",(dialog,which)->{showButtons(false);check();}).setOnCancelListener(dialog->{showButtons(false);check();}).show();
    }
    private void manualCheck(){retries=0;if(autoTrusted)beginAuto(false);else check();}
    private void retryCheck(){
        ui.removeCallbacks(recheck);
        if(!dead&&foreground&&chatVisible&&(!fingerprint.isEmpty()||retries<3)) {
            if(fingerprint.isEmpty())beginAuto(false);
            ui.postDelayed(recheck,2000L<<Math.min(3,retries++));
        }
    }
    private void check(){
        ui.removeCallbacks(recheck);
        if(!chatVisible||active!=null)return;
        final Wire w;
        try{w=currentWire();}catch(IllegalArgumentException e){showPair(err(e));return;}
        final int n=++serial;active=w;ready=false;showButtons(false);
        say(retries==0?"正在检查电脑…":"正在重新连接电脑…",false);
        new Thread(()->{
            try{
                final String fp=fingerprint, saved=cookie;
                JSONObject response;String connected=host;
                try{response=w.status(saved);}
                catch(java.io.IOException first){
                    if(fp.isEmpty()||first instanceof Wire.HttpFailure)throw first;
                    connected=SharedDiscovery.locate(fp);
                    if(connected==null)throw first;
                    response=new Wire(connected,fp).status(saved);
                }
                final JSONObject s=response;final String endpoint=connected;
                runOnUiThread(()->{if(!validView(n))return;active=null;ready=s.optBoolean("ready");testSpace=s.optBoolean("test_space");actorName=s.optString("actor","");if(!fingerprint.isEmpty()){host=endpoint;prefs.edit().putString("host",host).apply();if(modelLabel!=null)modelLabel.setText((testSpace?"测试平板 · ":"已配对 · ")+actorName);}showButtons(false);say(s.optString("message"),!ready);
                    if(ready)retries=0;else retryCheck();});
            }catch(Exception e){
                runOnUiThread(()->{if(!validView(n))return;active=null;if(e instanceof Wire.HttpFailure&&((Wire.HttpFailure)e).code==401){forget();showPair("电脑已取消授权。请在电脑选择原设备，生成换绑二维码。");}else{say(err(e),true);showButtons(false);retryCheck();}});
            }
        },"qiyu-status").start();
    }
    private TextView pendingUser,pendingBot;
    private boolean testSpace=false;
    private String currentPrompt="",retryText="",retryTurn="";
    private void stopChat(){
        stopWire();
        if(pendingUser!=null)bubbles.removeView((View)pendingUser.getParent());
        if(pendingBot!=null)bubbles.removeView((View)pendingBot.getParent());
        pendingUser=pendingBot=null;
        if(input.getText().toString().trim().isEmpty())input.setText(currentPrompt);
        if(history.isEmpty()&&bubbles.getChildCount()==0)welcome();
        say("已停止，可以重新发送。",false);showButtons(false);
    }
    private void startChat(){
        if(!ready||active!=null)return;
        final String v=input.getText().toString().trim();
        if(v.isEmpty())return;
        int chars=v.length();for(JSONObject m:history)chars+=m.optString("content").length();
        int first=0;
        while(first+1<history.size() && (history.size()-first>=20 || chars>(fingerprint.isEmpty()?7500:32000))){
            chars-=history.get(first++).optString("content").length();
            chars-=history.get(first++).optString("content").length();
        }
        if(!v.equals(retryText)){retryText=v;retryTurn=java.util.UUID.randomUUID().toString();}
        final String turn=retryTurn;
        final JSONObject prompt=new JSONObject();
        try{prompt.put("role","user").put("content",v);}catch(JSONException e){return;}
        StringBuilder summary=new StringBuilder();
        for(int i=0;i<first;i+=2){
            String line=history.get(i).optString("content");
            if(line.matches("(?s)^(临时聊 |查看|查记忆|忘掉|共同记住).*"))continue;
            int end=Math.min(70,line.length());
            if(end>0&&Character.isHighSurrogate(line.charAt(end-1)))end--;
            if(summary.length()+end>850)summary.delete(0,summary.indexOf("\n")+1);
            summary.append(line,0,end).append('\n');
        }
        final JSONArray msgs=new JSONArray();for(int i=first;i<history.size();i++)msgs.put(history.get(i));msgs.put(prompt);
        final String chosen=mode,c=cookie;final Wire w=currentWire();final int n=++serial;active=w;
        View intro=bubbles.findViewWithTag("welcome");if(intro!=null)bubbles.removeView(intro);
        currentPrompt=v;followBottom=true;keyboardOff();input.setText(""); pendingUser=bubble("user",v); pendingBot=bubble("assistant","正在想…");
        final TextView bot=pendingBot;showButtons(true);say("正在等待或生成回复…",false);scrollEnd();
        new Thread(()->{
            StringBuilder reply=new StringBuilder();long[] last={0};
            try{
                w.chat(c,chosen,msgs,turn,summary.toString(),part->{
                    reply.append(part);
                    if(reply.length()>24000)throw new IOException("回复太长。");
                    long now=android.os.SystemClock.elapsedRealtime();
                    if(now-last[0]>=55){
                        last[0]=now;String view=reply.toString();
                        runOnUiThread(()->{if(validView(n)){bot.setText(view);scrollEnd();}});
                    }
                });
                final String answer=reply.toString().trim();if(answer.isEmpty())throw new IOException("无回复。");
                runOnUiThread(()->{
                    if(!validView(n))return;
                    bot.setText(answer);answerActions(bot);retryText="";history.add(prompt);
                    try{history.add(new JSONObject().put("role","assistant").put("content",!fingerprint.isEmpty()?answer:answer.substring(0,Math.min(answer.length(),2500))));}catch(JSONException ignored){}
                    active=null;pendingUser=pendingBot=null;showButtons(false);say("模型已就绪",false);scrollEnd();
                });
            }catch(Exception e){runOnUiThread(()->{
                if(!validView(n))return;
                if(e instanceof Wire.HttpFailure&&((Wire.HttpFailure)e).code==401){active=null;forget();showPair("配对已失效，请在电脑生成换绑二维码。");}
                else{
                    if(pendingUser!=null)bubbles.removeView((View)pendingUser.getParent());
                    if(pendingBot!=null)bubbles.removeView((View)pendingBot.getParent());
                    pendingUser=pendingBot=null;active=null;if(input.getText().toString().trim().isEmpty())input.setText(v);
                    if(history.isEmpty())welcome();
                    boolean lost=e instanceof IOException && !(e instanceof Wire.HttpFailure) && !(e instanceof Wire.StreamFailure);
                    if(lost){ready=false;retries=0;retryCheck();}
                    showButtons(false);say(err(e)+" 输入已保留。",true);
                }
            });}
        },"qiyu-chat").start();
    }
}
