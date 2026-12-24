
"""
Script separado de preset_opcoes.py, so pra SOBRESCREVER slots de preset
existentes com um NOME NOVO diferente do nome atual - use isto quando o
usuario pede EXPLICITAMENTE pra substituir um preset ja configurado (ex.:
"Régua 3m" virando "Régua 313"). preset_opcoes.py so escreve em slots
livres - ele nunca faz esse tipo de substituicao por posicao/pedido manual,
de proposito.

Edite SUBSTITUICOES_POR_ESTACAO abaixo (uma entrada por estacao) e rode no
Ignition Script Console. Pra cada estacao, faz backup da linha ATUAL do
Dataset Opcoes de cada slot que vai ser alterado (CSV, antes de escrever
qualquer coisa), depois reescreve o Dataset inteiro com essas linhas
substituidas (ou adicionadas, se o slot ainda nao tiver linha no Opcoes).
So toca os slots listados - todo o resto da estacao fica intocado.

⚠️ ESTE SCRIPT SO ESCREVE NO DATASET "Opcoes" - NUNCA nos tags UDT
Camera/Presets/PresetNNN. Reformulacao 2026-08-31: a versao anterior
(legacy/sobrescrever_preset.py) escrevia direto no UDT e sofreu
Bad_OutOfRange numa estacao (STB-004, Preset004/005) porque aquela
instancia UDT tinha virado um REFERENCE TAG apontando pro Opcoes depois de
um sync anterior - a escrita passou a validar contra a coluna do dataset em
vez do range nativo do UDT. Como este script NUNCA escreve no UDT, esse
mecanismo fica estruturalmente impossivel de acontecer a partir daqui.
Detalhes completos: project_camera_north_calibration_routine na memoria.

IMPORTANTE: releia os presets AO VIVO antes de rodar (checar_presets.py) -
o slot certo (ex. "Preset004") pode ter mudado desde a ultima vez que voce
olhou, e sobrescrever o slot errado apaga um preset real por engano.
"""

import os
import system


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

# Uma entrada por estacao: (codigo, rede, substituicoes). substituicoes e
# uma lista de (slot, nome_novo, azimute_graus, elevacao_graus, zoom_x) -
# valores em graus/x puros (nao bruto x10). O slot e o Preset### ATUAL que
# vai ser sobrescrito no Opcoes - confira contra o estado ao vivo antes de
# rodar.
#
# STB-004: pendente - substituir "Régua 3m"/Preset004 e "Régua 4m"/
# Preset005 pelas leituras PTZ de "Régua 313" e "Régua 314 e 315" (valores
# de referencia, reconfirmar antes de rodar - fica de fora por padrao ate
# o usuario confirmar que quer rodar via este script novo).
SUBSTITUICOES_POR_ESTACAO = [
    # ("STB-00004", "STB", [
    #     ("Preset004", "Régua 313", 105.0, 45.1, 4.2),
    #     ("Preset005", "Régua 314 e 315", 103.8, 29.5, 5.0),
    # ]),
]

TAG_DATASET_TEMPLATE = (
    "[meteorologia_cameras_tag]{base}/{codigo}/Camera/Camera - 1/Preset/"
    "Datasets/Opcoes"
)

COLUNAS_OPCOES = ["codigo", "nome", "pan", "tilt", "zoom", "ativo"]

logger = system.util.getLogger("cameras.sobrescrever_preset_opcoes")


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


def path_dataset_opcoes(codigo, rede_cfg):
    return TAG_DATASET_TEMPLATE.format(base=rede_cfg["base"], codigo=codigo)


def pan_tilt_zoom_opcoes(azimute, elevacao, zoom_x):
    """Mesma conversao de preset_opcoes.py: pan/tilt = graus inteiros
    arredondados, zoom = round(Zoom Absoluto) - 1, clampado em 0 no minimo."""
    pan = int(round(azimute)) if azimute is not None else 0
    tilt = int(round(elevacao)) if elevacao is not None else 0
    if zoom_x is None:
        zoom = 0
    else:
        zoom = int(round(zoom_x)) - 1
        if zoom < 0:
            zoom = 0
    return pan, tilt, zoom


def ler_opcoes(codigo, rede_cfg):
    tag_dataset = path_dataset_opcoes(codigo, rede_cfg)
    qv = system.tag.readBlocking([tag_dataset])[0]

    if not qv.quality.isGood() or qv.value is None:
        return tag_dataset, []

    ds = qv.value
    linhas = [[ds.getValueAt(r, c) for c in range(ds.getColumnCount())]
              for r in range(ds.getRowCount())]
    return tag_dataset, linhas


