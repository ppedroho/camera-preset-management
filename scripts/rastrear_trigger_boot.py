
"""
Read-only: tenta achar o que dispara o movimento automatico da camera pro
Preset000 depois que ela liga (Reset Camera vira False). Nao mexe em nada.

O que procura:
1. Configuracao completa da tag 'Camera/Commands/Reset Camera' de
   STB-00001 - se ela tiver um tag event script (valueChanged) anexado
   diretamente na propria tag (Ignition permite isso), aparece aqui.
2. Se existir alguma tag tipo "Preset Atual"/"Preset Selecionado" no
   caminho Camera/ que indique qual preset e considerado o "default" -
   moveCameraHike() tem um parametro default "Preset001", entao procura
   variantes desse nome.
3. Lista TODAS as tags dentro de Camera/ (nao so Presets/) pra ver se tem
   algo tipo "Startup"/"Boot"/"Inicial" que eu ainda nao vi.

Cole este arquivo inteiro no Script Console e rode rastrear().
"""

import system

PROVIDER = "example_provider"
BASE_ESTACAO = "Sites/RegionB/Stations/STB-00001"
BASE_CAMERA = BASE_ESTACAO + "/Camera"


def dump_configuracao(path):
    try:
        [cfg] = system.tag.getConfiguration("[%s]%s" % (PROVIDER, path))
    except Exception, e:
        print "  ERRO lendo config de %s: %s" % (path, e)
        return
    for k in cfg:
        v = cfg[k]
        # eventScripts costuma ser uma lista de dicts com o codigo Jython -
        # imprime cru mesmo, sem tentar resumir, pra nao perder nada
        print "    %s = %r" % (k, v)


def listar_recursivo(path, prefixo=""):
    res = system.tag.browse("[%s]%s" % (PROVIDER, path))
    nomes = []
    for r in res.getResults():
        nome = str(r["name"])
        tipo = str(r.get("tagType"))
        nomes.append((nome, tipo))
    return nomes


def rastrear():
    print "=== 1. Configuracao completa de Reset Camera (procurando eventScripts) ==="
    dump_configuracao(BASE_CAMERA + "/Commands/Reset Camera")

    print ""
    print "=== 2. Tudo que existe direto dentro de Camera/ (nao so Presets/) ==="
    itens = listar_recursivo(BASE_CAMERA)
    for nome, tipo in itens:
        print "  %s (%s)" % (nome, tipo)

    print ""
    print "=== 3. Tudo dentro de Camera/Commands/ ==="
    try:
        itens_cmd = listar_recursivo(BASE_CAMERA + "/Commands")
        for nome, tipo in itens_cmd:
            print "  %s (%s)" % (nome, tipo)
    except Exception, e:
        print "  ERRO: %s" % e

    print ""
    print "=== 4. Procurando tag tipo 'Preset Atual' / 'Preset Selecionado' / 'Preset Default' ==="
    candidatos = ["Preset Atual", "Preset Selecionado", "Preset Default",
                  "Preset Inicial", "Startup Preset", "Preset Boot"]
    for c in candidatos:
        path = "%s/%s" % (BASE_CAMERA, c)
        try:
            [tag] = system.tag.readBlocking(["[%s]%s" % (PROVIDER, path)])
            if tag.quality.isGood() or tag.value is not None:
                print "  ACHOU: %s = %r (quality=%s)" % (path, tag.value, tag.quality)
        except Exception, e:
            pass

    print ""
    print "=== 5. Configuracao de 'Data Atualizacao' e da propria pasta Camera (procurando script na pasta) ==="
    dump_configuracao(BASE_CAMERA)


if __name__ == "__main__":
    rastrear()
