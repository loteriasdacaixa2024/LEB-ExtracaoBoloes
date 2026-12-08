# -*- coding: utf-8 -*-
"""
Cards em #/inicio-bolao — lê modalidade + concurso e abre a lista via
"Compre seu bolão" (ciclo automático [C]).
"""
from __future__ import annotations

import re
import time
from typing import Any, Callable, Dict, List, Optional

from boloes_modalidades import (
    MODALIDADES_MENU,
    TODAS_MODALIDADES,
    filtrar_cards_so_quina,
    _inferir_base_do_titulo,
    _norm_busca,
    modalidade_dinamica_do_site,
    resolver_modalidade_menu,
    slugify_titulo_site,
)

URL_INICIO_BOLAO = (
    'https://www.loteriasonline.caixa.gov.br/silce-web/#/inicio-bolao'
)

LogFn = Callable[[str], None]

# Tutorial "Escolha seu bolão digital" — overlay que tapa os cards.
_JS_FECHAR_TUTORIAL_BOLAO = r"""
function visivel(el) {
  if (!el) return false;
  try {
    var st = window.getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden' || st.opacity === '0') return false;
  } catch (e) {}
  return !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
}
function txt(el) {
  return ((el && (el.innerText || el.textContent)) || '').replace(/\s+/g, ' ').trim();
}
var pagina = txt(document.body).toLowerCase();
if (
  pagina.indexOf('bolão digital') < 0 && pagina.indexOf('bolao digital') < 0
  && pagina.indexOf('pular apresentação') < 0 && pagina.indexOf('pular apresentacao') < 0
  && pagina.indexOf('vamos começar') < 0 && pagina.indexOf('vamos comecar') < 0
) {
  return 'ausente';
}
function marcarCheckbox() {
  var nos = document.querySelectorAll('label, span, div, p, li');
  for (var i = 0; i < nos.length; i++) {
    var t = txt(nos[i]).toLowerCase();
    if (t.indexOf('não exibir este tutorial') < 0 && t.indexOf('nao exibir este tutorial') < 0) continue;
    var inp = nos[i].querySelector('input[type="checkbox"]');
    if (!inp && nos[i].htmlFor) inp = document.getElementById(nos[i].htmlFor);
    if (!inp) {
      var prev = nos[i].previousElementSibling;
      if (prev && prev.tagName === 'INPUT') inp = prev;
      var next = nos[i].nextElementSibling;
      if (!inp && next && next.tagName === 'INPUT') inp = next;
      var pai = nos[i].parentElement;
      if (!inp && pai) inp = pai.querySelector('input[type="checkbox"]');
    }
    if (inp && !inp.checked) {
      try { inp.click(); } catch (e) { inp.checked = true; }
      return true;
    }
    if (inp && inp.checked) return true;
  }
  return false;
}
marcarCheckbox();
var alvos = ['pular apresentação', 'pular apresentacao'];
var btns = document.querySelectorAll('button, a, [role="button"], input[type="button"]');
for (var j = 0; j < btns.length; j++) {
  if (!visivel(btns[j])) continue;
  var lab = txt(btns[j]).toLowerCase();
  for (var k = 0; k < alvos.length; k++) {
    if (lab.indexOf(alvos[k]) >= 0) {
      btns[j].click();
      return 'pulou';
    }
  }
}
return 'visto-sem-botao';
"""


def fechar_tutorial_bolao_digital(driver, log_fn: LogFn = print) -> str:
    """
    Fecha o overlay 'Escolha seu bolão digital':
    marca 'Não exibir este tutorial novamente' e clica 'Pular apresentação'.
    """
    if driver is None:
        return 'ausente'
    ultimo = 'ausente'
    for _ in range(3):
        try:
            ultimo = driver.execute_script(_JS_FECHAR_TUTORIAL_BOLAO) or 'ausente'
        except Exception:
            ultimo = 'erro'
        if ultimo == 'pulou':
            log_fn('  [TUTORIAL] Overlay bolão digital — Pular apresentação + não exibir de novo.')
            time.sleep(1.2)
            return ultimo
        if ultimo == 'ausente':
            return ultimo
        time.sleep(0.6)
    if ultimo == 'visto-sem-botao':
        log_fn('  [TUTORIAL] Overlay visível, mas não achou Pular apresentação — conferir no Edge (SIM).')
    return ultimo