def backup(codigo, rede, rede_cfg, substituicoes, linhas_opcoes):
    """Salva a linha ATUAL do Opcoes de cada slot que vai ser alterado,
    antes de escrever qualquer coisa - paper trail do 'antes'. Slot sem
    linha existente vira uma linha 'null' no backup (sera criado, nao
    substituido)."""
    por_slot = dict((linha[0], linha) for linha in linhas_opcoes)

    cabecalho = ["estacao", "rede", "slot", "nome_atual", "pan_atual",
                 "tilt_atual", "zoom_atual", "ativo_atual"]
    linhas_backup = []
    for slot, _nome_novo, _az, _ele, _zoom in substituicoes:
        atual = por_slot.get(slot)
        if atual is None:
            linhas_backup.append([codigo, rede, slot, None, None, None, None, None])
        else:
            _, nome, pan, tilt, zoom, ativo = atual
            linhas_backup.append([codigo, rede, slot, nome, pan, tilt, zoom, ativo])

    ds = system.dataset.toDataSet(cabecalho, linhas_backup)
    carimbo = system.date.format(system.date.now(), "yyyyMMdd_HHmmss")
    caminho = caminho_saida("sobrescrever_preset_opcoes_%s_backup_%s.csv" % (
        codigo.lower().replace("-", ""), carimbo))
    system.file.writeFile(caminho, system.dataset.toCSV(ds, True, False))

    print "Backup de %d slot(s) salvo em %s" % (len(linhas_backup), caminho)
    for linha in linhas_backup:
        print "  %s" % linha
    return caminho


def escrever(codigo, rede_cfg, substituicoes, linhas_opcoes):
    # Elevacao negativa quebra o PTZ real da camera (confirmado pelo
    # usuario 2026-08-30) - o Dataset aceita o valor sem reclamar, mas a
    # camera nao. Validar ANTES de qualquer escrita e abortar a estacao
    # inteira se algum vier negativo.
    negativos = [nome for _, nome, _, ele, _ in substituicoes if ele is not None and ele < 0]
    if negativos:
        print "ABORTADO: elevacao negativa em %s - nao escrevendo nada." % ", ".join(negativos)
        return False

    por_slot = dict((linha[0], linha) for linha in linhas_opcoes)

    for slot, nome, az, ele, zoom_x in substituicoes:
        pan, tilt, zoom = pan_tilt_zoom_opcoes(az, ele, zoom_x)
        por_slot[slot] = [slot, nome, pan, tilt, zoom, True]
        print "%s: %r (pan=%s tilt=%s zoom=%s)" % (slot, nome, pan, tilt, zoom)

    linhas_finais = sorted(por_slot.values(), key=lambda linha: linha[0])
    ds_novo = system.dataset.toDataSet(COLUNAS_OPCOES, linhas_finais)

    tag_dataset = path_dataset_opcoes(codigo, rede_cfg)
    qualidades = system.tag.writeBlocking([tag_dataset], [ds_novo])
    status = "OK" if all(q.isGood() for q in qualidades) else "FALHOU"
    print "Escrita no Dataset Opcoes (%d linhas): [%s]" % (len(linhas_finais), status)
    if status == "FALHOU":
        print "  quality: %s" % qualidades[0]

    return status == "OK"


def rodar_estacao(codigo, rede, substituicoes):
    rede_cfg = REDE_CFG_POR_REDE[rede]

    print "=" * 70
    print "sobrescrever_preset_opcoes.py: %s (rede %s), %d slot(s)" % (
        codigo, rede, len(substituicoes))
    print "=" * 70

    _tag_dataset, linhas_opcoes = ler_opcoes(codigo, rede_cfg)
    backup(codigo, rede, rede_cfg, substituicoes, linhas_opcoes)
    escrever(codigo, rede_cfg, substituicoes, linhas_opcoes)


def rodar_tudo(substituicoes_por_estacao=SUBSTITUICOES_POR_ESTACAO):
    for codigo, rede, substituicoes in substituicoes_por_estacao:
        rodar_estacao(codigo, rede, substituicoes)
        print ""


if __name__ == "__main__":
    rodar_tudo(SUBSTITUICOES_POR_ESTACAO)
