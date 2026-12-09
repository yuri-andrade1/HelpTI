# HelpTI

Aplicativo desktop em Python pensado para **usuários comuns e empresas** no Windows resolverem problemas do dia a dia, verem todas as informações da máquina e instalarem programas essenciais com segurança, sem precisar usar terminal nem entender termos técnicos.

## Download direto (Windows 10 e 11)

Não precisa instalar Python — baixe o executável pronto e dê dois cliques:

- **[Baixar HelpTI.exe (última versão)](https://github.com/yuri-andrade1/HelpTI/releases/latest/download/HelpTI.exe)**
- Ou acesse a página completa de lançamentos em **[Releases](https://github.com/yuri-andrade1/HelpTI/releases/latest)**.

> **Aviso do Windows SmartScreen:** por ser um projeto open-source sem certificado digital comercial, o Windows pode mostrar *"O Windows protegeu o computador"* na primeira vez. Clique em **Mais informações → Executar assim mesmo**.

## Compatibilidade com versões do Windows

| Versão do Windows | Raio-X, Limpeza e Rede | Reparar Windows | Instalar Programas | Atualizar Tudo (1 clique) |
|---|---|---|---|---|
| **Windows 11 (64 bits)** | Completo | DISM + SFC | Automático (`winget`) | Completo |
| **Windows 10 (1809+, 32/64 bits)** | Completo | DISM + SFC | Automático (`winget`) ou links oficiais* | Completo (com App Installer) |
| **Windows 10 (builds antigos) / 8.1** | Completo | DISM + SFC | Links oficiais seguros no navegador | Indisponível (sem `winget`) |
| **Windows 7 (via Python 3.8)** | Completo | SFC | Links oficiais seguros no navegador | Indisponível (sem `winget`) |

*\*Se o `winget` ainda não estiver ativo no Windows 10, o aplicativo oferece um botão para abrir o "Instalador de Aplicativo" na Microsoft Store ou abrir diretamente as páginas oficiais de download sem propagandas.*

Também detecta automaticamente:
- Unidade onde o Windows está instalado (ex.: `C:\`, `D:\`) e pasta `%SystemRoot%\Temp`.
- Arquitetura **32 bits vs 64 bits** (escolhendo o pacote compatível automaticamente).
- Executável do `winget` mesmo rodando em **Modo Administrador**.

## Como executar

No Windows (PowerShell), dentro da pasta do projeto:

```powershell
.\.venv\Scripts\python.exe main.py
```

Ou dê dois cliques em `Abrir HelpTI.bat`.

## Como rodar os testes

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

## Como gerar um executável (`.exe`) para distribuir

Basta rodar o script pronto (gera `dist\HelpTI.exe` compatível com Windows 10 e 11 sem precisar instalar Python):

```powershell
.\build_exe.ps1
```

> **Dica para máxima compatibilidade em PCs antigos:** executáveis gerados com Python 3.10–3.14 rodam no Windows 10 e 11 (mais de 97% dos PCs Windows hoje). Se precisar de um `.exe` para Windows 7/8.1 especificamente, gere o build usando Python 3.8.
