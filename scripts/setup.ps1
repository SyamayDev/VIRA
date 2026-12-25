<#
  Memasang VIRA. Biasanya dijalankan lewat "Pasang VIRA.bat". Aman dijalankan ulang: yang sudah ada dilewati,
  dan unduhan yang terputus dilanjutkan. Tidak meminta hak administrator dan tidak mengubah pengaturan keamanan Windows.

    -Ya              jangan bertanya, langsung pasang dengan pilihan yang disarankan
    -TanpaGambar     lewati pembuat gambar (hemat sekitar 5 GB)
    -TanpaOtak       jangan memasang Ollama (pasang sendiri nanti)
    -TanpaPintasan   jangan membuat pintasan di desktop dan Start Menu
    -Model nama      unduh model AI ini sekarang juga, contoh: -Model qwen3.5:4b. Tanpa ini, modelnya dipilih saat VIRA pertama dibuka
#>
param([switch]$Ya, [switch]$TanpaGambar, [switch]$TanpaOtak, [switch]$TanpaPintasan, [string]$Model = "")
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$root = Split-Path $PSScriptRoot -Parent
Set-Location -LiteralPath $root

# Program pendukung, langsung dari pembuatnya. Checksum-nya dicocokkan sebelum dipakai.
$sumberJendela = @{ Url = "https://github.com/electron/electron/releases/download/v45.8.2/electron-v45.8.2-win32-x64.zip"; Sha = "995589212d0daceb6e37e828dcc565765c343aba9bf2b7acbc4f912c8b1be3b3" }
$sumberUv = @{ Url = "https://github.com/astral-sh/uv/releases/download/0.14.0/uv-x86_64-pc-windows-msvc.zip"; Sha = "4599e5fcab7f4eb1c1524c2ead0a95f825971b5d32015cdc22477193b4b7e27f" }

# Alat bawaan Windows dipanggil dengan alamat lengkap, supaya tidak tertukar dengan program lain yang bernama sama.
$TAR = Join-Path $env:SystemRoot "System32\tar.exe"; $CURL = Join-Path $env:SystemRoot "System32\curl.exe"

function Step($t) { Write-Host "`n== $t" -ForegroundColor Magenta }
function Info($t) { Write-Host "   $t" }
function Run([scriptblock]$what, $failed) { & $what; if ($LASTEXITCODE -ne 0) { throw $failed } }
function Get-Checked($spec, $to) {
  if ((Test-Path -LiteralPath $to) -and (Get-FileHash -LiteralPath $to -Algorithm SHA256).Hash -eq $spec.Sha) { return }
  $part = "$to.part"
  & $CURL -L --fail --retry 8 --retry-delay 3 -C - --progress-bar -o $part $spec.Url
  if ($LASTEXITCODE -ne 0) { throw "Unduhan terputus: $($spec.Url)" }
  if ((Get-FileHash -LiteralPath $part -Algorithm SHA256).Hash -ne $spec.Sha) { Remove-Item -LiteralPath $part; throw "Berkas yang terunduh tidak cocok dengan aslinya, jadi dihapus. Jalankan lagi." }
  Move-Item -LiteralPath $part $to -Force
}
function Find-Ollama {
  $c = Get-Command ollama -ErrorAction SilentlyContinue
  if ($c) { return $c.Source }
  $p = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
  if (Test-Path $p) { return $p }
}
function Test-Ollama { try { $null = Invoke-RestMethod "http://127.0.0.1:11434/api/version" -TimeoutSec 3; $true } catch { $false } }

