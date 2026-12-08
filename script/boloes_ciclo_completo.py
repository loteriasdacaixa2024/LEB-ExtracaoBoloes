# -*- coding: utf-8 -*-
"""
Orquestrador [C] — ciclo AUTOMÁTICO pelas cards de #/inicio-bolao.

Fluxo:
  1) Login 1× (Entrar automático após senha)
  2) Abre inicio-bolao e LÊ os cards (modalidade + concurso)
  3) UM SIM — a partir daí o ciclo não pede outra confirmação
  4) Para cada modalidade: Detalhes de todos os bolões da página, grava, próxima página
  5) O site troca de estado sozinho nessa paginação; acabou a lista → próxima modalidade
"""
from __future__ import annotations

import os
import re
import time
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from boloes_cards_inicio import (
    URL_INICIO_BOLAO,
    abrir_lista_do_card,
    ir_para_inicio_bolao,
    listar_cards_modalidades,
    ordenar_cards_por_prioridade,
)
from boloes_checkpoint_ciclo import (
    STATUS_AGUARDANDO,
    STATUS_ANDAMENTO,
    STATUS_CICLO_OK,
    STATUS_CICLO_PAUSA,
    STATUS_CICLO_EXEC,
    STATUS_CONCLUIDO,
    STATUS_ERRO,
    STATUS_PAUSADO,
    STATUS_PENDENTE,
    STATUS_VAZIO,
    atualizar_modalidade,
    atualizar_uf,
    calcular_resumo,
    hidratar_ciclo_com_jsons,
    modalidade_concluida_pelas_ufs,
    novo_ciclo,
    perguntar_retomada_ciclo,
    salvar_ciclo,
    set_operacao,
    ufs_concluidas_da_modalidade,
    STATUS_CICLO_OCORRENCIAS,
)
from boloes_estados import estados_varredura
from boloes_modalidades import (
    FOCO_CICLO_SLUG,
    MODALIDADES_MENU,
    eh_quina_do_ciclo,
    filtrar_cards_so_quina,
    modalidade_por_slug,
)

UNIDADE_LISTA = 'LISTA'
_STATUS_UF_FECHADA = (STATUS_CONCLUIDO, STATUS_VAZIO)
LogFn = Callable[[str], None]


def _siglas_brasil() -> List[str]:
    return [e.sigla for e in estados_varredura('SP')]


def _slots_uf(mod: Dict[str, Any]) -> Dict[str, Any]:
    """UFs reais (AC..TO). Ignora a unidade legada LISTA."""
    out: Dict[str, Any] = {}
    for sigla, slot in (mod.get('ufs') or {}).items():
        chave = str(sigla or '').upper()
        if chave == UNIDADE_LISTA or len(chave) != 2:
            continue
        out[chave] = slot
    return out


def _ufs_fechadas(ciclo: Dict[str, Any], slug: str) -> bool:
    mod = (ciclo.get('modalidades') or {}).get(slug) or {}
    slots = _slots_uf(mod)
    if len(slots) < len(_siglas_brasil()):
        return False
    return all(str(s.get('status') or '') in _STATUS_UF_FECHADA for s in slots.values())


def _contagem_ufs(mod: Dict[str, Any]) -> tuple:
    slots = _slots_uf(mod)
    ok = sum(1 for s in slots.values() if str(s.get('status') or '') in _STATUS_UF_FECHADA)
    n = sum(int(s.get('boloes') or 0) for s in slots.values())
    total = len(_siglas_brasil())
    return ok, total, n


def _barra(pct: float, largura: int = 20) -> str:
    pct = max(0.0, min(100.0, float(pct)))
    cheios = int(round(largura * pct / 100.0))
    return '█' * cheios + '░' * (largura - cheios)


def _ufs_dos_boloes(boloes: list) -> List[str]:
    return sorted({
        str(b.get('uf') or '').upper()
        for b in (boloes or [])
        if str(b.get('uf') or '').strip()
    })


def _boloes_desta_uf(boloes: list, sigla: str) -> List[dict]:
    alvo = (sigla or '').upper()
    out = []
    for b in boloes or []:
        marca = str(b.get('uf_varredura') or '').upper()
        uf = str(b.get('uf') or '').upper()
        if marca == alvo or (not marca and uf == alvo):
            out.append(b)
    return out


def imprimir_painel_ciclo(ciclo: Dict[str, Any], out_fn: LogFn = print, ordem_slugs: Optional[List[str]] = None) -> None:
    res = ciclo.get('resumo') or calcular_resumo(ciclo)
    mods = ciclo.get('modalidades') or {}
    total = len(mods) or 1
    feitos = sum(
        1 for m in mods.values()
        if str(m.get('status') or '') in (STATUS_CONCLUIDO, STATUS_VAZIO, STATUS_ERRO)
    )
    pct = 100.0 * feitos / total

    out_fn('')
    out_fn('=' * 64)
    out_fn('  CICLO — SOMENTE QUINA (cards inicio-bolao)')
    out_fn('  As outras modalidades do site são ignoradas')
    out_fn('  1 JSON da Quina | Detalhes + próxima página até o fim da lista (todos os estados)')
    out_fn('=' * 64)
    out_fn(f'  Status     : {ciclo.get("status")}')
    out_fn(f'  Modalidade : {ciclo.get("modalidade_atual") or "—"}')
    out_fn(f'  UF atual   : {ciclo.get("uf_atual") or "—"}')
    out_fn(f'  Operação   : {ciclo.get("operacao") or "—"}')
    out_fn(f'  Progresso  : {_barra(pct)} {pct:.0f}%  ({feitos}/{total} modalidades)')
    out_fn(f'  Bolões≈    : {res.get("boloes_total", 0)} | Erros: {res.get("erros", 0)}')
    out_fn('-' * 64)
    slugs = list(ordem_slugs) if ordem_slugs else list(mods.keys())
    for slug in slugs:
        if slug not in mods:
            continue
        mod = mods[slug]
        st = str(mod.get('status') or STATUS_AGUARDANDO)
        label = mod.get('label') or slug
        conc = mod.get('concurso') or ''
        ufs_txt = mod.get('ufs_encontradas') or ''
        extra = f'conc {conc}' if conc else 'paginação do site'
        if ufs_txt:
            extra += f' | UFs no JSON: {ufs_txt}'
        out_fn(f'  {label:<28} {st:<14} {extra}')
    out_fn('=' * 64)


