
"""
Script unico por estacao: edite CODIGO/REDE/PRESETS_A_ADICIONAR abaixo e rode no
Ignition Script Console. Faz tudo em sequencia:

  1. Le todos os presets da estacao e salva os CONFIGURADOS num CSV
     (paper trail do "antes", antes de qualquer escrita).
  2. Acha os slots vazios; se houver >= len(PRESETS_A_ADICIONAR) vazios, escreve os
     presets da lista nos primeiros. Se houver menos, ABORTA sem escrever nada
     (nenhum preset existente e sobrescrito em nenhum caso).
  3. Exporta um CSV de detalhe com TODOS os presets configurados da estacao
     (incluindo os recem-escritos, se o passo 2 rodou).
  4. Sincroniza o tag Dataset "Opcoes" (usado por uma tela de UI) a partir
     dos mesmos presets configurados.

Escala: Azimute/Elevacao/Zoom Absoluto se escrevem no valor real (graus ou
x de zoom), NAO multiplicado por 10.

Esta versao salva os CSVs na pasta Downloads do usuario que roda o script
(em vez de resultados), pra rodar em qualquer maquina
sem precisar dessa estrutura de pastas especifica.
"""

import os
import system


# ---------------------------------------------------------------------------
# CONFIG - edite isto por estacao antes de rodar
# ---------------------------------------------------------------------------

CODIGO = "STB-00009"

REDE = "STB"  # usado so como rotulo no CSV de detalhe/backup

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

# (nome, azimute_graus, elevacao_graus, zoom_x) - valores em graus/x puros
# (nao bruto x10). offsetNorte ja calibrado e salvo no Console de Imagens
# antes de rodar este script - ver project_camera_north_calibration_routine
# na memoria pra rotina completa. Ordem em que preenchem os slots vazios,
# do primeiro ao ultimo. Nao precisa ser so os 4 cardeais - qualquer preset
# extra pedido pelo usuario entra na mesma lista.
#
# IMPORTANTE: SEMPRE perguntar ao usuario se ele quer adicionar algum preset
# alem dos 4 cardeais padrao ANTES de rodar o script pra uma estacao nova -
# nao presumir que so N/L/S/O basta.
PRESETS_A_ADICIONAR = [
    ("Norte", 60.0, 0, 1),
    ("Leste", 150.0, 0, 1),
    ("Sul", 240.0, 0, 1),
    ("Oeste", 330.0, 0, 1),
]

REDE_CFG = REDE_CFG_POR_REDE[REDE]

PROPS_PRESET = ["Nome", "Ativo", "Azimute", "Elevacao", "Zoom Absoluto"]

TAG_DATASET_TEMPLATE = (
    "[meteorologia_cameras_tag]{base}/{codigo}/Camera/Camera - 1/Preset/"
    "Datasets/Opcoes"
)

logger = system.util.getLogger("cameras.camera_estacao")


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
    return os.path.join(dir_usuario(), "Downloads", nome)


def path_camera(codigo):
    return "[%s]%s/%s/Camera" % (REDE_CFG["provider"], REDE_CFG["base"], codigo)


def _valor(qv):
    if qv is None or not qv.quality.isGood():
        return None
    return qv.value


def arred(v):
    return None if v is None else round(float(v), 1)


def listar_presets(codigo):
    base = "%s/Presets" % path_camera(codigo)
    try:
        res = system.tag.browse(base, {"tagType": "UdtInstance"})
        nomes = [str(r["name"]) for r in res.getResults()]
        if nomes:
            return sorted(nomes)
    except Exception, e:
        logger.warn("Browse falhou em %s: %s" % (base, e))
    return ["Preset%03d" % i for i in range(32)]


def ler_presets(codigo):
    base = "%s/Presets" % path_camera(codigo)
    slots = listar_presets(codigo)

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
        # Nenhum campo sozinho da conta (zero exato de Azimute e o valor de
        # fabrica de slot nunca tocado; Ativo=false pode ser preset real
        # desativado; slot pode ter azimute gravado sem Nome). Configurado =
        # tem nome, OU esta ativo, OU o azimute e diferente de zero.
        dados["configurado"] = bool(nome) or bool(dados.get("Ativo")) or (
            azimute is not None and azimute != 0
        )
        presets.append(dados)

    return presets


def slots_vazios(presets):
    return [p["slot"] for p in presets if not p["configurado"]]


# ---------------------------------------------------------------------------
# 1. Backup
# ---------------------------------------------------------------------------