try {
  Write-Host "`n  VIRA - Virtual Intelligent Room Assistant" -ForegroundColor Cyan
  Write-Host "  Pemasangan untuk Windows 11`n" -ForegroundColor Cyan

  Step "Memeriksa laptop"
  if (-not (Test-Path "app\app.asar") -or -not (Test-Path "services\core\vira_core")) { throw "Isi folder belum lengkap. Klik kanan berkas zip-nya, pilih 'Extract All', lalu jalankan 'Pasang VIRA.bat' dari folder hasil ekstraknya." }
  if (-not [Environment]::Is64BitOperatingSystem -or $env:PROCESSOR_ARCHITECTURE -eq "ARM64") { throw "VIRA hanya untuk Windows 64-bit dengan prosesor Intel atau AMD." }
  if ([Environment]::OSVersion.Version.Build -lt 22000) { Write-Host "   Windows ini bukan Windows 11. VIRA hanya diuji di Windows 11, jadi mungkin ada yang tidak jalan." -ForegroundColor Yellow }
  if ($root.Length -gt 70) { throw "Alamat foldernya terlalu panjang untuk Windows. Pindahkan folder VIRA ke tempat yang pendek, misalnya C:\VIRA, lalu coba lagi." }
  if ($root -match "OneDrive") { throw "Folder ini ada di OneDrive, jadi belasan GB model akan ikut diunggah. Pindahkan dulu, misalnya ke C:\VIRA, lalu coba lagi." }
  if ($root -match "\\Program Files|\\Windows\\") { throw "Pindahkan folder VIRA ke tempat biasa, misalnya C:\VIRA. Folder ini dijaga Windows." }
  $gpu = $null
  try { $gpu = (nvidia-smi --query-gpu=name,memory.total --format=csv,noheader,nounits | Select-Object -First 1) -split ", " } catch { }
  $vram = if ($gpu) { [int]$gpu[1] } else { 0 }
  $ram = [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)
  Info "RAM $ram GB. $(if ($gpu) { "$($gpu[0]), VRAM $([math]::Round($vram / 1024)) GB." } else { 'Kartu grafis NVIDIA tidak ditemukan. VIRA tetap jalan memakai prosesor, tapi jawabannya lambat.' })"
  if ($ram -lt 15) { Write-Host "   RAM di bawah 16 GB. VIRA bisa terasa berat di laptop ini." -ForegroundColor Yellow }

  # Model AI-nya dipilih di panduan awal VIRA, dari 3 sampai 8 GB. Ollama sendiri butuh sekitar 2 GB. Pembuat gambar butuh VRAM sekitar 6 GB.
  $brain = 2 + $(if ($Model) { 8 } else { 3 })
  $gambar = -not $TanpaGambar -and $vram -ge 5800
  $need = 6 + $(if ($gambar) { 5.5 } else { 0 })

  Step "Yang akan dipasang"
  Info "Jendela VIRA (Electron)             0,1 GB   dari github.com/electron"
  Info "Python khusus VIRA dan paketnya     1 GB     dari github.com/astral-sh dan pypi.org"
  Info "Karakter, suara, dan pendengaran    4 GB     dari huggingface.co dan github.com"
  if ($gambar) { Info "Pembuat gambar                      5,1 GB   dari huggingface.co dan github.com" }
  if (-not $TanpaOtak) { Info "Ollama, penjalan model AI           2 GB     dari ollama.com" }
  if ($Model) { Info "Model AI $Model, lewat Ollama" } else { Info "Model AI dipilih saat VIRA pertama dibuka, ukurannya 3 sampai 8 GB sesuai laptopmu." }
  Info "Semuanya masuk ke folder ini, kecuali Ollama dan model AI-nya yang disimpan di folder penggunamu."
  Info "Lama pemasangan tergantung internet. Kalau terputus, jalankan lagi dan unduhannya dilanjutkan."

  $here = (Get-Item -LiteralPath $root).PSDrive; $free = $here.Free / 1GB
  $userDrive = (Get-Item $env:USERPROFILE).PSDrive
  if ((Test-Path "models\whisper-large-v3-turbo\model.bin") -and (Test-Path ".venv\Scripts\python.exe")) { $need = 2 }  # melanjutkan pemasangan
  $needHere = $need + $(if (-not $TanpaOtak -and $here.Name -eq $userDrive.Name) { $brain } else { 0 })
  if ($free -lt $needHere) { throw ("Ruang kosong di drive {0} tinggal {1:N0} GB, butuh sekitar {2:N0} GB." -f $here.Name, $free, $needHere) }
  if (-not $TanpaOtak -and $here.Name -ne $userDrive.Name -and $userDrive.Free / 1GB -lt $brain + 1) { throw ("Model AI-nya disimpan di drive {0}, tetapi ruang kosongnya tinggal {1:N0} GB." -f $userDrive.Name, ($userDrive.Free / 1GB)) }
  if (-not $Ya) {
    $a = Read-Host "`n   Lanjut memasang? Ketik Y lalu Enter"
    if ($a -notmatch "^(y|ya|yes)$") { Write-Host "   Dibatalkan. Belum ada yang dipasang."; return }
  }

  $tmp = Join-Path $root "unduhan"; New-Item -ItemType Directory -Force $tmp | Out-Null

  Step "Jendela VIRA"
  $win = Join-Path $root "dist\win-unpacked"; $exe = Join-Path $win "VIRA.exe"
  if (-not (Test-Path $exe)) {
    Get-Checked $sumberJendela (Join-Path $tmp "electron.zip")
    $new = Join-Path $root "dist\baru"; if (Test-Path $new) { Remove-Item -Recurse -Force $new }
    New-Item -ItemType Directory -Force $new | Out-Null
    & $TAR -xf (Join-Path $tmp "electron.zip") -C $new
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path "$new\electron.exe") -or -not (Test-Path "$new\d3dcompiler_47.dll")) { throw "Berkas jendela tidak bisa dibuka lengkap. Kalau program keamanan memberi peringatan, baca bagian 'Kalau ada masalah' di BACA DULU.txt, lalu jalankan lagi." }
    Rename-Item "$new\electron.exe" "VIRA.exe"
    Remove-Item "$new\resources\default_app.asar" -ErrorAction SilentlyContinue
    if (Test-Path $win) { Remove-Item -Recurse -Force $win }
    Rename-Item $new "win-unpacked"
    Remove-Item (Join-Path $tmp "electron.zip")
  }
  try { Copy-Item "app\app.asar" "$win\resources\app.asar" -Force } catch { throw "VIRA sedang terbuka. Tutup dulu lewat ikon VIRA di pojok kanan bawah layar (klik kanan, Keluar), lalu coba lagi." }
  Info "Siap."

  Step "Python khusus VIRA"
  $uv = Join-Path $root "bin\uv\uv.exe"
  if (-not (Test-Path $uv)) {
    Get-Checked $sumberUv (Join-Path $tmp "uv.zip"); New-Item -ItemType Directory -Force (Split-Path $uv) | Out-Null
    Run { & $TAR -xf (Join-Path $tmp "uv.zip") -C (Split-Path $uv) } "uv tidak bisa dibuka."
    Remove-Item (Join-Path $tmp "uv.zip")
  }
  $env:UV_PYTHON_INSTALL_DIR = Join-Path $root "bin\python"; $env:UV_CACHE_DIR = Join-Path $tmp "uv"; $env:UV_PYTHON_PREFERENCE = "only-managed"; $env:UV_LINK_MODE = "copy"; $env:UV_NO_CONFIG = "1"; $env:UV_PYTHON_INSTALL_BIN = "0"; $env:UV_PYTHON_INSTALL_REGISTRY = "0"
  if (-not (Test-Path ".venv\Scripts\python.exe")) { Run { & $uv venv --python 3.11 .venv } "Python tidak bisa disiapkan. Periksa internetmu, lalu jalankan lagi." }
  Run { & $uv pip install --python .venv\Scripts\python.exe -r services\core\requirements.txt } "Paket Python belum lengkap. Periksa internetmu, lalu jalankan lagi."
  if (Test-Path $env:UV_CACHE_DIR) { Remove-Item -Recurse -Force $env:UV_CACHE_DIR }

  Step "Karakter, suara, dan pendengaran"
  $groups = @("karakter", "suara", "tts", "stt")
  if ($gambar) { $groups += "gambar" }
  & .venv\Scripts\python.exe -X utf8 scripts\download_models.py @groups
  $kurang = $LASTEXITCODE
  $wajib = @("models\libra\talker.onnx", "models\whisper-large-v3-turbo\model.bin") + $(if (-not (Get-ChildItem models\vrm\*.vrm -ErrorAction SilentlyContinue)) { "models\vrm" })
  if ($wajib | Where-Object { $_ -and -not (Test-Path $_) }) { throw "Ada model penting yang belum terunduh. Jalankan lagi, unduhannya akan dilanjutkan." }
  if ($kurang) { Write-Host "   Ada bagian yang belum terunduh. VIRA tetap bisa dibuka. Jalankan pemasangan ini lagi kapan saja untuk melengkapinya." -ForegroundColor Yellow }

  if (-not $TanpaOtak) {
    Step "Ollama"
    $ollama = Find-Ollama
    if (-not $ollama) {
      if (-not (Get-Command winget -ErrorAction SilentlyContinue)) { throw "Pasang Ollama dari https://ollama.com/download, lalu jalankan ini lagi." }
      Info "Memasang Ollama lewat winget, toko program bawaan Windows."
      winget install --id Ollama.Ollama -e --accept-source-agreements --accept-package-agreements
      $ollama = Find-Ollama
      if (-not $ollama) { throw "Ollama belum terpasang. Pasang dari https://ollama.com/download, lalu jalankan ini lagi." }
    }
    if (-not (Test-Ollama)) {
      $app = Join-Path (Split-Path $ollama) "ollama app.exe"
      if (Test-Path $app) { Start-Process $app -WindowStyle Hidden } else { Start-Process $ollama "serve" -WindowStyle Hidden }
      for ($i = 0; $i -lt 40 -and -not (Test-Ollama); $i++) { Start-Sleep 1 }
      if (-not (Test-Ollama)) { throw "Ollama belum menyala. Buka Ollama dari Start Menu, lalu jalankan ini lagi." }
    }
    if ($Model) { Run { & $ollama pull $Model } "Model AI-nya belum terunduh lengkap. Jalankan lagi untuk melanjutkan." }
    Info "Siap."
  }

  if (-not $TanpaPintasan) { Step "Pintasan"; & (Join-Path $PSScriptRoot "shortcut.ps1") }
  if ((Test-Path $tmp) -and -not (Get-ChildItem $tmp)) { Remove-Item $tmp }

  Write-Host "`n  Selesai! VIRA sudah siap." -ForegroundColor Green
  Info "Buka lewat pintasan VIRA di desktop. Panduan awalnya mengajakmu memilih nama, karakter, suara, dan model AI."
  if (-not $Ya) { $a = Read-Host "`n   Buka VIRA sekarang? Ketik Y lalu Enter"; if ($a -match "^(y|ya|yes)$") { Start-Process $exe -WorkingDirectory $root } }
} catch {
  Write-Host "`n  Belum selesai: $($_.Exception.Message)" -ForegroundColor Red
  exit 1
}
