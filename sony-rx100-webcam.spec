Name:           sony-rx100-webcam
Version:        0.2.0
Release:        1%{?dist}
Summary:        On-demand USB webcam for the Sony RX100 VII
License:        LicenseRef-Undeclared
URL:            https://github.com/varyagnord/sony-rx100-webcam
Source0:        %{url}/archive/refs/tags/v%{version}.tar.gz#/%{name}-%{version}.tar.gz
BuildArch:      noarch
BuildRequires:  systemd-rpm-macros
BuildRequires:  python3
BuildRequires:  desktop-file-utils
%{?systemd_requires}
Requires:       gphoto2
Requires:       gstreamer1 >= 1.26
Requires:       gstreamer1-plugins-base
Requires:       gstreamer1-plugins-good
Requires:       gstreamer1-plugins-bad-free
Requires:       pipewire-gstreamer
Requires:       pipewire-utils
Requires:       python3-gobject-base
Requires:       python3-pyudev
Requires:       wireplumber

%description
Publishes Sony DSC-RX100M7 live view as a PipeWire camera in a Fedora
desktop session. The camera appears when connected in PC Remote mode.
Opening it in a video application starts USB capture. Closing the last
client releases the camera.

%package v4l2
Summary:        Video4Linux device for the Sony RX100 VII webcam
Requires:       %{name} = %{version}-%{release}
Requires:       akmod-v4l2loopback
Requires:       v4l2loopback >= 0.13
Requires:       v4l2-relayd >= 0.2.0
Requires:       kmod
# Notify.Notification.get_activation_app_launch_context for Wayland.
Requires:       libnotify >= 0.8.7
Requires:       mokutil
Requires:       openssl
Requires:       sudo
Requires:       systemd-udev
%{?systemd_requires}

%description v4l2
Adds a virtual camera for applications that use the Video4Linux interface.
The kernel module and video relay are distributed by RPM Fusion Free.

%prep
%autosetup -n %{name}-%{version}

%build
# Both services use the system Python interpreter.

%install
install -Dpm0755 core/sony-rx100-camera-service %{buildroot}%{_libexecdir}/%{name}/sony-rx100-camera-service
install -Dpm0644 core/sony-rx100-webcam.service %{buildroot}%{_userunitdir}/sony-rx100-webcam.service
install -Dpm0755 v4l2/sony-rx100-v4l2 %{buildroot}%{_libexecdir}/%{name}/sony-rx100-v4l2
install -Dpm0755 v4l2/sony-rx100-secure-boot %{buildroot}%{_bindir}/sony-rx100-secure-boot
install -Dpm0644 v4l2/sony-rx100-secure-boot.1 %{buildroot}%{_mandir}/man1/sony-rx100-secure-boot.1
install -Dpm0644 v4l2/io.github.varyagnord.SonyRx100SecureBoot.desktop %{buildroot}%{_datadir}/applications/io.github.varyagnord.SonyRx100SecureBoot.desktop
install -Dpm0644 v4l2/sony-rx100-v4l2-relay.service %{buildroot}%{_userunitdir}/sony-rx100-v4l2-relay.service
install -Dpm0644 v4l2/sony-rx100-v4l2-node.service %{buildroot}%{_unitdir}/sony-rx100-v4l2-node.service
install -Dpm0644 v4l2/70-sony-rx100-v4l2.rules %{buildroot}%{_udevrulesdir}/70-sony-rx100-v4l2.rules
install -d %{buildroot}%{_userpresetdir} %{buildroot}%{_presetdir}
echo 'enable sony-rx100-webcam.service' > %{buildroot}%{_userpresetdir}/85-sony-rx100-webcam.preset
echo 'enable sony-rx100-v4l2-relay.service' > %{buildroot}%{_userpresetdir}/85-sony-rx100-v4l2.preset
echo 'enable sony-rx100-v4l2-node.service' > %{buildroot}%{_presetdir}/85-sony-rx100-v4l2.preset

%check
python3 -c 'from pathlib import Path; import sys; [compile(Path(p).read_text(), p, "exec") for p in sys.argv[1:]]' core/sony-rx100-camera-service v4l2/sony-rx100-v4l2
python3 -B tests/test_secure_boot.py
desktop-file-validate %{buildroot}%{_datadir}/applications/io.github.varyagnord.SonyRx100SecureBoot.desktop

# Presets cover the next login. Apply the requested operation to enabled
# services in existing graphical sessions as well.
%define start_graphical_unit() %{expand:
if [ -d /run/systemd/system ]; then
    for uid in $(loginctl list-users --no-legend --no-pager | awk '{print $1}'); do
        [ -S "/run/user/$uid/bus" ] || continue
        if systemctl --user -M "$uid@" is-active --quiet graphical-session.target 2>/dev/null; then
            systemctl --user -M "$uid@" daemon-reload || continue
            if systemctl --user -M "$uid@" is-enabled --quiet %1; then
                systemctl --user -M "$uid@" %2 --no-block %1 || :
            fi
        fi
    done
fi}

%post
%systemd_user_post sony-rx100-webcam.service

%preun
%systemd_user_preun sony-rx100-webcam.service

%post v4l2
%systemd_post sony-rx100-v4l2-node.service
%systemd_user_post sony-rx100-v4l2-relay.service

%preun v4l2
%systemd_user_preun sony-rx100-v4l2-relay.service
%systemd_preun sony-rx100-v4l2-node.service

%postun v4l2
%systemd_postun_with_restart sony-rx100-v4l2-node.service
%systemd_user_postun sony-rx100-v4l2-relay.service

%posttrans
%start_graphical_unit sony-rx100-webcam.service start

%posttrans v4l2
%start_graphical_unit sony-rx100-v4l2-relay.service restart
if [ -d /run/systemd/system ]; then
    systemctl daemon-reload || :
    udevadm control --reload || :
    if systemctl is-enabled --quiet sony-rx100-v4l2-node.service; then
        systemctl start --no-block sony-rx100-v4l2-node.service || :
    fi
fi

%files
%license LICENSE
%doc README.md
%dir %{_libexecdir}/%{name}
%{_libexecdir}/%{name}/sony-rx100-camera-service
%{_userunitdir}/sony-rx100-webcam.service
%{_userpresetdir}/85-sony-rx100-webcam.preset

%files v4l2
%doc README.md
%{_bindir}/sony-rx100-secure-boot
%{_mandir}/man1/sony-rx100-secure-boot.1*
%{_datadir}/applications/io.github.varyagnord.SonyRx100SecureBoot.desktop
%{_libexecdir}/%{name}/sony-rx100-v4l2
%{_userunitdir}/sony-rx100-v4l2-relay.service
%{_unitdir}/sony-rx100-v4l2-node.service
%{_udevrulesdir}/70-sony-rx100-v4l2.rules
%{_userpresetdir}/85-sony-rx100-v4l2.preset
%{_presetdir}/85-sony-rx100-v4l2.preset

%changelog
* Fri Dec 04 2026 Varyag Nord <varyagnord@users.noreply.github.com> - 0.2.0-1
- Guide local akmods key enrollment when Secure Boot blocks the V4L2 bridge.

* Fri Dec 04 2026 Varyag Nord <varyagnord@users.noreply.github.com> - 0.1.0-1
- Package the PipeWire camera and optional on-demand Video4Linux bridge.
