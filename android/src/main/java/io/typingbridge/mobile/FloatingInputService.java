package io.typingbridge.mobile;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.graphics.Color;
import android.graphics.PixelFormat;
import android.graphics.drawable.GradientDrawable;
import android.os.Build;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.provider.Settings;
import android.text.Editable;
import android.text.InputFilter;
import android.text.InputType;
import android.text.TextWatcher;
import android.view.Gravity;
import android.view.KeyEvent;
import android.view.View;
import android.view.WindowManager;
import android.view.inputmethod.BaseInputConnection;
import android.view.inputmethod.EditorInfo;
import android.view.inputmethod.InputConnection;
import android.view.inputmethod.InputConnectionWrapper;
import android.view.inputmethod.InputMethodManager;
import android.webkit.WebResourceRequest;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.TextView;

import org.json.JSONException;
import org.json.JSONObject;

import java.net.URI;
import java.net.URISyntaxException;

public final class FloatingInputService extends Service {
    static final String ORIGIN = "typingbridge.origin";
    private static final String STOP = "typingbridge.stopFloatingInput";
    private static final String CHANNEL = "typingbridge-floating";
    private static final int NOTICE = 63;
    private static final String LIVE = "window.typingBridgeLive";

    private final Handler handler = new Handler(Looper.getMainLooper());
    private WindowManager manager;
    private WindowManager.LayoutParams layout;
    private FrameLayout root;
    private TextView ball;
    private TextView status;
    private TextView submit;
    private EditText editor;
    private WebView page;
    private boolean expanded;
    private boolean applyingReset;
    private boolean retry;
    private int reset = -1;
    private int deletes;
    private int revision;

    @Override public IBinder onBind(Intent intent) {
        return null;
    }

    @Override public int onStartCommand(Intent intent, int flags, int startId) {
        if (intent == null || STOP.equals(intent.getAction()) || !Settings.canDrawOverlays(this)) {
            stopSelf();
            return START_NOT_STICKY;
        }
        try {
            ServerAddress address = ServerAddress.parse(intent.getStringExtra(ORIGIN), false);
            NotificationManager notifications = getSystemService(NotificationManager.class);
            notifications.createNotificationChannel(new NotificationChannel(CHANNEL, "悬浮输入", NotificationManager.IMPORTANCE_LOW));
            Intent stop = new Intent(this, FloatingInputService.class).setAction(STOP);
            PendingIntent finish = PendingIntent.getService(this, 0, stop, PendingIntent.FLAG_IMMUTABLE);
            Notification notice = new Notification.Builder(this, CHANNEL)
                    .setSmallIcon(R.drawable.ic_typingbridge).setContentTitle("跨设备输入已就绪")
                    .addAction(new Notification.Action.Builder(null, "关闭悬浮球", finish).build())
                    .setOngoing(true).build();
            if (Build.VERSION.SDK_INT >= 34) startForeground(NOTICE, notice, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
            else startForeground(NOTICE, notice);
            removeWindow();
            setup(address);
        } catch (RuntimeException | URISyntaxException error) {
            stopSelf();
        }
        return START_NOT_STICKY;
    }

    private void setup(ServerAddress address) {
        manager = getSystemService(WindowManager.class);
        layout = new WindowManager.LayoutParams(dp(48), dp(48), WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL,
                PixelFormat.TRANSLUCENT);
        layout.gravity = Gravity.TOP | Gravity.END;
        layout.y = dp(110);
        root = new FrameLayout(this);
        root.setBackground(shape(Color.rgb(32, 43, 100), dp(24)));
        root.setClipToOutline(true);

        page = new WebView(this);
        page.setFocusable(false);
        page.setAlpha(0);
        page.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        page.getSettings().setJavaScriptEnabled(true);
        page.getSettings().setDomStorageEnabled(true);
        page.getSettings().setAllowFileAccess(false);
        page.getSettings().setAllowContentAccess(false);
        page.getSettings().setMixedContentMode(android.webkit.WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        page.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView view, WebResourceRequest request) {
                try {
                    return !request.isForMainFrame() || !address.allows(new URI(request.getUrl().toString()));
                } catch (URISyntaxException error) {
                    return true;
                }
            }
        });
        root.addView(page, new FrameLayout.LayoutParams(1, 1));

