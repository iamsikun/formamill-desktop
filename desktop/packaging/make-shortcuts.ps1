# Put a "FormaMill" shortcut on the desktop and in the Start menu, pointing at this release's launcher.
# Called by Launch-FormaMill.cmd the first time it runs from a newly extracted folder. Nothing is installed:
# the shortcuts are ordinary .lnk files, and deleting the release folder and the shortcuts removes FormaMill.
# FORMAMILL_SHORTCUT_FOLDERS (paths separated by ';') replaces the desktop and Start menu, for tests.
# Uses the Unicode IShellLinkW directly: WScript.Shell rejects paths with characters outside the system code page,
# such as a Chinese folder name on an English Windows.
param(
    [Parameter(Mandatory = $true)][string]$Launcher,
    [Parameter(Mandatory = $true)][string]$Icon,
    [Parameter(Mandatory = $true)][string]$Done
)
$ErrorActionPreference = 'Stop'
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using System.Text;

[ComImport, Guid("00021401-0000-0000-C000-000000000046")]
class FormaMillShellLink {}

[ComImport, InterfaceType(ComInterfaceType.InterfaceIsIUnknown), Guid("000214F9-0000-0000-C000-000000000046")]
interface IFormaMillShellLinkW {
    void GetPath([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder file, int size, IntPtr data, int flags);
    void GetIDList(out IntPtr idList);
    void SetIDList(IntPtr idList);
    void GetDescription([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder name, int size);
    void SetDescription([MarshalAs(UnmanagedType.LPWStr)] string name);
    void GetWorkingDirectory([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder dir, int size);
    void SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string dir);
    void GetArguments([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder args, int size);
    void SetArguments([MarshalAs(UnmanagedType.LPWStr)] string args);
    void GetHotkey(out short hotkey);
    void SetHotkey(short hotkey);
    void GetShowCmd(out int showCmd);
    void SetShowCmd(int showCmd);
    void GetIconLocation([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder path, int size, out int index);
    void SetIconLocation([MarshalAs(UnmanagedType.LPWStr)] string path, int index);
    void SetRelativePath([MarshalAs(UnmanagedType.LPWStr)] string path, int reserved);
    void Resolve(IntPtr hwnd, int flags);
    void SetPath([MarshalAs(UnmanagedType.LPWStr)] string file);
}

public static class FormaMillShortcut {
    public static void Save(string link, string target, string icon) {
        var shell = (IFormaMillShellLinkW)new FormaMillShellLink();
        shell.SetPath(target);
        shell.SetWorkingDirectory(System.IO.Path.GetDirectoryName(target));
        shell.SetIconLocation(icon, 0);
        shell.SetDescription("FormaMill");
        shell.SetShowCmd(7);  // minimized: the launcher's console window does not flash up
        ((IPersistFile)shell).Save(link, true);
    }
}
'@
if ($env:FORMAMILL_SHORTCUT_FOLDERS) {
    $folders = $env:FORMAMILL_SHORTCUT_FOLDERS -split ';' | Where-Object { $_ }
} else {
    $folders = [Environment]::GetFolderPath('Desktop'), [Environment]::GetFolderPath('Programs')
}
foreach ($folder in $folders) {
    if (Test-Path -LiteralPath $folder) {
        [FormaMillShortcut]::Save((Join-Path $folder 'FormaMill.lnk'), $Launcher, $Icon)
    }
}
New-Item -ItemType File -Force -Path $Done | Out-Null
