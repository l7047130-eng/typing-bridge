package io.typingbridge.mobile;

import android.Manifest;
import android.app.Activity;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.content.res.Configuration;
import android.graphics.Color;
import android.graphics.SurfaceTexture;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.hardware.Camera;
import android.os.Bundle;
import android.os.SystemClock;
import android.view.Gravity;
import android.view.Surface;
import android.view.TextureView;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import com.google.zxing.BinaryBitmap;
import com.google.zxing.PlanarYUVLuminanceSource;
import com.google.zxing.ReaderException;
import com.google.zxing.common.HybridBinarizer;
import com.google.zxing.qrcode.QRCodeReader;

import java.io.IOException;
import java.net.URI;
import java.net.URISyntaxException;
import java.util.Comparator;
import java.util.List;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;

@SuppressWarnings("deprecation")
public final class MainActivity extends Activity implements TextureView.SurfaceTextureListener {
    private static final int CAMERA_PERMISSION = 19;
    private static final int ACCENT = Color.rgb(33, 89, 211);
    private final ExecutorService decoder = Executors.newSingleThreadExecutor();
    private final AtomicBoolean decoding = new AtomicBoolean();
    private SharedPreferences preferences;
    private WebView web;
    private TextureView cameraView;
    private Camera camera;
    private int cameraId;
    private int cameraEpoch;
    private long lastFrame;
    private boolean active;
    private boolean scanning;
    private boolean dark;
    private int background;
    private int foreground;
    private int muted;
    private int panel;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        preferences = getSharedPreferences("connection", Context.MODE_PRIVATE);
        dark = (getResources().getConfiguration().uiMode & Configuration.UI_MODE_NIGHT_MASK)
                == Configuration.UI_MODE_NIGHT_YES;
        background = dark ? 0xff101827 : 0xffedf2f9;
        foreground = dark ? 0xffedf3ff : 0xff17233d;
        muted = dark ? 0xffb0c1dc : 0xff516582;
        panel = dark ? 0xff203150 : Color.WHITE;
        getWindow().setStatusBarColor(background);
        getWindow().setNavigationBarColor(background);
        if (!dark) getWindow().getDecorView().setSystemUiVisibility(
                View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR | View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR);
        getWindow().setSoftInputMode(WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE);
        WebView.setWebContentsDebuggingEnabled(false);
        showHome("");
    }

    private void showHome(String message) {
        scanning = false;
        closeCamera();
        closeWeb();
        cameraView = null;
        ScrollView scroll = new ScrollView(this);
        scroll.setFillViewport(true);
        scroll.setBackgroundColor(background);
        LinearLayout page = column();
        page.setPadding(dp(22), dp(26), dp(22), dp(22));
        scroll.addView(page);
        LinearLayout heading = new LinearLayout(this);
        heading.setGravity(Gravity.CENTER_VERTICAL);
        ImageView icon = new ImageView(this);
        icon.setImageResource(R.drawable.ic_typingbridge);
        icon.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        LinearLayout.LayoutParams iconSize = new LinearLayout.LayoutParams(dp(40), dp(40));
        iconSize.setMarginEnd(dp(10));
        heading.addView(icon, iconSize);
        heading.addView(text("跨设备打字", 28, foreground, true));
        page.addView(heading, matchWrap());
        addSpace(page, 17);
        page.addView(button("扫描电脑二维码", true, this::requestScan));
        addSpace(page, 10);

        EditText manual = new EditText(this);
        manual.setTextColor(foreground);
        manual.setHintTextColor(muted);
        manual.setTextSize(16);
        manual.setHint("粘贴电脑端的配对链接");
        manual.setSingleLine(true);
        manual.setInputType(android.text.InputType.TYPE_CLASS_TEXT
                | android.text.InputType.TYPE_TEXT_VARIATION_URI);
        manual.setPadding(dp(13), dp(12), dp(13), dp(12));
        manual.setBackground(card(panel, 12));
        page.addView(manual, matchWrap());
        addSpace(page, 9);
        TextView status = text(message, 14, muted, false);
        Runnable open = () -> {
            try {
                showConnection(ServerAddress.parse(manual.getText().toString(), false));
            } catch (URISyntaxException error) {
                status.setText(error.getReason());
            }
        };
        page.addView(button("连接", false, open));
        manual.setOnEditorActionListener((view, action, event) -> { open.run(); return true; });

        String last = preferences.getString("last_origin", "");
        if (!last.isEmpty()) {
            addSpace(page, 19);
            page.addView(button("打开上次连接", false, () -> {
                try {
                    showConnection(ServerAddress.parse(last, false));
                } catch (URISyntaxException error) {
                    status.setText(error.getReason());
                }
            }));
            TextView saved = text(last, 13, muted, false);
            saved.setPadding(0, dp(5), 0, 0);
            page.addView(saved);
        }
        addSpace(page, 10);
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        page.addView(status);
        setContentView(scroll);
    }

    private void showConnection(ServerAddress connection) {
        scanning = false;
        closeCamera();
        closeWeb();
        cameraView = null;
        preferences.edit().putString("last_origin", connection.origin.toASCIIString()).apply();
        LinearLayout holder = column();
        holder.setBackgroundColor(background);
        LinearLayout bar = new LinearLayout(this);
        bar.setPadding(dp(10), dp(3), dp(10), dp(3));
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.addView(button("返回连接", false, () -> showHome("")));
        TextView status = text("连接中…", 14, muted, false);
        status.setPadding(dp(12), 0, 0, 0);
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        bar.addView(status, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1));
        holder.addView(bar, matchWrap());

        web = new WebView(this);
        web.setBackgroundColor(background);
        WebSettings settings = web.getSettings();
        settings.setJavaScriptEnabled(true);
        settings.setDomStorageEnabled(true);
        settings.setAllowFileAccess(false);
        settings.setAllowContentAccess(false);
        settings.setJavaScriptCanOpenWindowsAutomatically(false);
        settings.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                if (!request.isForMainFrame()) return true;
                try {
                    return !connection.allows(new URI(request.getUrl().toString()));
                } catch (URISyntaxException error) {
                    return true;
                }
            }

            @Override public void onPageFinished(WebView view, String url) {
                if (status.getText().equals("连接中…")) status.setText(connection.origin.getHost());
            }

            @Override public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request.isForMainFrame()) status.setText("连接失败，请返回后重新扫码");
            }
        });
        holder.addView(web, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, 0, 1));
        setContentView(holder);
        web.loadUrl(connection.page.toASCIIString());
    }

    private void requestScan() {
        if (!getPackageManager().hasSystemFeature(PackageManager.FEATURE_CAMERA_ANY)) {
            showHome("这台设备没有可用摄像头，可以粘贴配对链接。");
            return;
        }
        if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) showScanner();
        else requestPermissions(new String[]{Manifest.permission.CAMERA}, CAMERA_PERMISSION);
    }

    @Override public void onRequestPermissionsResult(int request, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(request, permissions, results);
        if (request != CAMERA_PERMISSION) return;
        if (results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED) showScanner();
        else showHome("相机权限未开启，可以粘贴配对链接。");
    }

    private void showScanner() {
        scanning = true;
        closeWeb();
        FrameLayout holder = new FrameLayout(this);
        holder.setBackgroundColor(Color.BLACK);
        cameraView = new TextureView(this);
        cameraView.setSurfaceTextureListener(this);
        holder.addView(cameraView, new FrameLayout.LayoutParams(-1, -1));
        LinearLayout bar = column();
        bar.setPadding(dp(16), dp(10), dp(16), dp(16));
        bar.setBackgroundColor(0xd9111b2d);
        bar.addView(text("对准电脑上的配对二维码", 16, Color.WHITE, true));
        addSpace(bar, 6);
        bar.addView(button("取消", false, () -> showHome("")));
        holder.addView(bar, new FrameLayout.LayoutParams(-1, -2, Gravity.BOTTOM));
        setContentView(holder);
    }

    private void startCamera(SurfaceTexture surface) {
        if (!active || !scanning || camera != null || surface == null) return;
        try {
            cameraId = backCamera();
            camera = Camera.open(cameraId);
            Camera.Parameters settings = camera.getParameters();
            List<Camera.Size> sizes = settings.getSupportedPreviewSizes();
            Camera.Size size = sizes.stream().min(Comparator.comparingInt(
                    value -> Math.abs(value.width * value.height - 960 * 540)))
                    .orElseThrow(() -> new IllegalStateException("No camera preview size"));
            settings.setPreviewSize(size.width, size.height);
            settings.setPreviewFormat(android.graphics.ImageFormat.NV21);
            List<String> focusModes = settings.getSupportedFocusModes();
            if (focusModes != null && focusModes.contains(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE))
                settings.setFocusMode(Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE);
            camera.setParameters(settings);
            rotateCamera();
            camera.setPreviewTexture(surface);
            int epoch = ++cameraEpoch;
            camera.setPreviewCallback((frame, unused) -> readFrame(frame, size.width, size.height, epoch));
            camera.startPreview();
        } catch (RuntimeException | IOException error) {
            showHome("摄像头暂不可用，请用接收端的复制链接功能。");
        }
    }

    private int backCamera() {
        Camera.CameraInfo info = new Camera.CameraInfo();
        for (int i = 0; i < Camera.getNumberOfCameras(); i++) {
            Camera.getCameraInfo(i, info);
            if (info.facing == Camera.CameraInfo.CAMERA_FACING_BACK) return i;
        }
        return 0;
    }

    private void rotateCamera() {
        if (camera == null) return;
        Camera.CameraInfo info = new Camera.CameraInfo();
        Camera.getCameraInfo(cameraId, info);
        int rotation = getWindowManager().getDefaultDisplay().getRotation();
        int degrees = rotation == Surface.ROTATION_90 ? 90
                : rotation == Surface.ROTATION_180 ? 180 : rotation == Surface.ROTATION_270 ? 270 : 0;
        int display = info.facing == Camera.CameraInfo.CAMERA_FACING_FRONT
                ? (360 - (info.orientation + degrees) % 360) % 360
                : (info.orientation - degrees + 360) % 360;
        camera.setDisplayOrientation(display);
    }

    private void readFrame(byte[] frame, int width, int height, int epoch) {
        long now = SystemClock.elapsedRealtime();
        if (frame == null || frame.length < width * height || now - lastFrame < 160
                || !decoding.compareAndSet(false, true)) return;
        lastFrame = now;
        byte[] luma = java.util.Arrays.copyOf(frame, width * height);
        decoder.execute(() -> {
            try {
                PlanarYUVLuminanceSource source = new PlanarYUVLuminanceSource(
                        luma, width, height, 0, 0, width, height, false);
                String result = new QRCodeReader().decode(new BinaryBitmap(new HybridBinarizer(source))).getText();
                ServerAddress connection = ServerAddress.parse(result, true);
                runOnUiThread(() -> {
                    if (active && scanning && epoch == cameraEpoch) showConnection(connection);
                });
            } catch (ReaderException | URISyntaxException ignored) {
                // Keep scanning until a valid pairing code is visible.
            } finally {
                decoding.set(false);
            }
        });
    }

    private void closeCamera() {
        cameraEpoch++;
        if (camera == null) return;
        try {
            camera.setPreviewCallback(null);
            camera.stopPreview();
        } catch (RuntimeException ignored) {
            // The camera can already have stopped when its surface disappears.
        } finally {
            camera.release();
            camera = null;
        }
    }

    private void closeWeb() {
        if (web == null) return;
        web.stopLoading();
        if (web.getParent() instanceof ViewGroup) ((ViewGroup) web.getParent()).removeView(web);
        web.destroy();
        web = null;
    }

    @Override protected void onResume() {
        super.onResume();
        active = true;
        if (web != null) web.onResume();
        if (cameraView != null && cameraView.isAvailable()) startCamera(cameraView.getSurfaceTexture());
    }

    @Override protected void onPause() {
        active = false;
        closeCamera();
        if (web != null) web.onPause();
        super.onPause();
    }

    @Override protected void onDestroy() {
        closeCamera();
        closeWeb();
        decoder.shutdownNow();
        super.onDestroy();
    }

    @Override public void onBackPressed() {
        if (scanning || web != null) showHome("");
        else super.onBackPressed();
    }

    @Override public void onConfigurationChanged(Configuration config) {
        super.onConfigurationChanged(config);
        rotateCamera();
    }

    @Override public void onSurfaceTextureAvailable(SurfaceTexture surface, int width, int height) {
        startCamera(surface);
    }
    @Override public void onSurfaceTextureSizeChanged(SurfaceTexture surface, int width, int height) {}
    @Override public boolean onSurfaceTextureDestroyed(SurfaceTexture surface) { closeCamera(); return true; }
    @Override public void onSurfaceTextureUpdated(SurfaceTexture surface) {}

    private LinearLayout column() {
        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        return layout;
    }

    private TextView text(String value, int size, int color, boolean bold) {
        TextView label = new TextView(this);
        label.setText(value);
        label.setTextColor(color);
        label.setTextSize(size);
        if (bold) label.setTypeface(Typeface.DEFAULT, Typeface.BOLD);
        return label;
    }

    private Button button(String title, boolean primary, Runnable action) {
        Button button = new Button(this);
        button.setText(title);
        button.setTextSize(15);
        button.setAllCaps(false);
        button.setTextColor(primary ? Color.WHITE : foreground);
        button.setMinHeight(dp(48));
        button.setPadding(dp(14), dp(5), dp(14), dp(5));
        button.setBackground(card(primary ? ACCENT : panel, 12));
        button.setOnClickListener(view -> action.run());
        return button;
    }

    private GradientDrawable card(int color, int radius) {
        GradientDrawable shape = new GradientDrawable();
        shape.setColor(color);
        shape.setCornerRadius(dp(radius));
        return shape;
    }

    private void addSpace(LinearLayout layout, int size) {
        layout.addView(new View(this), new LinearLayout.LayoutParams(1, dp(size)));
    }

    private LinearLayout.LayoutParams matchWrap() {
        return new LinearLayout.LayoutParams(-1, -2);
    }

    private int dp(int value) {
        return Math.round(getResources().getDisplayMetrics().density * value);
    }
}
