package edu.uchicago.retailiq.hadoop;

import java.io.IOException;
import java.net.URI;
import java.net.URISyntaxException;

import org.apache.hadoop.conf.Configuration;
import org.apache.hadoop.fs.ChecksumFs;
import org.apache.hadoop.fs.DelegateToFileSystem;

/**
 * FileContext (AbstractFileSystem) counterpart of {@link WindowsLocalFileSystem}.
 *
 * Mirrors org.apache.hadoop.fs.local.LocalFs, but delegates to the
 * permission-free raw file system. Delta Lake writes its transaction log via
 * FileContext, so both APIs must be covered on a native Windows host.
 */
public class WindowsLocalFs extends ChecksumFs {

    public WindowsLocalFs(URI theUri, Configuration conf) throws IOException, URISyntaxException {
        super(new RawFs(theUri, conf));
    }

    /** DelegateToFileSystem over the permission-free raw local file system. */
    public static class RawFs extends DelegateToFileSystem {
        public RawFs(URI theUri, Configuration conf) throws IOException, URISyntaxException {
            super(theUri, new WindowsLocalFileSystem.NoPermissionRawLocalFileSystem(), conf,
                    theUri.getScheme(), false);
        }
    }
}
