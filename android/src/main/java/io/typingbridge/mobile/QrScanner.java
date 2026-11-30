package io.typingbridge.mobile;

import com.google.zxing.BinaryBitmap;
import com.google.zxing.DecodeHintType;
import com.google.zxing.LuminanceSource;
import com.google.zxing.PlanarYUVLuminanceSource;
import com.google.zxing.ReaderException;
import com.google.zxing.common.GlobalHistogramBinarizer;
import com.google.zxing.common.HybridBinarizer;
import com.google.zxing.qrcode.QRCodeReader;

import java.util.Collections;
import java.util.Map;

final class QrScanner {
    private static final Map<DecodeHintType, Object> HINTS =
            Collections.singletonMap(DecodeHintType.TRY_HARDER, Boolean.TRUE);

    static String readFrame(byte[] luma, int width, int height) throws ReaderException {
        return read(new PlanarYUVLuminanceSource(luma, width, height, 0, 0, width, height, false));
    }

    static String read(LuminanceSource source) throws ReaderException {
        QRCodeReader reader = new QRCodeReader();
        try {
            return reader.decode(new BinaryBitmap(new HybridBinarizer(source)), HINTS).getText();
        } catch (ReaderException adaptiveMiss) {
            try {
                return reader.decode(new BinaryBitmap(new GlobalHistogramBinarizer(source)), HINTS).getText();
            } catch (ReaderException globalMiss) {
                return reader.decode(new BinaryBitmap(new HybridBinarizer(source.invert())), HINTS).getText();
            }
        }
    }
}
