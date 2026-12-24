# Membuat pintasan VIRA di desktop dan Start Menu. Pintasan bernama sama hanya diganti kalau memang mengarah ke VIRA.
$root = Split-Path $PSScriptRoot -Parent
$exe = Join-Path $root "dist\win-unpacked\VIRA.exe"
if (-not (Test-Path $exe)) { throw "VIRA belum terpasang. Jalankan 'Pasang VIRA.bat' dulu." }
$shell = New-Object -ComObject WScript.Shell
foreach ($place in "Desktop", "Programs") {
  $path = Join-Path ([Environment]::GetFolderPath($place)) "VIRA.lnk"
  if ((Test-Path $path) -and ($shell.CreateShortcut($path).TargetPath -notlike "*\VIRA.exe")) {
    Write-Host "   Dilewati, sudah ada pintasan lain bernama VIRA: $path"
    continue
  }
  $s = $shell.CreateShortcut($path)
  $s.TargetPath = $exe
  $s.WorkingDirectory = $root
  $s.IconLocation = (Join-Path $root "app\icon.ico") + ",0"
  $s.Description = "VIRA, teman AI di desktop"
  $s.Save()
  Write-Host "   Pintasan dibuat: $path"
}