# Sobe no DOM até achar bloco com "concurso NNN" (o card real, não só o botão).
_JS_LISTAR_CARDS = r"""
var out = [];
function visivel(el) {
  if (!el) return false;
  try {
    var st = window.getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden') return false;
  } catch (e) {}
  return !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
}
function textoEl(el) {
  return ((el && (el.innerText || el.textContent)) || '').replace(/\s+/g, ' ').trim();
}
function cardComConcurso(btn) {
  var el = btn;
  var melhor = null;
  for (var i = 0; i < 18 && el; i++) {
    var t = textoEl(el);
    if (t && /concurso\s*\d{2,6}/i.test(t) && t.length >= 25 && t.length < 2500) {
      melhor = el;
      // Continua um pouco — às vezes o card maior tem o nome da modalidade
      if (/mega|quina|lotof|timemania|dia de sorte|super sete|dupla|milion|lotomania/i.test(t)) {
        return el;
      }
    }
    el = el.parentElement;
  }
  return melhor;
}
function ehBotaoCompre(b) {
  var lab = textoEl(b).toLowerCase();
  if (lab.indexOf('compre') >= 0 && lab.indexOf('bol') >= 0) return true;
  var cls = ((b.className || '') + '').toLowerCase();
  if (cls.indexOf('compre-seu-bolao') >= 0) return true;
  return false;
}
var btns = Array.prototype.slice.call(document.querySelectorAll('button, a, [role="button"]'));
var vistos = {};
for (var i = 0; i < btns.length; i++) {
  var b = btns[i];
  if (!visivel(b) || !ehBotaoCompre(b)) continue;
  var card = cardComConcurso(b);
  var texto = textoEl(card);
  if (!texto || !/concurso\s*\d{2,6}/i.test(texto)) continue;
  var m = texto.match(/concurso\s*(\d{2,6})/i);
  var conc = m ? m[1] : '';
  var key = (conc || '') + '|' + texto.slice(0, 60).toLowerCase();
  if (vistos[key]) continue;
  vistos[key] = true;
  out.push({ texto: texto.slice(0, 500), concurso: conc, indice: out.length });
}
// Fallback: blocos com "concurso N" mesmo sem botão classificado
if (out.length === 0) {
  var all = document.querySelectorAll('div, section, article, li, mat-card');
  for (var j = 0; j < all.length; j++) {
    var el2 = all[j];
    if (!visivel(el2)) continue;
    var t2 = textoEl(el2);
    if (!t2 || t2.length < 30 || t2.length > 800) continue;
    if (!/concurso\s*\d{2,6}/i.test(t2)) continue;
    if (t2.toLowerCase().indexOf('compre') < 0) continue;
    var m2 = t2.match(/concurso\s*(\d{2,6})/i);
    var c2 = m2 ? m2[1] : '';
    var k2 = c2 + '|' + t2.slice(0, 60).toLowerCase();
    if (vistos[k2]) continue;
    vistos[k2] = true;
    out.push({ texto: t2.slice(0, 500), concurso: c2, indice: out.length });
  }
}
return out;
"""

