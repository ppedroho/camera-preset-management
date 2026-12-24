
"""
Leitura dos presets de TODAS as estacoes de uma rede (STA/STB), nao so a
agenda semanal de reguas. Feita para checar cobertura de presets cardeais
(Norte/Sul/Leste/Oeste) na frota inteira (130 STA + 173 STB).

Self-contained: nao depende de importar presets_camera.py (esse modulo nao
esta publicado no Project Library do Ignition, so existe como arquivo solto).
Cole este arquivo inteiro no Script Console e rode exportar_frota().

Estrutura de tag usada (igual presets_camera.py):
  [example_provider]Sites/RegionA/Stations/<CODIGO>/Camera/Presets/PresetNNN/
      {Nome, Ativo, Azimute, Elevacao, Zoom Absoluto}
"""

import os
import system


REDES = {
    "STA": {
        "provider": "example_provider",
        "base": "Sites/RegionA/Stations",
    },
    "STB": {
        "provider": "example_provider",
        "base": "Sites/RegionB/Stations",
    },
}

PROPS_PRESET = ["Nome", "Ativo", "Azimute", "Elevacao", "Zoom Absoluto"]

logger = system.util.getLogger("cameras.presets_fleet")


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


def rede_de(codigo):
    return (codigo or "").strip().upper().split("-")[0]


def path_estacao(codigo, rede_cfg):
    return "[%s]%s/%s" % (rede_cfg["provider"], rede_cfg["base"], codigo)


def path_camera(codigo, rede_cfg):
    return "%s/Camera" % path_estacao(codigo, rede_cfg)


def _valor(qv):
    if qv is None or not qv.quality.isGood():
        return None
    return qv.value


def listar_estacoes(rede):
    """Codigos de TODAS as estacoes daquela rede que aparecem na tag tree.

    Browse no nivel 'Estacoes' - pega o que existir de verdade, sem assumir
    range denso (1..130 ou 1..173): estacoes descomissionadas/renomeadas nao
    aparecem, estacoes novas aparecem sem precisar atualizar range.
    """
    cfg = REDES.get(rede)
    if cfg is None:
        raise ValueError("Rede desconhecida: %r" % rede)
    caminho = "[%s]%s" % (cfg["provider"], cfg["base"])
    res = system.tag.browse(caminho)
    codigos = sorted(str(r["name"]) for r in res.getResults())
    return codigos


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


def ler_presets(codigo, rede_cfg):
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
        dados["configurado"] = bool(nome) or dados.get("Azimute") is not None
        presets.append(dados)

    return presets


def montar_detalhe_frota(rede):
    """Uma linha por preset configurado, para TODA estacao da rede."""
    cfg = REDES[rede]
    codigos = listar_estacoes(rede)

    cabecalho = ["estacao", "rede", "slot", "nome", "ativo",
                 "azimute_bruto", "azimute_graus",
                 "elevacao_bruto", "elevacao_graus",
                 "zoom_bruto", "zoom_x"]
    linhas = []
    falharam = []

    def escala(v):
        return None if v is None else round(float(v) / 10.0, 1)

    for cod in codigos:
        try:
            presets = ler_presets(cod, cfg)
        except Exception, e:
            falharam.append((cod, str(e)))
            continue
        for p in presets:
            if not p["configurado"]:
                continue
            linhas.append([cod, rede, p["slot"], p["Nome"], p["Ativo"],
                           p["Azimute"], escala(p["Azimute"]),
                           p["Elevacao"], escala(p["Elevacao"]),
                           p["Zoom Absoluto"], escala(p["Zoom Absoluto"])])

    print "%s: %d estacoes na tag tree, %d com falha de leitura" % (
        rede, len(codigos), len(falharam))
    for cod, erro in falharam:
        print "  FALHOU %s: %s" % (cod, erro)

    return system.dataset.toDataSet(cabecalho, linhas), codigos, falharam


def exportar_frota(redes=("STA", "STB")):
    resultados = {}
    for rede in redes:
        ds, codigos, falharam = montar_detalhe_frota(rede)
        caminho = caminho_saida("presets_camera_detalhe_frota_%s.csv" % rede.lower())
        system.file.writeFile(caminho, system.dataset.toCSV(ds, True, False))
        print "Exportado %s: %d presets configurados -> %s" % (rede, ds.getRowCount(), caminho)
        resultados[rede] = {
            "csv": caminho,
            "qtd_estacoes": len(codigos),
            "qtd_falhas": len(falharam),
            "qtd_presets": ds.getRowCount(),
        }
    return resultados


if __name__ == "__main__":
    print "Home: %s" % dir_usuario()
    print
    exportar_frota()
