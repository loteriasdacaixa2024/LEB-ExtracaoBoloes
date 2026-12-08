# -*- coding: utf-8 -*-
"""
Catálogo híbrido — 9 modalidades Caixa + concursos especiais.

Usado pelo extrator API e popup para menu, faixa de dezenas e parser.
"""

from __future__ import annotations

import json
import os
import re
import unicodedata
from datetime import datetime
from dataclasses import dataclass, field
from typing import Any, Callable, List, Optional

from boloes_extrair_popup import MODALIDADES, ConfigModalidade

# Raiz do projeto (pai de script/) — catálogo persistente de surpresas do site
_DIR_PROJETO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ARQUIVO_CATALOGO_SITE = os.path.join(_DIR_PROJETO, 'catalogo_modalidades_site.json')
LogFn = Callable[[str], None]


@dataclass
class ModalidadeMenu:
    numero: int
    slug: str
    parser_slug: str
    label: str
    extracao: str
    keywords: List[str] = field(default_factory=list)
    especial: bool = False
    base_label: str = ''
    epoca: str = ''
    tecla: str = ''

    @property
    def cfg(self) -> ConfigModalidade:
        return MODALIDADES[self.parser_slug]


# Ciclo automático [C]: só a Quina base (sem Friday, São João nem as outras 8).
FOCO_CICLO_SLUG = 'quina'


def eh_quina_do_ciclo(slug: str = '', label: str = '', especial: bool = False) -> bool:
    """True só para a Quina comum. Variantes e as outras modalidades ficam de fora."""
    if especial:
        return False
    s = (slug or '').strip().lower()
    if s == FOCO_CICLO_SLUG:
        return True
    return _norm_busca(label) == 'quina' and s in ('', FOCO_CICLO_SLUG)


def filtrar_cards_so_quina(cards: list) -> tuple:
    """Separa cards da Quina comum dos demais (outras modalidades e especiais)."""
    quina = []
    fora = []
    for card in cards or []:
        if not isinstance(card, dict):
            fora.append(card)
            continue
        if eh_quina_do_ciclo(
            slug=str(card.get('slug') or ''),
            label=str(card.get('label') or ''),
            especial=bool(card.get('especial')),
        ):
            quina.append(card)
        else:
            fora.append(card)
    return quina, fora


# Menu principal 1–9 (Federal e Loteca fora de escopo)
MODALIDADES_MENU: List[ModalidadeMenu] = [
    ModalidadeMenu(1, 'mega-sena', 'mega-sena', 'Mega-Sena',
                   'dezenas (6–20)', ['mega-sena', 'mega sena']),
    ModalidadeMenu(2, 'quina', 'quina', 'Quina',
                   'dezenas (5–15)', ['quina']),
    ModalidadeMenu(3, 'lotofacil', 'lotofacil', 'Lotofácil',
                   'dezenas (15–20)', ['lotofacil', 'lotofácil']),
    ModalidadeMenu(4, 'lotomania', 'lotomania', 'Lotomania',
                   '50 dezenas (00–99)', ['lotomania']),
    ModalidadeMenu(5, 'timemania', 'timemania', 'Timemania',
                   '10 dezenas + time', ['timemania']),
    ModalidadeMenu(6, 'dia-de-sorte', 'dia-de-sorte', 'Dia de Sorte',
                   'dezenas (7–15) + mês', ['dia de sorte']),
    ModalidadeMenu(7, 'super-sete', 'super-sete', 'Super Sete',
                   'colunas (7×1–3)', ['super sete']),
    ModalidadeMenu(8, 'dupla-sena', 'dupla-sena', 'Dupla Sena',
                   'dezenas (6–15)', ['dupla sena']),
    ModalidadeMenu(9, 'mais-milionaria', 'mais-milionaria', '+Milionária',
                   'dezenas + trevos', ['milionaria', 'milionária', '+milion']),
]