_JS_CLICAR_CARD = r"""
var alvoTexto = arguments[0] || '';
var alvoConc = arguments[1] || '';
function visivel(el) {
  if (!el) return false;
  try {
    var st = window.getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden') return false;
  } catch (e) {}
  return !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
}
function textoEl(el) {
  return ((el && (el.innerText || el.textContent)) || '').replace(/\s+/g, ' ').trim();
}
function cardComConcurso(btn) {
  var el = btn;
  var melhor = null;
  for (var i = 0; i < 18 && el; i++) {
    var t = textoEl(el);
    if (t && /concurso\s*\d{2,6}/i.test(t) && t.length >= 25 && t.length < 2500) {
      melhor = el;
      if (/mega|quina|lotof|timemania|dia de sorte|super sete|dupla|milion|lotomania/i.test(t)) {
        return el;
      }
    }
    el = el.parentElement;
  }
  return melhor;
}
function norm(s) {
  return (s || '').toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '');
}
function ehBotaoCompre(b) {
  var lab = textoEl(b).toLowerCase();
  if (lab.indexOf('compre') >= 0 && lab.indexOf('bol') >= 0) return true;
  var cls = ((b.className || '') + '').toLowerCase();
  return cls.indexOf('compre-seu-bolao') >= 0;
}
var alvoN = norm(alvoTexto);
var btns = Array.prototype.slice.call(document.querySelectorAll('button, a, [role="button"]'));
for (var i = 0; i < btns.length; i++) {
  var b = btns[i];
  if (!visivel(b) || !ehBotaoCompre(b)) continue;
  var card = cardComConcurso(b);
  var texto = textoEl(card) || textoEl(b);
  var tn = norm(texto);
  var okNome = !alvoN;
  if (alvoN) {
    if (tn.indexOf(alvoN) >= 0) okNome = true;
    else {
      var partes = alvoN.split(/\s+/).filter(function(p){ return p.length > 3; });
      if (partes.length && partes.every(function(p){ return tn.indexOf(p) >= 0; })) okNome = true;
      // mega-sena / dia-de-sorte etc.
      var slug = alvoN.replace(/[^a-z0-9]+/g, '');
      if (slug && tn.replace(/[^a-z0-9]+/g, '').indexOf(slug) >= 0) okNome = true;
    }
  }
  var okConc = true;
  if (alvoConc) {
    var m = texto.match(/concurso\s*(\d{2,6})/i);
    okConc = !!(m && m[1] === String(alvoConc));
  }
  if (okNome && okConc) {
    try { b.scrollIntoView({block: 'center'}); } catch (e) {}
    b.click();
    return true;
  }
}
// Só concurso
if (alvoConc) {
  for (var j = 0; j < btns.length; j++) {
    var b2 = btns[j];
    if (!visivel(b2) || !ehBotaoCompre(b2)) continue;
    var t2 = textoEl(cardComConcurso(b2));
    var m2 = t2.match(/concurso\s*(\d{2,6})/i);
    if (m2 && m2[1] === String(alvoConc)) {
      try { b2.scrollIntoView({block: 'center'}); } catch (e) {}
      b2.click();
      return true;
    }
  }
}
return false;
"""

_JS_DEBUG_PAGINA = r"""
return {
  url: location.href || '',
  title: document.title || '',
  nCompre: (document.body.innerText || '').toLowerCase().split('compre seu').length - 1,
  nConcurso: (document.body.innerText || '').toLowerCase().split('concurso').length - 1,
  sample: ((document.body.innerText || '').replace(/\s+/g, ' ').trim()).slice(0, 300)
};
"""


def ir_para_inicio_bolao(driver, log_fn: LogFn = print, espera: float = 3.5) -> bool:
    if driver is None:
        return False
    try:
        # Hash SPA: às vezes precisa forçar reload do hash
        cur = ''
        try:
            cur = driver.current_url or ''
        except Exception:
            pass
        if 'inicio-bolao' not in cur:
            driver.get(URL_INICIO_BOLAO)
        else:
            driver.get(URL_INICIO_BOLAO)
        time.sleep(espera)
        # Dispara hashchange se a URL não mudou o conteúdo
        try:
            driver.execute_script(
                "if (location.hash !== '#/inicio-bolao') {"
                "  location.hash = '#/inicio-bolao';"
                "}"
            )
            time.sleep(1.5)
        except Exception:
            pass
        fechar_tutorial_bolao_digital(driver, log_fn=log_fn)
        return True
    except Exception as exc:
        log_fn(f'  [CARDS] Falha ao abrir inicio-bolao: {exc}')
        return False


