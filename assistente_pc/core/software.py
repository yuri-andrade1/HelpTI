"""Catálogo seguro e instalação/atualização automática de programas via winget (com fallback oficial)."""

from __future__ import annotations

import datetime as dt
import json
import webbrowser
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Sequence

from .compat import find_winget_executable, is_64bit_os
from .runner import CommandResult, LogCallback, run_command_stream
from .self_heal import heal_winget_sources

RunnerFn = Callable[[Sequence[str], LogCallback | None, int | None], CommandResult]
StatusCallback = Callable[[str], None]


@dataclass(frozen=True)
class SoftwareItem:
    """Representa um programa seguro disponível para instalação com 1 clique."""

    winget_id: str
    name: str
    category: str
    description: str
    download_url: str = ""
    recommended: bool = False
    business: bool = False
    source: str = "winget"
    winget_id_32bit: str | None = None

    def resolved_winget_id(self, is_64bit: bool = True) -> str:
        if not is_64bit and self.winget_id_32bit:
            return self.winget_id_32bit
        return self.winget_id


@dataclass(frozen=True)
class SoftwarePreset:
    """Pacote pronto de programas por perfil de uso (Casa, Empresa, Criação, Suporte/TI)."""

    key: str
    label: str
    description: str
    winget_ids: tuple[str, ...]


