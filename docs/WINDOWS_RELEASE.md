# Windows Release Package

After `install_source.bat` and `build_windows.bat` complete successfully, run:

```text
package_windows_release.bat
```

It creates:

```text
ReStim-Vector-0.1.0-RC1-Windows-x64.zip
ReStim-Vector-0.1.0-RC1-Windows-x64.zip.sha256.txt
```

The ZIP contains the complete PyInstaller one-folder executable and the public release documents. Do not distribute `ReStimVector.exe` by itself; the `_internal` directory is required.
