package io.typingbridge.mobile;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.ActivityNotFoundException;
import android.content.Intent;
import android.content.pm.PackageManager;
import android.net.Uri;
import android.provider.Settings;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

import java.io.File;
import java.io.IOException;

@SuppressWarnings("deprecation")
final class UpdateDialog {
    private final Activity activity;
    private final String version;
    private final TextView status;
    private final Button install;
    private final AlertDialog dialog;
    private ReleaseUpdater.Update selected;
    private File downloaded;

    static void show(Activity activity) {
        try {
            new UpdateDialog(activity, activity.getPackageManager().getPackageInfo(activity.getPackageName(), 0).versionName)
                    .show();
        } catch (PackageManager.NameNotFoundException error) {
            new AlertDialog.Builder(activity).setMessage("无法读取当前应用版本。").setPositiveButton("关闭", null).show();
        }
    }

    private UpdateDialog(Activity activity, String version) {
        this.activity = activity;
        this.version = version;
        LinearLayout content = new LinearLayout(activity);
        content.setOrientation(LinearLayout.VERTICAL);
        int padding = (int) (24 * activity.getResources().getDisplayMetrics().density);
        content.setPadding(padding, padding / 2, padding, 0);
        TextView label = new TextView(activity);
        label.setText("当前版本 " + version);
        content.addView(label);
        status = new TextView(activity);
        status.setText("检查 GitHub 上的最新版本。");
        status.setAccessibilityLiveRegion(View.ACCESSIBILITY_LIVE_REGION_POLITE);
        content.addView(status);
        install = new Button(activity);
        install.setText("下载并安装");
        install.setEnabled(false);
        install.setOnClickListener(view -> download());
        content.addView(install);
        dialog = new AlertDialog.Builder(activity).setTitle("应用更新").setView(content)
                .setPositiveButton("检查更新", null).setNegativeButton("关闭", null)
                .setNeutralButton("打开发布页", null).create();
    }

    private void show() {
        dialog.show();
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(view -> check());
        dialog.getButton(AlertDialog.BUTTON_NEUTRAL).setOnClickListener(view -> {
            try {
                activity.startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse(ReleaseUpdater.RELEASE_PAGE)));
            } catch (ActivityNotFoundException error) {
                status.setText("请在浏览器中打开项目的 GitHub 发布页。");
            }
        });
    }

    private void busy(boolean running, String message) {
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(!running);
        install.setEnabled(!running && selected != null);
        status.setText(message);
    }

    private void check() {
        selected = null;
        downloaded = null;
        install.setText("下载并安装");
        busy(true, "正在检查更新…");
        new Thread(() -> {
            try {
                ReleaseUpdater.Update update = ReleaseUpdater.check(version);
                onScreen(() -> {
                    selected = update;
                    busy(false, update == null ? "当前已经是最新版本。" : "发现 v" + update.version + "，可以覆盖安装。");
                });
            } catch (IOException | IllegalArgumentException error) {
                failed(error);
            }
        }, "TypingBridge release check").start();
    }

    private void download() {
        if (downloaded != null && downloaded.isFile()) {
            launchInstaller();
            return;
        }
        ReleaseUpdater.Update update = selected;
        busy(true, "正在下载和校验安装包…");
        new Thread(() -> {
            try {
                File file = ReleaseUpdater.download(activity.getApplicationContext(), update);
                onScreen(() -> {
                    downloaded = file;
                    install.setText("启动安装");
                    busy(false, "安装包校验通过。");
                    launchInstaller();
                });
            } catch (IOException | IllegalArgumentException error) {
                failed(error);
            }
        }, "TypingBridge release download").start();
    }

    private void launchInstaller() {
        try {
            if (!activity.getPackageManager().canRequestPackageInstalls()) {
                status.setText("允许此应用安装更新后，返回点「启动安装」。");
                activity.startActivity(new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                        Uri.fromParts("package", activity.getPackageName(), null)));
                return;
            }
            Uri apk = new Uri.Builder().scheme("content").authority(activity.getPackageName() + ".updates")
                    .appendPath(downloaded.getName()).build();
            Intent installIntent = new Intent(Intent.ACTION_INSTALL_PACKAGE)
                    .setDataAndType(apk, "application/vnd.android.package-archive")
                    .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
            activity.startActivity(installIntent);
        } catch (ActivityNotFoundException | SecurityException error) {
            status.setText("无法打开系统安装界面，可在 GitHub 发布页下载安装包。");
        }
    }

    private void failed(Exception error) {
        onScreen(() -> busy(false, error instanceof ReleaseUpdater.UpdateFailure
                ? error.getMessage() : "更新失败，请检查网络后重试。"));
    }

    private void onScreen(Runnable work) {
        activity.runOnUiThread(() -> {
            if (!activity.isFinishing() && !activity.isDestroyed() && dialog.isShowing()) work.run();
        });
    }
}
