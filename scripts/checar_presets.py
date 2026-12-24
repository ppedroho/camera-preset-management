
"""
So leitura de tags: nao escreve nada em tag nenhuma. Roda checar_tudo() por
padrao, que checa as 6 estacoes do lote 2026-08-30 (ver ESTACOES abaixo);
pra checar so uma estacao ad hoc, chame checar(codigo="...", rede="...")
direto. checar_tudo() sempre exporta um CSV com o resultado ao final (uma
linha por slot configurado, todas as estacoes), independente de ter achado
divergencia/reference tag ou nao - ver exportar_csv().

Mostra lado a lado os dois lugares onde presets de camera ficam guardados:

  1. Tags UDT Camera/Presets/PresetNNN (Nome/Ativo/Azimute/Elevacao/Zoom Absoluto)
  2. Dataset Camera/Camera - 1/Preset/Datasets/Opcoes (codigo/nome/pan/tilt/zoom/ativo)

Compara os dois lugares em varias camadas: (3) quais slots existem em cada
um, (4) para os slots em comum, se os VALORES batem (nome/pan/tilt/zoom/
ativo, mesma conversao que os scripts de escrita usam), e (5) a CONFIG de
cada tag UDT (valueSource) - deteccao de reference tag (ver ROOT CAUSE em
project_camera_north_calibration_routine na memoria: rodar o antigo
camera_estacao.py contra uma estacao podia converter silenciosamente uma
instancia UDT de preset num reference tag apontando pro Opcoes, o que faz
escritas diretas no UDT validarem contra a coluna do dataset em vez do
range nativo do UDT - Bad_OutOfRange em valor fisicamente valido e o
sintoma). Esta secao so LE a configuracao (system.tag.getConfiguration),
nunca corrige - se achar um reference tag suspeito, o conserto e desfazer o
binding no Designer, nao mexer daqui.

Self-contained (mesmo motivo dos outros scripts de camera: presets_camera.py
nao esta publicado no Project Library).
"""

import os
import system


logger = system.util.getLogger("cameras.checar_presets")


# ---------------------------------------------------------------------------
# CONFIG
# ---------------------------------------------------------------------------

# As 6 estacoes do lote 2026-08-30 (camera_estacao.py, antes da reformulacao
# preset_opcoes.py) - candidatas a terem sofrido a conversao reference-tag
# descrita no ROOT CAUSE da memoria. Checadas por padrao via checar_tudo().
ESTACOES = [
    ("STA-00002", "STA"),
    ("STB-00002", "STB"),
    ("STB-00003", "STB"),
    ("STB-00004", "STB"),
    ("STB-00005", "STB"),
    ("STB-00006", "STB"),
]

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

PROPS_PRESET = ["Nome", "Ativo", "Azimute", "Elevacao", "Zoom Absoluto"]

TAG_DATASET_TEMPLATE = (
    "[meteorologia_cameras_tag]{base}/{codigo}/Camera/Camera - 1/Preset/"
    "Datasets/Opcoes"
)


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


def _valor(qv):
    if qv is None or not qv.quality.isGood():
        return None
    return qv.value


def arred(v):
    return None if v is None else round(float(v), 1)


def listar_presets(codigo, rede_cfg):
    base = "%s/Presets" % path_camera(codigo, rede_cfg)
    try:
        res = system.tag.browse(base, {"tagType": "UdtInstance"})
        nomes = [str(r["name"]) for r in res.getResults()]
        if nomes:
            return sorted(nomes)
    except Exception, e:
        print "Browse falhou em %s: %s" % (base, e)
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
        dados["configurado"] = bool(nome) or bool(dados.get("Ativo")) or (
            azimute is not None and azimute != 0
        )
        presets.append(dados)

    return presets


def ler_opcoes(codigo, rede_cfg):
    tag_dataset = TAG_DATASET_TEMPLATE.format(base=rede_cfg["base"], codigo=codigo)
    qv = system.tag.readBlocking([tag_dataset])[0]

    if not qv.quality.isGood() or qv.value is None:
        return tag_dataset, [], qv.quality

    ds = qv.value
    linhas = [[ds.getValueAt(r, c) for c in range(ds.getColumnCount())]
              for r in range(ds.getRowCount())]
    return tag_dataset, linhas, qv.quality


