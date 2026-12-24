
"""
Read-only: investiga 'Preset Atual' (valor = 'preset008') de STB-00001 -
por que a camera parou em Preset000 ("Regua 1m") se o "preset atual"
apontado pela tag e o 008? Dumpa a config completa da tag (procura
eventScripts/binding) e mostra o conteudo de Preset008 pra comparar com
onde a camera realmente parou (306.0/54.4/11.0x).

Cole este arquivo inteiro no Script Console e rode checar().
"""

import system

PROVIDER = "example_provider"
BASE_CAMERA = "Sites/RegionB/Stations/STB-00001/Camera"


def checar():
    print "=== Configuracao completa de 'Preset Atual' ==="
    [cfg] = system.tag.getConfiguration("[%s]%s/Preset Atual" % (PROVIDER, BASE_CAMERA))
    for k in cfg:
        print "    %s = %r" % (k, cfg[k])

    print ""
    print "=== Configuracao completa de 'Nome Preset Atual' ==="
    [cfg2] = system.tag.getConfiguration("[%s]%s/Nome Preset Atual" % (PROVIDER, BASE_CAMERA))
    for k in cfg2:
        print "    %s = %r" % (k, cfg2[k])

    print ""
    print "=== Valor ao vivo de 'Nome Preset Atual' ==="
    [tag] = system.tag.readBlocking(["[%s]%s/Nome Preset Atual" % (PROVIDER, BASE_CAMERA)])
    print "    valor = %r (quality=%s)" % (tag.value, tag.quality)

    print ""
    print "=== Preset008 na UDT (pra comparar com 'preset008' apontado) ==="
    paths = ["%s/Presets/Preset008/%s" % (BASE_CAMERA, p)
              for p in ["Nome", "Ativo", "Azimute", "Elevacao", "Zoom Absoluto"]]
    paths = ["[%s]%s" % (PROVIDER, p) for p in paths]
    valores = system.tag.readBlocking(paths)
    for p, v in zip(paths, valores):
        print "    %s = %r" % (p, v.value)

    print ""
    print "=== Preset000 na UDT (onde a camera realmente parou) ==="
    paths2 = ["%s/Presets/Preset000/%s" % (BASE_CAMERA, p)
               for p in ["Nome", "Ativo", "Azimute", "Elevacao", "Zoom Absoluto"]]
    paths2 = ["[%s]%s" % (PROVIDER, p) for p in paths2]
    valores2 = system.tag.readBlocking(paths2)
    for p, v in zip(paths2, valores2):
        print "    %s = %r" % (p, v.value)


if __name__ == "__main__":
    checar()