        editor = new EditText(this) {
            @Override public InputConnection onCreateInputConnection(EditorInfo attributes) {
                InputConnection base = super.onCreateInputConnection(attributes);
                if (base == null) return null;
                return new InputConnectionWrapper(base, false) {
                    @Override public boolean deleteSurroundingText(int before, int after) {
                        return remoteBackspace(before, after) || super.deleteSurroundingText(before, after);
                    }
                    @Override public boolean deleteSurroundingTextInCodePoints(int before, int after) {
                        return remoteBackspace(before, after) || super.deleteSurroundingTextInCodePoints(before, after);
                    }
                    @Override public boolean sendKeyEvent(KeyEvent event) {
                        if (event.getKeyCode() == KeyEvent.KEYCODE_DEL && editor.length() == 0) {
                            if (event.getAction() == KeyEvent.ACTION_DOWN) remoteBackspace(1, 0);
                            return true;
                        }
                        return super.sendKeyEvent(event);
                    }
                    @Override public boolean finishComposingText() {
                        boolean handled = super.finishComposingText();
                        scheduleInput();
                        return handled;
                    }
                    @Override public boolean commitText(CharSequence text, int cursor) {
                        boolean handled = super.commitText(text, cursor);
                        scheduleInput();
                        return handled;
                    }
                };
            }
            @Override public void onWindowFocusChanged(boolean focused) {
                super.onWindowFocusChanged(focused);
                if (focused && expanded) post(FloatingInputService.this::showKeyboard);
            }
            @Override public boolean onKeyDown(int keyCode, KeyEvent event) {
                return (keyCode == KeyEvent.KEYCODE_DEL && remoteBackspace(1, 0)) || super.onKeyDown(keyCode, event);
            }
            @Override public boolean onKeyPreIme(int keyCode, KeyEvent event) {
                if (keyCode == KeyEvent.KEYCODE_BACK) {
                    if (event.getAction() == KeyEvent.ACTION_UP) expand(false);
                    return true;
                }
                return super.onKeyPreIme(keyCode, event);
            }
        };
        editor.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE);
        editor.setImeOptions(EditorInfo.IME_FLAG_NO_EXTRACT_UI | EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING);
        editor.setFilters(new InputFilter[]{new InputFilter.LengthFilter(4000)});
        editor.setAlpha(0);
        editor.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO);
        editor.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
        editor.addTextChangedListener(new TextWatcher() {
            @Override public void beforeTextChanged(CharSequence text, int start, int count, int after) {}
            @Override public void onTextChanged(CharSequence text, int start, int before, int count) {}
            @Override public void afterTextChanged(Editable text) {
                if (!applyingReset) scheduleInput();
            }
        });
        root.addView(editor, new FrameLayout.LayoutParams(dp(100), dp(42), Gravity.START));
        editor.setVisibility(View.GONE);

        status = label("", 13);
        status.setGravity(Gravity.START | Gravity.CENTER_VERTICAL);
        status.setPadding(dp(11), 0, dp(97), 0);
        status.setOnClickListener(view -> {
            if (retry) evaluate(LIVE + "?.retry()", null);
        });
        status.setVisibility(View.GONE);
        root.addView(status, new FrameLayout.LayoutParams(-1, -1));

        submit = label("发送", 14);
        submit.setContentDescription("发送，在电脑按回车");
        submit.setFocusable(false);
        submit.setEnabled(false);
        submit.setVisibility(View.GONE);
        submit.setOnClickListener(view -> submitText());
        FrameLayout.LayoutParams sendLayout = new FrameLayout.LayoutParams(dp(49), -1, Gravity.END);
        sendLayout.setMarginEnd(dp(48));
        root.addView(submit, sendLayout);

        ball = label("⌨", 20);
        ball.setContentDescription("打开电脑输入");
        ball.setOnClickListener(view -> expand(!expanded));
        ball.setOnLongClickListener(view -> {
            stopSelf();
            return true;
        });
        root.addView(ball, new FrameLayout.LayoutParams(dp(48), -1, Gravity.END));
        manager.addView(root, layout);
        page.loadUrl(address.origin.toASCIIString() + "?floating=1");
    }

    private boolean remoteBackspace(int before, int after) {
        if (!expanded || editor.length() != 0 || before <= 0 || after != 0) return false;
        deletes = Math.min(4000, deletes + before);
        scheduleInput();
        return true;
    }

    private void expand(boolean open) {
        if (root == null) return;
        if (!open && expanded) {
            handler.removeCallbacks(send);
            Editable value = editor.getText();
            int start = BaseInputConnection.getComposingSpanStart(value);
            int end = BaseInputConnection.getComposingSpanEnd(value);
            if (start >= 0 && end >= 0) {
                applyingReset = true;
                BaseInputConnection.removeComposingSpans(value);
                value.delete(Math.min(start, end), Math.max(start, end));
                applyingReset = false;
            }
            send.run();
        }
        expanded = open;
        layout.width = dp(open ? 228 : 48);
        layout.flags = WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL
                | (open ? 0 : WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE);
        layout.softInputMode = WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE;
        if (!open) {
            getSystemService(InputMethodManager.class).hideSoftInputFromWindow(editor.getWindowToken(), 0);
            editor.clearFocus();
        }
        manager.updateViewLayout(root, layout);
        status.setVisibility(open ? View.VISIBLE : View.GONE);
        submit.setVisibility(open ? View.VISIBLE : View.GONE);
        submit.setEnabled(false);
        editor.setVisibility(open ? View.VISIBLE : View.GONE);
        ball.setText(open ? "×" : "⌨");
        ball.setContentDescription(open ? "收起电脑输入" : "打开电脑输入");
        if (open) {
            status.setText("正在连接…");
            evaluate(LIVE + "?.resume(); " + LIVE + "?.state() ?? null", this::render);
            editor.requestFocus();
            editor.postDelayed(this::showKeyboard, 120);
            handler.post(poll);
        } else {
            handler.removeCallbacks(poll);
        }
    }

    private void showKeyboard() {
        if (expanded && editor != null && editor.isFocused()) {
            getSystemService(InputMethodManager.class).showSoftInput(editor, InputMethodManager.SHOW_IMPLICIT);
        }
    }

    private void submitText() {
        if (BaseInputConnection.getComposingSpanStart(editor.getText()) >= 0) {
            status.setText("请先在键盘选字");
            return;
        }
        handler.removeCallbacks(send);
        send.run();
        submit.setEnabled(false);
        evaluate(LIVE + "?.submit(" + reset + ")", accepted -> {
            if (expanded && !"true".equals(accepted)) status.setText("同步完成后可发送");
        });
    }

    private final Runnable poll = new Runnable() {
        @Override public void run() {
            if (!expanded) return;
            evaluate(LIVE + "?.state() ?? null", FloatingInputService.this::render);
            handler.postDelayed(this, 300);
        }
    };

    private void render(String json) {
        if (!expanded || json == null || !json.startsWith("{")) return;
        try {
            JSONObject state = new JSONObject(json);
            int current = state.getInt("reset");
            if (reset != current) {
                reset = current;
                clearEditor();
            }
            retry = state.optBoolean("retry");
            submit.setEnabled(state.optBoolean("canSubmit"));
            submit.setAlpha(submit.isEnabled() ? 1 : .55f);
            String message = state.optString("message");
            if (retry) message = "点此重试上一操作";
            else if (message.isEmpty()) {
                if (!state.optBoolean("paired")) message = "配对失效，请回应用重连";
                else if (!state.optBoolean("online")) message = "正在重连电脑";
                else if (!state.optBoolean("ready")) message = "在电脑点一下输入位置";
                else if (editor.length() >= 4000) message = "收起再点开，继续输入";
                else message = "在电脑屏幕查看输入";
            }
            status.setText(message);
        } catch (JSONException ignored) {
            // A replaced or loading page can return an incomplete state.
        }
    }

    private void scheduleInput() {
        handler.removeCallbacks(send);
        handler.post(send);
    }

    private final Runnable send = () -> {
        if (!expanded || editor == null || applyingReset) return;
        Editable value = editor.getText();
        if (BaseInputConnection.getComposingSpanStart(value) >= 0) return;
        int sent = ++revision;
        int count = deletes;
        deletes = 0;
        evaluate(LIVE + "?.input(" + JSONObject.quote(value.toString()) + "," + count + "," + reset + ")", accepted -> {
            if (editor != null && !"true".equals(accepted) && sent == revision) {
                clearEditor();
            }
        });
    };

    private void clearEditor() {
        revision++;
        deletes = 0;
        applyingReset = true;
        BaseInputConnection.removeComposingSpans(editor.getText());
        editor.getText().clear();
        applyingReset = false;
    }

    private void evaluate(String source, android.webkit.ValueCallback<String> callback) {
        if (page != null) page.evaluateJavascript(source, callback);
    }

    private TextView label(String text, int size) {
        TextView view = new TextView(this);
        view.setText(text);
        view.setTextColor(Color.WHITE);
        view.setTextSize(size);
        view.setGravity(Gravity.CENTER);
        return view;
    }

    private GradientDrawable shape(int color, int radius) {
        GradientDrawable background = new GradientDrawable();
        background.setColor(color);
        background.setCornerRadius(radius);
        return background;
    }

    private int dp(int value) {
        return Math.round(value * getResources().getDisplayMetrics().density);
    }

    private void removeWindow() {
        handler.removeCallbacksAndMessages(null);
        expanded = false;
        reset = -1;
        revision++;
        deletes = 0;
        if (root != null) {
            if (editor != null) getSystemService(InputMethodManager.class)
                    .hideSoftInputFromWindow(editor.getWindowToken(), 0);
            if (root.isAttachedToWindow()) manager.removeViewImmediate(root);
            root = null;
        }
        if (page != null) {
            page.stopLoading();
            page.destroy();
            page = null;
        }
        editor = null;
    }

    @Override public void onDestroy() {
        removeWindow();
        super.onDestroy();
    }
}
