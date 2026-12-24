
"""
Script por estacao(s): edite ESTACOES abaixo e rode no Ignition Script
Console. Pra cada estacao da lista, faz tudo em sequencia:

  1. Le todos os presets da estacao pelos tags UDT (Camera/Presets/PresetNNN)
     e salva os CONFIGURADOS num CSV (paper trail do "antes").
  2. Le o Dataset "Opcoes" atual da estacao e decide quais slots (codigos
     PresetNNN) estao livres pra receber os novos cardeais - um slot conta
     como livre se seu UDT correspondente NAO esta configurado (ver regra
     "configurado" abaixo) E a linha correspondente no Opcoes (se existir)
     tambem esta vazia/sem nome. Precisa de slots livres suficientes pra
     PRESETS_A_ADICIONAR; se nao tiver, ABORTA sem escrever nada (so pra
     ESSA estacao - as outras da lista continuam).
  3. Reconstroi o Dataset "Opcoes" inteiro (todos os presets configurados,
     lidos do UDT, MAIS os novos cardeais nos slots livres escolhidos) e
     escreve tudo de uma vez com um unico system.tag.writeBlocking.
  4. Exporta um CSV de detalhe com o conteudo final do Opcoes pos-escrita.

⚠️ ESTE SCRIPT SO ESCREVE NO DATASET "Opcoes" - NUNCA nos tags UDT
Camera/Presets/PresetNNN. Essa e a mudanca central da reformulacao
(2026-08-31): rodar um sync que escreve no Opcoes a partir do UDT nunca foi
o problema em si - o problema (ver historico abaixo) e que uma versao
anterior deste fluxo tambem ESCREVIA no caminho UDT, e depois de passar por
um sync anterior, essa instancia UDT tinha virado um REFERENCE TAG apontando
pro Opcoes, fazendo escritas diretas no UDT validarem contra a coluna do
dataset (range errado) em vez do range nativo do UDT - Bad_OutOfRange mesmo
em valores fisicamente validos (confirmado 2026-08-30, STB-004,
Preset004/005). Como este script NUNCA escreve no UDT, esse mecanismo fica
estruturalmente impossivel de acontecer a partir daqui - nao e so
disciplina, o caminho de codigo que causava o problema nao existe mais.
Detalhes completos: project_camera_north_calibration_routine na memoria.
Versao anterior (escrevia no UDT) preservada em legacy/camera_estacao.py
so como referencia historica - nao use.

Escala: pan/tilt/zoom no Dataset Opcoes vao em graus/x convertidos (nao
bruto x10) - ver conversao em pan_tilt_zoom_opcoes() abaixo.

⚠️ ANTES DE RODAR: releia os presets AO VIVO (checar_presets.py) e confira
o estado atual da camera - um dump colado numa conversa anterior pode estar
desatualizado se a camera foi reconfigurada depois.
"""

import os
import system


# ---------------------------------------------------------------------------
# CONFIG - edite isto antes de rodar
# ---------------------------------------------------------------------------

REDE_CFG_POR_REDE = {
    "STA": {
        "provider": "example_provider",
        "base": "Sites/RegionA/Stations",
    },
    "STB": {
        "provider": "example_provider",
        "base": "Sites/RegionB/Stations",
    },
}

# Uma entrada por estacao: (codigo, rede, presets_a_adicionar). presets e
# uma lista de (nome, azimute_graus, elevacao_graus, zoom_x) - valores em
# graus/x puros (nao bruto x10). offsetNorte ja calibrado e salvo no
# Console de Imagens antes de rodar este script pra cada estacao - ver
# project_camera_north_calibration_routine na memoria pra rotina completa.
#
# IMPORTANTE: SEMPRE perguntar ao usuario se ele quer adicionar algum preset
# alem dos 4 cardeais padrao ANTES de rodar o script pra uma estacao nova -
# nao presumir que so N/L/S/O basta.
ESTACOES = [
    # ("STA-00002", "STA", [
    #     ("Norte", 171.3, 0, 1),
    #     ("Leste", 261.3, 0, 1),
    #     ("Sul", 351.3, 0, 1),
    #     ("Oeste", 81.3, 0, 1),
    # ]),
]

PROPS_PRESET = ["Nome", "Ativo", "Azimute", "Elevacao", "Zoom Absoluto"]

TAG_DATASET_TEMPLATE = (
    "[meteorologia_cameras_tag]{base}/{codigo}/Camera/Camera - 1/Preset/"
    "Datasets/Opcoes"
)

