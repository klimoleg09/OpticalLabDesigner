# Registers this checkout (its .venv) as the program that opens .olab files for the current user.
# Double-clicking a .olab file then starts Optical Laboratory Designer with that setup.
# Run:     powershell -NoProfile -ExecutionPolicy Bypass -File packaging\register_file_association.ps1
# Undo:    ... -File packaging\register_file_association.ps1 -Remove
# (The installer in installer.iss does the same for the packaged .exe.)
param([switch]$Remove)
$ErrorActionPreference = 'Stop'

$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$py   = Join-Path $root '.venv\Scripts\pythonw.exe'
$ico  = Join-Path $root 'src\optlab\resources\app.ico'
$prog = 'OpticalLabDesigner.Project'
$hkcu = [Microsoft.Win32.Registry]::CurrentUser

if ($Remove) {
    $hkcu.DeleteSubKeyTree("Software\Classes\$prog", $false)
    $ext = $hkcu.OpenSubKey('Software\Classes\.olab', $true)
    if ($ext) {
        if ($ext.GetValue('') -eq $prog) { $ext.DeleteValue('', $false) }
        $ext.Close()
    }
    Write-Host 'Removed the .olab association.'
} else {
    if (-not (Test-Path $py)) { throw "pythonw.exe not found: $py (create the .venv first)" }
    $k = $hkcu.CreateSubKey("Software\Classes\$prog");                    $k.SetValue('', 'Optical Lab Designer setup'); $k.Close()
    $k = $hkcu.CreateSubKey("Software\Classes\$prog\DefaultIcon");        $k.SetValue('', "`"$ico`""); $k.Close()
    $k = $hkcu.CreateSubKey("Software\Classes\$prog\shell\open\command"); $k.SetValue('', "`"$py`" -m optlab.gui.app `"%1`""); $k.Close()
    $k = $hkcu.CreateSubKey('Software\Classes\.olab');                    $k.SetValue('', $prog); $k.Close()
    $k = $hkcu.CreateSubKey('Software\Classes\.olab\OpenWithProgids');    $k.SetValue($prog, [byte[]]@(), [Microsoft.Win32.RegistryValueKind]::None); $k.Close()
    Write-Host ".olab files now open with: `"$py`" -m optlab.gui.app `"%1`""
    $uc = $hkcu.OpenSubKey('Software\Microsoft\Windows\CurrentVersion\Explorer\FileExts\.olab\UserChoice')
    if ($uc) {
        Write-Host "Note: an earlier 'Always use this app' choice ($($uc.GetValue('ProgId'))) overrides this;"
        Write-Host "      right-click a .olab file > Open with > Choose another app > Optical Lab Designer > Always."
        $uc.Close()
    }
}

# tell Explorer to refresh file icons/associations
Add-Type -Namespace Win32 -Name Shell -MemberDefinition '[DllImport("shell32.dll")] public static extern void SHChangeNotify(int e, uint f, System.IntPtr a, System.IntPtr b);'
[Win32.Shell]::SHChangeNotify(0x08000000, 0, [IntPtr]::Zero, [IntPtr]::Zero)
