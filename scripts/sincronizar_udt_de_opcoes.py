
"""
Escreve na UDT (Camera/Presets/PresetNNN) os valores que ja existem no
dataset Opcoes (Camera/Camera - 1/Preset/Datasets/Opcoes) - motivo: a UDT
de STB-00001 esta com todo preset zerado (Azimute/Elevacao/Zoom = 0), mas
o Opcoes tem os valores reais (confirmado 2026-09-04: Opcoes Preset003
"Regua 4m" = pan 306.0/tilt 46.8/zoom 8.0x bate exatamente com a posicao
de repouso real da camera lida ao vivo via ISAPI).

So ESCREVE VALOR nas properties que ja existem na instancia UDT (Nome,
Ativo, Azimute, Elevacao, Zoom Absoluto) - nunca cria/renomeia/apaga
instancia UDT, nunca mexe em estrutura. Faz o join Opcoes -> UDT pelo
NOME do preset, nao pelo codigo/slot - os dois stores tem numeracao de
slot diferente entre si (confirmado: "Reset da Camera" e Preset011 no
Opcoes mas Preset006 na UDT).

Escala: Opcoes guarda pan/tilt/zoom em unidade "real" (graus, graus, x).
A UDT guarda em bruto x10 (Azimute=3060 pra 306.0 graus). zoom da UDT
segue a convencao confirmada no calibration-routine: zoom_udt = round((zoom_opcoes + 1) * 10)
(inverso de "zoom = round(Zoom Absoluto)-1" usado pro caminho Opcoes->zoom
no camera_estacao.py antigo).

Protecao (ROOT CAUSE 2026-08-30, ver project_camera_north_calibration_routine):
antes de escrever em cada slot, confere getConfiguration() da instancia -
se alguma property tiver valueSource != normal (memory/opc/etc), a
instancia foi convertida em reference tag apontando pro Opcoes; aborta
esse slot especifico com aviso em vez de tentar escrever (escrita por
referencia pode dar Bad_OutOfRange mesmo com valor fisicamente valido).

Cole este arquivo inteiro no Script Console e rode sincronizar(dry_run=True)
primeiro pra ver o que seria escrito, depois sincronizar(dry_run=False)
pra aplicar de verdade.
"""

import system

PROVIDER_UDT = "example_provider"
BASE_UDT = "Sites/RegionB/Stations/STB-00001/Camera/Presets"

PATH_OPCOES = u"[meteorologia_cameras_tag]Sites/RegionB/Stations/STB-00001/Camera/Camera - 1/Preset/Datasets/Opcoes"

PROPS = ["Nome", "Ativo", "Azimute", "Elevacao", "Zoom Absoluto"]

# valueSource esperado numa property normal (nao-referencia). Varia por
# instalacao Ignition - "memory" e o mais comum pra UDT parameter/tag
# normal; qualquer coisa diferente disso (ex.: referencia a outro tag) e
# tratado como suspeito.
VALUE_SOURCES_NORMAIS = ("memory", "opc")


def ler_opcoes():
    [tag] = system.tag.readBlocking([PATH_OPCOES])
    if tag.value is None:
        raise Exception("Dataset Opcoes vazio ou tag nao encontrada (quality=%s)" % tag.quality)
    return system.dataset.toPyDataSet(tag.value)


def listar_slots_udt():
    res = system.tag.browse("[%s]%s" % (PROVIDER_UDT, BASE_UDT), {"tagType": "UdtInstance"})
    return sorted(str(r["name"]) for r in res.getResults())


def ler_nomes_udt(slots):
    paths = ["[%s]%s/%s/Nome" % (PROVIDER_UDT, BASE_UDT, s) for s in slots]
    valores = system.tag.readBlocking(paths)
    return dict(zip(slots, [v.value for v in valores]))


def slot_e_referencia(slot):
    """True se alguma property do slot foi convertida em reference tag
    (ver ROOT CAUSE note) - nesse caso nao deve receber escrita direta."""
    base = "[%s]%s/%s" % (PROVIDER_UDT, BASE_UDT, slot)
    for prop in PROPS:
        try:
            [cfg] = system.tag.getConfiguration("%s/%s" % (base, prop))
        except Exception, e:
            print "  AVISO: nao consegui ler configuracao de %s/%s: %s" % (slot, prop, e)
            continue
        value_source = cfg.get("valueSource")
        if value_source is not None and value_source not in VALUE_SOURCES_NORMAIS:
            print "  SUSPEITO: %s/%s tem valueSource=%r (possivel reference tag)" % (slot, prop, value_source)
            return True
    return False