def imprimir_resumo_final(ciclo: Dict[str, Any], out_fn: LogFn = print) -> None:
    res = calcular_resumo(ciclo)
    inicio = ciclo.get('inicio') or ''
    fim = ciclo.get('fim') or ''
    out_fn('')
    out_fn('=' * 64)
    out_fn('  EXTRAÇÃO COMPLETA — RESUMO')
    out_fn('=' * 64)
    out_fn(f'  Início : {inicio}')
    out_fn(f'  Fim    : {fim}')
    if inicio and fim:
        try:
            t0 = datetime.strptime(inicio, '%Y-%m-%d %H:%M:%S')
            t1 = datetime.strptime(fim, '%Y-%m-%d %H:%M:%S')
            secs = int((t1 - t0).total_seconds())
            h, rem = divmod(secs, 3600)
            m, s = divmod(rem, 60)
            out_fn(f'  Duração: {h:02d}:{m:02d}:{s:02d}')
        except Exception:
            pass
    out_fn(f'  Modalidades concluídas : {res.get("modalidades_ok")}')
    out_fn(f'  Bolões                 : {res.get("boloes_total")}')
    out_fn(f'  Erros / pendências     : {res.get("erros")} / {res.get("ufs_pendente")}')
    out_fn('=' * 64)


def _slot_uf_novo() -> Dict[str, Any]:
    return {
        'status': STATUS_AGUARDANDO,
        'pagina_atual': 0,
        'total_paginas': 0,
        'boloes': 0,
        'tentativas': 0,
        'erro': '',
        'atualizado_em': '',
    }


def _garantir_unidade_lista(ciclo: Dict[str, Any], slug: str, label: str) -> None:
    """Garante a modalidade e um slot por UF. Não apaga progresso já gravado."""
    mods = ciclo.setdefault('modalidades', {})
    if slug not in mods:
        mods[slug] = {
            'label': label,
            'status': STATUS_AGUARDANDO,
            'concurso': '',
            'arquivo_base': '',
            'ufs': {},
            'ufs_encontradas': '',
            'inicio': '',
            'fim': '',
        }
    else:
        mods[slug]['label'] = label or mods[slug].get('label') or slug
    ufs = mods[slug].setdefault('ufs', {})
    ufs.pop(UNIDADE_LISTA, None)
    for sigla in _siglas_brasil():
        ufs.setdefault(sigla, _slot_uf_novo())


def _mod_de_card(card: dict):
    mod = card.get('mod')
    if mod is not None:
        return mod
    return modalidade_por_slug(str(card.get('slug') or ''))


def _ja_baixada(ciclo: Dict[str, Any], slug: str) -> bool:
    """Modalidade marcada como baixada no checkpoint do ciclo. Não recomeça.

    CONCLUÍDO com só 1 UF (ex.: só SP) NÃO conta — a paginação do site deve
    percorrer todos os estados; reabre no Continuar.
    """
    mod = (ciclo.get('modalidades') or {}).get(slug, {}) or {}
    st = str(mod.get('status') or '')
    if st == STATUS_VAZIO:
        return True
    if st != STATUS_CONCLUIDO:
        return False
    ufs_txt = str(mod.get('ufs_encontradas') or '')
    ufs = [u.strip().upper() for u in ufs_txt.replace(';', ',').split(',') if u.strip()]
    if len(ufs) <= 1:
        return False
    return True


def _ordenar_continuar(cards: List[dict], ciclo: Dict[str, Any]) -> List[dict]:
    """
    Continuar: não põe o Dia de Sorte na frente se ele já foi baixado.
    Primeiro a modalidade do checkpoint que ainda falta; o restante pendente;
    as já baixadas ficam no fim (o loop só as anuncia e pula).
    """
    def feita(card: dict) -> bool:
        return _ja_baixada(ciclo, str(card.get('slug') or ''))

    pendentes = [c for c in cards if not feita(c)]
    feitas = [c for c in cards if feita(c)]
    atual = str(ciclo.get('modalidade_atual') or '')
    if atual and not _ja_baixada(ciclo, atual):
        pendentes = [c for c in pendentes if c.get('slug') == atual] + [
            c for c in pendentes if c.get('slug') != atual
        ]
    return pendentes + feitas