SOFTWARE_CATALOG: tuple[SoftwareItem, ...] = (
    # Navegadores
    SoftwareItem(
        winget_id="Google.Chrome",
        name="Google Chrome",
        category="Navegadores",
        description="Navegador mais popular e compatível com sistemas web, bancos e sites corporativos.",
        download_url="https://www.google.com/chrome/",
        recommended=True,
        business=True,
    ),
    SoftwareItem(
        winget_id="Mozilla.Firefox",
        name="Mozilla Firefox",
        category="Navegadores",
        description="Navegador leve, rápido e focado em privacidade.",
        download_url="https://www.mozilla.org/pt-BR/firefox/new/",
    ),
    SoftwareItem(
        winget_id="Brave.Brave",
        name="Brave",
        category="Navegadores",
        description="Navegador que já vem com bloqueador de anúncios e rastreadores integrado.",
        download_url="https://brave.com/pt-br/download/",
    ),
    SoftwareItem(
        winget_id="Opera.Opera",
        name="Opera",
        category="Navegadores",
        description="Navegador com barra lateral para mensageiros e economia de bateria.",
        download_url="https://www.opera.com/pt-br/download",
    ),
    # Documentos e Escritório
    SoftwareItem(
        winget_id="Adobe.Acrobat.Reader.64-bit",
        winget_id_32bit="Adobe.Acrobat.Reader.32-bit",
        name="Adobe Acrobat Reader",
        category="Documentos e Escritório",
        description="Padrão mundial para abrir, assinar e imprimir documentos PDF.",
        download_url="https://get.adobe.com/br/reader/",
        recommended=True,
        business=True,
    ),
    SoftwareItem(
        winget_id="Foxit.FoxitReader",
        name="Foxit PDF Reader",
        category="Documentos e Escritório",
        description="Leitor de PDF leve e rápido, muito usado em escritórios.",
        download_url="https://www.foxit.com/pt-br/pdf-reader/",
        business=True,
    ),
    SoftwareItem(
        winget_id="TheDocumentFoundation.LibreOffice",
        name="LibreOffice",
        category="Documentos e Escritório",
        description="Pacote de escritório gratuito compatível com Word, Excel e PowerPoint.",
        download_url="https://pt-br.libreoffice.org/baixe-ja/libreoffice-novo/",
        business=True,
    ),
    SoftwareItem(
        winget_id="ONLYOFFICE.DesktopEditors",
        name="OnlyOffice Desktop",
        category="Documentos e Escritório",
        description="Suíte gratuita com visual moderno e alta compatibilidade com arquivos do Microsoft Office.",
        download_url="https://www.onlyoffice.com/pt/download-desktop.aspx",
        business=True,
    ),
    SoftwareItem(
        winget_id="7zip.7zip",
        name="7-Zip",
        category="Documentos e Escritório",
        description="Abre e compacta arquivos .zip, .rar e .7z sem propagandas ou avisos pagos.",
        download_url="https://www.7-zip.org/download.html",
        recommended=True,
        business=True,
    ),
    SoftwareItem(
        winget_id="RARLab.WinRAR",
        name="WinRAR",
        category="Documentos e Escritório",
        description="Descompactador clássico muito popular para arquivos .rar e .zip.",
        download_url="https://www.win-rar.com/download.html",
    ),
    SoftwareItem(
        winget_id="Notepad++.Notepad++",
        name="Notepad++",
        category="Documentos e Escritório",
        description="Editor de texto rápido e leve com abas, ótimo para notas, XML, CSV e suporte.",
        download_url="https://notepad-plus-plus.org/downloads/",
        business=True,
    ),
    # Empresas e Comunicação
    SoftwareItem(
        winget_id="Microsoft.Teams",
        name="Microsoft Teams",
        category="Empresas e Comunicação",
        description="Reuniões por vídeo, chat corporativo e colaboração em equipe.",
        download_url="https://www.microsoft.com/pt-br/microsoft-teams/download-app",
        business=True,
    ),
    SoftwareItem(
        winget_id="Zoom.Zoom",
        name="Zoom",
        category="Empresas e Comunicação",
        description="Videoconferências, reuniões de trabalho e aulas online.",
        download_url="https://zoom.us/download",
        business=True,
    ),
    SoftwareItem(
        winget_id="SlackTechnologies.Slack",
        name="Slack",
        category="Empresas e Comunicação",
        description="Comunicação organizada por canais para times e empresas.",
        download_url="https://slack.com/intl/pt-br/downloads/windows",
        business=True,
    ),
    SoftwareItem(
        winget_id="9NKSQGP7F2NH",
        name="WhatsApp",
        category="Empresas e Comunicação",
        description="Aplicativo oficial do WhatsApp para Windows (pessoal e atendimento).",
        download_url="https://www.whatsapp.com/download",
        recommended=True,
        source="msstore",
    ),
    SoftwareItem(
        winget_id="Telegram.TelegramDesktop",
        name="Telegram Desktop",
        category="Empresas e Comunicação",
        description="Mensageiro rápido com envio de arquivos grandes na nuvem.",
        download_url="https://desktop.telegram.org/",
    ),
    SoftwareItem(
        winget_id="Discord.Discord",
        name="Discord",
        category="Empresas e Comunicação",
        description="Chat de voz, vídeo e comunidades.",
        download_url="https://discord.com/download",
    ),
    # Acesso Remoto e Suporte
    SoftwareItem(
        winget_id="AnyDesk.AnyDesk",
        name="AnyDesk",
        category="Acesso Remoto e Suporte",
        description="Acesso remoto leve e instantâneo para receber ou prestar suporte técnico.",
        download_url="https://anydesk.com/pt/downloads/windows",
        business=True,
    ),
    SoftwareItem(
        winget_id="TeamViewer.TeamViewer",
        name="TeamViewer",
        category="Acesso Remoto e Suporte",
        description="Ferramenta tradicional de acesso remoto corporativo e suporte a distância.",
        download_url="https://www.teamviewer.com/pt-br/download/windows/",
        business=True,
    ),
    # Nuvem e Backup
    SoftwareItem(
        winget_id="Google.GoogleDrive",
        name="Google Drive",
        category="Nuvem e Backup",
        description="Sincroniza e protege automaticamente seus arquivos e pastas no Google Drive.",
        download_url="https://www.google.com/intl/pt-BR/drive/download/",
        business=True,
    ),
    SoftwareItem(
        winget_id="Dropbox.Dropbox",
        name="Dropbox",
        category="Nuvem e Backup",
        description="Armazenamento em nuvem e compartilhamento fácil de arquivos entre equipes.",
        download_url="https://www.dropbox.com/pt_BR/install",
        business=True,
    ),
    # Vídeo, Áudio e Criação
    SoftwareItem(
        winget_id="VideoLAN.VLC",
        name="VLC Media Player",
        category="Vídeo, Áudio e Criação",
        description="Reprodutor gratuito que abre praticamente qualquer formato de vídeo ou áudio.",
        download_url="https://www.videolan.org/vlc/index.pt_BR.html",
        recommended=True,
    ),
    SoftwareItem(
        winget_id="Spotify.Spotify",
        name="Spotify",
        category="Vídeo, Áudio e Criação",
        description="Aplicativo oficial para ouvir músicas e podcasts no computador.",
        download_url="https://www.spotify.com/br-pt/download/windows/",
    ),
    SoftwareItem(
        winget_id="Canva.Canva",
        name="Canva",
        category="Vídeo, Áudio e Criação",
        description="Criação fácil de apresentações, posts, artes e materiais para negócios.",
        download_url="https://www.canva.com/pt_br/download/windows/",
        business=True,
    ),
    SoftwareItem(
        winget_id="OBSProject.OBSStudio",
        name="OBS Studio",
        category="Vídeo, Áudio e Criação",
        description="Gravação de tela, tutoriais e transmissões ao vivo gratuitas e profissionais.",
        download_url="https://obsproject.com/pt-br/download",
    ),
    SoftwareItem(
        winget_id="GIMP.GIMP.3",
        name="GIMP",
        category="Vídeo, Áudio e Criação",
        description="Editor gratuito de imagens e fotos (alternativa livre ao Photoshop).",
        download_url="https://www.gimp.org/downloads/",
    ),
    SoftwareItem(
        winget_id="Audacity.Audacity",
        name="Audacity",
        category="Vídeo, Áudio e Criação",
        description="Gravador e editor gratuito de áudio para podcasts, aulas e narrações.",
        download_url="https://www.audacityteam.org/download/",
    ),
    # Segurança e Produtividade
    SoftwareItem(
        winget_id="Bitwarden.Bitwarden",
        name="Bitwarden",
        category="Segurança e Produtividade",
        description="Cofre gratuito e seguro para guardar e preencher senhas pessoais ou da empresa.",
        download_url="https://bitwarden.com/download/",
        business=True,
    ),
    SoftwareItem(
        winget_id="KeePassXCTeam.KeePassXC",
        name="KeePassXC",
        category="Segurança e Produtividade",
        description="Gerenciador de senhas 100% offline e gratuito.",
        download_url="https://keepassxc.org/download/",
        business=True,
    ),
    SoftwareItem(
        winget_id="Microsoft.PowerToys",
        name="Microsoft PowerToys",
        category="Segurança e Produtividade",
        description="Conjunto oficial da Microsoft com organizador de janelas, captura de texto e atalhos.",
        download_url="https://learn.microsoft.com/pt-br/windows/powertoys/install",
        business=True,
    ),
    SoftwareItem(
        winget_id="voidtools.Everything",
        name="Everything (Busca Rápida)",
        category="Segurança e Produtividade",
        description="Encontra qualquer arquivo ou pasta no Windows instantaneamente.",
        download_url="https://www.voidtools.com/downloads/",
        business=True,
    ),
    SoftwareItem(
        winget_id="ShareX.ShareX",
        name="ShareX",
        category="Segurança e Produtividade",
        description="Capturas de tela com setas/anotações e gravação rápida em GIF ou vídeo.",
        download_url="https://getsharex.com/",
        business=True,
    ),
    SoftwareItem(
        winget_id="Malwarebytes.Malwarebytes",
        name="Malwarebytes",
        category="Segurança e Produtividade",
        description="Verificação extra sob demanda contra vírus, adwares e programas suspeitos.",
        download_url="https://br.malwarebytes.com/",
    ),
)