def escala_zoom_udt(zoom_opcoes):
    # Confirmado ao vivo 2026-09-04 contra ISAPI (ground truth): posicao de
    # repouso real da STB-00001 tem absoluteZoom=110 (bruto ISAPI) e bate
    # com Opcoes Preset002 "Regua 3m" zoom=11.0x -> 110 = round(11.0 * 10),
    # SEM o "+1" que a formula antiga (zoom_opcoes = round(ZoomAbsoluto)-1,
    # usada no camera_estacao.py legado) sugeria na inversa. Nao usar
    # (zoom_opcoes + 1) * 10 aqui - da errado por uma casa de 10 unidades
    # brutas (confirmado no dry-run: Preset002 saiu 120 em vez do 110 real).
    return int(round(zoom_opcoes * 10))


def normalizar_nome(nome):
    """Casefold + remove espacos/hifens/pontuacao pra casar nomes que
    diferem so em formatacao (ex.: 'Estrada - Norte' vs 'Estrada Norte')."""
    import re
    return re.sub(r"[^a-z0-9]", "", nome.strip().lower())


def sincronizar(dry_run=True):
    opcoes = ler_opcoes()
    slots_udt = listar_slots_udt()
    nomes_udt = ler_nomes_udt(slots_udt)

    # indice nome (normalizado, sem pontuacao/espacos) -> slot UDT
    slot_por_nome = {}
    for slot, nome in nomes_udt.items():
        if nome:
            slot_por_nome[normalizar_nome(nome)] = slot

    escritas_path = []
    escritas_valor = []
    resumo = []
    nao_encontrados = []

    for row in opcoes:
        nome = row["nome"]
        if not nome:
            continue
        chave = normalizar_nome(nome)
        slot = slot_por_nome.get(chave)

        if slot is None:
            nao_encontrados.append(nome)
            continue

        if slot_e_referencia(slot):
            print "PULANDO %s (%s) - slot parece ser reference tag, nao escrevo" % (slot, nome)
            continue

        # Confirmado ao vivo 2026-09-04 via getConfiguration() em Preset000:
        # Azimute/Elevacao SAO tags com escala Linear (scaleMode=Linear,
        # engLimitMode=Clamp_Both) cujo valor de engenharia (o que
        # readBlocking/writeBlocking le/escreve) JA E o grau real
        # (engHigh=359.99 pra Azimute, engLow=-15/engHigh=90 pra Elevacao)
        # - nao precisa multiplicar por 10. A convencao "bruto x10" dos
        # memory-files antigos (project_lances_presets_camera,
        # camera_north_calibration_routine) NAO se aplica a esta UDT -
        # escrever x10 aqui deu Bad_OutOfRange (confirmado: write de 3060
        # em Azimute com engHigh=359.99 falhou).
        azim_udt = row["pan"]
        elev_udt = row["tilt"]
        # Zoom Absoluto tem engLimitMode=No_Clamp (nao rejeita fora da
        # faixa, so grava errado silenciosamente) - confirmado que o
        # valor de engenharia e zoom_x * 10 (rawHigh=10 -> engHigh=100,
        # e o valor de engenharia already reflete essa escala 1:10 direto,
        # sem duplicar).
        zoom_udt = escala_zoom_udt(row["zoom"])
        ativo = bool(row["ativo"])

        base = "[%s]%s/%s" % (PROVIDER_UDT, BASE_UDT, slot)
        valores_novos = {
            "Nome": nome,
            "Ativo": ativo,
            "Azimute": azim_udt,
            "Elevacao": elev_udt,
            "Zoom Absoluto": zoom_udt,
        }

        for prop, val in valores_novos.items():
            escritas_path.append("%s/%s" % (base, prop))
            escritas_valor.append(val)

        resumo.append((slot, nome, valores_novos))

    print "=== %s ===" % ("DRY RUN - nada sera escrito" if dry_run else "APLICANDO ESCRITAS")
    for slot, nome, valores_novos in resumo:
        print "%s (%s): %s" % (slot, nome, valores_novos)

    if nao_encontrados:
        print ""
        print "Presets do Opcoes sem slot UDT correspondente (por nome): %s" % nao_encontrados

    if not dry_run and escritas_path:
        resultados = system.tag.writeBlocking(escritas_path, escritas_valor)
        falhas = [(p, r) for p, r in zip(escritas_path, resultados) if not r.isGood()]
        if falhas:
            print ""
            print "FALHAS NA ESCRITA:"
            for p, r in falhas:
                print "  %s -> %s" % (p, r)
        else:
            print ""
            print "Todas as %d escritas OK." % len(escritas_path)

    return resumo


if __name__ == "__main__":
    sincronizar(dry_run=True)