COLUNAS_OPCOES = ["codigo", "nome", "pan", "tilt", "zoom", "ativo"]

logger = system.util.getLogger("cameras.preset_opcoes")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def dir_usuario():
    try:
        from java.lang import System as JSystem
        home = JSystem.getProperty("user.home")
        if home:
            return home
    except Exception, e:
        logger.debug("user.home indisponivel: %s" % e)
    return os.path.expanduser("~")


def caminho_saida(nome):
    return os.path.join(dir_usuario(), "resultados", nome)


def path_camera(codigo, rede_cfg):
    return "[%s]%s/%s/Camera" % (rede_cfg["provider"], rede_cfg["base"], codigo)


def path_dataset_opcoes(codigo, rede_cfg):
    return TAG_DATASET_TEMPLATE.format(base=rede_cfg["base"], codigo=codigo)


def _valor(qv):
    if qv is None or not qv.quality.isGood():
        return None
    return qv.value


def arred(v):
    return None if v is None else round(float(v), 1)


def pan_tilt_zoom_opcoes(azimute, elevacao, zoom_x):
    """Converte Azimute/Elevacao/Zoom Absoluto (graus/x, como armazenados no
    UDT) pro formato do Dataset Opcoes: pan/tilt = graus inteiros
    arredondados, zoom = round(Zoom Absoluto) - 1 (0 = 1x/sem zoom).
    Confirmado 2026-08-24/28 (STB-008/STB-009). Zoom clampado em 0 no
    minimo - Zoom Absoluto < 1 arredondaria pra -1, invalido (ja aconteceu
    com valores tipo 0.1 gravados por engano no UDT, STB-009)."""
    pan = int(round(azimute)) if azimute is not None else 0
    tilt = int(round(elevacao)) if elevacao is not None else 0
    if zoom_x is None:
        zoom = 0
    else:
        zoom = int(round(zoom_x)) - 1
        if zoom < 0:
            zoom = 0
    return pan, tilt, zoom


# ---------------------------------------------------------------------------
# 1. Leitura do UDT (fonte de verdade pro que ja esta configurado)
# ---------------------------------------------------------------------------

def listar_presets(codigo, rede_cfg):
    base = "%s/Presets" % path_camera(codigo, rede_cfg)
    try:
        res = system.tag.browse(base, {"tagType": "UdtInstance"})
        nomes = [str(r["name"]) for r in res.getResults()]
        if nomes:
            return sorted(nomes)
    except Exception, e:
        logger.warn("Browse falhou em %s: %s" % (base, e))
    return ["Preset%03d" % i for i in range(32)]


def ler_presets_udt(codigo, rede_cfg):
    base = "%s/Presets" % path_camera(codigo, rede_cfg)
    slots = listar_presets(codigo, rede_cfg)

    paths = []
    for slot in slots:
        for prop in PROPS_PRESET:
            paths.append("%s/%s/%s" % (base, slot, prop))

    valores = system.tag.readBlocking(paths)

    presets = []
    i = 0
    for slot in slots:
        dados = {"slot": slot}
        for prop in PROPS_PRESET:
            dados[prop] = _valor(valores[i])
            i += 1

        nome = dados.get("Nome")
        azimute = dados.get("Azimute")
        elevacao = dados.get("Elevacao")
        zoom_x = dados.get("Zoom Absoluto")

        # Configurado = tem nome real (nao vazio/None, nao o default de
        # fabrica "Preset") E/OU tem pelo menos um dos tres campos PTZ
        # diferente de zero. So conta como VAZIO quando NENHUM dos dois
        # sinais existe - nome vazio/default E azimute=elevacao=zoom=0 os
        # tres simultaneamente (decisao explicita do usuario 2026-08-31: um
        # preset real com elevacao=0 sozinho, como os cardeais desta sessao,
        # continua contando como configurado - so o estado all-zero de
        # fabrica intocado e excluido).
        nome_e_default_fabrica = nome is None or unicode(nome) == u"Preset"
        ptz_todos_zero = (
            (azimute is None or azimute == 0) and
            (elevacao is None or elevacao == 0) and
            (zoom_x is None or zoom_x == 0)
        )
        dados["configurado"] = not (nome_e_default_fabrica and ptz_todos_zero)
        presets.append(dados)

    return presets


# ---------------------------------------------------------------------------
# 2. Leitura do Dataset Opcoes atual
# ---------------------------------------------------------------------------

