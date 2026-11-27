# Подготовка телефона как монитора Phone Monitor.
# БЕЗ factory reset: Google-аккаунт и системные компоненты остаются.
#
#   .\phone_cleanup.ps1                 -> только показать, что будет удалено
#   .\phone_cleanup.ps1 -Confirm        -> удалить сторонние приложения
#   .\phone_cleanup.ps1 -Confirm -IncludeBloat  -> плюс известный мусор realme/oppo
#   .\phone_cleanup.ps1 -MonitorTweaks  -> экран не гаснуть, без блокировки

param(
    [switch]$Confirm,
    [switch]$IncludeBloat,
    [switch]$MonitorTweaks
)

$ErrorActionPreference = "Stop"
$adb = if ($env:PM_ADB) { $env:PM_ADB } else { Join-Path $PSScriptRoot "tools\adb.exe" }
if (-not (Test-Path $adb)) { $adb = "adb" }

if (-not $adb) { throw "adb не найден" }

$devices = (& $adb devices | Select-String "`tdevice$").Count
if ($devices -eq 0) {
    Write-Error "Телефон не подключён. Подключи USB и включай отладку."
    exit 1
}

# Что сохраняем в любом случае (чтобы не потерять аккаунт Google и само приложение)
$keep = @(
    'ru\.phonemonitor\.app',
    '^com\.google\.',
    '^com\.android\.vending$',
    '^com\.android\.bmgr$'
)

# Известный мусор realme/oppo/social — трогаем только с -IncludeBloat
$bloat = @(
    '^com\.realme\.',
    '^com\.coloros\.',
    '^com\.oppo\.',
    '^com\.facebook\.',
    '^com\.instagram$',
    '^com\.whatsapp$',
    '^com\.twitter\.android$',
    '^com\.android\.gallery$',
    '^com\.android\.music$'
)

$third = @(& $adb shell pm list packages -3 | ForEach-Object {
    if ($_ -match '^package:(.+)$') { $Matches[1].Trim() }
} | Where-Object { $_ })

function Test-Keep([string]$p) {
    foreach ($r in $keep) { if ($p -match $r) { return $true } }
    return $false
}
function Test-Bloat([string]$p) {
    foreach ($r in $bloat) { if ($p -match $r) { return $true } }
    return $false
}

$remove = @($third | Where-Object { -not (Test-Keep $_) })
$removeBloat = @()
if ($IncludeBloat) {
    $all = @(& $adb shell pm list packages | ForEach-Object {
        if ($_ -match '^package:(.+)$') { $Matches[1].Trim() }
    } | Where-Object { $_ })
    $removeBloat = @($all | Where-Object { (Test-Bloat $_) -and -not (Test-Keep $_) })
}

Write-Host "Оставляем: $($third.Count - $remove.Count) сторонних (Google + Phone Monitor)"
Write-Host "Удаляем сторонних: $($remove.Count)"
$remove | ForEach-Object { Write-Host "  - $_" }
if ($IncludeBloat) {
    Write-Host "Удаляем мусор realme/oppo: $($removeBloat.Count)"
    $removeBloat | ForEach-Object { Write-Host "  - $_" }
}

function Invoke-Adb([string[]]$CmdArgs) {
    # $Args зарезервирован PowerShell — иначе команда до adb не доходит.
    # adb пишет ошибки в stderr — при ErrorActionPreference=Stop это роняет скрипт.
    try { (& $adb @CmdArgs 2>&1 | Out-String).Trim() } catch { "" }
}

if ($MonitorTweaks) {
    Invoke-Adb @("shell", "settings", "put", "system", "screen_off_timeout", "2147483647")
    # на Android 11 команда locksettings set-disabled может отсутствовать — не падаем
    Invoke-Adb @("shell", "locksettings", "set-disabled", "1")
    Invoke-Adb @("shell", "settings", "put", "global", "window_animation_scale", "0")
    Invoke-Adb @("shell", "settings", "put", "global", "transition_animation_scale", "0")
    Write-Host "Монитор-твики: экран не гаснет, анимации убраны."
}

if (-not $Confirm) {
    Write-Host "`nЭто был просмотр. Для реального удаления: -Confirm"
    exit 0
}

foreach ($p in $remove) {
    $r = Invoke-Adb @("shell", "pm", "uninstall", "-k", $p)
    Write-Host ("  {0}: {1}" -f $p, ($r | Select-Object -First 1))
}
foreach ($p in $removeBloat) {
    $r = Invoke-Adb @("shell", "pm", "uninstall", $p)
    Write-Host ("  {0}: {1}" -f $p, ($r | Select-Object -First 1))
}
Write-Host "`nГотово. Перезапусти приложение: adb shell am force-stop ru.phonemonitor.app"
