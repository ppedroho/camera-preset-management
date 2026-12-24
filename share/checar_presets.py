
"""
So leitura: edite CODIGO/REDE abaixo e rode no Ignition Script Console.
Mostra lado a lado os dois lugares onde presets de camera ficam guardados:

  1. Tags UDT Camera/Presets/PresetNNN (Nome/Ativo/Azimute/Elevacao/Zoom Absoluto)
  2. Dataset Camera/Camera - 1/Preset/Datasets/Opcoes (codigo/nome/pan/tilt/zoom/ativo)

Nao escreve nada em tag nenhuma - so imprime. Compara os dois lugares em
duas camadas: (3) quais slots existem em cada um, e (4) para os slots em
comum, se os VALORES batem (nome/pan/tilt/zoom/ativo), usando a mesma
conversao que camera_estacao.py usa pra escrever o Opcoes.

Self-contained (mesmo motivo do camera_estacao.py: presets_camera.py nao
esta publicado no Project Library).
"""

import system


# ---------------------------------------------------------------------------
# CONFIG - edite isto por estacao antes de rodar
# ---------------------------------------------------------------------------

CODIGO = "STB-00009"

REDE = "STB"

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

REDE_CFG = REDE_CFG_POR_REDE[REDE]

PROPS_PRESET = ["Nome", "Ativo", "Azimute", "Elevacao", "Zoom Absoluto"]

TAG_DATASET_TEMPLATE = (
    "[meteorologia_cameras_tag]{base}/{codigo}/Camera/Camera - 1/Preset/"
    "Datasets/Opcoes"
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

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
        print "Browse falhou em %s: %s" % (base, e)
    return ["Preset%03d" % i for i in range(32)]


def ler_presets_udt(codigo):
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
        dados["configurado"] = bool(nome) or bool(dados.get("Ativo")) or (
            azimute is not None and azimute != 0
        )
        presets.append(dados)

    return presets


def ler_opcoes(codigo):
    tag_dataset = TAG_DATASET_TEMPLATE.format(base=REDE_CFG["base"], codigo=codigo)
    qv = system.tag.readBlocking([tag_dataset])[0]

    if not qv.quality.isGood() or qv.value is None:
        return tag_dataset, [], qv.quality

    ds = qv.value
    linhas = [[ds.getValueAt(r, c) for c in range(ds.getColumnCount())]
              for r in range(ds.getRowCount())]
    return tag_dataset, linhas, qv.quality


# ---------------------------------------------------------------------------
# Execucao
# ---------------------------------------------------------------------------

def checar(codigo=CODIGO):
    print "=" * 70
    print "PRESETS - %s" % codigo
    print "=" * 70

    # 1. Tags UDT
    presets = ler_presets_udt(codigo)
    configurados = [p for p in presets if p["configurado"]]

    print ""
    print "--- 1. Tags UDT (Camera/Presets/PresetNNN) - %d configurado(s) ---" % len(configurados)
    if not configurados:
        print "  (nenhum slot configurado)"
    for p in configurados:
        print "  %s: nome=%r ativo=%s az=%s ele=%s zoom=%s" % (
            p["slot"], p["Nome"], p["Ativo"],
            arred(p["Azimute"]), arred(p["Elevacao"]), arred(p["Zoom Absoluto"]))

    # 2. Dataset Opcoes
    tag_dataset, linhas_opcoes, qualidade = ler_opcoes(codigo)

    print ""
    print "--- 2. Dataset Opcoes (%s) - %d linha(s) ---" % (tag_dataset, len(linhas_opcoes))
    if not qualidade.isGood():
        print "  quality: %s" % qualidade
    if not linhas_opcoes:
        print "  (vazio)"
    for linha in linhas_opcoes:
        print "  %s" % linha

    # 3. Comparacao de slots (quais existem em cada lugar)
    slots_udt = set(p["slot"] for p in configurados)
    slots_opcoes = set(linha[0] for linha in linhas_opcoes)

    so_no_udt = slots_udt - slots_opcoes
    so_no_opcoes = slots_opcoes - slots_udt

    print ""
    print "--- 3. Comparacao de slots (quais existem em cada lugar) ---"
    if not so_no_udt and not so_no_opcoes:
        print "  Mesmos slots nos dois lugares (%d)." % len(slots_udt)
    else:
        if so_no_udt:
            print "  So no UDT (falta no Opcoes): %s" % ", ".join(sorted(so_no_udt))
        if so_no_opcoes:
            print "  So no Opcoes (nao vem de nenhum preset UDT configurado): %s" % ", ".join(sorted(so_no_opcoes))

    # 4. Comparacao de valores (mesma conversao usada por camera_estacao.py:
    # pan/tilt = Azimute/Elevacao arredondados, zoom = round(Zoom Absoluto) - 1)
    por_slot_udt = dict((p["slot"], p) for p in configurados)
    por_slot_opcoes = dict((linha[0], linha) for linha in linhas_opcoes)

    print ""
    print "--- 4. Comparacao de valores (so slots presentes nos dois lados) ---"
    divergentes = 0
    for slot in sorted(slots_udt & slots_opcoes):
        p = por_slot_udt[slot]
        linha = por_slot_opcoes[slot]
        _, nome_op, pan_op, tilt_op, zoom_op, ativo_op = linha

        azimute = p.get("Azimute")
        elevacao = p.get("Elevacao")
        zoom_x = p.get("Zoom Absoluto")
        pan_udt = int(round(azimute)) if azimute is not None else None
        tilt_udt = int(round(elevacao)) if elevacao is not None else None
        zoom_udt = 0 if zoom_x is None else int(round(zoom_x)) - 1

        diffs = []
        if p["Nome"] != nome_op:
            diffs.append("nome: %r (UDT) x %r (Opcoes)" % (p["Nome"], nome_op))
        if pan_udt != pan_op:
            diffs.append("pan: %s (UDT) x %s (Opcoes)" % (pan_udt, pan_op))
        if tilt_udt != tilt_op:
            diffs.append("tilt: %s (UDT) x %s (Opcoes)" % (tilt_udt, tilt_op))
        if zoom_udt != zoom_op:
            diffs.append("zoom: %s (UDT) x %s (Opcoes)" % (zoom_udt, zoom_op))
        if bool(p["Ativo"]) != bool(ativo_op):
            diffs.append("ativo: %s (UDT) x %s (Opcoes)" % (p["Ativo"], ativo_op))

        if diffs:
            divergentes += 1
            print "  %s DIVERGE: %s" % (slot, "; ".join(diffs))

    if divergentes == 0 and (slots_udt & slots_opcoes):
        print "  Nenhuma divergencia de valor nos slots comuns."
    elif not (slots_udt & slots_opcoes):
        print "  (nenhum slot em comum pra comparar)"

    return presets, linhas_opcoes


if __name__ == "__main__":
    checar(CODIGO)
