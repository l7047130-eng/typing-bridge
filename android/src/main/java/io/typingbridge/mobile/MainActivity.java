package io.typingbridge.mobile;

import android.Manifest;
import android.app.Activity;
import android.content.Context;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.content.res.Configuration;
import android.graphics.Color;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Matrix;
import android.graphics.SurfaceTexture;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.hardware.Camera;
import android.net.Uri;
import android.net.http.SslError;
import android.os.Bundle;
import android.os.SystemClock;
import android.provider.Settings;
import android.view.Gravity;
import android.view.Surface;
import android.view.TextureView;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.webkit.WebResourceError;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.SslErrorHandler;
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

import com.google.zxing.RGBLuminanceSource;
import com.google.zxing.ReaderException;

import java.io.IOException;
import java.io.InputStream;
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
    private static final int QR_IMAGE = 20;
    private static final int OVERLAY_PERMISSION = 21;
    private static final int ACCENT = Color.rgb(33, 89, 211);
    private final ExecutorService decoder = Executors.newSingleThreadExecutor();
    private final AtomicBoolean decoding = new AtomicBoolean();
    private SharedPreferences preferences;
    private String pendingOverlay;
    private WebView web;
    private FrameLayout scanPage;
    private TextureView cameraView;
    private SurfaceTexture previewSurface;
    private Camera camera;
    private int cameraId;
    private int cameraEpoch;
    private int previewWidth;
    private int previewHeight;
    private long lastFrame;
    private TextView scanStatus;
    private boolean tapFocus;
    private boolean continuousFocus;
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
        scanPage = null;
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
        addSpace(page, 6);
        page.addView(button("从图片识别二维码", false, this::chooseQrImage));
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
            page.addView(button("触控板 · 打开上次连接", false, () -> {
                try {
                    showConnection(ServerAddress.parse(last, false), false, true);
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
        addSpace(page, 10);
        page.addView(button("应用更新", false, () -> UpdateDialog.show(this)));
        setContentView(scroll);
    }

    private void showConnection(ServerAddress connection) {
        showConnection(connection, false);
    }

    private void showConnection(ServerAddress connection, boolean recognized) {
        showConnection(connection, recognized, false);
    }

    private void showConnection(ServerAddress connection, boolean recognized, boolean touchpad) {
        stopService(new Intent(this, FloatingInputService.class));
        scanning = false;
        scanPage = null;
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
        String connecting = "连接中…";
        TextView status = text(connecting, 14, muted, false);
        status.setPadding(dp(12), 0, 0, 0);
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        bar.addView(status, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1));
        bar.addView(button("悬浮球", true, () -> requestFloatingInput(connection, status)));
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
                if (status.getText().equals(connecting)) status.setText(connection.origin.getHost());
            }

            @Override public void onReceivedError(WebView view, WebResourceRequest request, WebResourceError error) {
                if (request.isForMainFrame()) {
                    String message = connection.origin.getScheme().equals("http")
                            && !"127.0.0.1".equals(connection.origin.getHost())
                            ? "手机无法访问这个电脑地址。请检查 Windows 防火墙、本机地址和网络是否允许设备互访。也可用 Android USB 或跨网络 HTTPS。"
                            : "无法连接电脑，请检查接收端和当前连接方式。";
                    failed(view, message);
                }
            }

            @Override public void onReceivedHttpError(WebView view, WebResourceRequest request, WebResourceResponse error) {
                if (request.isForMainFrame()) failed(view, "电脑地址返回 HTTP " + error.getStatusCode() + "。");
            }

            @Override public void onReceivedSslError(WebView view, SslErrorHandler handler, SslError error) {
                handler.cancel();
                String failedUrl = error.getUrl();
                if (failedUrl != null && connection.origin.toASCIIString().equals(
                        Uri.parse(failedUrl).buildUpon().clearQuery().fragment(null).build().toString())) {
                    failed(view, "HTTPS 证书验证失败，请核对电脑接收端的固定域名。");
                }
            }

            private void failed(WebView view, String message) {
                if (!recognized) {
                    status.setText(message);
                    return;
                }
                view.post(() -> {
                    if (web == view) showScanResult(connection, message);
                });
            }
        });
        holder.addView(web, new LinearLayout.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, 0, 1));
        setContentView(holder);
        Uri.Builder page = Uri.parse(connection.page.toASCIIString()).buildUpon()
                .appendQueryParameter("client", "android");
        if (touchpad) page.appendQueryParameter("view", "touchpad");
        web.loadUrl(page.build().toString());
    }

    private void requestFloatingInput(ServerAddress connection, TextView status) {
        WebView current = web;
        if (current == null) return;
        current.evaluateJavascript("window.typingBridgeLive ? window.typingBridgeLive.state().online : null", answer -> {
            if (web != current) return;
            if (!"true".equals(answer)) {
                status.setText("请先完成配对，并确认 Windows 为新版。");
                return;
            }
            String origin = connection.origin.toASCIIString();
            if (Settings.canDrawOverlays(this)) {
                launchFloatingInput(origin);
            } else {
                pendingOverlay = origin;
                try {
                    startActivityForResult(new Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                            Uri.fromParts("package", getPackageName(), null)), OVERLAY_PERMISSION);
                } catch (ActivityNotFoundException error) {
                    pendingOverlay = null;
                    status.setText("请从系统设置允许「跨设备打字」显示在其他应用上层。");
                }
            }
        });
    }

    private void launchFloatingInput(String origin) {
        try {
            startForegroundService(new Intent(this, FloatingInputService.class).putExtra(FloatingInputService.ORIGIN, origin));
            showHome("悬浮球已开启。轻点展开，拖动可移动。");
            moveTaskToBack(true);
        } catch (RuntimeException error) {
            showHome("无法开启悬浮球，请检查系统悬浮窗权限后重试。");
        }
    }

    private void requestScan() {
        if (!getPackageManager().hasSystemFeature(PackageManager.FEATURE_CAMERA_ANY)) {
            showHome("这台设备没有可用摄像头，可以粘贴配对链接。");
            return;
        }
        if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) showScanner();
        else requestPermissions(new String[]{Manifest.permission.CAMERA}, CAMERA_PERMISSION);
    }

    private void chooseQrImage() {
        try {
            startActivityForResult(new Intent(Intent.ACTION_OPEN_DOCUMENT)
                    .setType("image/*").addCategory(Intent.CATEGORY_OPENABLE), QR_IMAGE);
        } catch (ActivityNotFoundException error) {
            showHome("无法打开图片选择器，可以粘贴配对链接。");
        }
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (request == OVERLAY_PERMISSION) {
            String origin = pendingOverlay;
            pendingOverlay = null;
            if (origin != null && Settings.canDrawOverlays(this)) {
                getWindow().getDecorView().post(() -> launchFloatingInput(origin));
            }
            return;
        }
        if (request != QR_IMAGE || result != RESULT_OK || data == null || data.getData() == null) return;
        Uri uri = data.getData();
        showHome("正在识别图片…");
        decoder.execute(() -> {
            try {
                String decoded = readQrImage(uri);
                ServerAddress address = ServerAddress.parse(decoded, true);
                runOnUiThread(() -> {
                    if (!isDestroyed() && !isFinishing() && scanPage == null && web == null) {
                        showScanResult(address, "");
                    }
                });
            } catch (IOException | ReaderException | SecurityException error) {
                qrImageError("未能识别图片中的二维码，请选一张清晰的完整截图。");
            } catch (URISyntaxException error) {
                runOnUiThread(() -> {
                    if (!isDestroyed() && !isFinishing() && scanPage == null && web == null) {
                        showScanResult(null, error.getReason());
                    }
                });
            }
        });
    }

    private String readQrImage(Uri uri) throws IOException, ReaderException {
        BitmapFactory.Options options = new BitmapFactory.Options();
        options.inJustDecodeBounds = true;
        try (InputStream stream = getContentResolver().openInputStream(uri)) {
            BitmapFactory.decodeStream(stream, null, options);
        }
        int largest = Math.max(options.outWidth, options.outHeight);
        if (largest <= 0) throw new IOException("Invalid QR image");
        options.inSampleSize = 1;
        while (largest / options.inSampleSize > 2048) options.inSampleSize *= 2;
        options.inJustDecodeBounds = false;
        try (InputStream stream = getContentResolver().openInputStream(uri)) {
            Bitmap bitmap = BitmapFactory.decodeStream(stream, null, options);
            if (bitmap == null) throw new IOException("Invalid QR image");
            try {
                int width = bitmap.getWidth();
                int height = bitmap.getHeight();
                int[] pixels = new int[width * height];
                bitmap.getPixels(pixels, 0, width, 0, 0, width, height);
                return QrScanner.read(new RGBLuminanceSource(width, height, pixels));
            } finally {
                bitmap.recycle();
            }
        }
    }

    private void qrImageError(String message) {
        runOnUiThread(() -> {
            if (!isDestroyed() && !isFinishing() && scanPage == null && web == null) showHome(message);
        });
    }

    @Override public void onRequestPermissionsResult(int request, String[] permissions, int[] results) {
        super.onRequestPermissionsResult(request, permissions, results);
        if (request != CAMERA_PERMISSION) return;
        if (results.length > 0 && results[0] == PackageManager.PERMISSION_GRANTED) showScanner();
        else showHome("相机权限未开启，可以粘贴配对链接。");
    }

    private void showScanner() {
        scanning = true;
        closeCamera();
        closeWeb();
        FrameLayout holder = new FrameLayout(this);
        scanPage = holder;
        holder.setBackgroundColor(Color.BLACK);
        cameraView = new TextureView(this);
        cameraView.setSurfaceTextureListener(this);
        cameraView.setOnClickListener(view -> focusCamera());
        holder.addView(cameraView, new FrameLayout.LayoutParams(-1, -1));
        LinearLayout bar = column();
        bar.setPadding(dp(16), dp(10), dp(16), dp(16));
        bar.setBackgroundColor(0xd9111b2d);
        scanStatus = text("对准电脑上的配对二维码，可轻点画面对焦。", 16, Color.WHITE, true);
        bar.addView(scanStatus);
        addSpace(bar, 6);
        bar.addView(button("取消", false, () -> showHome("")));
        holder.addView(bar, new FrameLayout.LayoutParams(-1, -2, Gravity.BOTTOM));
        setContentView(holder);
        TextureView preview = cameraView;
        preview.postDelayed(() -> {
            if (scanning && cameraView == preview && scanStatus.getText().toString().startsWith("对准")) {
                scanStatus.setText("仍在识别，请把二维码完整放进画面，或轻点对焦。");
            }
        }, 7000);
    }

    private void showScanResult(ServerAddress address, String message) {
        scanning = false;
        closeCamera();
        closeWeb();
        cameraView = null;
        FrameLayout screen = scanPage;
        if (screen == null) {
            screen = new FrameLayout(this);
            scanPage = screen;
            setContentView(screen);
        } else {
            screen.removeAllViews();
        }
        screen.setBackgroundColor(background);
        LinearLayout center = column();
        center.setBackground(card(panel, 18));
        center.setPadding(dp(19), dp(19), dp(19), dp(19));
        TextView heading = text("已识别二维码", 22, foreground, true);
        heading.setGravity(Gravity.CENTER);
        heading.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        center.addView(heading, matchWrap());
        if (address != null) {
            addSpace(center, 7);
            TextView target = text(address.origin.toASCIIString(), 14, muted, false);
            target.setGravity(Gravity.CENTER);
            center.addView(target, matchWrap());
        }
        if (!message.isEmpty()) {
            addSpace(center, 7);
            TextView detail = text(message, 14, foreground, false);
            detail.setGravity(Gravity.CENTER);
            center.addView(detail, matchWrap());
        }
        addSpace(center, 13);
        if (address != null) {
            center.addView(button(message.isEmpty() ? "连接电脑" : "重试连接", true,
                    () -> showConnection(address, true)), matchWrap());
            addSpace(center, 7);
        }
        center.addView(button("重新扫码", address == null, this::requestScan), matchWrap());
        addSpace(center, 7);
        center.addView(button("返回主页", false, () -> showHome("")), matchWrap());
        FrameLayout.LayoutParams layout = new FrameLayout.LayoutParams(-1, -2, Gravity.CENTER);
        layout.setMargins(dp(23), dp(12), dp(23), dp(12));
        FrameLayout content = new FrameLayout(this);
        content.addView(center, layout);
        ScrollView viewport = new ScrollView(this);
        viewport.setFillViewport(true);
        viewport.addView(content, new FrameLayout.LayoutParams(-1, -2));
        screen.addView(viewport, new FrameLayout.LayoutParams(-1, -1));
    }

    private void startCamera(SurfaceTexture surface) {
        if (!active || !scanning || camera != null || surface == null) return;
        try {
            cameraId = backCamera();
            camera = Camera.open(cameraId);
            Camera.Parameters settings = camera.getParameters();
            List<Camera.Size> sizes = settings.getSupportedPreviewSizes();
            Camera.Size size = sizes.stream().min(Comparator.comparingInt(
                    value -> Math.abs(value.width * value.height - 1280 * 720)))
                    .orElseThrow(() -> new IllegalStateException("No camera preview size"));
            settings.setPreviewSize(size.width, size.height);
            settings.setPreviewFormat(android.graphics.ImageFormat.NV21);
            List<String> focusModes = settings.getSupportedFocusModes();
            tapFocus = false;
            continuousFocus = false;
            if (focusModes != null) {
                for (String mode : new String[]{Camera.Parameters.FOCUS_MODE_CONTINUOUS_PICTURE,
                        Camera.Parameters.FOCUS_MODE_CONTINUOUS_VIDEO, Camera.Parameters.FOCUS_MODE_AUTO}) {
                    if (focusModes.contains(mode)) {
                        settings.setFocusMode(mode);
                        tapFocus = true;
                        continuousFocus = !Camera.Parameters.FOCUS_MODE_AUTO.equals(mode);
                        break;
                    }
                }
            }
            camera.setParameters(settings);
            Camera.Size preview = camera.getParameters().getPreviewSize();
            previewWidth = preview.width;
            previewHeight = preview.height;
            lastFrame = 0;
            rotateCamera();
            camera.setPreviewTexture(surface);
            previewSurface = surface;
            int epoch = ++cameraEpoch;
            camera.setPreviewCallback((frame, unused) -> readFrame(frame, preview.width, preview.height, epoch));
            camera.startPreview();
            if (tapFocus && !continuousFocus) focusCamera();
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
        int width = cameraView.getWidth();
        int height = cameraView.getHeight();
        if (width == 0 || height == 0 || previewWidth == 0 || previewHeight == 0) return;
        float sourceRatio = display % 180 == 0
                ? (float) previewWidth / previewHeight : (float) previewHeight / previewWidth;
        float viewRatio = (float) width / height;
        Matrix transform = new Matrix();
        transform.setScale(Math.min(1, sourceRatio / viewRatio), Math.min(1, viewRatio / sourceRatio),
                width / 2f, height / 2f);
        cameraView.setTransform(transform);
    }

    private void focusCamera() {
        if (camera == null || !tapFocus) return;
        try {
            camera.cancelAutoFocus();
            camera.autoFocus((success, activeCamera) -> {
                if (camera == activeCamera && continuousFocus) {
                    try {
                        activeCamera.cancelAutoFocus();
                    } catch (RuntimeException ignored) {
                        // The camera may be reconfiguring its preview.
                    }
                }
            });
        } catch (RuntimeException ignored) {
            // Some camera drivers reject focus requests while changing preview state.
        }
    }

    private void readFrame(byte[] frame, int width, int height, int epoch) {
        long now = SystemClock.elapsedRealtime();
        if (!active || !scanning || epoch != cameraEpoch || frame == null
                || frame.length < width * height || now - lastFrame < 160
                || !decoding.compareAndSet(false, true)) return;
        lastFrame = now;
        byte[] luma = java.util.Arrays.copyOf(frame, width * height);
        decoder.execute(() -> {
            try {
                String result = QrScanner.readFrame(luma, width, height);
                ServerAddress connection = ServerAddress.parse(result, true);
                runOnUiThread(() -> {
                    if (active && scanning && epoch == cameraEpoch) showScanResult(connection, "");
                });
            } catch (URISyntaxException invalid) {
                runOnUiThread(() -> {
                    if (active && scanning && epoch == cameraEpoch) {
                        showScanResult(null, invalid.getReason());
                    }
                });
            } catch (ReaderException ignored) {
                // Keep scanning while the code is out of view.
            } finally {
                decoding.set(false);
            }
        });
    }

    private void closeCamera() {
        cameraEpoch++;
        previewSurface = null;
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
        if (scanPage != null || web != null) showHome("");
        else super.onBackPressed();
    }

    @Override public void onConfigurationChanged(Configuration config) {
        super.onConfigurationChanged(config);
        rotateCamera();
    }

    @Override public void onSurfaceTextureAvailable(SurfaceTexture surface, int width, int height) {
        if (cameraView != null && cameraView.getSurfaceTexture() == surface) startCamera(surface);
    }
    @Override public void onSurfaceTextureSizeChanged(SurfaceTexture surface, int width, int height) {
        if (cameraView != null && cameraView.getSurfaceTexture() == surface) rotateCamera();
    }
    @Override public boolean onSurfaceTextureDestroyed(SurfaceTexture surface) {
        if (previewSurface == surface) closeCamera();
        return true;
    }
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
