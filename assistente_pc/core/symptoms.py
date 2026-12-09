"""Catálogo de solução por sintoma humano ('O que está acontecendo?')."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SymptomItem:
    """Representa um problema descrito como um usuário comum realmente fala."""

    key: str
    icon: str
    title: str
    subtitle: str
    action_id: str


SYMPTOM_CATALOG: tuple[SymptomItem, ...] = (
    SymptomItem(
        key="pc_lento",
        icon="clean",
        title="Meu PC está lento",
        subtitle="Limpa arquivos temporários e libera espaço com segurança.",
        action_id="clean_temp",
    ),
    SymptomItem(
        key="sem_internet",
        icon="network",
        title="Internet não abre sites",
        subtitle="Limpa DNS e renova a conexão com o roteador.",
        action_id="repair_network",
    ),
    SymptomItem(
        key="pc_novo",
        icon="apps",
        title="PC novo ou formatado",
        subtitle="Prepara os programas essenciais para instalar em 1 clique.",
        action_id="preset_casa",
    ),
    SymptomItem(
        key="impressora_travada",
        icon="printer",
        title="Impressora travou na fila",
        subtitle="Limpa documentos presos e reinicia o serviço de impressão.",
        action_id="repair_spooler",
    ),
    SymptomItem(
        key="erros_windows",
        icon="repair",
        title="Windows com erros",
        subtitle="Cria ponto de segurança e repara arquivos corrompidos.",
        action_id="repair_windows",
    ),
)
