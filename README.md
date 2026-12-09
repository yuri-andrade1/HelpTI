# HelpTI

[![CI — Testes Automatizados](https://github.com/yuri-andrade1/HelpTI/actions/workflows/ci.yml/badge.svg)](https://github.com/yuri-andrade1/HelpTI/actions/workflows/ci.yml)
[![Última Release](https://img.shields.io/github/v/release/yuri-andrade1/HelpTI?color=0078D4&label=download)](https://github.com/yuri-andrade1/HelpTI/releases/latest)
[![Licença MIT](https://img.shields.io/badge/license-MIT-4CC2FF.svg)](LICENSE)
[![Windows 10 / 11](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4?logo=windows)](https://github.com/yuri-andrade1/HelpTI/releases/latest)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)

**HelpTI** é um aplicativo desktop em Python com visual nativo do Windows 11 (Preto & Azul) pensado para **usuários comuns, técnicos e pequenas empresas** resolverem problemas do dia a dia, visualizarem todas as informações da máquina e instalarem programas essenciais com segurança — sem precisar usar terminal nem entender termos técnicos.

---

## Download direto (Windows 10 e 11)

Não precisa instalar Python — baixe o executável pronto e dê dois cliques:

- **[Baixar HelpTI.exe (última versão)](https://github.com/yuri-andrade1/HelpTI/releases/latest/download/HelpTI.exe)**
- Ou acesse a página de lançamentos em **[Releases](https://github.com/yuri-andrade1/HelpTI/releases/latest)**.

> **Nota do Windows SmartScreen:** por ser um projeto open-source sem certificado digital comercial, o Windows pode mostrar *"O Windows protegeu o computador"* na primeira execução. Clique em **Mais informações → Executar assim mesmo**.

---

## Interface

### Central do PC — Saúde, telemetria e solução por sintoma
![Central do PC do HelpTI](docs/screenshots/central_do_pc.jpg)

### Catálogo de Programas — Casa, Escritório/Empresa e pacotes `.json` compartilháveis
![Catálogo de Programas do HelpTI](docs/screenshots/programas.png)

---

## Principais recursos

- **Central do PC:** medidores circulares animados de Saúde, Disco e Memória RAM, botão **Limpar e otimizar** e **Resumo p/ Suporte (WhatsApp)** sem dados pessoais.
- **Solução guiada por sintoma:** botões diretos para *Meu PC está lento*, *Internet não abre sites*, *PC novo ou formatado*, *Impressora travou na fila*, *Windows com erros* e *Checar apps suspeitos*.
- **Meu PC:** ficha técnica completa (CPU, GPU, RAM, todos os discos, bateria, IP local, tempo ligado), **Teste de Internet (Ping)** e gerenciador seguro dos **programas que abrem ao ligar o Windows** (com backup automático para reativar).
- **Programas (33 apps verificados):** pacotes prontos em 1 clique (*Casa*, *Escritório / Empresa*, *Criação e Mídia*, *Suporte / TI*), busca instantânea, atualização geral via `winget` e **exportação/importação de pacotes `.json`** para padronizar máquinas em empresas.
- **Reparos seguros:** Consertar Internet (DNS + IP + Winsock), Reiniciar Barra de Tarefas/Explorador (`explorer.exe`), Destravar Fila de Impressão (`Spooler`), Limpar Cache da Microsoft Store (`wsreset`), Ponto de Restauração do Windows e Reparo de Arquivos (`DISM` + `SFC`).
- **Verificação de ameaças ocultas:** analisa Windows Defender, processos impostores fora de `System32`, mineradores/adwares, scripts PowerShell ofuscados, inicialização e tarefas agendadas fora da Microsoft.
- **Autocorreção (*self-healing*):** restaura configurações corrompidas, rotaciona logs locais e repara automaticamente fontes do `winget` em caso de falha.

---

## Arquitetura e engenharia

```text
assistente_pc/
├── assets/          # Logo oficial (.png e .ico multi-resolução)
├── core/            # Regras de negócio puras (100% desacopladas da UI e testáveis)
│   ├── compat.py        # Detecção de versão do Windows (7/8.1/10/11), 32/64/ARM64 e winget
│   ├── diagnostics.py   # Raio-X de disco/RAM e resumo p/ suporte
│   ├── hardware.py      # Ficha completa da máquina (WMI + Win32 API) e teste de Ping
│   ├── privileges.py    # Verificação e elevação UAC nativa
│   ├── repairs.py       # Limpeza segura, rede, spooler, explorer, restore point, DISM/SFC
│   ├── runner.py        # Executor silencioso com decodificação UTF-16/OEM/UTF-8 e filtro de logs
│   ├── security.py      # Scanner heurístico de processos, startup, tarefas e Defender
│   ├── self_heal.py     # Autocorreção de config, rotação de logs e reparo de fontes winget
│   ├── software.py      # Catálogo de 33 apps, presets e export/import de pacotes .json
│   ├── startup.py       # Gerenciador seguro de inicialização (HKCU Run) com backup
│   └── symptoms.py      # Mapeamento de sintomas humanos para automações
└── ui/              # Interface Windows 11 Fluent (CustomTkinter + Pillow + DWM)
    ├── app.py           # Navegação lateral, lazy loading das 7 abas e filtro instantâneo
    ├── theme.py         # Tokens Preto Carbono & Azul Azure + Segoe Fluent Icons + DWM
    └── widgets.py       # Medidores circulares com gradiente e animação cubic ease-out
tests/               # 44 testes automatizados com pytest (CI no Windows via GitHub Actions)
```

---

## Compatibilidade com versões do Windows

| Versão do Windows | Raio-X, Meu PC, Limpeza e Rede | Reparar Windows | Instalar Programas | Atualizar Tudo (1 clique) |
|---|---|---|---|---|
| **Windows 11 (x64 / ARM64)** | Completo | DISM + SFC | Automático (`winget`) | Completo |
| **Windows 10 (1809+, 32/64 bits)** | Completo | DISM + SFC | Automático (`winget`) ou links oficiais | Completo (com App Installer) |
| **Windows 10 (antigos) / 8.1** | Completo | DISM + SFC | Links oficiais seguros no navegador | Indisponível (sem `winget`) |
| **Windows 7** *(via Python 3.8)* | Completo (sem `wsreset`) | SFC | Links oficiais seguros no navegador | Indisponível (sem `winget`) |

---

## Como executar em modo desenvolvimento

```powershell
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

## Como rodar os testes

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

## Como gerar o executável (`HelpTI.exe`)

```powershell
.\build_exe.ps1
```

---

## Licença

Distribuído sob a licença **MIT**. Veja [LICENSE](LICENSE) para mais informações.
