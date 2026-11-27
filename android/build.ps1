# Собирает и ставит APK-пульт без Android Studio / Gradle.
# Запуск:  powershell -ExecutionPolicy Bypass -File android\build.ps1
$ErrorActionPreference = 'Continue'
$root = $PSScriptRoot
$base = Split-Path $root
$sdk  = Join-Path $base 'tools\android-sdk'
$adb  = if ($env:PM_ADB) { $env:PM_ADB } else { Join-Path $base 'tools\adb.exe' }
if (-not (Test-Path $adb)) { $adb = 'adb' }

# --- приводим распакованный SDK к нормальной раскладке ---
$btRoot = Join-Path $sdk '_bt'
$plRoot = Join-Path $sdk '_plat'
if (Test-Path $btRoot) {
  New-Item -ItemType Directory -Force (Join-Path $sdk 'build-tools\35.0.1') | Out-Null
  $d = Get-ChildItem $btRoot -Directory | Select-Object -First 1
  if ($d) { Copy-Item "$($d.FullName)\*" (Join-Path $sdk 'build-tools\35.0.1') -Recurse -Force }
}
if (Test-Path $plRoot) {
  New-Item -ItemType Directory -Force (Join-Path $sdk 'platforms\android-35') | Out-Null
  $d = Get-ChildItem $plRoot -Directory | Select-Object -First 1
  if ($d) { Copy-Item "$($d.FullName)\*" (Join-Path $sdk 'platforms\android-35') -Recurse -Force }
}

$bt  = Join-Path $sdk 'build-tools\35.0.1'
$jar = Join-Path $sdk 'platforms\android-35\android.jar'
if (-not (Test-Path "$bt\aapt2.exe")) { throw "Нет aapt2 в $bt" }
if (-not (Test-Path $jar)) { throw "Нет android.jar в $jar" }

if (-not $env:JAVA_HOME -or -not (Test-Path "$env:JAVA_HOME\bin\javac.exe")) {
  $candidates = @(
    "$env:ProgramFiles\Java\latest\jdk-21\bin\javac.exe",
    "$env:ProgramFiles\Java\jdk-21\bin\javac.exe",
    "$env:ProgramFiles\Eclipse Adoptium\jdk-21\bin\javac.exe"
  )
  $javacPath = $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
  if ($javacPath) { $env:JAVA_HOME = Split-Path (Split-Path $javacPath) }
  else { throw "JDK не найден" }
}
Write-Output "JAVA_HOME: $env:JAVA_HOME"

$out = Join-Path $root 'build'
Remove-Item $out -Recurse -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force "$out\res\drawable", "$out\classes", "$out\dex" | Out-Null
Copy-Item (Join-Path $base 'web\icon-512.png') "$out\res\drawable\ic_launcher.png" -Force

# 1. ресурсы + манифест
& "$bt\aapt2.exe" compile --dir "$out\res" -o "$out\res.zip"
if ($LASTEXITCODE) { throw 'aapt2 compile failed' }
& "$bt\aapt2.exe" link -o "$out\base.apk" -I $jar --manifest "$root\AndroidManifest.xml" "$out\res.zip" --min-sdk-version 26 --target-sdk-version 30
if ($LASTEXITCODE) { throw 'aapt2 link failed' }

# 2. Java -> dex
$src = @(Get-ChildItem (Join-Path $root 'src') -Recurse -Filter *.java | ForEach-Object { $_.FullName })
& "$env:JAVA_HOME\bin\javac.exe" -nowarn -XDsuppressNotes --release 11 -cp $jar -d "$out\classes" @src
if ($LASTEXITCODE) { throw 'javac failed' }
$classes = @(Get-ChildItem "$out\classes" -Recurse -Filter *.class | ForEach-Object { $_.FullName })
& "$bt\d8.bat" --release --min-api 26 --lib $jar --output "$out\dex" @classes
if ($LASTEXITCODE) { throw 'd8 failed' }

# 3. dex в APK, выравнивание, подпись
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = [System.IO.Compression.ZipFile]::Open("$out\base.apk", 'Update')
[System.IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, "$out\dex\classes.dex", 'classes.dex') | Out-Null
$zip.Dispose()
& "$bt\zipalign.exe" -f -p 4 "$out\base.apk" "$out\aligned.apk"
if ($LASTEXITCODE) { throw 'zipalign failed' }

$ks = Join-Path $root 'signing.keystore'
$ksPass = if ($env:PM_KEYSTORE_PASS) { $env:PM_KEYSTORE_PASS } else { 'phonemonitor' }
if (-not (Test-Path $ks)) {
  & "$env:JAVA_HOME\bin\keytool.exe" -genkeypair -keystore $ks -storepass $ksPass -keypass $ksPass `
    -alias pm -keyalg RSA -keysize 2048 -validity 10000 -dname 'CN=Phone Monitor' 2>$null
}
$apk = Join-Path $base 'PhoneMonitor.apk'
& "$bt\apksigner.bat" sign --ks $ks --ks-pass pass:$ksPass --key-pass pass:$ksPass --out $apk "$out\aligned.apk"
if ($LASTEXITCODE) { throw 'apksigner failed' }

"APK: $apk ({0:N0} KB)" -f ((Get-Item $apk).Length / 1KB)

if ($args -contains '-Install' -or $Install) {
  & $adb install -r $apk
}
