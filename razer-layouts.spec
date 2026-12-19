%global debug_package %{nil}

Name:           razer-layouts
Version:        1.2
Release:        0
Summary:        Per-key RGB lighting layouts for Razer keyboards
License:        GPL-3.0-or-later
URL:            https://github.com/thhardesty/razer-layouts
Source0:        %{name}-%{version}.tar.gz
BuildArch:      noarch

# The point of this package: declare the runtime dependencies so zypper protects
# them. python3-PyQt6 and python3-openrazer arrive as somebody else's
# dependencies (Polychromatic's, historically) and are recorded as auto-installed;
# once this package Requires them, no orphan sweep or --clean-deps run can take
# them away without also removing razer-layouts.
Requires:       python3-PyQt6
Requires:       python3-openrazer
Requires:       openrazer-daemon
Recommends:     openrazer-kernel-modules-dkms

%description
Per-key lighting layouts for Razer keyboards exposing a 6x16 LED matrix through
OpenRazer: 29 layouts, a CLI to apply them, and a PyQt6 picker with live previews,
an animation speed slider, mouse colour sync and a system tray icon.

%prep
%setup -q

%build

%install
install -Dm 0755 razer_layouts.py     %{buildroot}%{_bindir}/razer-layouts
install -Dm 0755 razer_layouts_gui.py %{buildroot}%{_bindir}/razer-layouts-gui
install -Dm 0644 packaging/razer-layouts.desktop \
        %{buildroot}%{_datadir}/applications/razer-layouts.desktop
install -Dm 0644 LICENSE %{buildroot}%{_datadir}/licenses/%{name}/LICENSE

%files
%{_bindir}/razer-layouts
%{_bindir}/razer-layouts-gui
%{_datadir}/applications/razer-layouts.desktop
%{_datadir}/licenses/%{name}/LICENSE

%changelog
* Sat Dec 19 2026 Trent Hardesty <140998570+thhardesty@users.noreply.github.com> - 1.2-0
- Add seven static gradient layouts matched to the hexworld wallpaper colour
  schemes: alien, desert, fall, forest, volcanic, winter and winter-variant

* Wed Dec 09 2026 Trent Hardesty <140998570+thhardesty@users.noreply.github.com> - 1.1-0
- Single-instance socket moved to an absolute path in XDG_RUNTIME_DIR: a bare name
  resolves against $TMPDIR, so two processes with different TMPDIR values each
  listened somewhere the other never looked, and both animated the hardware
- Package the app as an RPM so the runtime dependencies are declared, not inferred

* Sat Nov 28 2026 Trent Hardesty <140998570+thhardesty@users.noreply.github.com> - 1.0-0
- Initial package: 22 layouts, CLI, PyQt6 picker, mouse sync