# Concursos especiais oficiais (Caixa) — parser usa a modalidade base
CONCURSOS_ESPECIAIS: List[ModalidadeMenu] = [
    ModalidadeMenu(
        101, 'dupla-pascoa', 'dupla-sena', 'Dupla de Páscoa',
        'dezenas (6–15)', ['dupla de pascoa', 'dupla de páscoa', 'dupla pascoa', 'dsp'],
        especial=True, base_label='Dupla Sena', epoca='Páscoa', tecla='DSP',
    ),
    ModalidadeMenu(
        102, 'quina-sao-joao', 'quina', 'Quina de São João',
        'dezenas (5–15)', ['quina de sao joao', 'quina são joão', 'quina sao joao', 'qsj'],
        especial=True, base_label='Quina', epoca='Junho', tecla='QSJ',
    ),
    ModalidadeMenu(
        103, 'lotofacil-independencia', 'lotofacil', 'Lotofácil da Independência',
        'dezenas (15–20)',
        ['lotofacil da independencia', 'lotofácil da independência', 'independencia', 'lti'],
        especial=True, base_label='Lotofácil', epoca='Setembro', tecla='LTI',
    ),
    ModalidadeMenu(
        104, 'mega-virada', 'mega-sena', 'Mega da Virada',
        'dezenas (6–20)', ['mega da virada', 'mega virada', 'msv'],
        especial=True, base_label='Mega-Sena', epoca='31 de dezembro', tecla='MSV',
    ),
    ModalidadeMenu(
        105, 'mega-30-anos', 'mega-sena', 'Mega Sena 30 Anos',
        'dezenas (6–20)', ['mega sena 30 anos', 'mega 30 anos', '30 anos', 'ms3'],
        especial=True, base_label='Mega-Sena', epoca='Especial', tecla='MS3',
    ),
]

TECLAS_ESPECIAIS = {m.tecla.upper(): m for m in CONCURSOS_ESPECIAIS if m.tecla}

# Códigos oficiais da API Caixa (campo "modalidade" no JSON)
CODIGOS_API_CAIXA: dict[str, str] = {
    'MEGA_SENA': 'mega-sena',
    'MEGASENA': 'mega-sena',
    'QUINA': 'quina',
    'LOTOFACIL': 'lotofacil',
    'LOTOMANIA': 'lotomania',
    'TIMEMANIA': 'timemania',
    'DIA_DE_SORTE': 'dia-de-sorte',
    'DIADESORTE': 'dia-de-sorte',
    'SUPER_SETE': 'super-sete',
    'SUPERSETE': 'super-sete',
    'DUPLA_SENA': 'dupla-sena',
    'DUPLASENA': 'dupla-sena',
    'MAIS_MILIONARIA': 'mais-milionaria',
    'MAISMILIONARIA': 'mais-milionaria',
    '+MILIONARIA': 'mais-milionaria',
}

# Surpresas / especiais vistos no inicio-bolao (persistidos em JSON)
MODALIDADES_SITE: List[ModalidadeMenu] = []

# Lista viva (bases + especiais oficiais + site) — mutável in-place
TODAS_MODALIDADES: List[ModalidadeMenu] = []


def _agora_str() -> str:
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


def _atualizar_todas_modalidades() -> None:
    """Recompõe TODAS_MODALIDADES mantendo a mesma lista (referências externas)."""
    TODAS_MODALIDADES[:] = (
        list(MODALIDADES_MENU) + list(CONCURSOS_ESPECIAIS) + list(MODALIDADES_SITE)
    )


def _slugs_fixos() -> set[str]:
    return {m.slug for m in MODALIDADES_MENU} | {m.slug for m in CONCURSOS_ESPECIAIS}


