# Ставим и запускаем сторож на телефоне:
# без сервера ПК гасим экран, когда сервер появился — будим экран и открываем PhoneMonitor.
# PowerShell 5.1 превращает stderr от adb в terminating error при Stop — держим Continue.
$ErrorActionPreference = "Continue"
# adb лежит рядом с программой; старый путь на рабочем столе — запасной вариант.
$adb = Join-Path $PSScriptRoot "tools\adb.exe"
if (-not (Test-Path $adb)) { $adb = if ($env:PM_ADB) { $env:PM_ADB } else { "adb" } }

if (-not (Test-Path $adb)) { throw "adb не найден: $adb" }
$devs = @(& $adb devices | Select-String "`tdevice$")
if ($devs.Count -eq 0) { throw "Телефон не подключён" }

$local = Join-Path $PSScriptRoot "tools\phone_watch.sh"
$remote = "/data/local/tmp/phone_watch.sh"

& $adb push $local $remote 2>$null | Out-Null
& $adb shell chmod 755 $remote 2>$null | Out-Null

# чтобы не плодить копии при повторном запуске
# [.] в шаблоне — чтобы pkill не убил собственную оболочку с этим же текстом
& $adb shell "pkill -f 'phone_watch[.]sh'" 2>$null | Out-Null
Start-Sleep -Seconds 1

# setsid отрывает процесс от adb, чтобы он жил после закрытия соединения
# ВАЖНО: ps -A без -o обрезает имя до «sh» — копии не видны, поэтому только -o pid,args.
for ($try = 1; $try -le 3; $try++) {
    & $adb shell "setsid sh $remote >/dev/null 2>&1 < /dev/null &" 2>$null | Out-Null
    Start-Sleep -Seconds 1
    $running = @(& $adb shell "ps -A -o pid,args" 2>$null | Select-String "phone_watch.sh")
    if ($running.Count -gt 0) { break }
}
if ($running.Count -gt 0) {
    Write-Host "Сторож запущен: $($running.Count) процесс(а)"
} else {
    throw "Сторож не запустился"
}
