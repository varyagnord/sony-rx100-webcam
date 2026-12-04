# Sony RX100 VII как USB-веб-камера на Fedora

Подключите Sony DSC-RX100M7 обычным кабелем Micro USB с передачей данных. В меню камеры выберите **Настройка → USB-соединение → PC Remote**. В графическом сеансе Fedora появится камера **Sony-RX100-VII**. Захват начинается, когда приложение открывает источник, и заканчивается после закрытия последнего клиента. Предпросмотр в OBS тоже использует камеру.

Проверено на Fedora 45 KDE. Исходный USB Live View даёт **1024 × 576**. Служба публикует поток с частотой 30 кадров/с и повторяет кадр, если камера прислала следующий позже. Для звука выберите микрофон компьютера или гарнитуры.

## Установка на Fedora 45

Для OBS и приложений с поддержкой камер PipeWire достаточно одного RPM.

```bash
release=https://github.com/varyagnord/sony-rx100-webcam/releases/download/v0.1.0
sudo dnf install "$release/sony-rx100-webcam-0.1.0-1.fc45.noarch.rpm"
```

В OBS добавьте **Устройство захвата видео (PipeWire)** и выберите **Sony-RX100-VII**. Служба отслеживает USB автоматически при входе в графический сеанс. Если камера была включена до входа, служба также её обнаружит.

### Программы, которым нужен /dev/video

Для этого режима подключите RPM Fusion Free, если репозиторий ещё не включён, и установите оба RPM одной транзакцией. DNF установит модуль ядра и программу передачи видео в V4L2.

```bash
sudo dnf install "https://mirrors.rpmfusion.org/free/fedora/rpmfusion-free-release-$(rpm -E %fedora).noarch.rpm"
release=https://github.com/varyagnord/sony-rx100-webcam/releases/download/v0.1.0
sudo dnf install "$release/sony-rx100-webcam-0.1.0-1.fc45.noarch.rpm" \
                 "$release/sony-rx100-webcam-v4l2-0.1.0-1.fc45.noarch.rpm"
```

При подключении камеры появляется **/dev/sony-rx100-vii**. Это ссылка на выделенный системой **/dev/videoN**. В приложении выбирайте **Sony RX100 VII (V4L2)**. Поток проходит через ту же камеру PipeWire, поэтому два приложения могут использовать одну USB-сессию.

### Если включён Secure Boot

Для V4L2 ядру нужен доверенный модуль `v4l2loopback`. Проверьте состояние подписи и попробуйте загрузить модуль.

```bash
mokutil --sb-state
sudo mokutil --test-key /etc/pki/akmods/certs/public_key.der
sudo modprobe v4l2loopback
```

Если загрузка завершилась сообщением `Key was rejected by service` и вы решили доверять модулям, подписанным локальным ключом akmods, запустите импорт его публичного сертификата. Выберите одноразовый пароль в терминале.

```bash
sudo mokutil --import /etc/pki/akmods/certs/public_key.der
```

При следующей перезагрузке в меню MOK выберите **Enroll MOK → Continue → Yes**, введите пароль и завершите перезагрузку. При ошибке `Module not found` проверьте наличие пакета разработки для текущего ядра и соберите модуль.

```bash
sudo dnf install "kernel-devel-$(uname -r)"
sudo akmods --force --kernels "$(uname -r)" --akmod v4l2loopback
```

Подробности регистрации ключа приведены в `/usr/share/doc/akmods/README.secureboot`. Базовый пакет PipeWire работает с включённым Secure Boot без регистрации ключа.

## Диагностика

```bash
systemctl --user status sony-rx100-webcam.service
wpctl status
journalctl --user -u sony-rx100-webcam.service -b
```

Для V4L2 доступны дополнительные проверки.

```bash
systemctl status sony-rx100-v4l2-node.service
systemctl --user status sony-rx100-v4l2-relay.service
readlink -e /dev/sony-rx100-vii
```

Если Sony появляется в списке, но после выбора остаётся чёрный кадр и в журнале есть `PTP Timeout`, закройте другие программы управления фотоаппаратом и переподключите USB.

## Сборка

На Fedora установите `rpm-build`, `python3` и `systemd-rpm-macros`. В клоне репозитория выполните:

```bash
git archive --prefix=sony-rx100-webcam-0.1.0/ --format=tar.gz \
  -o /tmp/sony-rx100-webcam-0.1.0.tar.gz v0.1.0
rpmbuild -ta /tmp/sony-rx100-webcam-0.1.0.tar.gz
```

Результат включает основной RPM, подпакет V4L2 и исходный RPM. Для удаления используйте `sudo dnf remove sony-rx100-webcam`. DNF также предложит удалить установленный подпакет V4L2.

Модель и режим подключения описаны в [руководстве Sony](https://helpguide.sony.net/dsc/1920/v1/en/contents/TP0001117083.html) и [перечне поддерживаемых камер libgphoto2](https://gphoto.sourceforge.io/proj/libgphoto2/support.php).

Сквозную проверку V4L2 можно повторить командой `./tests/v4l2-vm.sh` на Fedora с KVM, `virtme-ng`, `v4l-utils`, установленными зависимостями обоих пакетов и модулем `v4l2loopback` для запущенного ядра. В гостевой системе тест подключает виртуальное USB-устройство дважды, открывает V4L2-камеру обычным пользователем и проверяет пиксели на выходе.
