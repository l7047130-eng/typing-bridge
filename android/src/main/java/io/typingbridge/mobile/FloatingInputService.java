package io.typingbridge.mobile;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ServiceInfo;
import android.graphics.Color;
import android.graphics.PixelFormat;
import android.graphics.Point;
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
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewConfiguration;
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
import android.widget.ImageButton;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;
import android.widget.Toast;

import org.json.JSONException;
import org.json.JSONObject;

import java.net.URI;
import java.net.URISyntaxException;
import java.util.ArrayList;
import java.util.List;

public final class FloatingInputService extends Service {
    static final String ORIGIN = "typingbridge.origin";
    private static final String STOP = "typingbridge.stopFloatingInput";
    private static final String CHANNEL = "typingbridge-floating";
    private static final int NOTICE = 63;
    private static final String LIVE = "window.typingBridgeLive";
    private static final int BALL_SIZE = 48;
    private static final int CONTROL_HEIGHT = 44;

    private final Handler handler = new Handler(Looper.getMainLooper());
    private WindowManager manager;
    private WindowManager.LayoutParams layout;
    private FrameLayout root;
    private ImageButton ball;
    private ScrollView panel;
    private TextView submit;
    private final List<TextView> arrows = new ArrayList<>();
    private EditText editor;
    private WebView page;
    private boolean expanded;
    private boolean applyingReset;
    private boolean retry;
    private boolean canSubmit;
    private SharedPreferences position;
    private int anchorX;
    private int anchorY;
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
        position = getSharedPreferences("floating-position", MODE_PRIVATE);
        anchorX = position.getInt("x", screenSize().x - dp(BALL_SIZE + 6));
        anchorY = position.getInt("y", dp(110));
        layout = new WindowManager.LayoutParams(dp(BALL_SIZE), dp(BALL_SIZE), WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL,
                PixelFormat.TRANSLUCENT);
        layout.gravity = Gravity.TOP | Gravity.LEFT;
        updateLayout();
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
                    @Override public boolean performEditorAction(int action) {
                        return commitText("\n", 1);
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
        editor.setImeOptions(EditorInfo.IME_ACTION_NONE | EditorInfo.IME_FLAG_NO_ENTER_ACTION
                | EditorInfo.IME_FLAG_NO_EXTRACT_UI | EditorInfo.IME_FLAG_NO_PERSONALIZED_LEARNING);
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

        LinearLayout controls = new LinearLayout(this);
        controls.setOrientation(LinearLayout.VERTICAL);
        arrows.clear();
        arrows.add(addControl(controls, "↑", "上移光标", () -> pressComputerKey("up")));
        arrows.add(addControl(controls, "↓", "下移光标", () -> pressComputerKey("down")));
        arrows.add(addControl(controls, "←", "左移光标", () -> pressComputerKey("left")));
        arrows.add(addControl(controls, "→", "右移光标", () -> pressComputerKey("right")));
        submit = addControl(controls, "➤", "发送，在电脑按回车", () -> pressComputerKey(null));
        addControl(controls, "−", "收起悬浮球", () -> expand(false));
        addControl(controls, "×", "关闭悬浮球", this::stopSelf);
        panel = new ScrollView(this);
        panel.setVerticalScrollBarEnabled(false);
        panel.addView(controls);
        panel.setVisibility(View.GONE);
        root.addView(panel, new FrameLayout.LayoutParams(-1, -1));

        ball = new ImageButton(this);
        ball.setImageResource(R.drawable.ic_typingbridge);
        ball.setScaleType(android.widget.ImageView.ScaleType.FIT_CENTER);
        ball.setPadding(dp(6), dp(6), dp(6), dp(6));
        ball.setBackgroundColor(Color.TRANSPARENT);
        ball.setContentDescription("打开电脑输入");
        ball.setOnClickListener(view -> expand(true));
        handleBallDrag();
        root.addView(ball, new FrameLayout.LayoutParams(-1, -1));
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
        layout.flags = WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL
                | (open ? 0 : WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE);
        layout.softInputMode = WindowManager.LayoutParams.SOFT_INPUT_ADJUST_RESIZE;
        if (!open) {
            getSystemService(InputMethodManager.class).hideSoftInputFromWindow(editor.getWindowToken(), 0);
            editor.clearFocus();
        }
        updateLayout();
        panel.setVisibility(open ? View.VISIBLE : View.GONE);
        ball.setVisibility(open ? View.GONE : View.VISIBLE);
        editor.setVisibility(open ? View.VISIBLE : View.GONE);
        if (open) {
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

    private void pressComputerKey(String direction) {
        if (direction == null && retry) {
            evaluate(LIVE + "?.retry()", null);
            return;
        }
        if (!canSubmit) {
            Toast.makeText(this, "请先连接电脑并选好输入位置", Toast.LENGTH_SHORT).show();
            return;
        }
        if (BaseInputConnection.getComposingSpanStart(editor.getText()) >= 0) {
            Toast.makeText(this, "请先在键盘选字", Toast.LENGTH_SHORT).show();
            return;
        }
        handler.removeCallbacks(send);
        send.run();
        canSubmit = false;
        String command = direction == null ? "?.submit(" : "?.arrow(" + JSONObject.quote(direction) + ",";
        evaluate(LIVE + command + reset + ")", accepted -> {
            if (expanded && !"true".equals(accepted)) {
                Toast.makeText(this, "文字同步完成后可操作", Toast.LENGTH_SHORT).show();
            }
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
            canSubmit = state.optBoolean("canSubmit");
            for (TextView arrow : arrows) arrow.setAlpha(canSubmit ? 1 : .5f);
            submit.setAlpha(canSubmit || retry ? 1 : .5f);
            submit.setText(retry ? "↻" : "➤");
            submit.setContentDescription(retry ? "重试上一操作" : "发送，在电脑按回车");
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

    private TextView addControl(LinearLayout parent, String icon, String description, Runnable action) {
        TextView control = new TextView(this);
        control.setText(icon);
        control.setTextColor(Color.WHITE);
        control.setTextSize(21);
        control.setGravity(Gravity.CENTER);
        control.setContentDescription(description);
        control.setTooltipText(description);
        control.setOnClickListener(view -> action.run());
        parent.addView(control, new LinearLayout.LayoutParams(-1, dp(CONTROL_HEIGHT)));
        return control;
    }

    private void handleBallDrag() {
        int slop = ViewConfiguration.get(this).getScaledTouchSlop();
        ball.setOnTouchListener(new View.OnTouchListener() {
            private float x, y;
            private int originX, originY;
            private boolean dragging;

            @Override public boolean onTouch(View view, MotionEvent event) {
                switch (event.getActionMasked()) {
                    case MotionEvent.ACTION_DOWN:
                        x = event.getRawX();
                        y = event.getRawY();
                        originX = layout.x;
                        originY = layout.y;
                        dragging = false;
                        return true;
                    case MotionEvent.ACTION_MOVE:
                        float dx = event.getRawX() - x;
                        float dy = event.getRawY() - y;
                        if (dragging || Math.hypot(dx, dy) >= slop) {
                            dragging = true;
                            anchorX = originX + Math.round(dx);
                            anchorY = originY + Math.round(dy);
                            updateLayout();
                        }
                        return true;
                    case MotionEvent.ACTION_UP:
                    case MotionEvent.ACTION_CANCEL:
                        if (dragging) {
                            anchorX = layout.x;
                            anchorY = layout.y;
                            position.edit().putInt("x", anchorX).putInt("y", anchorY).apply();
                        } else if (event.getActionMasked() == MotionEvent.ACTION_UP
                                && event.getEventTime() - event.getDownTime() < ViewConfiguration.getLongPressTimeout()) {
                            view.performClick();
                        }
                        return true;
                    default:
                        return true;
                }
            }
        });
    }

    @SuppressWarnings("deprecation")
    private Point screenSize() {
        Point size = new Point();
        manager.getDefaultDisplay().getSize(size);
        return size;
    }

    private void updateLayout() {
        Point size = screenSize();
        int availableHeight = expanded ? size.y / 2 : size.y;
        layout.width = dp(BALL_SIZE);
        layout.height = expanded ? Math.min(availableHeight, dp(CONTROL_HEIGHT * 7)) : dp(BALL_SIZE);
        layout.x = Math.max(0, Math.min(anchorX, size.x - layout.width));
        layout.y = Math.max(0, Math.min(anchorY, availableHeight - layout.height));
        if (root != null && root.isAttachedToWindow()) manager.updateViewLayout(root, layout);
    }

    @Override public void onConfigurationChanged(android.content.res.Configuration configuration) {
        super.onConfigurationChanged(configuration);
        if (root != null) updateLayout();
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
        retry = canSubmit = false;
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