def ler_config_udt(codigo, rede_cfg, configurados):
    """Le a CONFIGURACAO (nao o valor) de cada slot UDT configurado e das
    suas 5 propriedades - deteccao de reference tag (ver ROOT CAUSE na
    memoria). Devolve dict slot -> {"parent": cfg_dict_ou_None,
    "props": {prop: cfg_dict_ou_None}}."""
    base = "%s/Presets" % path_camera(codigo, rede_cfg)
    resultado = {}

    for p in configurados:
        slot = p["slot"]
        slot_path = "%s/%s" % (base, slot)

        cfg_parent = system.tag.getConfiguration(slot_path, False)
        parent = cfg_parent[0] if cfg_parent else None

        props_cfg = {}
        for prop in PROPS_PRESET:
            prop_path = "%s/%s" % (slot_path, prop)
            cfg = system.tag.getConfiguration(prop_path, False)
            props_cfg[prop] = cfg[0] if cfg else None

        resultado[slot] = {"parent": parent, "props": props_cfg}

    return resultado


# ---------------------------------------------------------------------------
# Execucao
# ---------------------------------------------------------------------------

def checar(codigo, rede):
    rede_cfg = REDE_CFG_POR_REDE[rede]

    print "=" * 70
    print "PRESETS - %s" % codigo
    print "=" * 70

    # 1. Tags UDT
    presets = ler_presets_udt(codigo, rede_cfg)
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
    tag_dataset, linhas_opcoes, qualidade = ler_opcoes(codigo, rede_cfg)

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
    diffs_por_slot = {}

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

        diffs_por_slot[slot] = diffs
        if diffs:
            divergentes += 1
            print "  %s DIVERGE: %s" % (slot, "; ".join(diffs))

    if divergentes == 0 and (slots_udt & slots_opcoes):
        print "  Nenhuma divergencia de valor nos slots comuns."
    elif not (slots_udt & slots_opcoes):
        print "  (nenhum slot em comum pra comparar)"

    # 5. Config das tags UDT - deteccao de reference tag (ROOT CAUSE, ver
    # project_camera_north_calibration_routine na memoria). So LEITURA de
    # configuracao (system.tag.getConfiguration) - nunca corrige aqui.
    print ""
    print "--- 5. Config das tags UDT (deteccao de reference tag) ---"
    config_por_slot = {}
    suspeitos_por_slot = {}
    if not configurados:
        print "  (nenhum slot configurado pra checar)"
    else:
        config_por_slot = ler_config_udt(codigo, rede_cfg, configurados)
        suspeitos = []
        for slot in sorted(config_por_slot.keys()):
            info = config_por_slot[slot]
            parent = info["parent"]
            vs_parent = parent.get("valueSource") if parent else None
            print "  %s (instancia): valueSource=%r" % (slot, vs_parent)
            slot_suspeitos = []
            for prop in PROPS_PRESET:
                cfg = info["props"].get(prop)
                vs = cfg.get("valueSource") if cfg else None
                print "    %s: valueSource=%r dataType=%r" % (
                    prop, vs, cfg.get("dataType") if cfg else None)
                # valueSource default de membro UDT normal e None ou "opc" -
                # qualquer outra coisa (ex.: "reference") e suspeito. String
                # exata ainda nao confirmada - por isso tambem se imprime
                # todo mundo acima, nao so quando bate esta condicao.
                if vs is not None and vs not in ("opc", "memory"):
                    slot_suspeitos.append((prop, vs))
            if vs_parent is not None and vs_parent not in ("opc", "memory"):
                slot_suspeitos.append(("(instancia)", vs_parent))
            suspeitos_por_slot[slot] = slot_suspeitos
            suspeitos.extend((slot, prop, vs) for prop, vs in slot_suspeitos)

        print ""
        if suspeitos:
            print "  !! POSSIVEL REFERENCE TAG - valueSource fora do esperado:"
            for slot, prop, vs in suspeitos:
                print "     %s/%s: valueSource=%r" % (slot, prop, vs)
            print "  Se confirmado, o conserto e desfazer o binding no Designer -"
            print "  nao escrever/reescrever valor nenhum a partir daqui."
        else:
            print "  Nenhum valueSource fora do esperado encontrado."

    # Uma linha por slot configurado, juntando o que foi apurado nas secoes
    # 1/2/4/5 - usado por exportar_csv() em checar_tudo().
    linhas_csv = []
    for slot in sorted(slots_udt):
        p = por_slot_udt[slot]
        linha_op = por_slot_opcoes.get(slot)
        diffs = diffs_por_slot.get(slot, [])
        slot_suspeitos = suspeitos_por_slot.get(slot, [])
        linhas_csv.append({
            "estacao": codigo,
            "rede": rede,
            "slot": slot,
            "nome_udt": p["Nome"],
            "ativo_udt": p["Ativo"],
            "azimute_udt": arred(p["Azimute"]),
            "elevacao_udt": arred(p["Elevacao"]),
            "zoom_udt": arred(p["Zoom Absoluto"]),
            "existe_no_opcoes": linha_op is not None,
            "nome_opcoes": linha_op[1] if linha_op else None,
            "pan_opcoes": linha_op[2] if linha_op else None,
            "tilt_opcoes": linha_op[3] if linha_op else None,
            "zoom_opcoes": linha_op[4] if linha_op else None,
            "ativo_opcoes": linha_op[5] if linha_op else None,
            "diverge_valor": bool(diffs),
            "detalhe_divergencia": "; ".join(diffs) if diffs else None,
            "possivel_reference_tag": bool(slot_suspeitos),
            "detalhe_reference_tag": (
                "; ".join("%s=%r" % (prop, vs) for prop, vs in slot_suspeitos)
                if slot_suspeitos else None
            ),
        })
    for slot in sorted(so_no_opcoes):
        linha_op = por_slot_opcoes[slot]
        linhas_csv.append({
            "estacao": codigo,
            "rede": rede,
            "slot": slot,
            "nome_udt": None,
            "ativo_udt": None,
            "azimute_udt": None,
            "elevacao_udt": None,
            "zoom_udt": None,
            "existe_no_opcoes": True,
            "nome_opcoes": linha_op[1],
            "pan_opcoes": linha_op[2],
            "tilt_opcoes": linha_op[3],
            "zoom_opcoes": linha_op[4],
            "ativo_opcoes": linha_op[5],
            "diverge_valor": None,
            "detalhe_divergencia": "linha so existe no Opcoes, sem preset UDT configurado",
            "possivel_reference_tag": None,
            "detalhe_reference_tag": None,
        })

    return {"presets": presets, "opcoes": linhas_opcoes, "linhas_csv": linhas_csv}