def ler_opcoes(codigo, rede_cfg):
    """Retorna (tag_dataset, linhas) onde linhas e uma lista de
    [codigo, nome, pan, tilt, zoom, ativo] - vazia se o tag estiver vazio ou
    com quality ruim."""
    tag_dataset = path_dataset_opcoes(codigo, rede_cfg)
    qv = system.tag.readBlocking([tag_dataset])[0]

    if not qv.quality.isGood() or qv.value is None:
        return tag_dataset, []

    ds = qv.value
    linhas = [[ds.getValueAt(r, c) for c in range(ds.getColumnCount())]
              for r in range(ds.getRowCount())]
    return tag_dataset, linhas


def opcoes_slot_vazio(linha):
    """Uma linha do Opcoes conta como vazia com a mesma regra usada pro
    UDT: sem nome real E pan/tilt/zoom todos zero."""
    if linha is None:
        return True
    _, nome, pan, tilt, zoom, _ativo = linha
    nome_vazio = nome is None or unicode(nome) == u"" or unicode(nome) == u"Preset"
    ptz_todos_zero = (not pan) and (not tilt) and (not zoom)
    return nome_vazio and ptz_todos_zero


# ---------------------------------------------------------------------------
# 3. Backup (a partir do UDT, so leitura)
# ---------------------------------------------------------------------------

def backup_configurados(codigo, rede, presets):
    """Salva os presets UDT JA configurados num CSV, antes de escrever
    nada no Opcoes."""
    configurados = [p for p in presets if p["configurado"]]

    cabecalho = ["estacao", "rede", "slot", "nome", "ativo",
                 "azimute_graus", "elevacao_graus", "zoom_x"]
    linhas = []
    for p in configurados:
        linhas.append([codigo, rede, p["slot"], p["Nome"], p["Ativo"],
                       arred(p["Azimute"]),
                       arred(p["Elevacao"]),
                       arred(p["Zoom Absoluto"])])

    ds = system.dataset.toDataSet(cabecalho, linhas)

    carimbo = system.date.format(system.date.now(), "yyyyMMdd_HHmmss")
    caminho = caminho_saida("presets_%s_backup_%s.csv" % (
        codigo.lower().replace("-", ""), carimbo))
    system.file.writeFile(caminho, system.dataset.toCSV(ds, True, False))

    print "%d presets configurados (UDT) salvos em %s" % (len(configurados), caminho)
    return caminho


# ---------------------------------------------------------------------------
# 4. Escolha de slots livres + escrita do Opcoes
# ---------------------------------------------------------------------------

def slots_livres_para_opcoes(presets_udt, linhas_opcoes):
    """Um slot (codigo PresetNNN) conta como livre pra receber um cardeal
    novo quando o UDT correspondente NAO esta configurado E a linha
    correspondente no Opcoes (se existir) tambem esta vazia. Ordenado por
    slot pra escolha deterministica."""
    por_slot_opcoes = dict((linha[0], linha) for linha in linhas_opcoes)
    livres = []
    for p in presets_udt:
        slot = p["slot"]
        if p["configurado"]:
            continue
        linha_opcoes = por_slot_opcoes.get(slot)
        if not opcoes_slot_vazio(linha_opcoes):
            continue
        livres.append(slot)
    return sorted(livres)