def backup_configurados(codigo, presets):
    """Salva os presets JA configurados num CSV, antes de escrever nada."""
    configurados = [p for p in presets if p["configurado"]]

    cabecalho = ["estacao", "rede", "slot", "nome", "ativo",
                 "azimute_graus", "elevacao_graus", "zoom_x"]
    linhas = []
    for p in configurados:
        linhas.append([codigo, REDE, p["slot"], p["Nome"], p["Ativo"],
                       arred(p["Azimute"]),
                       arred(p["Elevacao"]),
                       arred(p["Zoom Absoluto"])])

    ds = system.dataset.toDataSet(cabecalho, linhas)

    carimbo = system.date.format(system.date.now(), "yyyyMMdd_HHmmss")
    caminho = caminho_saida("presets_%s_backup_%s.csv" % (
        codigo.lower().replace("-", ""), carimbo))
    system.file.writeFile(caminho, system.dataset.toCSV(ds, True, False))

    print "%d presets configurados salvos em %s" % (len(configurados), caminho)
    return caminho


# ---------------------------------------------------------------------------
# 2. Escrita dos cardeais (so em slots vazios)
# ---------------------------------------------------------------------------

def adicionar_cardeais(codigo, presets):
    """Escreve PRESETS_A_ADICIONAR nos primeiros slots vazios. Aborta sem escrever nada
    se houver menos vazios do que presets a escrever."""
    vazios = slots_vazios(presets)

    if len(vazios) < len(PRESETS_A_ADICIONAR):
        print "ABORTADO: %d slot(s) vazio(s), precisa de %d." % (
            len(vazios), len(PRESETS_A_ADICIONAR))
        print "Vazios encontrados: %s" % (", ".join(vazios) if vazios else "nenhum")
        return False

    base = "%s/Presets" % path_camera(codigo)

    for slot, (nome, az, ele, zoom) in zip(vazios[:len(PRESETS_A_ADICIONAR)], PRESETS_A_ADICIONAR):
        paths = [
            "%s/%s/Nome" % (base, slot),
            "%s/%s/Ativo" % (base, slot),
            "%s/%s/Azimute" % (base, slot),
            "%s/%s/Elevacao" % (base, slot),
            "%s/%s/Zoom Absoluto" % (base, slot),
        ]
        valores = [nome, True, az, ele, zoom]
        qualidades = system.tag.writeBlocking(paths, valores)
        status = "OK" if all(q.isGood() for q in qualidades) else "FALHOU"
        print "%s: %r (az=%s ele=%s zoom=%s)  [%s]" % (
            slot, nome, az, ele, zoom, status)

    return True


# ---------------------------------------------------------------------------
# 3. Export do detalhe (todos os presets configurados, pos-escrita)
# ---------------------------------------------------------------------------

def exportar_detalhe(codigo, presets):
    cabecalho = ["estacao", "rede", "slot", "nome", "ativo",
                 "azimute_graus", "elevacao_graus", "zoom_x"]
    linhas = []
    for p in presets:
        if not p["configurado"]:
            continue
        linhas.append([codigo, REDE, p["slot"], p["Nome"], p["Ativo"],
                       arred(p["Azimute"]),
                       arred(p["Elevacao"]),
                       arred(p["Zoom Absoluto"])])

    ds = system.dataset.toDataSet(cabecalho, linhas)
    print "%s: %d presets configurados" % (codigo, len(linhas))

    caminho = caminho_saida("presets_camera_detalhe_%s.csv" % codigo.lower())
    system.file.writeFile(caminho, system.dataset.toCSV(ds, True, False))
    print "Exportado -> %s" % caminho
    return caminho


# ---------------------------------------------------------------------------
# 4. Sincroniza o tag Dataset "Opcoes"
# ---------------------------------------------------------------------------

def ler_opcoes_atual(codigo):
    """Le o estado ATUAL do tag Dataset Opcoes antes de qualquer escrita -
    pra nao sobrescrever cego algo que ja exista la e nao venha dos tags
    UDT (ex: linha adicionada direto no dataset, fora do fluxo normal)."""
    tag_dataset = TAG_DATASET_TEMPLATE.format(base=REDE_CFG["base"], codigo=codigo)
    qv = system.tag.readBlocking([tag_dataset])[0]

    if not qv.quality.isGood() or qv.value is None:
        print "Opcoes atual: vazio/quality ruim (%s)" % qv.quality
        return tag_dataset, []

    ds = qv.value
    linhas = [[ds.getValueAt(r, c) for c in range(ds.getColumnCount())]
              for r in range(ds.getRowCount())]
    print "Opcoes atual (%d linhas):" % len(linhas)
    for linha in linhas:
        print "  %s" % linha
    return tag_dataset, linhas


