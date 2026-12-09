package edu.uchicago.retailiq.hadoop;

import java.io.File;
import java.io.FileNotFoundException;
import java.io.IOException;
import java.util.Arrays;

import org.apache.hadoop.fs.FileStatus;
import org.apache.hadoop.fs.LocalFileSystem;
import org.apache.hadoop.fs.Path;
import org.apache.hadoop.fs.RawLocalFileSystem;
import org.apache.hadoop.fs.permission.FsPermission;

/**
 * Local file system for running Spark on a native Windows development host.
 *
 * Hadoop's RawLocalFileSystem applies POSIX permissions by shelling out to
 * winutils.exe, which Apache does not distribute. NTFS does not use POSIX mode
 * bits, so this subclass makes permission and ownership changes no-ops and
 * delegates every read/write/rename operation to the stock implementation.
 *
 * Only enabled when the pipeline runs on Windows (see retailiq/spark_session.py).
 * Linux, Docker, CI and Dataproc use the unmodified Hadoop file system.
 */
public class WindowsLocalFileSystem extends LocalFileSystem {

    public WindowsLocalFileSystem() {
        super(new NoPermissionRawLocalFileSystem());
    }

    /** RawLocalFileSystem with POSIX permission/ownership calls disabled. */
    public static class NoPermissionRawLocalFileSystem extends RawLocalFileSystem {
        @Override
        public void setPermission(Path p, FsPermission permission) throws IOException {
            // NTFS has no POSIX mode bits; nothing to apply.
        }

        @Override
        public void setOwner(Path p, String username, String groupname) throws IOException {
            // Ownership is managed by Windows ACLs; nothing to apply.
        }

        @Override
        public FileStatus getFileStatus(Path f) throws IOException {
            return plain(super.getFileStatus(f));
        }

        @Override
        public FileStatus[] listStatus(Path f) throws IOException {
            // The stock listing checks readability through NativeIO (hadoop.dll);
            // list with java.io.File instead.
            File local = pathToFile(f);
            if (!local.exists()) {
                throw new FileNotFoundException("File " + f + " does not exist");
            }
            if (local.isFile()) {
                return new FileStatus[] {getFileStatus(f)};
            }
            String[] names = local.list();
            if (names == null) {
                throw new IOException("Error listing directory " + f);
            }
            FileStatus[] result = new FileStatus[names.length];
            int count = 0;
            for (String name : names) {
                try {
                    result[count++] = getFileStatus(new Path(f, name));
                } catch (FileNotFoundException removedDuringListing) {
                    count--;
                }
            }
            return Arrays.copyOf(result, count);
        }

        @Override
        public FileStatus getFileLinkStatus(Path f) throws IOException {
            // Symlink resolution needs winutils on Windows; local data dirs contain no links.
            return getFileStatus(f);
        }

        @Override
        public boolean supportsSymlinks() {
            return false;
        }

        /**
         * Copies a status without touching its permission fields, which the stock
         * implementation loads lazily by running winutils.
         */
        private static FileStatus plain(FileStatus s) {
            FsPermission perm = s.isDirectory() ? FsPermission.getDirDefault() : FsPermission.getFileDefault();
            return new FileStatus(s.getLen(), s.isDirectory(), s.getReplication(), s.getBlockSize(),
                    s.getModificationTime(), s.getAccessTime(), perm,
                    System.getProperty("user.name"), "users", s.getPath());
        }
    }
}