def escrever_opcoes(codigo, rede_cfg, presets_udt, linhas_opcoes, presets_a_adicionar):
    """Reconstroi o Dataset Opcoes inteiro (presets ja configurados no UDT +
    novos cardeais nos slots livres escolhidos) e escreve tudo de uma vez.
    Retorna True se escreveu, False se abortou sem escrever nada."""
    # Elevacao negativa quebra o PTZ real da camera (confirmado pelo
    # usuario 2026-08-30) - validar ANTES de qualquer escrita e abortar a
    # estacao inteira se algum vier negativo.
    negativos = [p[0] for p in presets_a_adicionar if p[2] is not None and p[2] < 0]
    if negativos:
        print "ABORTADO: elevacao negativa em presets_a_adicionar (quebra o PTZ real da camera): %s" % (
            ", ".join(negativos))
        return False

    livres = slots_livres_para_opcoes(presets_udt, linhas_opcoes)

    if len(livres) < len(presets_a_adicionar):
        print "ABORTADO: %d slot(s) livre(s) encontrados, precisa de %d pra %s." % (
            len(livres), len(presets_a_adicionar),
            ", ".join(p[0] for p in presets_a_adicionar))
        return False

    pares = list(zip(livres, presets_a_adicionar))
    print "Slots escolhidos: %s" % (
        ", ".join("%s<-%s" % (s, p[0]) for s, p in pares))

    # Linhas finais = presets UDT ja configurados (convertidos), com os
    # slots escolhidos SUBSTITUIDOS pelos novos cardeais - nunca duplica
    # um codigo de slot.
    slots_novos = set(s for s, _ in pares)
    linhas_finais = []
    por_slot_udt = dict((p["slot"], p) for p in presets_udt)

    for p in presets_udt:
        if not p["configurado"] or p["slot"] in slots_novos:
            continue
        pan, tilt, zoom = pan_tilt_zoom_opcoes(
            p.get("Azimute"), p.get("Elevacao"), p.get("Zoom Absoluto"))
        linhas_finais.append([p["slot"], p["Nome"], pan, tilt, zoom, bool(p["Ativo"])])

    for slot, (nome, az, ele, zoom_x) in pares:
        pan, tilt, zoom = pan_tilt_zoom_opcoes(az, ele, zoom_x)
        linhas_finais.append([slot, nome, pan, tilt, zoom, True])
        print "%s: %r (pan=%s tilt=%s zoom=%s)" % (slot, nome, pan, tilt, zoom)

    linhas_finais.sort(key=lambda linha: linha[0])

    ds_novo = system.dataset.toDataSet(COLUNAS_OPCOES, linhas_finais)
    tag_dataset = path_dataset_opcoes(codigo, rede_cfg)
    qualidades = system.tag.writeBlocking([tag_dataset], [ds_novo])
    status = "OK" if all(q.isGood() for q in qualidades) else "FALHOU"
    print "Escrita no Dataset Opcoes (%d linhas): [%s]" % (len(linhas_finais), status)
    if status == "FALHOU":
        print "  quality: %s" % qualidades[0]

    return status == "OK"


# ---------------------------------------------------------------------------
# 5. Export do detalhe (conteudo final do Opcoes, pos-escrita)
# ---------------------------------------------------------------------------

def exportar_detalhe(codigo, rede, rede_cfg):
    tag_dataset, linhas_opcoes = ler_opcoes(codigo, rede_cfg)

    cabecalho = ["estacao", "rede", "slot", "nome", "pan_graus",
                 "tilt_graus", "zoom_x_menos1", "ativo"]
    linhas = []
    for slot, nome, pan, tilt, zoom, ativo in linhas_opcoes:
        linhas.append([codigo, rede, slot, nome, pan, tilt, zoom, ativo])

    ds = system.dataset.toDataSet(cabecalho, linhas)
    print "%s: %d presets no Opcoes" % (codigo, len(linhas))

    caminho = caminho_saida("presets_opcoes_detalhe_%s.csv" % codigo.lower())
    system.file.writeFile(caminho, system.dataset.toCSV(ds, True, False))
    print "Exportado -> %s" % caminho
    return caminho


# ---------------------------------------------------------------------------
# Execucao direta no Script Console
# ---------------------------------------------------------------------------

def rodar_estacao(codigo, rede, presets_a_adicionar):
    rede_cfg = REDE_CFG_POR_REDE[rede]

    print "=" * 70
    print "preset_opcoes.py vai rodar para: %s (rede %s)" % (codigo, rede)
    print "=" * 70

    presets_udt = ler_presets_udt(codigo, rede_cfg)
    backup_configurados(codigo, rede, presets_udt)

    _tag_dataset, linhas_opcoes = ler_opcoes(codigo, rede_cfg)
    livres = slots_livres_para_opcoes(presets_udt, linhas_opcoes)
    print "Slots livres encontrados (%d): %s" % (
        len(livres), ", ".join(livres) if livres else "nenhum")

    escrever_opcoes(codigo, rede_cfg, presets_udt, linhas_opcoes, presets_a_adicionar)

    exportar_detalhe(codigo, rede, rede_cfg)


def rodar_tudo(estacoes=ESTACOES):
    """Roda rodar_estacao() pra cada (codigo, rede, presets_a_adicionar) da
    lista, em sequencia. Uma estacao que ABORTA (sem slot livre suficiente)
    nao impede as seguintes de rodar - cada uma e independente."""
    for codigo, rede, presets_a_adicionar in estacoes:
        rodar_estacao(codigo, rede, presets_a_adicionar)
        print ""


if __name__ == "__main__":
    rodar_tudo(ESTACOES)
