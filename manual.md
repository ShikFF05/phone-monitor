# Phone Monitor — manual для ИИ-агентов

Коротко: это **пульт для Windows-ПК на/Android-телефоне**. ПК держит локальный HTTP/WS-сервер, телефон — отдельное полноэкранное приложение (не браузер), которое подключается по USB через `adb reverse`. На ПК всё работает из одного `PhoneMonitor.exe`: сервер в фоне, иконка в трее, настройки по клику.

Репозиторий: https://github.com/ShikFF05/phone-monitor

> ⚠️ **Безопасность.** Локальный `AGENTS.md` (память проекта) и `config.json` **намеренно не лежат в репозитории**. Там могут быть учётные данные и личные пути. Никогда не коммить пароли, токены, `.env`, `*.keystore`, готовые бинарники и дампы телефона. Для публикации используй `config.example.json`.

---

## 1. Архитектура

```
[ Windows ]
  PhoneMonitor.exe  (PyInstaller onefile)
    ├─ поток сервера: aiohttp 127.0.0.1:8765 + WebSocket /ws
    ├─ поток трея:    pystray (Настройки / Обновить телефон / Выход)
    ├─ поток телефона: phone_landscape.ps1 → adb reverse → phone_watch.ps1
    └─ главный поток: окно настроек (ttkbootstrap), открывается по клику

[ USB ]
  adb reverse tcp:8765 tcp:8765   →   телефон видит 127.0.0.1:8765 как сам себя

[ Android ]
  ru.phonemonitor.app — WebView, landscape, без статусбара/навбара
  HTML/JS/CSS отдаёт ПК-сервер из папки web/
  tools/phone_watch.sh — сторож на телефоне: нет сигнала → гасим экран, есть → будим и открываем приложение
```

Поток данных: коллекторы ПК читают метрики → `STATE` → WebSocket раз в секунду → `web/app.js` рисует экран. `POST`-ручки управляют запуском программ и звуком.

---

## 2. Карта файлов

| Файл | Что делает |
|---|---|
| `main.py` | Вход в exe: сервер в daemon-потоке, будит телефон, трей, окно по команде. Флаги `--server-only`, `--settings-only`. |
| `tray.py` | Иконка `pystray`, меню и очередь команд в главный поток. |
| `settings.py` | GUI-редактор на 5 вкладок: программы, быстрый доступ, категории, тема, подключение. Пишет `config.json` и генерирует `web/theme.css` + `web/settings.js`. |
| `server/main.py` | aiohttp: API, WebSocket, раздача `web/`, `adb reverse`, рассылка состояния, `refresh_now()`. |
| `server/paths.py` | `USER_DIR` (рядом с exe = пользовательские данные), `RES_DIR` (внутри бандла = иконка/шаблоны). |
| `server/apps.py` | Список программ, категории, иконки из `.exe`, запуск/поднятие окна. |
| `server/scanner.py` | Сканер установленных ПО: `.lnk` меню «Пуск» через `IShellLink` + разделы Uninstall в реестре (32/64 бит). Только `pywin32`, без тяжёлых зависимостей. |
| `server/collectors/` | `stats` (CPU/RAM/GPU), `media` (все SMTC-сессии + обложки), `audio` (pycaw + winappaudiorouter), `batteries` (hidapi), `notifs` (UserNotificationListener). |
| `web/index.html`, `app.js`, `style.css` | Экран телефона: дашборд, микшер слева, каталог справа. |
| `web/sw.js` | Service worker; при правке `app.js`/`css` **повышать версию кэша**. |
| `android/` | Исходник APK (MainActivity + манифест) и `build.ps1`. SDK/JDK/keystore в репо **не лежат**. |
| `phone_landscape.ps1` | Поворот/лаунчер/туннель/сторож. Вызывается при старте exe. |
| `phone_watch.ps1` | Устанавливает `tools/phone_watch.sh` на телефон и запускает detached. |
| `phone_cleanup.ps1` | Чистка телефона без factory reset (сухой прогон по умолчанию). |
| `start.bat` | Запасной ручной запуск exe (дубли не плодит). |
| `PhoneMonitor.spec` | Сборка одного exe (hidden-imports winsdk/comtypes/server, иконка). |
| `requirements.txt` | Зависимости ПК. |
| `poc/parse_ui.py`, `poc/find_ui.py`, `poc/ws_check.py` | Мелочи для проверки: дамп UI и WebSocket. |

---

## 3. Запуск и сборка

**Быстрый старт (Windows):**
1. `python -m pip install -r requirements.txt`
2. Скопируй `config.example.json` → `config.json`, поправь пути под себя.
3. `python main.py` — трей + сервер. Или `python main.py --settings-only` — только окно настроек.
4. Для чистого сервера: `python server/main.py`.