def _titulo_do_card(texto: str) -> str:
    """Nome da modalidade como aparece no card (antes de 'concurso' / prêmio)."""
    t = re.sub(r'compre\s+seu\s+bol[aã]o', ' ', texto or '', flags=re.I)
    t = re.split(r'concurso\s*\d', t, maxsplit=1, flags=re.I)[0]
    t = re.split(r'R\$\s*\d', t, maxsplit=1, flags=re.I)[0]
    t = re.split(r'pr[eé]mio|estimativa|sorteio', t, maxsplit=1, flags=re.I)[0]
    t = re.sub(r'\s+', ' ', t).strip(' -–—|\t')
    # Se veio tudo numa linha, pega o começo útil
    if len(t) > 80:
        partes = re.split(r'\s{2,}|\n', t)
        t = next((p.strip() for p in partes if len(p.strip()) >= 4), t[:80])
    return t.strip()


def _melhor_modalidade_do_texto(texto: str):
    """
    Resolve o card do SITE para uma modalidade.
    Catálogo conhecido OU modalidade dinâmica (surpresa), sem ignorar o que a Caixa mostrar.
    Ex.: "Quina Friday" não vira Quina — vira quina-friday com parser quina.
    """
    texto = (texto or '').strip()
    if not texto:
        return None
    texto_limpo = re.sub(r'compre\s+seu\s+bol[aã]o', ' ', texto, flags=re.I)
    titulo = _titulo_do_card(texto_limpo) or texto_limpo[:80].strip()
    if not titulo:
        return None

    titulo_norm = _norm_busca(titulo)

    # 1) Match exato / especial do catálogo no título do card
    candidatos = []
    for pedaco in (titulo, texto_limpo):
        mod = resolver_modalidade_menu(pedaco)
        if not mod:
            continue
        lab = _norm_busca(mod.label)
        if lab == titulo_norm or (mod.especial and lab and lab in titulo_norm):
            score = len(mod.label) + (80 if mod.especial else 0)
            candidatos.append((score, mod))
    if candidatos:
        candidatos.sort(key=lambda x: x[0], reverse=True)
        melhor = candidatos[0][1]
        # Título do site é a própria modalidade do catálogo
        if _norm_busca(melhor.label) == titulo_norm or (
            melhor.especial and _norm_busca(melhor.label) in titulo_norm
        ):
            return melhor

    # 2) Base 1–9 contida no título
    base = _inferir_base_do_titulo(titulo)
    if base and _norm_busca(base.label) == titulo_norm:
        return base

    # 3) Surpresa / variante do site (ex.: Quina Friday, Mega da Virada se catálogo falhar)
    if base:
        return modalidade_dinamica_do_site(titulo, base=base)

    # 4) Sem base conhecida: ainda lista o card (parser best-effort)
    # Tenta achar qualquer keyword do catálogo no texto inteiro
    for mod in list(TODAS_MODALIDADES) + list(MODALIDADES_MENU):
        for alvo in (mod.label,) + tuple(mod.keywords):
            na = _norm_busca(str(alvo or ''))
            if na and len(na) >= 5 and na in _norm_busca(texto_limpo):
                return modalidade_dinamica_do_site(titulo, base=mod if not mod.especial else None)

    return modalidade_dinamica_do_site(titulo, base=None)