SOFTWARE_PRESETS: tuple[SoftwarePreset, ...] = (
    SoftwarePreset(
        key="casa",
        label="Essenciais (Casa)",
        description="Pacote básico para uso pessoal no dia a dia.",
        winget_ids=(
            "Google.Chrome",
            "Adobe.Acrobat.Reader.64-bit",
            "7zip.7zip",
            "VideoLAN.VLC",
            "9NKSQGP7F2NH",
        ),
    ),
    SoftwarePreset(
        key="empresa",
        label="Escritório / Empresa",
        description="Programas essenciais para trabalho, reuniões, PDF e nuvem.",
        winget_ids=(
            "Google.Chrome",
            "Adobe.Acrobat.Reader.64-bit",
            "ONLYOFFICE.DesktopEditors",
            "7zip.7zip",
            "Microsoft.Teams",
            "Zoom.Zoom",
            "Google.GoogleDrive",
            "AnyDesk.AnyDesk",
        ),
    ),
    SoftwarePreset(
        key="criacao",
        label="Criação e Mídia",
        description="Edição, apresentações, gravação de tela e mídia.",
        winget_ids=(
            "VideoLAN.VLC",
            "Canva.Canva",
            "OBSProject.OBSStudio",
            "GIMP.GIMP.3",
            "ShareX.ShareX",
            "Spotify.Spotify",
        ),
    ),
    SoftwarePreset(
        key="suporte",
        label="Suporte / TI",
        description="Ferramentas rápidas para manutenção, acesso remoto e produtividade.",
        winget_ids=(
            "7zip.7zip",
            "Notepad++.Notepad++",
            "AnyDesk.AnyDesk",
            "TeamViewer.TeamViewer",
            "voidtools.Everything",
            "Microsoft.PowerToys",
            "Bitwarden.Bitwarden",
        ),
    ),
)


