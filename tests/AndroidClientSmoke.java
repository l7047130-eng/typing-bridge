package io.typingbridge.mobile;

import com.google.zxing.RGBLuminanceSource;
import java.awt.image.BufferedImage;
import java.io.File;
import java.net.URI;
import java.net.URISyntaxException;
import javax.imageio.ImageIO;

public final class AndroidClientSmoke {
    private static void check(boolean condition) {
        if (!condition) throw new AssertionError();
    }

    private static void rejects(String text, boolean requireInvite) throws Exception {
        try {
            ServerAddress.parse(text, requireInvite);
        } catch (URISyntaxException expected) {
            return;
        }
        throw new AssertionError("Accepted an unexpected address");
    }

    public static void main(String[] args) throws Exception {
        BufferedImage raster = ImageIO.read(new File(args[0]));
        int width = raster.getWidth(), height = raster.getHeight();
        byte[] luma = new byte[width * height];
        for (int y = 0; y < height; y++) {
            for (int x = 0; x < width; x++) luma[y * width + x] = (byte) (raster.getRGB(x, y) & 0xff);
        }
        String decoded = QrScanner.readFrame(luma, width, height);
        byte[] rotated = new byte[luma.length];
        byte[] inverted = new byte[luma.length];
        byte[] lowContrast = new byte[luma.length];
        for (int y = 0; y < height; y++) {
            for (int x = 0; x < width; x++) {
                int i = y * width + x, value = luma[i] & 255;
                rotated[(width - 1 - x) * height + y] = luma[i];
                inverted[i] = (byte) (255 - value);
                lowContrast[i] = (byte) (80 + value / 3);
            }
        }
        check(QrScanner.readFrame(rotated, height, width).equals(decoded));
        check(QrScanner.readFrame(inverted, width, height).equals(decoded));
        check(QrScanner.readFrame(lowContrast, width, height).equals(decoded));
        check(QrScanner.read(new RGBLuminanceSource(width, height, raster.getRGB(0, 0, width, height, null, 0, width)))
                .equals(decoded));
        ServerAddress address = ServerAddress.parse(decoded, true);
        check(address.origin.toString().equals("http://192.168.1.10:8765/"));
        check(address.page.toString().equals(decoded));
        check(address.allows(new URI("http://192.168.1.10:8765/#pair")));
        check(!address.allows(new URI("http://192.168.1.11:8765/")));
        check(!address.allows(new URI("http://192.168.1.10:8766/")));
        check(ServerAddress.parse("http://127.0.0.1:43210/", false).page.getPort() == 43210);
        check(ServerAddress.parse("100.64.0.1:8765", false).origin.getHost().equals("100.64.0.1"));
        check(ServerAddress.parse("https://example.com:443/", false).allows(new URI("https://example.com/")));
        rejects("https://example.com/", true);
        rejects("http://example.com/", false);
        rejects("file:///sdcard/", false);
        rejects("https://user@example.com/", false);
        rejects("https://example.com/#pair=invalid", false);
        System.out.println("PASS | Android QR camera and image decoder: rotated, inverted and low-contrast frames; origin checks");
    }
}
