package io.typingbridge.mobile;

import java.net.URI;
import java.net.URISyntaxException;
import java.util.Locale;
import java.util.regex.Pattern;

final class ServerAddress {
    private static final Pattern INVITE = Pattern.compile("pair=[A-Za-z0-9_-]{24}\\.[A-Za-z0-9_-]{43}");
    final URI page;
    final URI origin;

    private ServerAddress(URI page, URI origin) {
        this.page = page;
        this.origin = origin;
    }

    static ServerAddress parse(String input, boolean requireInvite) throws URISyntaxException {
        String value = input.trim();
        if (value.isEmpty() || value.length() > 2048) {
            throw new URISyntaxException("", "请输入电脑端的配对链接。");
        }
        if (!value.contains("://")) value = "http://" + value;
        URI address = new URI(value);
        String scheme = address.getScheme().toLowerCase(Locale.ROOT);
        String host = address.getHost();
        int port = address.getPort();
        String fragment = address.getRawFragment();
        if (host == null || address.getRawUserInfo() != null || port == 0 || port > 65535
                || address.getRawQuery() != null || !rootPath(address.getRawPath())
                || !(scheme.equals("https") || (scheme.equals("http") && localIpv4(host)))) {
            throw new URISyntaxException("", "请使用局域网 IPv4 或 HTTPS 地址。");
        }
        if ((fragment != null && !INVITE.matcher(fragment).matches()) || (requireInvite && fragment == null)) {
            throw new URISyntaxException("", "请扫描电脑接收端上的配对二维码。");
        }
        host = host.toLowerCase(Locale.ROOT);
        if ((scheme.equals("http") && port == 80) || (scheme.equals("https") && port == 443)) port = -1;
        URI root = new URI(scheme, null, host, port, "/", null, null);
        URI page = new URI(scheme, null, host, port, "/", null, fragment);
        return new ServerAddress(page, root);
    }

    boolean allows(URI address) {
        return origin.getScheme().equalsIgnoreCase(address.getScheme())
                && origin.getHost().equalsIgnoreCase(address.getHost())
                && effectivePort(origin) == effectivePort(address)
                && address.getRawUserInfo() == null;
    }

    private static int effectivePort(URI address) {
        return address.getPort() != -1 ? address.getPort()
                : "https".equalsIgnoreCase(address.getScheme()) ? 443 : 80;
    }

    private static boolean rootPath(String path) {
        return path == null || path.isEmpty() || path.equals("/");
    }

    private static boolean localIpv4(String host) {
        String[] chunks = host.split("\\.", -1);
        if (chunks.length != 4) return false;
        int[] parts = new int[4];
        for (int i = 0; i < parts.length; i++) {
            if (!chunks[i].matches("0|[1-9][0-9]{0,2}")) return false;
            parts[i] = Integer.parseInt(chunks[i]);
            if (parts[i] > 255) return false;
        }
        int first = parts[0];
        int second = parts[1];
        return first == 10 || first == 127
                || (first == 192 && second == 168) || (first == 169 && second == 254)
                || (first == 172 && second >= 16 && second <= 31)
                || (first == 100 && second >= 64 && second <= 127);
    }
}
