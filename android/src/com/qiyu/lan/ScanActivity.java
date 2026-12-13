package com.qiyu.lan;

import android.Manifest;
import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.SurfaceTexture;
import android.hardware.Camera;
import android.net.Uri;
import android.os.Bundle;
import android.os.SystemClock;
import android.view.Gravity;
import android.view.Surface;
import android.view.TextureView;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;
import com.google.zxing.*;
import com.google.zxing.common.HybridBinarizer;
import com.google.zxing.qrcode.QRCodeReader;
import java.io.InputStream;
import java.util.EnumMap;
import java.util.concurrent.atomic.AtomicBoolean;

@SuppressWarnings("deprecation")
public final class ScanActivity extends Activity implements TextureView.SurfaceTextureListener {
    static final String RESULT="pairing-qr";
    private static final int CAMERA=81, PHOTO=82;
    private TextureView preview;
    private TextView hint;
    private Camera camera;
    private boolean visible=false, picking=false;
    private final AtomicBoolean busy=new AtomicBoolean();
    private long last;
    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        LinearLayout root=new LinearLayout(this);root.setOrientation(LinearLayout.VERTICAL);
        int pad=(int)(16*getResources().getDisplayMetrics().density);
        root.setPadding(pad,pad,pad,pad);root.setBackgroundColor(0xfff8f6f1);
        root.setOnApplyWindowInsetsListener((v,i)->{
            v.setPadding(pad+i.getSystemWindowInsetLeft(),pad+i.getSystemWindowInsetTop(),
                pad+i.getSystemWindowInsetRight(),pad+i.getSystemWindowInsetBottom());return i;
        });
        TextView title=new TextView(this);title.setText("扫描电脑上的栖语配对码");title.setTextSize(22);title.setTextColor(0xff203a33);
        root.addView(title);
        preview=new TextureView(this);preview.setSurfaceTextureListener(this);
        root.addView(preview,new LinearLayout.LayoutParams(-1,0,1f));
        hint=new TextView(this);hint.setGravity(Gravity.CENTER);hint.setText("把电脑屏幕上的完整二维码放进画面。");
        root.addView(hint);
        Button gallery=new Button(this);gallery.setText("从相册选二维码");gallery.setOnClickListener(v->selectPhoto());root.addView(gallery);
        Button back=new Button(this);back.setText("返回");back.setOnClickListener(v->finish());root.addView(back);
        setContentView(root);
        if(checkSelfPermission(Manifest.permission.CAMERA)!=PackageManager.PERMISSION_GRANTED && state==null)
            requestPermissions(new String[]{Manifest.permission.CAMERA},CAMERA);
    }
    @Override protected void onResume(){super.onResume();visible=true;startCamera();}
    @Override protected void onPause(){visible=false;stopCamera();super.onPause();}
    @Override public void onRequestPermissionsResult(int code,String[] p,int[] grants){
        super.onRequestPermissionsResult(code,p,grants);
        if(code==CAMERA){
            if(grants.length>0&&grants[0]==PackageManager.PERMISSION_GRANTED)startCamera();
            else hint.setText("相机未授权，可以从相册选图，或者返回手填。");
        }
    }
    @Override public void onSurfaceTextureAvailable(SurfaceTexture surface,int w,int h){startCamera();}
    @Override public void onSurfaceTextureSizeChanged(SurfaceTexture s,int w,int h){}
    @Override public void onSurfaceTextureUpdated(SurfaceTexture s){}
    @Override public boolean onSurfaceTextureDestroyed(SurfaceTexture s){stopCamera();return true;}
    private void startCamera(){
        if(camera!=null||!visible||picking||isFinishing()||!preview.isAvailable()
          ||checkSelfPermission(Manifest.permission.CAMERA)!=PackageManager.PERMISSION_GRANTED)return;
        try{
            Camera.CameraInfo info=new Camera.CameraInfo();
            int found=-1;
            for(int i=0;i<Camera.getNumberOfCameras();i++){
                Camera.getCameraInfo(i,info);
                if(info.facing==Camera.CameraInfo.CAMERA_FACING_BACK){found=i;break;}
            }
            if(found<0){hint.setText("没有可用的后置相机，请从相册选二维码。");return;}
            camera=Camera.open(found);
            int rotation=getWindowManager().getDefaultDisplay().getRotation();
            int degree=rotation==Surface.ROTATION_90?90:rotation==Surface.ROTATION_180?180:rotation==Surface.ROTATION_270?270:0;
            camera.setDisplayOrientation((info.orientation-degree+360)%360);
            Camera.Parameters p=camera.getParameters();
            if(p.getSupportedFocusModes()!=null&&p.getSupportedFocusModes().contains(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE)){
                p.setFocusMode(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE);camera.setParameters(p);
            }
            Camera.Size size=camera.getParameters().getPreviewSize();
            camera.setPreviewTexture(preview.getSurfaceTexture());
            camera.setPreviewCallback((frame,source)->{
                long now=SystemClock.elapsedRealtime();
                if(frame==null||frame.length<size.width*size.height||now-last<350L||!busy.compareAndSet(false,true))return;
                last=now;
                byte[] copy=java.util.Arrays.copyOf(frame,size.width*size.height);
                new Thread(()->{
                    try{
                        String text=decode(new PlanarYUVLuminanceSource(copy,size.width,size.height,0,0,size.width,size.height,false));
                        if(text!=null)runOnUiThread(()->{if(visible&&!picking)complete(text);});
                    }finally{busy.set(false);}
                },"qiyu-camera-scan").start();
            });
            camera.startPreview();
        }catch(Exception e){stopCamera();hint.setText("相机暂时无法打开，可以从相册选二维码。");}
    }
    private void stopCamera(){
        Camera c=camera;camera=null;
        if(c!=null){
            try{c.setPreviewCallback(null);c.stopPreview();}catch(RuntimeException ignored){}
            finally{c.release();}
        }
    }
    static String decode(LuminanceSource src){
        try{
            EnumMap<DecodeHintType,Object> hints=new EnumMap<>(DecodeHintType.class);
            hints.put(DecodeHintType.TRY_HARDER,Boolean.TRUE);
            return new QRCodeReader().decode(new BinaryBitmap(new HybridBinarizer(src)),hints).getText();
        }catch(ReaderException|RuntimeException e){return null;}
    }
    private void selectPhoto(){
        Intent pick=new Intent(Intent.ACTION_OPEN_DOCUMENT);pick.addCategory(Intent.CATEGORY_OPENABLE);pick.setType("image/*");
        try{picking=true;startActivityForResult(pick,PHOTO);}catch(android.content.ActivityNotFoundException e){picking=false;hint.setText("系统没有可用的图片选择器。");}
    }
    @Override protected void onActivityResult(int code,int result,Intent data){
        super.onActivityResult(code,result,data);
        if(code!=PHOTO)return;
        picking=false;
        if(result!=RESULT_OK||data==null||data.getData()==null){startCamera();return;}
        Uri uri=data.getData();
        if(!"content".equals(uri.getScheme())){hint.setText("无法读取这张图片。");return;}
        picking=true;stopCamera();
        new Thread(()->{
            String text=null;Bitmap resultImage=null;
            try{
                BitmapFactory.Options options=new BitmapFactory.Options();options.inJustDecodeBounds=true;
                try(InputStream in=getContentResolver().openInputStream(uri)){BitmapFactory.decodeStream(in,null,options);}
                int w=options.outWidth,h=options.outHeight;
                if(w<=0||h<=0||w>30000||h>30000)throw new IllegalArgumentException();
                options.inJustDecodeBounds=false;options.inSampleSize=1;
                while(Math.max(w,h)/options.inSampleSize>1500)options.inSampleSize*=2;
                try(InputStream in=getContentResolver().openInputStream(uri)){resultImage=BitmapFactory.decodeStream(in,null,options);}
                if(resultImage!=null){
                    w=resultImage.getWidth();h=resultImage.getHeight();int[] pixels=new int[w*h];
                    resultImage.getPixels(pixels,0,w,0,0,w,h);text=decode(new RGBLuminanceSource(w,h,pixels));
                }
            }catch(Exception ignored){}finally{if(resultImage!=null)resultImage.recycle();}
            final String value=text;
            runOnUiThread(()->{if(isFinishing()||isDestroyed())return;picking=false;if(value!=null)complete(value);
                else {hint.setText("没找到清晰的二维码，请换一张图片。");startCamera();}});
        },"qiyu-gallery-scan").start();
    }
    private void complete(String raw){
        if(isFinishing()||isDestroyed())return;
        try{
            PairCode.parse(raw);
            setResult(RESULT_OK,new Intent().putExtra(RESULT,raw));finish();
        }catch(IllegalArgumentException e){hint.setText("这不是栖语的局域网配对码。请扫电脑上的栖语二维码。");startCamera();}
    }
}