@dataclass(frozen=True)
class InstallOutcome:
    """Resultado da instalação de um programa individual."""

    item: SoftwareItem
    success: bool
    message: str
    auto_healed: bool = False


def get_catalog_by_category(
    catalog: Iterable[SoftwareItem] = SOFTWARE_CATALOG,
) -> dict[str, list[SoftwareItem]]:
    """Agrupa o catálogo por categoria mantendo a ordem original."""
    grouped: dict[str, list[SoftwareItem]] = {}
    for item in catalog:
        grouped.setdefault(item.category, []).append(item)
    return grouped


def get_preset_by_key(key: str) -> SoftwarePreset | None:
    """Retorna um pacote pronto pelo identificador (casa, empresa, criacao, suporte)."""
    for preset in SOFTWARE_PRESETS:
        if preset.key == key:
            return preset
    return None


def export_software_bundle(
    file_path: str | Path,
    items: Sequence[SoftwareItem],
    bundle_name: str = "Pacote Personalizado",
) -> Path:
    """Salva uma lista de programas em JSON compartilhável (ideal para empresas e técnicos)."""
    dest = Path(file_path)
    payload = {
        "schema": "assistente-do-pc-bundle-v1",
        "name": bundle_name.strip() or "Pacote Personalizado",
        "created_at": dt.datetime.now().isoformat(timespec="seconds"),
        "winget_ids": [item.winget_id for item in items],
    }
    dest.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    return dest