def _modalidade_de_dict_catalogo(item: dict, numero: int) -> Optional[ModalidadeMenu]:
    if not isinstance(item, dict):
        return None
    slug = (item.get('slug') or '').strip().lower()
    parser = (item.get('parser_slug') or '').strip().lower()
    label = (item.get('label') or slug or '').strip()
    if not slug or not label:
        return None
    if parser not in MODALIDADES:
        base = _inferir_base_do_titulo(label) or modalidade_por_slug_fixo(parser)
        parser = base.parser_slug if base else 'mega-sena'
    base_ref = next((m for m in MODALIDADES_MENU if m.parser_slug == parser), None)
    extracao = (
        item.get('extracao')
        or (base_ref.extracao if base_ref else 'dezenas (API do site)')
    )
    kws = item.get('keywords') or []
    if isinstance(kws, str):
        kws = [kws]
    kws = [str(k).strip() for k in kws if str(k).strip()]
    if not kws:
        kws = [_norm_busca(label)]
    return ModalidadeMenu(
        numero=int(item.get('numero') or numero),
        slug=slug,
        parser_slug=parser,
        label=label,
        extracao=str(extracao),
        keywords=kws,
        especial=True,
        base_label=str(item.get('base_label') or (base_ref.label if base_ref else '')),
        epoca=str(item.get('epoca') or 'Site (auto)'),
        tecla=str(item.get('tecla') or ''),
    )


def modalidade_por_slug_fixo(slug: str) -> Optional[ModalidadeMenu]:
    """Só bases 1–9 + especiais oficiais (sem catálogo site)."""
    s = (slug or '').strip().lower()
    if not s:
        return None
    for mod in list(MODALIDADES_MENU) + list(CONCURSOS_ESPECIAIS):
        if mod.slug == s or mod.parser_slug == s:
            return mod
    return None


def carregar_catalogo_site(path: Optional[str] = None) -> int:
    """Carrega surpresas do JSON para MODALIDADES_SITE. Retorna qtd carregada."""
    global MODALIDADES_SITE
    caminho = path or ARQUIVO_CATALOGO_SITE
    MODALIDADES_SITE = []
    if not os.path.isfile(caminho):
        _atualizar_todas_modalidades()
        return 0
    try:
        with open(caminho, encoding='utf-8') as f:
            data = json.load(f)
    except Exception:
        _atualizar_todas_modalidades()
        return 0
    itens = data.get('modalidades') if isinstance(data, dict) else data
    if not isinstance(itens, list):
        _atualizar_todas_modalidades()
        return 0
    fixos = _slugs_fixos()
    vistos: set[str] = set()
    carregadas: List[ModalidadeMenu] = []
    for i, raw in enumerate(itens):
        mod = _modalidade_de_dict_catalogo(raw if isinstance(raw, dict) else {}, 200 + i)
        if not mod or mod.slug in fixos or mod.slug in vistos:
            continue
        vistos.add(mod.slug)
        carregadas.append(mod)
    MODALIDADES_SITE = carregadas
    _atualizar_todas_modalidades()
    return len(MODALIDADES_SITE)


def _dict_de_modalidade_site(
    mod: ModalidadeMenu,
    concurso: str = '',
    premio: float = 0.0,
    origem: str = 'inicio-bolao',
    visto_em: str = '',
) -> dict:
    return {
        'slug': mod.slug,
        'parser_slug': mod.parser_slug,
        'label': mod.label,
        'base_label': mod.base_label or '',
        'keywords': list(mod.keywords or [_norm_busca(mod.label)]),
        'especial': True,
        'epoca': mod.epoca or 'Site (auto)',
        'tecla': mod.tecla or '',
        'extracao': mod.extracao,
        'numero': mod.numero,
        'origem': origem,
        'visto_em': visto_em or _agora_str(),
        'ultimo_concurso': str(concurso or ''),
        'ultimo_premio': float(premio or 0.0),
    }