def sincronizar_opcoes(codigo, presets):
    """pan/tilt = Azimute/Elevacao arredondados pro inteiro; zoom=0 significa
    1x/sem zoom (convencao inferida a partir de uma tabela de referencia do
    usuario em STB-008, aceita mas nao formalmente confirmada - ver
    project_camera_north_calibration_routine na memoria).

    Le o dataset atual primeiro e avisa se ha linhas que o rebuild a partir
    dos tags UDT NAO vai reproduzir (codigo de slot presente atualmente mas
    ausente nos presets configurados) - nesse caso ABORTA em vez de
    sobrescrever, porque isso indicaria dado que nao vem dos tags UDT.

    Tambem compara, slot a slot, os VALORES (nome/pan/tilt/zoom/ativo) entre
    o que ja esta no Opcoes e o que o rebuild vai escrever, e imprime um
    aviso para cada diferenca - isso NAO aborta a escrita (o rebuild a
    partir dos tags UDT e a fonte de verdade), mas garante que uma mudanca
    de valor fica visivel no console em vez de sobrescrever em silencio
    (foi assim que o zoom de Preset000/006 virou -1 sem aviso em
    STB-009/2026-08-24 - ver project_camera_north_calibration_routine)."""
    tag_dataset, linhas_atuais = ler_opcoes_atual(codigo)

    configurados = [p for p in presets if p["configurado"]]

    cabecalho = ["codigo", "nome", "pan", "tilt", "zoom", "ativo"]
    linhas = []
    slots_novos = set()
    for p in configurados:
        azimute = p.get("Azimute")
        elevacao = p.get("Elevacao")
        zoom_x = p.get("Zoom Absoluto")

        pan = int(round(azimute)) if azimute is not None else None
        tilt = int(round(elevacao)) if elevacao is not None else None
        zoom = 0 if zoom_x is None else int(round(zoom_x)) - 1

        linhas.append([p["slot"], p["Nome"], pan, tilt, zoom, bool(p["Ativo"])])
        slots_novos.add(p["slot"])

    slots_atuais = set(linha[0] for linha in linhas_atuais)
    orfaos = slots_atuais - slots_novos
    if orfaos:
        print "ABORTADO: Opcoes atual tem slot(s) que NAO vem dos presets UDT configurados: %s" % (
            ", ".join(sorted(orfaos)))
        print "Isso indica dado no dataset que nao seria reproduzido pelo rebuild - resolva manualmente antes de sincronizar."
        return False

    atuais_por_slot = dict((linha[0], linha) for linha in linhas_atuais)
    mudancas = []
    for linha_nova in linhas:
        slot = linha_nova[0]
        linha_antiga = atuais_por_slot.get(slot)
        if linha_antiga is not None and linha_antiga != linha_nova:
            mudancas.append((slot, linha_antiga, linha_nova))

    if mudancas:
        print "AVISO: %d slot(s) vao ter valores alterados no Opcoes (nao so adicionados):" % len(mudancas)
        for slot, antiga, nova in mudancas:
            print "  %s: %s -> %s" % (slot, antiga, nova)

    ds = system.dataset.toDataSet(cabecalho, linhas)
    print "%d linhas montadas p/ %s" % (ds.getRowCount(), tag_dataset)

    qualidades = system.tag.writeBlocking([tag_dataset], [ds])
    status = "OK" if all(q.isGood() for q in qualidades) else "FALHOU"
    print "Escrita no tag Opcoes: [%s]" % status
    return status == "OK"


# ---------------------------------------------------------------------------
# Execucao direta no Script Console
# ---------------------------------------------------------------------------

def rodar_tudo(codigo=CODIGO):
    print "=" * 70
    print "camera_estacao.py vai rodar para: %s (rede %s)" % (codigo, REDE)
    print "Confira que CODIGO/REDE/PRESETS_A_ADICIONAR no topo do arquivo"
    print "estao corretos para ESTA estacao antes de continuar."
    print "=" * 70

    presets = ler_presets(codigo)

    backup_configurados(codigo, presets)

    vazios = slots_vazios(presets)
    print "Slots vazios encontrados (%d): %s" % (
        len(vazios), ", ".join(vazios) if vazios else "nenhum")

    escreveu = adicionar_cardeais(codigo, presets)
    if escreveu:
        presets = ler_presets(codigo)  # reler pos-escrita antes de exportar/sincronizar

    exportar_detalhe(codigo, presets)
    sincronizar_opcoes(codigo, presets)


if __name__ == "__main__":
    rodar_tudo(CODIGO)
