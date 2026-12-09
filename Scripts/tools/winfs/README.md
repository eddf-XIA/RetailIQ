# retailiq-winfs: Hadoop local file system for native Windows hosts

Spark's bundled Hadoop client applies POSIX permissions on the local file system by
running `winutils.exe` and the `hadoop.dll` native library. Apache does not distribute
these for Windows, and community builds are unsigned third-party binaries.

This module provides two small classes instead:

* `WindowsLocalFileSystem` (`fs.file.impl`) for the FileSystem API
* `WindowsLocalFs` (`fs.AbstractFileSystem.file.impl`) for the FileContext API used by Delta Lake's transaction log

Both delegate reads, writes and renames to Hadoop's stock `RawLocalFileSystem`. They only
turn permission/ownership changes into no-ops (NTFS has no POSIX mode bits) and list
directories with `java.io.File`.

`retailiq/lakehouse/spark_session.py` enables the jar **only when `os.name == "nt"`**.
Docker, GitHub Actions, and Dataproc run on Linux and use the unmodified Hadoop file system.

Rebuild with `bash build.sh` (requires JDK 17+ and the pinned PySpark install).