def salvar_catalogo_site(path: Optional[str] = None) -> str:
    """Persiste MODALIDADES_SITE no JSON."""
    caminho = path or ARQUIVO_CATALOGO_SITE
    # Preserva metadados (visto_em/concurso) se o arquivo já existir
    antigos: dict[str, dict] = {}
    if os.path.isfile(caminho):
        try:
            with open(caminho, encoding='utf-8') as f:
                data = json.load(f)
            for raw in (data.get('modalidades') if isinstance(data, dict) else []) or []:
                if isinstance(raw, dict) and raw.get('slug'):
                    antigos[str(raw['slug']).lower()] = raw
        except Exception:
            pass
    modalidades = []
    for mod in MODALIDADES_SITE:
        prev = antigos.get(mod.slug, {})
        modalidades.append({
            **_dict_de_modalidade_site(mod),
            'visto_em': prev.get('visto_em') or _agora_str(),
            'ultimo_concurso': prev.get('ultimo_concurso') or '',
            'ultimo_premio': prev.get('ultimo_premio') or 0.0,
            'origem': prev.get('origem') or 'inicio-bolao',
        })
    payload = {
        'atualizado_em': _agora_str(),
        'descricao': (
            'Modalidades especiais/surpresa vistas no inicio-bolao. '
            'Atualizado automaticamente pelo extrator.'
        ),
        'modalidades': modalidades,
    }
    os.makedirs(os.path.dirname(caminho) or '.', exist_ok=True)
    with open(caminho, 'w', encoding='utf-8') as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    return caminho