NOME_SAIDA_CSV = "checar_presets_resultado.csv"

COLUNAS_CSV = [
    "estacao", "rede", "slot",
    "nome_udt", "ativo_udt", "azimute_udt", "elevacao_udt", "zoom_udt",
    "existe_no_opcoes", "nome_opcoes", "pan_opcoes", "tilt_opcoes",
    "zoom_opcoes", "ativo_opcoes",
    "diverge_valor", "detalhe_divergencia",
    "possivel_reference_tag", "detalhe_reference_tag",
]


def _texto_csv(v):
    """Sempre string (ou None) - o dataset e so pra exportar CSV de
    referencia, nunca reimportado como tag, entao nao ha motivo pra deixar
    system.dataset.toDataSet inferir tipo numerico por coluna. Colunas como
    pan_opcoes/tilt_opcoes podem vir de linhas com tipo Java numerico
    diferente entre estacoes (Integer numa, Double/Long noutra) - inferir
    tipo a partir da 1a linha e falha nas seguintes (visto na pratica:
    TypeError converting row N to java.lang.Integer)."""
    if v is None:
        return None
    if isinstance(v, bool):
        return u"True" if v else u"False"
    return unicode(v)


def exportar_csv(linhas_csv, caminho=None):
    """Escreve linhas_csv (lista de dicts, uma por slot) num CSV - roda
    sempre ao final de checar_tudo(), independente do resultado, pra
    referencia rapida sem precisar reler o output do Script Console."""
    caminho = caminho or caminho_saida(NOME_SAIDA_CSV)

    pasta = os.path.dirname(caminho)
    if pasta and not os.path.exists(pasta):
        os.makedirs(pasta)

    linhas = [[_texto_csv(linha.get(col)) for col in COLUNAS_CSV] for linha in linhas_csv]
    ds = system.dataset.toDataSet(COLUNAS_CSV, linhas)
    system.file.writeFile(caminho, system.dataset.toCSV(ds, True, False))

    print "CSV exportado (%d linha(s)): %s" % (len(linhas), caminho)
    return caminho


def checar_tudo(estacoes=ESTACOES, caminho_csv=None):
    """Roda checar() pra cada (codigo, rede) da lista, em sequencia -
    padrao: as 6 estacoes do lote 2026-08-30. Ao final, SEMPRE exporta um
    CSV com o resultado consolidado (uma linha por slot configurado, todas
    as estacoes) - independente de ter achado divergencia ou reference tag
    suspeito, pra dar uma referencia rapida sem precisar reler o console."""
    resultados = {}
    todas_linhas_csv = []
    for codigo, rede in estacoes:
        resultado = checar(codigo=codigo, rede=rede)
        resultados[codigo] = resultado
        todas_linhas_csv.extend(resultado["linhas_csv"])
        print ""

    caminho = exportar_csv(todas_linhas_csv, caminho_csv)
    resultados["_csv"] = caminho
    return resultados


if __name__ == "__main__":
    checar_tudo()
