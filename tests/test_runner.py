"""Testes para decodificação de console Windows e limpeza de logs."""

from assistente_pc.core.runner import clean_console_line, decode_console_bytes


def test_decode_console_bytes_handles_utf8_utf16_and_oem() -> None:
    assert decode_console_bytes("Atualização concluída".encode("utf-8")) == "Atualização concluída"
    assert decode_console_bytes("Verificação 100%".encode("utf-16-le")) == "Verificação 100%"
    assert "Configura" in decode_console_bytes("Configuração de IP".encode("cp850"))


def test_clean_console_line_strips_ansi_and_spinners() -> None:
    assert clean_console_line("\x1b[32mInstalado com sucesso\x1b[0m") == "Instalado com sucesso"
    assert clean_console_line("   \\   ") == ""
    assert clean_console_line("  █████▒▒▒▒  ") == ""
    assert clean_console_line("Baixando Google Chrome...") == "Baixando Google Chrome..."