**Сборка exe:**
```powershell
python -m PyInstaller --noconfirm --clean --distpath "." --workpath "build-main" PhoneMonitor.spec
```
Итог: `PhoneMonitor.exe` в корне. Рядом обязаны лежать `config.json`, `web/`, `tools/adb.exe`, `tools/phone_watch.sh`, `phone_landscape.ps1`, `phone_watch.ps1`. onefile = **два процесса** (родитель-распаковщик + ребёнок с окном/сервером) — это норма, проверяй `MainWindowHandle -ne 0`, а не PID родителя.

**Сборка APK:**
```powershell
powershell -ExecutionPolicy Bypass -File android\build.ps1 -Install
```
Нужны локальный Android SDK с build-tools 35.0.1, JDK 21 и `adb`. `signing.keystore` и APK в репо не кладём; ключ создаётся локально (пароль через `PM_KEYSTORE_PASS`, по умолчанию тестовый). Путь к adb — `tools\adb.exe` или env `PM_ADB`.

**Автозапуск:** ярлык в `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\Phone Monitor.lnk` — без прав админа. Создаётся вручную через `WScript.Shell`, в репо не входит.

---

## 4. API (все на `127.0.0.1:8765`)

| Метод | Путь | Назначение |
|---|---|---|
| GET | `/api/state` | stats + media_list + notifications + ts (синхронный опрос) |
| WS | `/ws` | Раз в секунду тот же набор плюс `refresh` — метка «перечитать списки» |
| POST | `/api/theme/reload` | Увеличить счётчик `theme` и послать телефону сигнал перечитать `theme.css` / `settings.js` (лёгкий ответ, без коллекторов) |
| POST | `/api/apply` | «Сохранить всё» с ПК: увеличить `theme` **и** `refresh`, сбросить кэши иконок, послать лёгкую метку. Телефон сам дёргает `/api/apps`, `theme.css`, громкость и батареи |
| GET | `/api/apps` | `{apps, categories}`, первая категория всегда `quick` (4 слота) |
| POST | `/api/apps/launch` | Запустить программу по id (или поднять уже открытую) |
| GET | `/api/apps/icon/{id}` | Иконка из `.exe`, кэшируется |
| GET/POST | `/api/media/art?key=`, `/api/media/volume?app=` | Обложка и громкость конкретного плеера |
| POST | `/api/media/{action}?app=` | prev/play/next адресуется конкретной SMTC-сессии |
| GET | `/api/audio/sessions`, `/api/audio/devices` | Сессии и устройства вывода |
| POST | `/api/audio/volume` | Громкость конкретного PID |
| POST | `/api/audio/device` | Маршрутизация звука только этой программы (`winappaudiorouter`) |
| POST | `/api/audio/default-device` | Общий вывод ПК (`pycaw.SetDefaultDevice`) |
| GET | `/api/batteries` | Три слота: наушники/мышь/клавиатура |

`refresh_now()` сбрасывает кэши и шлёт свежее состояние; `phone_setup()` вызывает его на старте и повтор через 5 сек.

---

## 5. Особенности телефона (важно не сломать)

- Экран **только горизонтальный**: `sensorLandscape`/`landscape` в манифесте + `WindowInsetsController.hide(systemBars)`. Чёрных полос быть не должно (1600×720).
- Система держится в горизонтали через `wm set-user-rotation lock 1` + `wm set-fix-to-user-rotation enabled`. **`wm size` не использовать** — урезает до 1440×720 и даёт кривой рендер.
- Стоковый лаунчер в этом режиме просит портрет → стоит `tvhome-zh` (`com.gathin.tvhome`). APK внешний, в репо не входит; источник: https://github.com/mclhm8182/tvhome-zh.
- Сторож проверяет `nc -w 1 127.0.0.1 8765 </dev/null` каждые 3 сек. Нет сигнала → `screen_off_timeout=15000` и сон; есть → maximized timeout, wake, `am start`.
- Уведомления: `UserNotificationListener` — доступ был ALLOWED, но живой тест тостов ещё не проведён.
- Второй экран и автозапуск ПК сделаны/отложены соответственно: автозапуск — готов, второй экран — не делать без отдельной просьбы.

---

## 6. Гочи, которые уже ловили (не наступай снова)