def registrar_modalidade_no_catalogo(
    mod: ModalidadeMenu,
    concurso: str = '',
    premio: float = 0.0,
    origem: str = 'inicio-bolao',
    log_fn: Optional[LogFn] = None,
) -> bool:
    """
    Inclui modalidade especial/surpresa no catálogo persistente.
    Bases 1–9 e especiais oficiais (QSJ/LTI/…) não entram (já estão no código).
    Retorna True se adicionou ou atualizou.
    """
    if mod is None:
        return False
    slug = (mod.slug or '').strip().lower()
    if not slug or slug in _slugs_fixos():
        return False
    # Só faz sentido se for especial/surpresa (ou variante da base)
    if not mod.especial and slug in {m.slug for m in MODALIDADES_MENU}:
        return False

    log = log_fn or (lambda _m: None)
    agora = _agora_str()
    existente = next((m for m in MODALIDADES_SITE if m.slug == slug), None)
    novo = ModalidadeMenu(
        numero=existente.numero if existente else (200 + len(MODALIDADES_SITE)),
        slug=slug,
        parser_slug=mod.parser_slug or 'mega-sena',
        label=mod.label or slug,
        extracao=mod.extracao or 'dezenas (API do site)',
        keywords=list(mod.keywords or [_norm_busca(mod.label or slug)]),
        especial=True,
        base_label=mod.base_label or '',
        epoca=mod.epoca or 'Site (auto)',
        tecla=mod.tecla or '',
    )
    if existente:
        # Atualiza label/parser se mudou
        idx = MODALIDADES_SITE.index(existente)
        MODALIDADES_SITE[idx] = novo
        _atualizar_todas_modalidades()
        # Atualiza JSON (metadados de vista)
        caminho = ARQUIVO_CATALOGO_SITE
        data = {'modalidades': []}
        if os.path.isfile(caminho):
            try:
                with open(caminho, encoding='utf-8') as f:
                    data = json.load(f) or {}
            except Exception:
                data = {'modalidades': []}
        itens = list(data.get('modalidades') or [])
        achou = False
        for i, raw in enumerate(itens):
            if isinstance(raw, dict) and str(raw.get('slug') or '').lower() == slug:
                itens[i] = {
                    **_dict_de_modalidade_site(novo, concurso, premio, origem, agora),
                    'visto_em': agora,
                    'ultimo_concurso': str(concurso or raw.get('ultimo_concurso') or ''),
                    'ultimo_premio': float(premio or raw.get('ultimo_premio') or 0),
                }
                achou = True
                break
        if not achou:
            itens.append(_dict_de_modalidade_site(novo, concurso, premio, origem, agora))
        data['modalidades'] = itens
        data['atualizado_em'] = agora
        data.setdefault(
            'descricao',
            'Modalidades especiais/surpresa vistas no inicio-bolao. '
            'Atualizado automaticamente pelo extrator.',
        )
        with open(caminho, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return True

    MODALIDADES_SITE.append(novo)
    _atualizar_todas_modalidades()
    # Append no arquivo
    caminho = ARQUIVO_CATALOGO_SITE
    data: dict = {
        'atualizado_em': agora,
        'descricao': (
            'Modalidades especiais/surpresa vistas no inicio-bolao. '
            'Atualizado automaticamente pelo extrator.'
        ),
        'modalidades': [],
    }
    if os.path.isfile(caminho):
        try:
            with open(caminho, encoding='utf-8') as f:
                loaded = json.load(f)
            if isinstance(loaded, dict):
                data = loaded
                data.setdefault('modalidades', [])
        except Exception:
            pass
    itens = [x for x in (data.get('modalidades') or []) if isinstance(x, dict)]
    itens = [x for x in itens if str(x.get('slug') or '').lower() != slug]
    itens.append(_dict_de_modalidade_site(novo, concurso, premio, origem, agora))
    data['modalidades'] = itens
    data['atualizado_em'] = agora
    os.makedirs(os.path.dirname(caminho) or '.', exist_ok=True)
    with open(caminho, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    log(
        f'  [CATÁLOGO] Nova modalidade do site: {novo.label} '
        f'(slug={novo.slug}, parser={novo.parser_slug}) → {os.path.basename(caminho)}'
    )
    return True


def registrar_modalidades_dos_cards(
    cards: List[dict],
    log_fn: Optional[LogFn] = None,
) -> int:
    """
    Ao listar cards do inicio-bolao: grava especiais/surpresas no catálogo.
    Retorna quantas foram adicionadas ou atualizadas.
    """
    log = log_fn or (lambda _m: None)
    if not cards:
        return 0
    n = 0
    for c in cards:
        if not isinstance(c, dict):
            continue
        mod = c.get('mod')
        if mod is None:
            slug = c.get('slug') or ''
            mod = modalidade_por_slug(str(slug)) if slug else None
            if mod is None and slug:
                # Monta a partir do card
                base = None
                ps = c.get('parser_slug')
                if ps:
                    base = next((m for m in MODALIDADES_MENU if m.parser_slug == ps), None)
                mod = modalidade_dinamica_do_site(str(c.get('label') or slug), base=base)
        if mod is None:
            continue
        # Bases oficiais do menu não precisam persistir
        if mod.slug in {m.slug for m in MODALIDADES_MENU}:
            continue
        # Especiais oficiais (MSV, QSJ…) já no código — só surpresas novas
        if mod.slug in {m.slug for m in CONCURSOS_ESPECIAIS}:
            continue
        if registrar_modalidade_no_catalogo(
            mod,
            concurso=str(c.get('concurso') or ''),
            premio=float(c.get('premio_valor') or 0),
            origem='inicio-bolao',
            log_fn=log,
        ):
            n += 1
    if n:
        log(f'  [CATÁLOGO] {n} modalidade(s) especial/surpresa sincronizada(s) com o catálogo.')
    return n


def imprimir_menu_modalidades() -> None:
    print('\n' + '=' * 60)
    print('  MODALIDADE — selecione aqui E no site da Caixa')
    print('=' * 60)
    print(f'\n  {"#":<3} {"Modalidade":<18} O que extrai')
    print('  ' + '-' * 54)
    for mod in MODALIDADES_MENU:
        print(f'  [{mod.numero}] {mod.label:<16} {mod.extracao}')
    print('\n  Concursos especiais (selecione aqui E no site da Caixa):')
    print(f'  {"Tecla":<5} {"Modalidade":<26} {"Base":<14} Epoca')
    print('  ' + '-' * 58)
    for mod in CONCURSOS_ESPECIAIS:
        print(f'  {mod.tecla:<5} {mod.label:<24} {mod.base_label:<14} {mod.epoca}')
    if MODALIDADES_SITE:
        print('\n  Surpresas do site (catálogo automático):')
        for mod in MODALIDADES_SITE:
            print(f'  • {mod.label:<26} parser={mod.parser_slug:<14} {mod.epoca}')
    print('\n  Ex.: 2 | QSJ | quina | Dupla de Pascoa')


def _norm_busca(termo: str) -> str:
    if not termo:
        return ''
    t = unicodedata.normalize('NFD', termo)
    t = ''.join(c for c in t if unicodedata.category(c) != 'Mn')
    t = re.sub(r'[\s_\-]+', ' ', t.lower().strip())
    return re.sub(r'\s+', ' ', t)


def resolver_modalidade_api(termo: str) -> Optional[ModalidadeMenu]:
    """MEGA_SENA, QUINA… — códigos do JSON da API Caixa."""
    raw = (termo or '').strip()
    if not raw:
        return None
    chave = re.sub(r'[\s\-]+', '_', raw.upper())
    chave_compact = re.sub(r'[^A-Z0-9+]', '', raw.upper())
    slug = CODIGOS_API_CAIXA.get(chave) or CODIGOS_API_CAIXA.get(chave_compact)
    if slug:
        return modalidade_por_slug(slug)
    slug_hifen = raw.lower().replace('_', '-')
    mod = modalidade_por_slug(slug_hifen)
    if mod:
        return mod
    return resolver_modalidade_menu(raw)


def resolver_modalidade_menu(termo: str) -> Optional[ModalidadeMenu]:
    termo = (termo or '').strip()
    if not termo:
        return None

    up = termo.upper()
    if up in TECLAS_ESPECIAIS:
        return TECLAS_ESPECIAIS[up]

    if termo.isdigit():
        n = int(termo)
        for mod in TODAS_MODALIDADES:
            if mod.numero == n:
                return mod
        return None

    norm = _norm_busca(termo)
    norm_sub = norm.replace(' ', '')
    candidatos = []
    for mod in TODAS_MODALIDADES:
        for alvo in (mod.label, mod.tecla, mod.slug.replace('-', ' ')) + tuple(mod.keywords):
            if not alvo:
                continue
            na = _norm_busca(str(alvo))
            na_sub = na.replace(' ', '')
            if na and (na == norm or norm in na or na in norm or na_sub == norm_sub):
                is_exact = (na == norm or na_sub == norm_sub)
                candidatos.append((is_exact, len(na), mod))
    if candidatos:
        # Prefere match exato, depois keyword mais longa, depois concurso especial
        candidatos.sort(
            key=lambda x: (x[0], x[1], 1 if getattr(x[2], 'especial', False) else 0),
            reverse=True,
        )
        return candidatos[0][2]
    return None


def ler_modalidade_terminal() -> ModalidadeMenu:
    imprimir_menu_modalidades()
    while True:
        raw = input('\nModalidade [1-9 | DSP QSJ LTI MSV MS3 | nome]: ').strip()
        mod = resolver_modalidade_menu(raw)
        if mod:
            print(f'\n>>> Modalidade: {mod.label}')
            if mod.especial:
                print(f'>>> Tecla: {mod.tecla} | Base: {mod.base_label} | Epoca: {mod.epoca}')
            print(f'>>> Extrai: {mod.extracao}')
            print('>>> Selecione a MESMA modalidade no site da Caixa antes de extrair.')
            return mod
        print('>>> Informe 1–9, tecla (DSP/QSJ/...) ou nome da modalidade.')


def modalidade_por_slug(slug: str) -> Optional[ModalidadeMenu]:
    s = (slug or '').strip().lower()
    if not s:
        return None
    # Garante catálogo site carregado (import parcial / reload)
    if not TODAS_MODALIDADES:
        carregar_catalogo_site()
    # 1) slug exato (lotofacil-independencia / quina-friday do catálogo)
    for mod in TODAS_MODALIDADES:
        if mod.slug == s:
            return mod
    # 2) parser_slug só se não houver especial com esse nome
    for mod in TODAS_MODALIDADES:
        if mod.parser_slug == s and not mod.especial:
            return mod
    for mod in TODAS_MODALIDADES:
        if mod.parser_slug == s:
            return mod
    # 3) card dinâmico ainda não persistido (ex.: quina-friday → parser quina)
    if '-' in s:
        titulo = s.replace('-', ' ')
        base = _inferir_base_do_titulo(titulo)
        if base and s != base.slug and s.startswith(base.slug):
            return modalidade_dinamica_do_site(titulo, base)
    return None


def concurso_para_arquivo(concurso: Any) -> str:
    """Normaliza concurso para nome de arquivo — ex.: 364, 4482."""
    digits = re.sub(r'\D', '', str(concurso or ''))
    return digits or 'sem-concurso'


def slugify_titulo_site(titulo: str) -> str:
    """Slug estável a partir do nome do card no site (ex.: Quina Friday → quina-friday)."""
    n = _norm_busca(titulo or '')
    n = re.sub(r'[^a-z0-9]+', '-', n).strip('-')
    return n or 'modalidade-site'


def modalidade_dinamica_do_site(
    titulo: str,
    base: Optional[ModalidadeMenu] = None,
) -> ModalidadeMenu:
    """
    Modalidade surpresa detectada no inicio-bolao (não precisa estar no catálogo).
    Usa o parser da base (ex.: Quina Friday → parser quina).
    """
    titulo_limpo = re.sub(r'\s+', ' ', (titulo or '').strip())
    # Capitaliza se o site mandar tudo minúsculo ("quina friday" → "Quina Friday")
    if titulo_limpo and titulo_limpo == titulo_limpo.lower():
        titulo_limpo = ' '.join(p.capitalize() for p in titulo_limpo.split())
    slug = slugify_titulo_site(titulo_limpo)
    if base is None:
        base = _inferir_base_do_titulo(titulo_limpo)
    parser = base.parser_slug if base else 'mega-sena'
    extracao = base.extracao if base else 'dezenas (API do site)'
    base_label = base.label if base else ''
    return ModalidadeMenu(
        numero=900,
        slug=slug,
        parser_slug=parser,
        label=titulo_limpo or slug,
        extracao=extracao,
        keywords=[_norm_busca(titulo_limpo)],
        especial=True,
        base_label=base_label,
        epoca='Site (auto)',
        tecla='',
    )


def _inferir_base_do_titulo(titulo: str) -> Optional[ModalidadeMenu]:
    """Acha a modalidade base (1–9) contida no título do card do site."""
    norm = _norm_busca(titulo)
    if not norm:
        return None
    melhores: List[tuple] = []
    for mod in MODALIDADES_MENU:
        for alvo in (mod.label, mod.slug.replace('-', ' ')) + tuple(mod.keywords):
            na = _norm_busca(str(alvo or ''))
            if not na or len(na) < 4:
                continue
            if na == norm or na in norm or norm in na:
                melhores.append((len(na), mod))
                break
    if not melhores:
        return None
    melhores.sort(key=lambda x: x[0], reverse=True)
    return melhores[0][1]


def slug_modalidade_arquivo(mod) -> str:
    """Slug da modalidade no nome do arquivo (ex.: mais-milionaria, quina-sao-joao)."""
    if mod is None:
        return 'boloes'
    return getattr(mod, 'slug', None) or getattr(mod, 'parser_slug', None) or 'boloes'


def nome_arquivo_sessao(concurso: Any, mod) -> str:
    """boloes_{concurso}_{modalidade} — sem extensão."""
    return f'boloes_{concurso_para_arquivo(concurso)}_{slug_modalidade_arquivo(mod)}'


def nome_arquivo_consolidado_padrao(concurso: Any, mod) -> str:
    """boloes_{concurso}_{modalidade}_CONSOLIDADO.json"""
    return f'{nome_arquivo_sessao(concurso, mod)}_CONSOLIDADO.json'


def extrair_concurso_de_boloes(boloes: list) -> str:
    """Concurso mais frequente na lista de bolões."""
    if not boloes:
        return 'sem-concurso'
    from collections import Counter
    vals = [concurso_para_arquivo(b.get('concurso')) for b in boloes if b.get('concurso')]
    if not vals:
        return 'sem-concurso'
    return Counter(vals).most_common(1)[0][0]


def extrair_modalidade_de_boloes(boloes: list) -> Optional[ModalidadeMenu]:
    """Modalidade mais frequente nos bolões extraídos."""
    if not boloes:
        return None
    from collections import Counter
    slugs: list[str] = []
    for b in boloes:
        for chave in ('modalidade_slug', 'modalidade'):
            mod = resolver_modalidade_menu(str(b.get(chave) or ''))
            if mod:
                slugs.append(mod.slug)
                break
    if not slugs:
        return None
    top = Counter(slugs).most_common(1)[0][0]
    return modalidade_por_slug(top)


def hint_filtro_dezenas(mod: ModalidadeMenu) -> str:
    cfg = mod.cfg
    if mod.parser_slug == 'lotomania':
        return '50 fixas (Enter = qualquer)'
    if mod.parser_slug == 'timemania':
        return f'{cfg.min_dez} dez. + time (Enter = qualquer)'
    if mod.parser_slug == 'super-sete':
        return f'colunas / {cfg.min_dez}–{cfg.max_dez} dez. (Enter = qualquer)'
    if mod.parser_slug == 'mais-milionaria':
        return f'{cfg.min_dez}–{cfg.max_dez} dez. + trevos (Enter = qualquer)'
    if mod.parser_slug == 'dia-de-sorte':
        return f'{cfg.min_dez}–{cfg.max_dez} dez. + mês (Enter = qualquer)'
    return f'{cfg.min_dez}–{cfg.max_dez} dez. (Enter = qualquer)'


def dezena_filtro_varredura(
    mod: Optional[ModalidadeMenu],
    override: Optional[int] = None,
) -> Optional[int]:
    """
    Dezenas por aposta no modo automático [1] — qualquer lotérica, varredura por estado/páginas.
    Usa override do terminal se informado; senão o teto usual da modalidade (ex. Quina/QJS 15, Mega 20).
    """
    if override is not None:
        return int(override)
    if not mod:
        return None
    c = mod.cfg
    if c.min_dez == c.max_dez:
        return c.min_dez
    return c.max_dez


def imprimir_tabela_varredura_automatica() -> None:
    """Referência: filtro de dezenas do modo [1] automático por modalidade."""
    print('\n  Modo [1] AUTOMÁTICO — qualquer lotérica | dezenas/aposta por modalidade:')
    print(f'  {"#":<3} {"Modalidade":<22} {"Dez. filtro":<10} Faixa Caixa')
    print('  ' + '-' * 52)
    for mod in MODALIDADES_MENU:
        c = mod.cfg
        dz = dezena_filtro_varredura(mod)
        faixa = f'{c.min_dez}–{c.max_dez}' if c.min_dez != c.max_dez else str(c.min_dez)
        print(f'  [{mod.numero}] {mod.label:<20} {dz or "—":<10} {faixa}')
    for mod in CONCURSOS_ESPECIAIS:
        c = mod.cfg
        dz = dezena_filtro_varredura(mod)
        faixa = f'{c.min_dez}–{c.max_dez}' if c.min_dez != c.max_dez else str(c.min_dez)
        print(f'  {mod.tecla:<4} {mod.label:<20} {dz or "—":<10} {faixa}')
    print('  (No site: modalidade + estado + essa qtd. de dezenas — sem lotérica)')


def menu_para_legacy(mod: ModalidadeMenu):
    return mod


def legacy_para_menu(legacy) -> Optional[ModalidadeMenu]:
    if legacy is None:
        return None
    return resolver_modalidade_menu(getattr(legacy, 'slug', '') or str(getattr(legacy, 'numero', '')))


# Catálogo persistente (surpresas do site) — carrega ao importar o módulo
carregar_catalogo_site()