def _perguntar_modalidades_ciclo(cards: List[dict], out_fn: LogFn = print) -> List[dict]:
    """
    Usuário escolhe: TODAS | uma | algumas (números da lista dos cards).
    Enter / T = todas — mantém ordem atual (Dia de Sorte primeiro).
    """
    if not cards:
        return cards
    out_fn('')
    out_fn('=' * 64)
    out_fn('  QUAIS MODALIDADES BAIXAR?')
    out_fn('=' * 64)
    out_fn('  Digite os números separados por vírgula ou espaço.')
    out_fn('  [Enter] ou T = TODAS (Dia de Sorte primeiro — lógica atual)')
    out_fn('  Ex.: 1        → só a 1ª da lista')
    out_fn('  Ex.: 1,4      → Dia de Sorte + Quina (se forem 1 e 4)')
    out_fn('  Ex.: 2 5 8    → três modalidades escolhidas')
    out_fn('-' * 64)
    for i, c in enumerate(cards, start=1):
        especial = ' ★especial' if c.get('especial') else ''
        out_fn(
            f'  [{i}] {c.get("label") or c.get("slug")}'
            f'  conc {c.get("concurso") or "?"}{especial}'
        )
    out_fn('-' * 64)
    try:
        raw = input('  Escolha [Enter=TODAS]: ').strip()
    except EOFError:
        raw = ''
    if not raw or raw.upper() in ('T', 'TODAS', 'ALL', '*'):
        out_fn(f'  >> TODAS ({len(cards)}) — ordem mantida (Dia de Sorte 1º).')
        return list(cards)

    nums: List[int] = []
    for part in re.split(r'[,;\s]+', raw):
        part = part.strip()
        if not part:
            continue
        if part.isdigit():
            nums.append(int(part))
            continue
        # Aceita tecla/slug/nome além do número
        from boloes_modalidades import resolver_modalidade_menu
        mod = resolver_modalidade_menu(part)
        if mod:
            for i, c in enumerate(cards, start=1):
                if c.get('slug') == mod.slug or c.get('parser_slug') == mod.slug:
                    nums.append(i)
                    break
    escolhidos: List[dict] = []
    vistos = set()
    for n in nums:
        if n < 1 or n > len(cards):
            out_fn(f'  [AVISO] Número inválido: {n} (lista tem 1..{len(cards)})')
            continue
        if n in vistos:
            continue
        vistos.add(n)
        escolhidos.append(cards[n - 1])
    if not escolhidos:
        out_fn('  [AVISO] Nenhuma válida — usando TODAS.')
        return list(cards)
    # Se o usuário incluiu Dia de Sorte, ele fica primeiro; senão, ordem da escolha.
    escolhidos = ordenar_cards_por_prioridade(escolhidos)
    nomes = ', '.join(str(c.get('label') or c.get('slug')) for c in escolhidos)
    out_fn(f'  >> Selecionadas ({len(escolhidos)}): {nomes}')
    return escolhidos


