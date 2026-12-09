"""Testes de compatibilidade entre versões do Windows (7, 8.1, 10, 11) e 32/64 bits."""

from pathlib import Path

from assistente_pc.core.compat import WindowsInfo, detect_windows_name
from assistente_pc.core.repairs import repair_windows_system
from assistente_pc.core.runner import CommandResult
from assistente_pc.core.software import SoftwareItem, open_official_downloads


def test_detect_windows_name_covers_common_versions() -> None:
    assert detect_windows_name(10, 0, 22631) == "Windows 11"
    assert detect_windows_name(10, 0, 22000) == "Windows 11"
    assert detect_windows_name(10, 0, 19045) == "Windows 10"
    assert detect_windows_name(6, 3, 9600) == "Windows 8.1"
    assert detect_windows_name(6, 2, 9200) == "Windows 8"
    assert detect_windows_name(6, 1, 7601) == "Windows 7"


def test_windows_info_feature_flags() -> None:
    win11 = WindowsInfo("Windows 11", 10, 0, 22631, True, "C:\\", Path(r"C:\Windows"), "winget.exe")
    assert win11.supports_winget is True
    assert win11.supports_dism_restorehealth is True
    assert win11.winget_ready is True

    win10_old = WindowsInfo("Windows 10", 10, 0, 15063, False, "D:\\", Path(r"D:\Windows"), None)
    assert win10_old.supports_winget is False
    assert win10_old.supports_dism_restorehealth is True
    assert win10_old.arch_label == "32 bits"

    win7 = WindowsInfo("Windows 7", 6, 1, 7601, True, "C:\\", Path(r"C:\Windows"), None)
    assert win7.supports_winget is False
    assert win7.supports_dism_restorehealth is False


def test_software_item_resolves_32bit_and_fallback_urls() -> None:
    adobe = SoftwareItem(
        winget_id="Adobe.Acrobat.Reader.64-bit",
        winget_id_32bit="Adobe.Acrobat.Reader.32-bit",
        name="Adobe",
        category="Docs",
        description="PDF",
        download_url="https://get.adobe.com/br/reader/",
    )
    assert adobe.resolved_winget_id(is_64bit=True) == "Adobe.Acrobat.Reader.64-bit"
    assert adobe.resolved_winget_id(is_64bit=False) == "Adobe.Acrobat.Reader.32-bit"

    opened_urls: list[str] = []
    count = open_official_downloads([adobe], opener=lambda url: opened_urls.append(url) or True)
    assert count == 1
    assert opened_urls == ["https://get.adobe.com/br/reader/"]


def test_repair_windows_system_skips_dism_on_windows_7() -> None:
    called: list[list[str]] = []

    def fake_runner(cmd, on_output, timeout):
        called.append(list(cmd))
        return CommandResult(list(cmd), 0, "OK", "")

    report = repair_windows_system(
        runner=fake_runner,
        admin_checker=lambda: True,
        supports_dism=False,
    )
    assert report.success is True
    assert called == [["sfc", "/scannow"]]
