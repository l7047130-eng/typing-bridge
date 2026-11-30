package io.typingbridge.mobile;

import android.content.Context;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.pm.Signature;
import android.os.Build;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.Arrays;
import java.util.HashSet;
import java.util.Locale;
import java.util.regex.Pattern;

@SuppressWarnings("deprecation")
final class ReleaseUpdater {
    private static final String RELEASES = "https://github.com/l7047130-eng/typing-bridge/releases";
    static final String RELEASE_PAGE = RELEASES + "/latest";
    private static final String MANIFEST = "TypingBridge-Update.json";
    private static final String APK = "TypingBridge-Android.apk";
    private static final String BINARY = "application/octet-stream";
    private static final long MAX_SIZE = 128L * 1024 * 1024;

    static final class UpdateFailure extends IOException {
        UpdateFailure(String message) { super(message); }
    }

    static final class Update {
        final String version;
        final long size;
        final String digest;

        Update(String version, long size, String digest) {
            this.version = version;
            this.size = size;
            this.digest = digest;
        }
    }

    static Update check(String current) throws IOException {
        HttpURLConnection connection = openRelease(RELEASE_PAGE + "/download/" + MANIFEST, MANIFEST);
        try {
            requireSuccess(connection.getResponseCode());
            try (InputStream source = connection.getInputStream()) {
                ByteArrayOutputStream body = new ByteArrayOutputStream();
                byte[] chunk = new byte[4096];
                int count;
                while ((count = source.read(chunk)) != -1) {
                    if (body.size() + count > 512 * 1024) throw invalidRelease();
                    body.write(chunk, 0, count);
                }
                return readRelease(current, new JSONObject(new String(body.toByteArray(), StandardCharsets.UTF_8)));
            } catch (JSONException | IllegalArgumentException error) {
                throw invalidRelease();
            }
        } finally {
            connection.disconnect();
        }
    }

    static Update readRelease(String current, JSONObject release) throws JSONException, IOException {
        String version = release.getString("tag_name").replaceFirst("^v", "");
        if (compareVersion(version, current) <= 0) return null;
        JSONArray assets = release.getJSONArray("assets");
        for (int i = 0; i < assets.length(); i++) {
            JSONObject asset = assets.getJSONObject(i);
            if (!APK.equals(asset.getString("name"))) continue;
            long size = asset.getLong("size");
            String digest = asset.getString("digest");
            if (size <= 0 || size > MAX_SIZE || !digest.matches("sha256:[A-Fa-f0-9]{64}")) {
                throw invalidRelease();
            }
            return new Update(version, size, digest.substring(7).toLowerCase(Locale.ROOT));
        }
        throw invalidRelease();
    }

    private static int compareVersion(String left, String right) {
        if (!left.matches("[0-9]{1,6}\\.[0-9]{1,6}\\.[0-9]{1,6}")
                || !right.matches("[0-9]{1,6}\\.[0-9]{1,6}\\.[0-9]{1,6}")) {
            throw new IllegalArgumentException("invalid version");
        }
        String[] a = left.split("\\.");
        String[] b = right.split("\\.");
        for (int i = 0; i < a.length; i++) {
            int compare = Integer.compare(Integer.parseInt(a[i]), Integer.parseInt(b[i]));
            if (compare != 0) return compare;
        }
        return 0;
    }

    static File download(Context context, Update update) throws IOException {
        File folder = new File(context.getCacheDir(), "updates");
        if (!folder.isDirectory() && !folder.mkdirs()) throw new UpdateFailure("无法创建安装包缓存。");
        File pending = File.createTempFile("download-", ".apk", folder);
        try {
            HttpURLConnection connection = openRelease(RELEASES + "/download/v" + update.version + "/" + APK, APK);
            try {
                requireSuccess(connection.getResponseCode());
                MessageDigest hash = sha256();
                long received = 0;
                try (InputStream input = connection.getInputStream(); FileOutputStream file = new FileOutputStream(pending)) {
                    byte[] chunk = new byte[64 * 1024];
                    int count;
                    while ((count = input.read(chunk)) != -1) {
                        received += count;
                        if (received > update.size) throw new UpdateFailure("安装包大小校验失败。");
                        hash.update(chunk, 0, count);
                        file.write(chunk, 0, count);
                    }
                }
                if (received != update.size || !hex(hash.digest()).equals(update.digest)) {
                    throw new UpdateFailure("安装包校验失败，请重新下载。");
                }
            } finally {
                connection.disconnect();
            }
            validatePackage(context, pending);
            File destination = new File(folder, "update-" + update.digest + ".apk");
            if (!pending.renameTo(destination)) throw new UpdateFailure("无法保存已验证的安装包。");
            clearUpdateCache(context, destination);
            return destination;
        } finally {
            pending.delete();
        }
    }