def executar_ciclo_completo(
    api,
    *,
    modalidades_slugs: Optional[List[str]] = None,
    out_fn: LogFn = print,
) -> Dict[str, Any]:
    """
    Login 1× → lê o card da Quina → UM SIM → a paginação percorre os estados.
    """
    pasta = api.PASTA_JSON
    # Foco fixo: outras modalidades pedidas por parâmetro são descartadas.
    if modalidades_slugs:
        outras = [
            s.strip().lower() for s in modalidades_slugs
            if s and str(s).strip() and str(s).strip().lower() != FOCO_CICLO_SLUG
        ]
        if outras:
            out_fn(
                '  [CICLO] Pedido ignorado (fora da Quina): '
                + ', '.join(outras)
            )

    # Pergunta C/N — retomada só da Quina, mesmo que o checkpoint tenha outras.
    continuar, ciclo_existente = perguntar_retomada_ciclo(pasta, out_fn=out_fn)

    slugs_escolhidos_ciclo: set = {FOCO_CICLO_SLUG}
    if continuar and ciclo_existente:
        ciclo = ciclo_existente
        ciclo['status'] = STATUS_CICLO_EXEC
        removidas = [
            s for s in list((ciclo.get('modalidades') or {}).keys())
            if not eh_quina_do_ciclo(
                slug=s,
                label=str((ciclo.get('modalidades') or {}).get(s, {}).get('label') or ''),
            )
        ]
        for s in removidas:
            ciclo['modalidades'].pop(s, None)
        if removidas:
            out_fn(
                '  [CICLO] Checkpoint tinha outras modalidades — ficam de fora: '
                + ', '.join(removidas)
            )
        _garantir_unidade_lista(ciclo, FOCO_CICLO_SLUG, 'Quina')
    else:
        out_fn('')
        out_fn('  CICLO — SOMENTE QUINA:')
        out_fn('  — App abre inicio-bolao e usa só o card da Quina')
        out_fn('  — Mega, Lotofácil, Dia de Sorte e as demais ficam de fora')
        out_fn('  — UM SIM: confirma a sessão e já começa a Quina')
        out_fn('  — Em cada página: Detalhes de todos, grava o JSON, próxima página')
        out_fn('  — O site troca de estado na paginação até esgotar a lista')
        out_fn('  — 1 JSON: boloes_{concurso}_quina.json')
        seed = [m for m in MODALIDADES_MENU if m.slug == FOCO_CICLO_SLUG]
        ciclo = novo_ciclo(
            [{'slug': m.slug, 'label': m.label} for m in seed],
            _siglas_brasil(),
        )
        ciclo['modo'] = 'cards-auto'
        ciclo['concurso_inicial'] = ''
        set_operacao(ciclo, operacao='Iniciando')

    hidratar_ciclo_com_jsons(pasta, ciclo, out_fn=out_fn)
    salvar_ciclo(pasta, ciclo)

    if getattr(api, 'driver', None) is None:
        if not api.iniciar_navegador():
            ciclo['status'] = STATUS_CICLO_PAUSA
            set_operacao(ciclo, operacao='Falha ao abrir navegador')
            salvar_ciclo(pasta, ciclo)
            return ciclo

    from boloes_pasta_bds import detectar_lista_boloes_aberta
    lista_inicio = detectar_lista_boloes_aberta(api.driver)
    if lista_inicio and not eh_quina_do_ciclo(
        slug=str(lista_inicio.get('slug') or ''),
        label=str(lista_inicio.get('label') or ''),
        especial=bool(lista_inicio.get('especial')),
    ):
        out_fn(
            f'  [CICLO] Lista aberta é {lista_inicio.get("label") or lista_inicio.get("slug")} '
            f'— fora da Quina. Volta ao hub para abrir só a Quina.'
        )
        lista_inicio = None

    # Continuar com a lista da Quina já aberta: NÃO volta ao hub
    if continuar and lista_inicio and lista_inicio.get('slug'):
        out_fn(
            f'  [CICLO] Continuar: site já em {lista_inicio["label"]} '
            f'conc {lista_inicio.get("concurso") or "?"} — mantém esta lista.'
        )
        cards = []
    else:
        # 1) Hub de cards (Bolões) — ainda SEM extrair
        try:
            if not ir_para_inicio_bolao(api.driver, log_fn=out_fn, espera=3.0):
                api.driver.get(getattr(api, 'URL_BOLOES', URL_INICIO_BOLAO))
                time.sleep(2)
        except Exception:
            pass
        cards = listar_cards_modalidades(api.driver, log_fn=out_fn)

    cards, _fora_cards = filtrar_cards_so_quina(cards)
    if not cards and ciclo.get('modalidades'):
        for slug, m in (ciclo.get('modalidades') or {}).items():
            cards.append({
                'slug': slug,
                'label': m.get('label') or slug,
                'concurso': str(m.get('concurso') or ''),
            })
        if cards:
            out_fn('  [CICLO] Cards do checkpoint (lista já estava aberta ou hub vazio).')
    cards, _fora_chk = filtrar_cards_so_quina(cards)
    # Ordem de prioridade (Dia de Sorte → maior premiação), sem mudar o fluxo
    if cards:
        cards = ordenar_cards_por_prioridade(cards)
    if continuar and cards:
        cards = _ordenar_continuar(cards, ciclo)
    if lista_inicio and lista_inicio.get('slug') and not (
        continuar and _ja_baixada(ciclo, str(lista_inicio.get('slug') or ''))
    ):
        # Continuar: mantém a lista já aberta na frente só se ela ainda não foi baixada
        slug_pri = lista_inicio['slug']
        cards = [c for c in cards if c.get('slug') == slug_pri] + [
            c for c in cards if c.get('slug') != slug_pri
        ]
        if lista_inicio.get('concurso'):
            atualizar_modalidade(ciclo, slug_pri, concurso=str(lista_inicio['concurso']))
    if not cards:
        out_fn('  [CICLO] Card da Quina não encontrado em inicio-bolao.')
        out_fn('  Abra Bolões no Edge (o hub com o card da Quina) e rode [C] de novo.')
        ciclo['status'] = STATUS_CICLO_PAUSA
        set_operacao(ciclo, operacao='Sem cards')
        salvar_ciclo(pasta, ciclo)
        return ciclo

    # Registra o que o site mostrou AGORA (a escolha vem DEPOIS do SIM)
    ordem_slugs: List[str] = []
    for card in cards:
        slug = card['slug']
        label = card['label']
        ordem_slugs.append(slug)
        _garantir_unidade_lista(ciclo, slug, label)
        if card.get('concurso'):
            atualizar_modalidade(ciclo, slug, concurso=str(card['concurso']))

    salvar_ciclo(pasta, ciclo)
    imprimir_painel_ciclo(ciclo, out_fn, ordem_slugs=ordem_slugs)

    # 3) PAUSA — só confirma login/lista; NADA baixa ainda
    api.SESSAO_AUTORIZADA = False
    if continuar and slugs_escolhidos_ciclo:
        out_fn('\n  ⏸⏸⏸  PAUSA — ciclo da Quina em andamento.')
        out_fn('  Digite SIM para continuar a Quina de onde parou.')
        out_fn('  As outras modalidades não entram neste ciclo.')
        out_fn('  Nada será baixado antes do SIM.')
    else:
        out_fn('\n  ⏸⏸⏸  PAUSA — card da Quina detectado.')
        out_fn('  Digite SIM para varrer a lista da Quina (todos os estados).')
        out_fn('  Nada será baixado antes do SIM.')
    if not api.aguardar_site_pronto(modo_ciclo=True):
        ciclo['status'] = STATUS_CICLO_PAUSA
        set_operacao(ciclo, operacao='Sessão/login indisponível no início do ciclo')
        salvar_ciclo(pasta, ciclo)
        return ciclo
    api.SESSAO_AUTORIZADA = False

    from boloes_pasta_bds import detectar_lista_boloes_aberta
    lista_aberta = detectar_lista_boloes_aberta(api.driver)
    if (
        lista_aberta and lista_aberta.get('slug') and continuar
        and eh_quina_do_ciclo(
            slug=str(lista_aberta.get('slug') or ''),
            label=str(lista_aberta.get('label') or ''),
            especial=bool(lista_aberta.get('especial')),
        )
    ):
        out_fn(
            f'  [CICLO] Lista da Quina já aberta '
            f'conc {lista_aberta.get("concurso") or "?"} — segue nesta lista.'
        )
        if lista_aberta.get('concurso'):
            atualizar_modalidade(
                ciclo, FOCO_CICLO_SLUG, concurso=str(lista_aberta['concurso']),
            )

    # Volta ao hub e relê a realidade do site após o SIM
    if not ir_para_inicio_bolao(api.driver, log_fn=out_fn, espera=2.0):
        ciclo['status'] = STATUS_CICLO_PAUSA
        set_operacao(ciclo, operacao='Falha ao reabrir inicio-bolao após SIM')
        salvar_ciclo(pasta, ciclo)
        return ciclo

    cards_pos = listar_cards_modalidades(api.driver, log_fn=out_fn)
    if cards_pos:
        cards = ordenar_cards_por_prioridade(cards_pos)
    cards, fora_pos = filtrar_cards_so_quina(cards)
    if fora_pos:
        out_fn(
            '  [CICLO] Fora da Quina, não entram: '
            + ', '.join(str(c.get('label') or c.get('slug')) for c in fora_pos if isinstance(c, dict))
        )
    if not cards:
        m = (ciclo.get('modalidades') or {}).get(FOCO_CICLO_SLUG) or {}
        if m:
            cards = [{
                'slug': FOCO_CICLO_SLUG,
                'label': m.get('label') or 'Quina',
                'concurso': str(m.get('concurso') or ''),
                'parser_slug': FOCO_CICLO_SLUG,
            }]
    if not cards:
        out_fn('  [CICLO] Card da Quina não encontrado — nada será baixado.')
        ciclo['status'] = STATUS_CICLO_PAUSA
        set_operacao(ciclo, operacao='Sem card da Quina')
        salvar_ciclo(pasta, ciclo)
        return ciclo
    nomes = ', '.join(str(c.get('label') or c.get('slug')) for c in cards)
    out_fn(f'\n  ✔ SIM OK — somente Quina ({nomes}). A lista segue até o último estado.')

    if continuar and cards:
        cards = _ordenar_continuar(cards, ciclo)

    ordem_slugs = []
    for card in cards:
        slug = card['slug']
        label = card['label']
        ordem_slugs.append(slug)
        _garantir_unidade_lista(ciclo, slug, label)
        if card.get('concurso'):
            atualizar_modalidade(ciclo, slug, concurso=str(card['concurso']))
    # Remove do painel o que o usuário NÃO escolheu (não apaga JSONs).
    # No Continuar, a escolha original permanece — card ausente no hub não apaga o ciclo.
    if continuar and slugs_escolhidos_ciclo:
        extras = [
            s for s in list((ciclo.get('modalidades') or {}).keys())
            if s not in slugs_escolhidos_ciclo
        ]
    else:
        extras = [
            s for s in list((ciclo.get('modalidades') or {}).keys())
            if s not in set(ordem_slugs)
        ]
    for s in extras:
        ciclo['modalidades'].pop(s, None)

    salvar_ciclo(pasta, ciclo)
    out_fn('\n  ✔ Seleção OK — inicia extração (Detalhes + próxima página).')
    imprimir_painel_ciclo(ciclo, out_fn, ordem_slugs=ordem_slugs)

    pausado = False
    total = len(cards)
    ordem_cards = list(cards)
    _pos_ciclo = 0
    _segunda_passagem = False
    while not pausado:
        if _pos_ciclo >= len(ordem_cards):
            if _segunda_passagem:
                break
            faltam_cards = []
            for card_f in cards:
                st_f = str(
                    (ciclo.get('modalidades') or {}).get(card_f.get('slug'), {}).get('status') or ''
                )
                if st_f not in (STATUS_CONCLUIDO, STATUS_VAZIO):
                    faltam_cards.append(card_f)
            if not faltam_cards:
                break
            _segunda_passagem = True
            nomes = ', '.join(str(c.get('label') or c.get('slug')) for c in faltam_cards)
            out_fn('')
            out_fn(
                '  [CICLO] Checkpoint — voltando às modalidades que ainda não '
                f'esgotaram a paginação: {nomes}'
            )
            ordem_cards = faltam_cards
            _pos_ciclo = 0
            total = len(ordem_cards)
            continue
        idx = _pos_ciclo + 1
        card = ordem_cards[_pos_ciclo]
        _pos_ciclo += 1
        if pausado:
            break
        mod = _mod_de_card(card)
        if mod is None:
            out_fn(f'  [CICLO] Card sem modalidade: {card!r}')
            continue
        slug = mod.slug
        _garantir_unidade_lista(ciclo, slug, mod.label)
        st_mod = str(ciclo['modalidades'][slug].get('status') or '')
        if _ja_baixada(ciclo, slug):
            out_fn(
                f'  [CHECKPOINT] {mod.label} já baixada ({st_mod}). '
                f'Não abre de novo e não volta para a página 2.'
            )
            continue

        conc_mod = str(card.get('concurso') or ciclo['modalidades'][slug].get('concurso') or '')
        if conc_mod:
            atualizar_modalidade(ciclo, slug, concurso=conc_mod)

        atualizar_modalidade(ciclo, slug, status=STATUS_ANDAMENTO, marcar_inicio=True)
        set_operacao(
            ciclo,
            modalidade=slug,
            uf='',
            operacao=f'Auto card — {mod.label} ({idx}/{total})',
        )
        salvar_ciclo(pasta, ciclo)
        imprimir_painel_ciclo(ciclo, out_fn, ordem_slugs=ordem_slugs)

        out_fn('')
        out_fn('=' * 64)
        out_fn(f'  {idx}/{total} — {mod.label} | conc {conc_mod or "?"} | AUTO')
        from boloes_modalidades import nome_arquivo_sessao
        arq_prev = nome_arquivo_sessao(conc_mod or 'sem-concurso', mod)
        out_fn(f'  Arquivo destino: json-boloes/{arq_prev}.json')
        out_fn('=' * 64)

        # Troca de modalidade: Caixa costuma expirar / Edge cair após longas extrações.
        out_fn('  [SESSÃO] Conferindo Edge/login antes de abrir o card...')
        if not api.garantir_sessao_ciclo(out_fn):
            atualizar_modalidade(ciclo, slug, status=STATUS_PENDENTE)
            set_operacao(ciclo, operacao=f'Checkpoint — sessão ao abrir {mod.label}')
            salvar_ciclo(pasta, ciclo)
            out_fn(
                f'  [SESSÃO] Não recuperou login agora em {mod.label}. '
                f'Fica no checkpoint. Segue para a próxima e volta depois.'
            )
            continue

        ok_lista = False
        try:
            ok_lista = abrir_lista_do_card(
                api.driver,
                label=mod.label,
                concurso=conc_mod,
                slug=slug,
                log_fn=out_fn,
            )
        except Exception as exc_abrir:
            out_fn(f'  [SESSÃO] Erro ao abrir lista: {exc_abrir}')
            if api._erro_indica_janela_morta(exc_abrir) or not api._janela_edge_viva():
                out_fn('  [SESSÃO] Edge morreu ao abrir lista — recuperando e tentando de novo...')
                if api.garantir_sessao_ciclo(out_fn):
                    try:
                        ok_lista = abrir_lista_do_card(
                            api.driver,
                            label=mod.label,
                            concurso=conc_mod,
                            slug=slug,
                            log_fn=out_fn,
                        )
                    except Exception as exc2:
                        out_fn(f'  [SESSÃO] 2ª tentativa falhou: {exc2}')
                        ok_lista = False

        if not ok_lista:
            out_fn(
                f'  [SESSÃO] Lista de {mod.label} não abriu (0 Detalhes / sessão). '
                f'Recuperando login e tentando 1×...'
            )
            if api.garantir_sessao_ciclo(out_fn):
                try:
                    ok_lista = abrir_lista_do_card(
                        api.driver,
                        label=mod.label,
                        concurso=conc_mod,
                        slug=slug,
                        log_fn=out_fn,
                    )
                except Exception as exc_retry:
                    out_fn(f'  [SESSÃO] Retry falhou: {exc_retry}')
                    ok_lista = False

        if ok_lista:
            ciclo['_falhas_hub_seguidas'] = 0

        if not ok_lista:
            falhas_hub = int(ciclo.get('_falhas_hub_seguidas') or 0) + 1
            ciclo['_falhas_hub_seguidas'] = falhas_hub
            # PENDENTE (não ERRO): [C] Continuar reabre estas modalidades.
            # Código de e-mail já pedido e lista vazia = sessão morta. Parar
            # evita repetir as outras modalidades com 0 Detalhes.
            if getattr(api, '_codigo_email_ja_pedido', False):
                atualizar_modalidade(ciclo, slug, status=STATUS_PENDENTE)
                ciclo['status'] = STATUS_CICLO_PAUSA
                set_operacao(
                    ciclo,
                    operacao=f'Pausa — login pendente ao abrir {mod.label}',
                )
                salvar_ciclo(pasta, ciclo)
                out_fn(
                    f'  [CICLO] {mod.label} não abriu (0 Detalhes) e o código de '
                    f'e-mail já foi pedido nesta execução.'
                )
                out_fn(
                    '  [CICLO] PAUSADO. Termine o login no Edge e rode [C] → Continuar.'
                )
                pausado = True
                break
            janela_ok = api._janela_edge_viva()
            atualizar_modalidade(ciclo, slug, status=STATUS_PENDENTE)
            salvar_ciclo(pasta, ciclo)
            if not janela_ok:
                set_operacao(ciclo, operacao=f'Checkpoint — Edge fechou em {mod.label}')
                salvar_ciclo(pasta, ciclo)
                out_fn(
                    f'  [CICLO] Edge fechado — {mod.label} PENDENTE. '
                    f'Relogin na próxima modalidade (não para o ciclo).'
                )
                api.garantir_sessao_ciclo(out_fn)
                continue
            if falhas_hub >= 2:
                ciclo['status'] = STATUS_CICLO_PAUSA
                set_operacao(ciclo, operacao='Pausa — hub sem cards (listas não abrem)')
                salvar_ciclo(pasta, ciclo)
                out_fn(
                    '  [CICLO] Duas modalidades seguidas não abriram a lista. '
                    'O hub está sem os cards.'
                )
                out_fn(
                    '  [CICLO] PAUSADO. Não repete as 9 modalidades vazias. '
                    'Faça login no Edge e rode [C] → Continuar.'
                )
                pausado = True
                break
            out_fn(f'  [CICLO] Não abriu lista de {mod.label} — fica PENDENTE; próxima.')
            continue

        conferida = detectar_lista_boloes_aberta(api.driver)
        if conferida and conferida.get('slug') and conferida['slug'] != slug:
            out_fn(
                f'  [CICLO] Site está em {conferida["label"]}, esperado {mod.label}. '
                f'Não extrai — evitaria gravar no arquivo errado.'
            )
            atualizar_modalidade(ciclo, slug, status=STATUS_PENDENTE)
            salvar_ciclo(pasta, ciclo)
            continue

        from boloes_modalidades import nome_arquivo_sessao
        arq_mod = nome_arquivo_sessao(conc_mod or 'sem-concurso', mod)
        out_fn(
            f'\n  ✔ Lista aberta: {mod.label} conc {conc_mod or "?"}. '
            f'Detalhes de cada bolão da página, grava e vai à próxima.'
        )
        out_fn('  Sem filtro de estado. A paginação do site é que troca a UF.')
        out_fn(f'  Arquivo: json-boloes/{arq_mod}.json')
        api.SESSAO_AUTORIZADA = True
        set_operacao(
            ciclo,
            modalidade=slug,
            uf='',
            operacao=f'Detalhes + próxima página — {mod.label}',
        )
        salvar_ciclo(pasta, ciclo)

        try:
            boloes_final, ab, painel = api._extrair_como_opcao_1(
                mod,
                conc_mod,
                rodada_filtro=idx,
                forcar_pagina_inicial=1,
                sem_popup=True,
            )
        except Exception as exc:
            if api._erro_indica_janela_morta(exc) or not api._janela_edge_viva():
                atualizar_modalidade(ciclo, slug, status=STATUS_PENDENTE)
                set_operacao(ciclo, operacao=f'Checkpoint — Edge caiu em {mod.label}')
                salvar_ciclo(pasta, ciclo)
                out_fn(
                    f'  [SESSÃO] Edge/sessão caiu em {mod.label}. '
                    f'Checkpoint guardado. Relogin e segue para a próxima.'
                )
                api.SESSAO_AUTORIZADA = False
                api.garantir_sessao_ciclo(out_fn)
                continue
            atualizar_modalidade(ciclo, slug, status=STATUS_PENDENTE)
            salvar_ciclo(pasta, ciclo)
            out_fn(f'  [CICLO] Erro em {mod.label}: {exc} — próxima.')
            api.SESSAO_AUTORIZADA = False
            continue

        painel = painel or {}
        if ab:
            atualizar_modalidade(ciclo, slug, arquivo_base=ab)
        conc = painel.get('concurso_alvo') or conc_mod
        if conc:
            atualizar_modalidade(ciclo, slug, concurso=conc)

        paginas = int(painel.get('paginas_processadas') or 0)
        path_json = os.path.join(pasta, f'{(ab or arq_mod)}.json')
        disco = []
        try:
            from boloes_consolidar import carregar_json_boloes
            disco = carregar_json_boloes(path_json)
        except Exception:
            disco = list(boloes_final or [])
        n_boloes = len(disco or boloes_final or [])
        ufs_found = _ufs_dos_boloes(disco or boloes_final)
        if ufs_found:
            ciclo['modalidades'][slug]['ufs_encontradas'] = ', '.join(ufs_found)

        if painel.get('pausado_operador'):
            atualizar_modalidade(ciclo, slug, status=STATUS_PAUSADO)
            ciclo['status'] = STATUS_CICLO_PAUSA
            set_operacao(ciclo, operacao='Pausa — sessão expirada (troca de modalidade)')
            salvar_ciclo(pasta, ciclo)
            out_fn(
                '  [SESSÃO] Não recuperou login/Edge. '
                'Ciclo PAUSADO (PENDENTE). Rode [C] → Continuar após login.'
            )
            pausado = True
            break

        if painel.get('sessao_perdida'):
            atualizar_modalidade(ciclo, slug, status=STATUS_PENDENTE)
            ciclo['status'] = STATUS_CICLO_PAUSA
            set_operacao(ciclo, operacao=f'Pausa — lista não voltou em {mod.label}')
            salvar_ciclo(pasta, ciclo)
            out_fn(
                f'\n  [CICLO] {mod.label} NÃO concluída — a lista não voltou (sessão). '
                f'JSON já gravado fica.'
            )
            out_fn(
                '  [CICLO] PAUSADO. Faça o login no Edge (código do e-mail) '
                'e rode [C] → Continuar.'
            )
            api.SESSAO_AUTORIZADA = False
            pausado = True
            break

        meta_pag = painel.get('paginacao_api') or {}
        pa_api = int(meta_pag.get('pagina_atual') or 0)
        up_api = int(meta_pag.get('ultima_pagina') or 0)
        # Só SP (ou 1 UF) + API ainda com páginas = NÃO concluído (bug antigo encerrava cedo).
        incompleto_ufs = (
            bool(painel.get('chegou_ao_fim') or painel.get('uf_concluida'))
            and len(ufs_found) <= 1
            and up_api > 0
            and pa_api > 0
            and pa_api < up_api
            and not painel.get('fim_lista_confirmado')
        )
        if incompleto_ufs:
            atualizar_modalidade(ciclo, slug, status=STATUS_PENDENTE)
            set_operacao(
                ciclo,
                operacao=(
                    f'Checkpoint — {mod.label} incompleto '
                    f'(UF={",".join(ufs_found) or "?"} API {pa_api}/{up_api})'
                ),
            )
            salvar_ciclo(pasta, ciclo)
            out_fn(
                f'\n  [CICLO] {mod.label} NÃO concluída — só UF '
                f'{", ".join(ufs_found) or "?"} e API ainda em {pa_api}/{up_api}. '
                f'Fica PENDENTE para Continuar paginar todos os estados.'
            )
            api.SESSAO_AUTORIZADA = False
            continue

        if painel.get('uf_concluida') or painel.get('chegou_ao_fim'):
            st = STATUS_VAZIO if (paginas <= 0 and n_boloes <= 0) else STATUS_CONCLUIDO
            atualizar_modalidade(ciclo, slug, status=st, marcar_fim=True)
            out_fn(
                f'\n  [OK] {mod.label} concluída pela paginação '
                f'({n_boloes} bolões | UFs: {", ".join(ufs_found) or "—"}).'
            )
            try:
                if os.path.isfile(path_mod):
                    kb_arq = os.path.getsize(path_mod) / 1024
                    existentes_mod = carregar_json_boloes(path_mod)
                    n_arq = len(existentes_mod)
            except Exception:
                pass
        else:
            atualizar_modalidade(ciclo, slug, status=STATUS_PENDENTE)
            if painel.get('lista_interrompida'):
                set_operacao(
                    ciclo,
                    operacao=f'Checkpoint — {mod.label} lista interrompida (API ainda tem páginas)',
                )
            else:
                set_operacao(ciclo, operacao=f'Checkpoint — {mod.label} pág. {paginas}')
            salvar_ciclo(pasta, ciclo)
            if painel.get('lista_interrompida'):
                out_fn(
                    f'\n  [CICLO] {mod.label} interrompida com a API ainda no meio da lista '
                    f'({n_boloes} bolões). Fica PENDENTE — Continuar retoma a paginação.'
                )
            else:
                out_fn(
                    f'\n  [CICLO] {mod.label} parou na pág. {paginas} '
                    f'({n_boloes} bolões). Checkpoint guardado. '
                    f'Segue para a próxima modalidade e volta nesta depois.'
                )
            api.SESSAO_AUTORIZADA = False
            continue

        salvar_ciclo(pasta, ciclo)
        imprimir_painel_ciclo(ciclo, out_fn, ordem_slugs=ordem_slugs)
        api.SESSAO_AUTORIZADA = False

        # Limpa capturas da modalidade anterior (evita misturar +Milionária etc.)
        try:
            from boloes_api_caixa import limpar_capturas_api
            limpar_capturas_api(api.driver)
        except Exception:
            pass

        # Volta ao hub com sessão viva antes da próxima modalidade
        out_fn('  [SESSÃO] Voltando ao hub / conferindo login para a próxima...')
        if not api.garantir_sessao_ciclo(out_fn):
            set_operacao(ciclo, operacao='Checkpoint — sessão caiu após modalidade')
            salvar_ciclo(pasta, ciclo)
            out_fn(
                '  [SESSÃO] Sessão caiu após a modalidade. '
                'Segue para a próxima (relogin de novo, sem parar o ciclo).'
            )
            continue
        try:
            ir_para_inicio_bolao(api.driver, log_fn=out_fn, espera=2.0)
        except Exception as exc_hub:
            out_fn(f'  [SESSÃO] Aviso ao voltar ao hub: {exc_hub}')
            if api._erro_indica_janela_morta(exc_hub) or not api._janela_edge_viva():
                if not api.garantir_sessao_ciclo(out_fn):
                    set_operacao(ciclo, operacao='Checkpoint — Edge fechou no hub')
                    salvar_ciclo(pasta, ciclo)
                    out_fn('  [SESSÃO] Edge fechou no hub. A próxima modalidade tenta de novo.')
                    continue
                try:
                    ir_para_inicio_bolao(api.driver, log_fn=out_fn, espera=2.0)
                except Exception:
                    pass

    if not pausado:
        todas_ok = True
        for slug in ordem_slugs:
            st = str(ciclo['modalidades'].get(slug, {}).get('status') or '')
            if st != STATUS_CONCLUIDO:
                todas_ok = False
                break
        from boloes_checkpoint_ciclo import agora_iso
        from boloes_relatorio_execucao import gerar_entregaveis_finais
        ciclo['fim'] = agora_iso()
        ciclo['status'] = STATUS_CICLO_OK if todas_ok else STATUS_CICLO_OCORRENCIAS
        set_operacao(ciclo, modalidade='', uf='', operacao='Finalizado')
        salvar_ciclo(pasta, ciclo)
        gerar_entregaveis_finais(pasta, ciclo, ordem_slugs, out_fn=out_fn, pausado=False)
        try:
            from boloes_avisos import avisar_ciclo_finalizado
            avisar_ciclo_finalizado(ciclo.get('status') or '', out_fn=out_fn)
        except Exception:
            pass
    else:
        from boloes_checkpoint_ciclo import agora_iso
        ciclo['fim'] = ''
        set_operacao(ciclo, operacao=ciclo.get('operacao') or 'Pausado — extração incompleta')
        salvar_ciclo(pasta, ciclo)
        out_fn('')
        out_fn('  [CICLO] PAUSADO — extração ainda NÃO terminou.')
        out_fn('  [CICLO] Excel e JSON consolidado NÃO serão gerados agora.')
        out_fn('  [CICLO] Rode [C] de novo: continua a UF atual e só para no último estado.')
        out_fn('  [CICLO] Relatório final sai só depois da última modalidade.')

    return ciclo
