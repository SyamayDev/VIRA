# Memeriksa kesiapan VIRA tanpa mengubah apa pun. Kamera dan mikrofon hanya didaftar, tidak dinyalakan.
$root = Split-Path $PSScriptRoot -Parent
Set-Location $root
function Line($name, $value, $ok = $true) { Write-Host ("{0,-22}" -f $name) -NoNewline; Write-Host $value -ForegroundColor $(if ($ok) { "Gray" } else { "Yellow" }) }
function Ver($cmd, $arg = "--version") { try { (& $cmd $arg 2>$null | Select-Object -First 1) } catch { $null } }

$os = Get-CimInstance Win32_OperatingSystem
Line "Windows" "$($os.Caption) $($os.Version) $($os.OSArchitecture)"
Line "CPU" (Get-CimInstance Win32_Processor | Select-Object -First 1).Name.Trim()
Line "RAM" "$([math]::Round($os.TotalVisibleMemorySize / 1MB)) GB, kosong $([math]::Round($os.FreePhysicalMemory / 1MB)) GB"
$gpu = try { nvidia-smi --query-gpu=name,memory.total,memory.free,driver_version --format=csv,noheader | Select-Object -First 1 } catch { $null }
Line "GPU NVIDIA" $(if ($gpu) { $gpu } else { "tidak terdeteksi, VIRA memakai CPU" }) ([bool]$gpu)
Line "Ruang kosong" "$([math]::Round((Get-Item $root).PSDrive.Free / 1GB)) GB"
$node = Ver "node"; Line "Node.js" $(if ($node) { $node } else { "belum terpasang" }) ([bool]$node)
$venv = Test-Path ".venv\Scripts\python.exe"
Line "Python VIRA" $(if ($venv) { & .venv\Scripts\python.exe --version } else { "belum dipasang, jalankan scripts\setup.ps1" }) $venv
$tags = try { (Invoke-RestMethod "http://127.0.0.1:11434/api/tags" -TimeoutSec 3).models.name -join ", " } catch { $null }
Line "Ollama" $(if ($tags) { "menyala: $tags" } else { "tidak menyala, buka Ollama dari Start Menu" }) ([bool]$tags)
foreach ($m in @(@("Karakter", "models\vrm\*.vrm"), @("Suara utama", "models\libra\talker.onnx"), @("Suara cadangan", "models\supertonic-3\onnx\*.onnx"), @("Pendengaran", "models\whisper-large-v3-turbo\model.bin"),
    @("Model gambar", "models\image\flux-2-klein-4b-Q4_0.gguf"), @("Pembuat gambar", "bin\sdcpp\sd-cli.exe"), @("Aplikasi VIRA", "dist\win-unpacked\VIRA.exe"))) {
  $n = @(Get-ChildItem $m[1] -ErrorAction SilentlyContinue).Count
  Line $m[0] $(if ($n) { "ada" } else { "belum ada, jalankan scripts\setup.ps1" }) ($n -gt 0)
}
$dev = Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue
$cams = @($dev | Where-Object Class -in "Camera", "Image")
$mics = @($dev | Where-Object { $_.Class -eq "AudioEndpoint" -and $_.InstanceId -like "*{0.0.1.*" })
Line "Kamera" $(if ($cams) { ($cams.FriendlyName -join ", ") } else { "tidak ditemukan" })
Line "Mikrofon" $(if ($mics) { ($mics.FriendlyName -join ", ") } else { "tidak ditemukan" }) ($mics.Count -gt 0)
$log = "data\vira.log"
if (Test-Path $log) { Write-Host "`nMasalah terakhir di ${log}:"; Get-Content $log -Tail 400 | Select-String "ERROR|WARNING" | Select-Object -Last 5 | ForEach-Object { Write-Host "  $_" } }