def _brutos_com_retry(driver, log_fn: LogFn, tentativas: int = 8, intervalo: float = 1.5) -> List[dict]:
    ultimo: List[dict] = []
    for n in range(1, tentativas + 1):
        try:
            ultimo = driver.execute_script(_JS_LISTAR_CARDS) or []
        except Exception as exc:
            log_fn(f'  [CARDS] Erro JS (tentativa {n}): {exc}')
            ultimo = []
        # Só conta cards que tenham "concurso"
        bons = [
            x for x in ultimo
            if isinstance(x, dict) and re.search(r'concurso\s*\d{2,6}', str(x.get('texto') or ''), re.I)
        ]
        if bons:
            return bons
        if n == 1 or n == tentativas:
            try:
                dbg = driver.execute_script(_JS_DEBUG_PAGINA) or {}
                log_fn(
                    f'  [CARDS] Aguardando cards… try {n}/{tentativas} | '
                    f'url={dbg.get("url", "?")} | compre≈{dbg.get("nCompre")} | '
                    f'concurso≈{dbg.get("nConcurso")}'
                )
                if n == tentativas and dbg.get('sample'):
                    log_fn(f'  [CARDS] Amostra página: {str(dbg.get("sample"))[:180]!r}')
            except Exception:
                pass
        time.sleep(intervalo)
    return ultimo if isinstance(ultimo, list) else []


def parse_premio_do_texto_card(texto: str) -> float:
    """
    Extrai o maior valor monetário do texto do card (premiação estimada).
    Aceita formatos BR: R$ 1.500.000,00 | R$ 1.500.000 | 1500000,00
    """
    t = str(texto or '')
    if not t.strip():
        return 0.0
    melhores: List[float] = []
    # R$ 1.234.567,89 ou R$ 1.234.567
    for m in re.finditer(
        r'R\$\s*([\d.]+(?:,\d{1,2})?)',
        t,
        flags=re.I,
    ):
        raw = m.group(1).strip()
        try:
            if ',' in raw:
                inteiro, cent = raw.rsplit(',', 1)
                inteiro = inteiro.replace('.', '')
                val = float(f'{inteiro}.{cent}')
            else:
                val = float(raw.replace('.', ''))
            if val > 0:
                melhores.append(val)
        except ValueError:
            continue
    # Fallback: "prêmio/estimativa ... 1234567"
    if not melhores:
        for m in re.finditer(
            r'(?:pr[eé]mio|estimativa|sorteio)[^\d]{0,40}([\d.]{4,}(?:,\d{1,2})?)',
            t,
            flags=re.I,
        ):
            raw = m.group(1).strip()
            try:
                if ',' in raw:
                    inteiro, cent = raw.rsplit(',', 1)
                    val = float(f'{inteiro.replace(".", "")}.{cent}')
                else:
                    val = float(raw.replace('.', ''))
                if val >= 1000:
                    melhores.append(val)
            except ValueError:
                continue
    return max(melhores) if melhores else 0.0


def _fmt_premio(valor: float) -> str:
    if not valor or valor <= 0:
        return '—'
    # Inteiro em estilo BR
    inteiro = int(round(valor))
    s = f'{inteiro:,}'.replace(',', '.')
    return f'R$ {s}'