    static void clearUpdateCache(Context context, File keep) {
        File folder = new File(context.getCacheDir(), "updates");
        File[] packages = folder.listFiles((directory, name) -> name.matches("update-[a-f0-9]{64}\\.apk")
                || (keep == null && name.matches("download-[0-9]+\\.apk")));
        if (packages == null) return;
        for (File file : packages) {
            if (!file.equals(keep)) file.delete();
        }
    }

    private static HttpURLConnection openRelease(String address, String name) throws IOException {
        URL current = new URL(address);
        for (int hops = 0; hops < 4; hops++) {
            HttpURLConnection connection = open(current);
            boolean keepOpen = false;
            try {
                int status = connection.getResponseCode();
                if (status == HttpURLConnection.HTTP_OK) {
                    keepOpen = true;
                    return connection;
                }
                if (status != 301 && status != 302 && status != 303 && status != 307 && status != 308) {
                    requireSuccess(status);
                }
                String location = connection.getHeaderField("Location");
                URL target = location == null ? null : new URL(current, location);
                if (target == null || !isGithubAsset(target, name)) throw new UpdateFailure("GitHub 下载地址无效。");
                current = target;
            } finally {
                if (!keepOpen) connection.disconnect();
            }
        }
        throw new UpdateFailure("GitHub 下载地址重定向过多，请打开发布页。");
    }

    private static boolean isGithubAsset(URL target, String name) {
        String host = target.getHost().toLowerCase(Locale.ROOT);
        boolean releasePath = "github.com".equals(host) && target.getPath().matches(
                "/l7047130-eng/typing-bridge/releases/download/v[0-9.]+/" + Pattern.quote(name));
        return "https".equals(target.getProtocol()) && target.getUserInfo() == null
                && (target.getPort() == -1 || target.getPort() == 443)
                && (releasePath || "release-assets.githubusercontent.com".equals(host) || "objects.githubusercontent.com".equals(host)
                    || "github-releases.githubusercontent.com".equals(host));
    }

    private static HttpURLConnection open(URL url) throws IOException {
        HttpURLConnection connection = (HttpURLConnection) url.openConnection();
        connection.setConnectTimeout(15000);
        connection.setReadTimeout(15000);
        connection.setInstanceFollowRedirects(false);
        connection.setRequestProperty("User-Agent", "TypingBridge-Updater");
        connection.setRequestProperty("Accept", BINARY);
        return connection;
    }

    private static void requireSuccess(int status) throws IOException {
        if (status == HttpURLConnection.HTTP_OK) return;
        throw new UpdateFailure("GitHub 返回 HTTP " + status + "，请稍后重试或打开发布页。");
    }

    private static IOException invalidRelease() {
        return new UpdateFailure("GitHub 发布版本缺少有效的 Android 安装包或校验值。");
    }

    private static MessageDigest sha256() {
        try {
            return MessageDigest.getInstance("SHA-256");
        } catch (NoSuchAlgorithmException error) {
            throw new IllegalStateException(error);
        }
    }

    private static String hex(byte[] digest) {
        StringBuilder result = new StringBuilder(digest.length * 2);
        for (byte value : digest) {
            result.append(Character.forDigit((value & 0xff) >>> 4, 16));
            result.append(Character.forDigit(value & 0x0f, 16));
        }
        return result.toString();
    }

    private static void validatePackage(Context context, File archive) throws IOException {
        PackageManager manager = context.getPackageManager();
        int flags = Build.VERSION.SDK_INT >= 28 ? PackageManager.GET_SIGNING_CERTIFICATES : PackageManager.GET_SIGNATURES;
        PackageInfo candidate = manager.getPackageArchiveInfo(archive.getPath(), flags);
        try {
            PackageInfo installed = manager.getPackageInfo(context.getPackageName(), flags);
            if (candidate == null || !installed.packageName.equals(candidate.packageName)
                    || versionCode(candidate) <= versionCode(installed) || !sameSigners(installed, candidate)) {
                throw new UpdateFailure("安装包的应用、版本或签名与当前版本不匹配。");
            }
        } catch (PackageManager.NameNotFoundException error) {
            throw new UpdateFailure("无法读取当前应用的安装信息。");
        }
    }

    private static long versionCode(PackageInfo info) {
        return Build.VERSION.SDK_INT >= 28 ? info.getLongVersionCode() : info.versionCode;
    }

    private static boolean sameSigners(PackageInfo first, PackageInfo second) {
        Signature[] a = signatures(first);
        Signature[] b = signatures(second);
        return a != null && a.length > 0 && b != null
                && new HashSet<>(Arrays.asList(a)).equals(new HashSet<>(Arrays.asList(b)));
    }

    private static Signature[] signatures(PackageInfo info) {
        if (Build.VERSION.SDK_INT < 28) return info.signatures;
        return info.signingInfo == null ? null : info.signingInfo.getApkContentsSigners();
    }
}
