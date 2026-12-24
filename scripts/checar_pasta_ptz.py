
"""
Read-only: nunca checamos a pasta Camera/PTZ/ de STB-00001 (so vimos ela
existir na listagem). Dumpa tudo dentro dela e a configuracao completa de
cada tag (procurando expression/reference bindings que apontem pra algum
mecanismo de "preset atual"/boot que ainda nao vimos).

Cole este arquivo inteiro no Script Console e rode checar().
"""

import system

PROVIDER = "example_provider"
BASE = "Sites/RegionB/Stations/STB-00001/Camera/PTZ"


def checar():
    res = system.tag.browse("[%s]%s" % (PROVIDER, BASE))
    itens = [(str(r["name"]), str(r.get("tagType"))) for r in res.getResults()]
    print "Itens em Camera/PTZ/: %s" % itens

    for nome, tipo in itens:
        path = "[%s]%s/%s" % (PROVIDER, BASE, nome)
        print ""
        print "=== %s (%s) ===" % (nome, tipo)
        try:
            [cfg] = system.tag.getConfiguration(path)
            for k in cfg:
                print "    %s = %r" % (k, cfg[k])
        except Exception, e:
            print "    ERRO: %s" % e


if __name__ == "__main__":
    checar()