def ordenar_cards_por_prioridade(cards: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Prioridade 1: Dia de Sorte (sempre primeiro).
    Prioridade 2+: demais por maior premiação no card (desc).
    """
    if not cards:
        return []
    enriquecidos: List[Dict[str, Any]] = []
    for c in cards:
        cc = dict(c)
        if 'premio_valor' not in cc or cc.get('premio_valor') is None:
            cc['premio_valor'] = parse_premio_do_texto_card(str(cc.get('texto') or ''))
        enriquecidos.append(cc)

    def _chave(c: dict) -> tuple:
        slug = str(c.get('slug') or '')
        if slug == 'dia-de-sorte':
            return (0, 0.0, slug)
        # Demais: maior prêmio primeiro → usar valor negativo
        premio = float(c.get('premio_valor') or 0.0)
        return (1, -premio, slug)

    enriquecidos.sort(key=_chave)
    return enriquecidos


def listar_cards_modalidades(driver, log_fn: LogFn = print) -> List[Dict[str, Any]]:
    """
    Retorna cards reconhecidos: {slug, label, concurso, texto, especial, premio_valor}.
    Ordem: Dia de Sorte → demais por maior premiação no card.
    """
    if driver is None:
        return []

    fechar_tutorial_bolao_digital(driver, log_fn=log_fn)
    brutos = _brutos_com_retry(driver, log_fn)

    por_chave: Dict[str, Dict[str, Any]] = {}
    for item in brutos:
        if not isinstance(item, dict):
            continue
        texto = str(item.get('texto') or '')
        if texto.strip().lower() in ('compre seu bolão', 'compre seu bolao'):
            continue
        conc = re.sub(r'\D', '', str(item.get('concurso') or ''))
        if not conc:
            m = re.search(r'concurso\s*(\d{2,6})', texto, re.I)
            if m:
                conc = m.group(1)
        if not conc:
            log_fn(f'  [CARDS] Sem concurso no card — ignorado: {texto[:80]!r}')
            continue
        mod = _melhor_modalidade_do_texto(texto)
        if not mod:
            titulo = _titulo_do_card(texto) or f'card-{conc}'
            mod = modalidade_dinamica_do_site(titulo, base=None)
            log_fn(f'  [CARDS] Surpresa sem base clara — lista mesmo assim: {mod.label}')
        # Chave = slug do SITE (não mistura Quina Friday com Quina)
        chave = f'{mod.slug}|{conc}'
        prev = por_chave.get(chave)
        if prev and prev.get('especial') and not mod.especial:
            continue
        if prev and prev.get('concurso') and not conc:
            continue
        premio = parse_premio_do_texto_card(texto)
        # Preferir label do catálogo/dinâmico (capitalização correta); site às vezes vem minúsculo
        label_site = mod.label or _titulo_do_card(texto) or mod.slug
        por_chave[chave] = {
            'slug': mod.slug,
            'label': label_site,
            'parser_slug': mod.parser_slug,
            'concurso': conc,
            'texto': texto[:500],
            'especial': bool(mod.especial),
            'premio_valor': premio,
            'mod': mod,
            'origem': 'site',
        }

    # Dedup por slug (mesmo nome, concursos iguais já na chave)
    por_slug: Dict[str, Dict[str, Any]] = {}
    for card in por_chave.values():
        slug = card['slug']
        prev = por_slug.get(slug)
        if not prev:
            por_slug[slug] = card
            continue
        # Preferir especial / maior prêmio / concurso preenchido
        if card.get('especial') and not prev.get('especial'):
            por_slug[slug] = card
        elif (card.get('premio_valor') or 0) > (prev.get('premio_valor') or 0):
            por_slug[slug] = card

    quina, fora = filtrar_cards_so_quina(list(por_slug.values()))
    if fora:
        nomes = ', '.join(str(c.get('label') or c.get('slug') or '?') for c in fora if isinstance(c, dict))
        log_fn(
            f'  [CARDS] Foco somente Quina — {len(fora)} card(s) ignorado(s): {nomes}'
        )
    cards = ordenar_cards_por_prioridade(quina)
    log_fn(f'  [CARDS] {len(cards)} card(s) da Quina no site (as outras modalidades ficam de fora).')
    slugs_fixos = {m.slug for m in MODALIDADES_MENU}
    for i, c in enumerate(cards, start=1):
        pri = '★1' if c['slug'] == 'quina' else f'  {i}'
        tag = ''
        if c.get('especial') and c.get('slug') not in slugs_fixos:
            if c.get('slug') not in {m.slug for m in TODAS_MODALIDADES}:
                tag = '  [surpresa]'
            elif c.get('slug') in {m.slug for m in TODAS_MODALIDADES if m.numero >= 200}:
                tag = '  [catálogo]'
            else:
                tag = '  [especial]'
        elif c.get('especial'):
            tag = '  [especial]'
        log_fn(
            f'    {pri} {c["label"]:<28} conc {c["concurso"] or "?":<6} '
            f'| prêmio {_fmt_premio(float(c.get("premio_valor") or 0))}{tag}'
        )
    return cards


def abrir_lista_do_card(
    driver,
    *,
    label: str,
    concurso: str = '',
    slug: str = '',
    log_fn: LogFn = print,
    timeout_detalhes: float = 25.0,
) -> bool:
    """
    Garante inicio-bolao, clica Compre seu bolão do card e espera botões Detalhes.
    Se a lista desta modalidade JÁ estiver aberta, não volta ao hub.
    """
    if driver is None:
        return False
    try:
        from boloes_pasta_bds import detectar_lista_boloes_aberta
        aberta = detectar_lista_boloes_aberta(driver)
        if aberta and aberta.get('slug') and slug and aberta['slug'] == str(slug).strip().lower():
            log_fn(
                f'  [CARDS] Já na lista de {aberta["label"]} — '
                f'retoma o JSON desta modalidade (não volta ao hub).'
            )
            return True
    except Exception:
        pass
    if not ir_para_inicio_bolao(driver, log_fn=log_fn):
        return False
    fechar_tutorial_bolao_digital(driver, log_fn=log_fn)
    # Garante que os cards carregaram antes do clique
    _brutos_com_retry(driver, log_fn, tentativas=6, intervalo=1.2)

    busca = (label or slug or '').strip()
    aliases = [busca]
    if slug:
        aliases.append(slug.replace('-', ' '))
    if 'independ' in busca.lower() or (slug and 'independ' in slug):
        aliases.extend(['lotofacil da independencia', 'independencia', 'lotofácil da independência'])
    if 'milion' in busca.lower() or (slug and 'milion' in slug):
        aliases.extend(['+milionária', 'milionaria', 'mais milionaria', '+milionaria'])

    clicou = False
    for alias in aliases:
        try:
            ok = driver.execute_script(_JS_CLICAR_CARD, alias, str(concurso or ''))
            if ok:
                clicou = True
                break
        except Exception:
            continue
    if not clicou and concurso:
        try:
            clicou = bool(driver.execute_script(_JS_CLICAR_CARD, '', str(concurso)))
        except Exception:
            clicou = False
    if not clicou:
        log_fn(f'  [CARDS] Não clicou Compre seu bolão: {label} (conc {concurso}).')
        return False

    log_fn(f'  [CARDS] Abriu lista: {label} | concurso {concurso or "?"}')
    time.sleep(2.0)
    fechar_tutorial_bolao_digital(driver, log_fn=log_fn)
    # Garante CSS anti-popup desligado ao abrir lista (não esconde Detalhes).
    try:
        from boloes_api_caixa import _modo_silencioso
        _modo_silencioso(driver, False)
    except Exception:
        pass
    try:
        from boloes_api_caixa import aguardar_detalhes_visiveis
        n = aguardar_detalhes_visiveis(
            driver, minimo=1, timeout=int(timeout_detalhes), log_fn=log_fn,
        )
        if n < 1:
            fechar_tutorial_bolao_digital(driver, log_fn=log_fn)
            log_fn('  [CARDS] Lista abriu, mas 0 Detalhes ainda — aguardando mais 8s...')
            time.sleep(8)
            n = aguardar_detalhes_visiveis(driver, minimo=1, timeout=12, log_fn=log_fn)
        if n < 1:
            # Recarrega a rota da lista / reclica o card uma vez.
            log_fn('  [CARDS] Ainda 0 Detalhes — refresh + reclique no card...')
            try:
                driver.refresh()
                time.sleep(3.0)
            except Exception:
                pass
            if not ir_para_inicio_bolao(driver, log_fn=log_fn):
                return False
            fechar_tutorial_bolao_digital(driver, log_fn=log_fn)
            _brutos_com_retry(driver, log_fn, tentativas=4, intervalo=1.0)
            for alias in aliases:
                try:
                    if driver.execute_script(_JS_CLICAR_CARD, alias, str(concurso or '')):
                        break
                except Exception:
                    continue
            time.sleep(2.5)
            fechar_tutorial_bolao_digital(driver, log_fn=log_fn)
            n = aguardar_detalhes_visiveis(driver, minimo=1, timeout=20, log_fn=log_fn)
        return n >= 1
    except Exception as exc:
        log_fn(f'  [CARDS] Aviso Detalhes: {exc}')
        return True
