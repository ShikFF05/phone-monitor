# Фиксируем горизонтальный режим телефона как у планшета.
# ВАЖНО: не использовать wm size — он урезается до 1440x720 и даёт кривой рендер.
# Приложение само screenOrientation=landscape и рисует честные 1600x720.

$ErrorActionPreference = "Stop"
# adb лежит рядом с программой; старый путь на рабочем столе — запасной вариант.
$adb = Join-Path $PSScriptRoot "tools\adb.exe"
if (-not (Test-Path $adb)) { $adb = if ($env:PM_ADB) { $env:PM_ADB } else { "adb" } }

if (-not (Test-Path $adb)) { throw "adb не найден: $adb" }
$devs = @(& $adb devices | Select-String "`tdevice$")
if ($devs.Count -eq 0) { throw "Телефон не подключён" }

# возвращаем физический размер 720x1600 (без кривого override)
& $adb shell wm size reset 2>&1 | Out-String | Write-Host

# отключаем автоповорот и ставим горизонталь (ROTATION_90)
& $adb shell settings put system accelerometer_rotation 0 2>&1 | Out-String | Write-Host
& $adb shell settings put system user_rotation 1 2>&1 | Out-String | Write-Host
# главный рубильник: игнорировать запросы приложений и держать user rotation
& $adb shell wm set-user-rotation lock 1 2>&1 | Out-String | Write-Host
& $adb shell wm set-fix-to-user-rotation enabled 2>&1 | Out-String | Write-Host

# разбудить и дёрнуть конфигурацию, чтобы поворот применился без перезагрузки
& $adb shell input keyevent 224 2>&1 | Out-Null
& $adb shell am broadcast -a android.intent.action.CONFIGURATION_CHANGED 2>&1 | Out-Null
Start-Sleep -Seconds 2

Write-Host "wm size: $((& $adb shell wm size 2>&1) -join ' ')"
Write-Host "user_rotation: $((& $adb shell settings get system user_rotation 2>&1) -join ' ')"
& $adb shell dumpsys window 2>&1 | Select-String "mGlobalConfiguration=" | Select-Object -First 1

# лаунчер: стоковый просит портрет и зажимается в узкую полоску —
# ставим горизонтальный домашний экран (LANDSCAPE в манифесте)
$homePkg = "com.gathin.tvhome"
$installed = & $adb shell pm list packages $homePkg 2>&1 | Out-String
$apk = Join-Path $PSScriptRoot "tools\tvhome-zh.apk"
if ($installed -notmatch [regex]::Escape($homePkg)) {
    if (Test-Path $apk) {
        Write-Host "Устанавливаем горизонтальный лаунчер..."
        & $adb install -r $apk 2>&1 | Out-String | Write-Host
    } else {
        Write-Host "ВНИМАНИЕ: лаунчер не найден — $apk"
    }
}
if (Test-Path $apk) {
    & $adb shell cmd package set-home-activity "$homePkg/com.gathin.tvhome.MainActivity" 2>&1 | Out-String | Write-Host
}

# поднимаем туннель и приложение
& $adb reverse tcp:8765 tcp:8765 2>&1 | Out-Null
try { & $adb shell am start -n ru.phonemonitor.app/.MainActivity 2>&1 | Out-Null } catch { }
Write-Host "Приложение PhoneMonitor запущено"

# сторож: без сервера ПК экран гаснет, когда сервер появился — сам будит экран и открывает монитор
& powershell -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "phone_watch.ps1") 2>&1 | Out-String | Write-Host