def import_software_bundle(
    file_path: str | Path,
    catalog: Iterable[SoftwareItem] = SOFTWARE_CATALOG,
) -> tuple[str, list[SoftwareItem], list[str]]:
    """Carrega um pacote .json e retorna (nome_do_pacote, itens_validos, ids_desconhecidos)."""
    src = Path(file_path)
    raw = json.loads(src.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or not isinstance(raw.get("winget_ids"), list):
        raise ValueError("Este arquivo não é um pacote válido do Assistente do PC.")

    by_id = {item.winget_id: item for item in catalog}
    matched: list[SoftwareItem] = []
    unknown: list[str] = []
    seen: set[str] = set()

    for pkg_id in raw["winget_ids"]:
        if not isinstance(pkg_id, str) or pkg_id in seen:
            continue
        seen.add(pkg_id)
        if pkg_id in by_id:
            matched.append(by_id[pkg_id])
        else:
            unknown.append(pkg_id)

    name = str(raw.get("name") or src.stem).strip()
    return name, matched, unknown


def build_install_command(
    winget_id: str,
    source: str = "winget",
    winget_exe: str = "winget",
) -> list[str]:
    """Monta o comando silencioso e oficial do winget para instalar um app."""
    cmd = [
        winget_exe,
        "install",
        "--id",
        winget_id,
        "--exact",
        "--silent",
        "--accept-package-agreements",
        "--accept-source-agreements",
    ]
    if source:
        cmd.extend(["--source", source])
    return cmd


def build_upgrade_all_command(winget_exe: str = "winget") -> list[str]:
    """Monta o comando oficial do winget para atualizar todos os programas."""
    return [
        winget_exe,
        "upgrade",
        "--all",
        "--silent",
        "--accept-package-agreements",
        "--accept-source-agreements",
    ]


def open_official_downloads(
    items: Sequence[SoftwareItem],
    opener: Callable[[str], bool] = webbrowser.open,
) -> int:
    """Fallback seguro: abre a página oficial de download de cada programa no navegador."""
    opened = 0
    for item in items:
        if item.download_url:
            opener(item.download_url)
            opened += 1
    return opened


def _is_already_installed(result: CommandResult) -> bool:
    stdout_lower = result.stdout.lower()
    return (
        result.returncode in (-1978335189, -1978335135)
        or "already installed" in stdout_lower
        or "já instalado" in stdout_lower
        or "nenhuma atualização disponível" in stdout_lower
    )


def install_software_list(
    items: Sequence[SoftwareItem],
    on_status: StatusCallback | None = None,
    on_output: LogCallback | None = None,
    runner: RunnerFn = run_command_stream,
    winget_exe: str | None = None,
    is_64bit: bool | None = None,
) -> list[InstallOutcome]:
    """Instala uma lista de programas em sequência, com autocorreção automática do winget em caso de falha."""
    resolved_winget = winget_exe or find_winget_executable() or "winget"
    arch_64 = is_64bit_os() if is_64bit is None else is_64bit

    outcomes: list[InstallOutcome] = []
    total = len(items)
    sources_healed_once = False

    for index, item in enumerate(items, start=1):
        pkg_id = item.resolved_winget_id(is_64bit=arch_64)
        cmd = build_install_command(pkg_id, item.source, winget_exe=resolved_winget)

        if on_status:
            on_status(f"Instalando {item.name} ({index} de {total})...")
        if on_output:
            on_output(f"--- Iniciando instalação: {item.name} ({pkg_id}) ---")

        result = runner(cmd, on_output, 600)
        healed_this_item = False

        if not result.ok and not _is_already_installed(result) and result.returncode != 127 and not sources_healed_once:
            sources_healed_once = True
            if on_status:
                on_status(f"Falha ao instalar {item.name}. Tentando autocorreção do instalador...")
            if heal_winget_sources(on_output=on_output, runner=runner, winget_exe=resolved_winget):
                if on_status:
                    on_status(f"Tentando instalar {item.name} novamente após autocorreção...")
                result = runner(cmd, on_output, 600)
                healed_this_item = result.ok or _is_already_installed(result)

        if result.ok:
            extra = " (após autocorreção automática)" if healed_this_item else ""
            outcomes.append(
                InstallOutcome(
                    item=item,
                    success=True,
                    message=f"{item.name} instalado com sucesso{extra}.",
                    auto_healed=healed_this_item,
                )
            )
        elif _is_already_installed(result):
            outcomes.append(
                InstallOutcome(
                    item=item,
                    success=True,
                    message=f"{item.name} já estava instalado e atualizado.",
                    auto_healed=healed_this_item,
                )
            )
        else:
            outcomes.append(
                InstallOutcome(
                    item=item,
                    success=False,
                    message=f"Não foi possível instalar {item.name}. Você pode baixar pela página oficial.",
                )
            )

    return outcomes


def upgrade_all_software(
    on_status: StatusCallback | None = None,
    on_output: LogCallback | None = None,
    runner: RunnerFn = run_command_stream,
    winget_exe: str | None = None,
) -> tuple[bool, str]:
    """Atualiza todos os programas suportados pelo winget em 1 clique (com autocorreção automática)."""
    resolved_winget = winget_exe or find_winget_executable() or "winget"
    cmd = build_upgrade_all_command(winget_exe=resolved_winget)

    if on_status:
        on_status("Procurando e atualizando seus programas... isso pode levar alguns minutos.")
    if on_output:
        on_output("--- Iniciando atualização geral via winget ---")

    result = runner(cmd, on_output, 1200)

    def _is_upgrade_ok(res: CommandResult) -> bool:
        out = res.stdout.lower()
        return (
            res.ok
            or res.returncode == -1978335189
            or "no installed package found" in out
            or "nenhum pacote instalado" in out
            or "no available upgrade" in out
            or "nenhuma atualização disponível" in out
        )

    if _is_upgrade_ok(result):
        return True, "Pronto! Seus programas foram verificados e estão atualizados."

    if result.returncode == 127:
        return (
            False,
            "O instalador oficial do Windows (winget) não está disponível neste computador.",
        )

    if on_status:
        on_status("Encontramos um problema nas fontes de atualização. Aplicando autocorreção...")
    if heal_winget_sources(on_output=on_output, runner=runner, winget_exe=resolved_winget):
        if on_status:
            on_status("Repetindo a atualização dos programas após autocorreção...")
        retry = runner(cmd, on_output, 1200)
        if _is_upgrade_ok(retry):
            return (
                True,
                "Pronto! O assistente corrigiu as fontes automaticamente e atualizou seus programas.",
            )

    return (
        False,
        "A atualização terminou com alguns avisos (alguns programas podem estar abertos no momento). "
        "Feche outros aplicativos e tente novamente se quiser.",
    )
