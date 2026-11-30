package io.typingbridge.mobile;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.database.Cursor;
import android.database.MatrixCursor;
import android.net.Uri;
import android.os.ParcelFileDescriptor;
import android.provider.OpenableColumns;

import java.io.File;
import java.io.FileNotFoundException;

/** Exposes a single verified update to the system installer via a temporary URI grant. */
public final class UpdateFiles extends ContentProvider {
    @Override public boolean onCreate() { return true; }

    private File file(Uri uri) {
        String name = uri.getLastPathSegment();
        if (uri.getPathSegments().size() != 1 || name == null || !name.matches("update-[a-f0-9]{64}\\.apk")) {
            return null;
        }
        return new File(new File(getContext().getCacheDir(), "updates"), name);
    }

    @Override public ParcelFileDescriptor openFile(Uri uri, String mode) throws FileNotFoundException {
        File target = file(uri);
        if (!"r".equals(mode) || target == null) throw new FileNotFoundException();
        return ParcelFileDescriptor.open(target, ParcelFileDescriptor.MODE_READ_ONLY);
    }

    @Override public Cursor query(Uri uri, String[] projection, String selection, String[] args, String order) {
        File target = file(uri);
        MatrixCursor result = new MatrixCursor(new String[]{OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE});
        if (target != null && target.isFile()) result.addRow(new Object[]{"TypingBridge-Android.apk", target.length()});
        return result;
    }

    @Override public String getType(Uri uri) { return "application/vnd.android.package-archive"; }
    @Override public Uri insert(Uri uri, ContentValues values) { throw new UnsupportedOperationException(); }
    @Override public int update(Uri uri, ContentValues values, String select, String[] args) { throw new UnsupportedOperationException(); }
    @Override public int delete(Uri uri, String select, String[] args) { throw new UnsupportedOperationException(); }
}
