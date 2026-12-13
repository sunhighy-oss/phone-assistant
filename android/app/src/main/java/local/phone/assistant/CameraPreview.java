package local.phone.assistant;

import android.Manifest;
import android.app.Activity;
import android.content.pm.PackageManager;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Matrix;
import android.hardware.Camera;
import android.os.Build;
import android.view.Surface;
import android.view.SurfaceHolder;
import android.view.SurfaceView;
import java.io.ByteArrayOutputStream;
import java.util.List;

/** Legacy Camera supports the project's API 22 baseline without AndroidX dependencies. */
@SuppressWarnings("deprecation")
final class CameraPreview extends SurfaceView implements SurfaceHolder.Callback {
    interface Listener { void message(String text); void captured(byte[] jpeg); }
    private final Activity activity;
    private final Listener listener;
    private Camera camera;
    private int cameraId = -1, rotation = 90, generation = 0;
    private boolean active, front, taking;
    private double aspect = 3.0 / 4.0;
    CameraPreview(Activity owner, Listener callback) {
        super(owner); activity = owner; listener = callback;
        getHolder().addCallback(this);
        setContentDescription("相机实时取景，点击画面对焦");
        setOnClickListener(v -> {
            if (camera != null && !taking) try { camera.autoFocus((ok, source) -> { }); } catch (RuntimeException ignored) { }
        });
    }
    void start() { active = true; open(); }
    void stop() {
        active = false; generation++; taking = false;
        if (camera != null) {
            try { camera.stopPreview(); } catch (RuntimeException ignored) { }
            camera.release(); camera = null;
        }
    }
    void switchLens() { boolean wasActive = active; stop(); front = !front; if (wasActive) start(); }
    private void open() {
        if (!active || camera != null || !getHolder().getSurface().isValid()) return;
        if (Build.VERSION.SDK_INT >= 23 && activity.checkSelfPermission(Manifest.permission.CAMERA) != PackageManager.PERMISSION_GRANTED) {
            listener.message("请点击开启取景，允许相机权限"); return;
        }
        try {
            Camera.CameraInfo info = new Camera.CameraInfo(); cameraId = -1;
            for (int i = 0; i < Camera.getNumberOfCameras(); i++) {
                Camera.getCameraInfo(i,info);
                if (info.facing == (front ? Camera.CameraInfo.CAMERA_FACING_FRONT : Camera.CameraInfo.CAMERA_FACING_BACK)) { cameraId = i; break; }
            }
            if (cameraId < 0) throw new Exception("没有可用的" + (front ? "前置" : "后置") + "摄像头");
            Camera.getCameraInfo(cameraId,info); camera = Camera.open(cameraId);
            int display = activity.getWindowManager().getDefaultDisplay().getRotation();
            int degrees = display == Surface.ROTATION_90 ? 90 : display == Surface.ROTATION_180 ? 180 : display == Surface.ROTATION_270 ? 270 : 0;
            rotation = front ? (info.orientation + degrees) % 360 : (info.orientation - degrees + 360) % 360;
            camera.setDisplayOrientation(front ? (360 - rotation) % 360 : rotation);
            Camera.Parameters parameters = camera.getParameters();
            Camera.Size preview = choose(parameters.getSupportedPreviewSizes(), 1280 * 720, 4.0 / 3.0);
            Camera.Size picture = choose(parameters.getSupportedPictureSizes(), 1920 * 1440, (double)preview.width / preview.height);
            parameters.setPreviewSize(preview.width,preview.height); parameters.setPictureSize(picture.width,picture.height);
            // Rotate the actual bitmap ourselves so the server never depends on EXIF orientation.
            parameters.setRotation(0); parameters.setJpegQuality(90);
            List<String> focuses = parameters.getSupportedFocusModes();
            if (focuses != null && focuses.contains(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE)) parameters.setFocusMode(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE);
            camera.setParameters(parameters);
            aspect = rotation % 180 == 0 ? (double)preview.width / preview.height : (double)preview.height / preview.width;
            requestLayout(); camera.setPreviewDisplay(getHolder()); camera.startPreview();
            listener.message("取景已开启，对准目标后拍照；点击画面可对焦");
        } catch (Exception error) { stop(); listener.message("相机无法开启：" + error.getMessage()); }
    }
    private Camera.Size choose(List<Camera.Size> sizes, int maxPixels, double ratio) {
        Camera.Size best = sizes.get(0); double bestScore = Double.MAX_VALUE;
        for (Camera.Size size : sizes) {
            int pixels = size.width * size.height;
            double score = Math.abs((double)size.width / size.height - ratio) * 100 + Math.abs(Math.log((double)pixels / maxPixels));
            if (score < bestScore) { bestScore = score; best = size; }
        }
        return best;
    }
    boolean isTaking() { return taking; }
    void capture() {
        if (camera == null || taking) { listener.message("请先开启取景，等待画面出现"); return; }
        taking = true; final int shotGeneration = generation, shotRotation = rotation; final boolean mirror = front;
        try {
            camera.takePicture(null,null,(data,source) -> {
                if (shotGeneration != generation) return;
                try { source.startPreview(); } catch (RuntimeException ignored) { }
                new Thread(() -> {
                    try {
                        BitmapFactory.Options bounds = new BitmapFactory.Options(); bounds.inJustDecodeBounds = true;
                        BitmapFactory.decodeByteArray(data,0,data.length,bounds);
                        BitmapFactory.Options options = new BitmapFactory.Options();
                        while (Math.max(bounds.outWidth,bounds.outHeight) / (options.inSampleSize == 0 ? 1 : options.inSampleSize) > 2400) options.inSampleSize = options.inSampleSize == 0 ? 2 : options.inSampleSize * 2;
                        Bitmap original = BitmapFactory.decodeByteArray(data,0,data.length,options);
                        if (original == null) throw new Exception("照片解码失败");
                        Matrix matrix = new Matrix(); matrix.postRotate(shotRotation); if (mirror) matrix.postScale(-1,1);
                        Bitmap upright = Bitmap.createBitmap(original,0,0,original.getWidth(),original.getHeight(),matrix,true);
                        ByteArrayOutputStream output = new ByteArrayOutputStream(); upright.compress(Bitmap.CompressFormat.JPEG,90,output);
                        if (upright != original) upright.recycle(); original.recycle();
                        byte[] jpeg = output.toByteArray();
                        activity.runOnUiThread(() -> { if (shotGeneration == generation) { taking = false; listener.captured(jpeg); } });
                    } catch (Exception error) { activity.runOnUiThread(() -> { if (shotGeneration == generation) { taking = false; listener.message("照片处理失败：" + error.getMessage()); } }); }
                },"camera-image").start();
            });
        } catch (RuntimeException error) { taking = false; listener.message("拍照失败：" + error.getMessage()); }
    }
    @Override protected void onMeasure(int widthSpec, int heightSpec) {
        int width = MeasureSpec.getSize(widthSpec);
        int limit = MeasureSpec.getMode(heightSpec) == MeasureSpec.UNSPECIFIED ? Integer.MAX_VALUE : MeasureSpec.getSize(heightSpec);
        int height = Math.min((int)(width / aspect),limit);
        setMeasuredDimension(Math.min(width,(int)(height * aspect)),height);
    }
    @Override public void surfaceCreated(SurfaceHolder holder) { open(); }
    @Override public void surfaceChanged(SurfaceHolder holder,int format,int width,int height) { }
    @Override public void surfaceDestroyed(SurfaceHolder holder) { boolean resume = active; stop(); active = resume; }
}