1. **COM.** `comtypes.CoInitialize()` вызывается в каждом потоке, где работает pycaw/WinRT.Общий поток GUI не должен делать COM-работу.
2. **Вертикальные ползунки.** WebView Android не понимает `writing-mode` у `<input type=range>`: обычный range крутится `transform:rotate(-90deg)`, а JS ставит ширину = высоте контейнера (`sizeVerticalSliders`).
3. **UI-дамп.** `uiautomator dump` может показывать `[0,0][0,0]` для абсолютно позиционированных элементов — проверяй скриншотом или `getBoundingClientRect`. Перед дампом буди экран отдельной командой. `input swipe` сразу после дампа может упасть с `INJECT_EVENTS permission`.
4. **Процесс сторожа.** Проверять только `adb shell "ps -A -o pid,args"` — `ps -A` без `-o` обрезает команду до `sh`, из-за чего плодились 9 копий. Чистка: `pkill -f 'phone_watch[.]sh'`, потом ждать 1 сек.
5. **PowerShell 5.1.** Файлы с кириллицей — UTF-8 **с BOM**; `$Args` зарезервирован (используй `$CmdArgs`); stderr от adb роняет скрипт при `$ErrorActionPreference="Stop"` — держи `Continue` и глуши `2>$null`.
6. **Перезагрузка телефона** сбрасывает поворот/сторожа — `start.bat`/exe применяют их заново.
7. **APK не пересобирать** при правке `web/` — сервер отдаёт файлы с ПК, достаточно обновить страницу и повысить версию в `web/sw.js`.
8. **Первый WS-пакет** должен содержать `refresh` и `media_list` (иначе телефон увидит stale-данные).
9. **Категория `quick`** зарезервирована: ровно 4 программы, всегда первая, удалить/переместить нельзя.
10. **Плееры.** Кнопки активных SMTC-сессий над музыкой, **не свайп** (человек прямо отказался от свайпа между плеерами).
11. **Готовые библиотеки, а не велосипеды:** `pystray` (трей), `ttkbootstrap` (GUI), `pycaw.SetDefaultDevice` (общий вывод), `winappaudiorouter` (per-app routing), `winsdk` (SMTC/уведомления), `hidapi` (батареи), `PyInstaller` (упаковка). `spacedesk` ставить нельзя — убивает `adb reverse`. AGPL-код не копировать.
12. **WinRT/COM не любят параллел:** все `winrt.run()` идут через один `threading.Lock` в `server/collectors/_winrt.py`; исследования SMTC имеют свой `asyncio.wait_for`. Иначе несколько вызовов в секунду вешают event loop и весь HTTP-сервер.
13. **Опрос не должен читать коллекторы:** `/api/state` (`build_state`) отдаёт уже собранные `STATE`-данные; свежие метрики кладёт `broadcast_once()`. Прямой вызов `media.get_media_list()` в HTTP-хендлере блокировал сервер на 8+ секунд.
14. **Тема применяется по счётчику:** `web/app.js` следит за полем `theme` в WS/state и меняет `href` у `#theme-link` на `/theme.css?v=N`, плюс перезагружает `settings.js`. Без этого `theme.css` лежал на диске, но телефон его не перечитывал.
15. **ttkbootstrap.Toplevel:** конструктор не принимает `master` позиционно и `geometry=` — используй `tb.Toplevel(title=..., size=(w, h), transient=parent)`. Иначе `TypeError: multiple values for argument 'title'`.
16. **Перенос настроек на телефон:** в GUI одна кнопка «Сохранить всё» (`Ctrl+S`) — `settings.py::save_all()` пишет `config.json` + `write_generated()`, потом дёргает `POST /api/apply`. Фолбэк — старый `POST /api/theme/reload` (если сервер старый). Телефон реагирует на метки `theme`/`refresh` в WS и `/api/state`; отдельная пересборка APK не нужна.

---

## 7. Как проверить, что всё живо

```powershell
$adb = "tools\adb.exe"
& $adb devices
& $adb shell "ps -A -o pid,args" | Select-String phone_watch.sh
try { (Invoke-WebRequest http://127.0.0.1:8765/api/apps -UseBasicParsing).StatusCode } catch { $_ }
python poc\ws_check.py
& $adb shell "input keyevent 224"
& $adb shell "uiautomator dump /sdcard/pm_ui.xml"
& $adb pull /sdcard/pm_ui.xml poc\pm_ui.xml
python poc\parse_ui.py poc\pm_ui.xml
python poc\test_scanner_gui.py
python poc\test_theme_apply.py
python poc\test_save_all_push.py
python poc\test_apply_push.py
```

Ожидаемо: один сторож, http `200`, в WS-пакете `refresh >= 1`, `stats=True`, в дампе — часы, заряд устройств, три кнопки плееров, быстрые 4 кнопки, чип «⚡ Быстрый доступ».

---

## 8. Что делать при новых задачах

1. Сначала найти готовое на GitHub (issues/примеры) — только потом писать своё.
2. Править маленькими шагами и проверять после каждого: http → дамп UI → экран.
3. Не трогать чужие/незнакомые файлы без причины, не удалять пользовательские данные.
4. Менял `web/` — повысь версию кэша в `sw.js`; менял код ПК — пересобери `PhoneMonitor.spec`.
5. Секреты — только локально (`.env` / локальный `AGENTS.md`), в публичный репо **никогда**.
6. В конце — короткий отчёт: что сделано, что проверено, что осталось.
