#!/system/bin/sh
# PhoneMonitor: спим без сигнала от ПК, просыпаемся и открываем монитор, когда сервер жив.
# Проверяем порт 8765 через adb reverse (localhost на телефоне = сервер на ПК).

LOG=/data/local/tmp/phone_watch.log
APP=ru.phonemonitor.app/.MainActivity
echo "watch started $(date)" >> $LOG

prev=2      # 1=сигнал есть, 0=нет, 2=первый запуск
grace=10    # даём серверу ~30 сек подняться при старте

while true; do
    nc -w 1 127.0.0.1 8765 </dev/null >/dev/null 2>&1
    sig=$?

    if [ $sig -eq 0 ]; then
        # --- ПК на связи ---
        if [ "$prev" -ne 1 ]; then
            echo "signal ON $(date)" >> $LOG
            grace=0   # сервер уже был один раз — дальше пропажа выключаем сразу
            settings put system screen_off_timeout 2147483647
            wake=$(dumpsys power | grep -i mWakefulness= | head -1)
            case "$wake" in *Awake*) ;; *) input keyevent 224 ;; esac
            am start -n $APP >/dev/null 2>&1
            prev=1
        else
            # держим экран и приложение, если нас сбросили на лаунчер
            wake=$(dumpsys power | grep -i mWakefulness= | head -1)
            case "$wake" in *Awake*) ;; *) input keyevent 224 ;; esac
            top=$(dumpsys activity activities | grep mResumedActivity | head -1)
            case "$top" in
                *ru.phonemonitor.app*) ;;
                *com.gathin.tvhome*) am start -n $APP >/dev/null 2>&1 ;;
            esac
        fi
    else
        # --- ПК пропал ---
        if [ $grace -gt 0 ]; then
            grace=$((grace-1))
        elif [ "$prev" -ne 0 ]; then
            echo "signal OFF $(date)" >> $LOG
            settings put system screen_off_timeout 15000
            wake=$(dumpsys power | grep -i mWakefulness= | head -1)
            case "$wake" in *Awake*) input keyevent 26 ;; esac
            prev=0
        fi
    fi

    sleep 3
done
