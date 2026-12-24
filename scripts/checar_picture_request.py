
"""
Read-only: dumpa a configuracao completa da tag Camera/Picture/Request de
STB-00001, pra descobrir o que realmente preenche essa tag (OPC device
tag ligada direto na camera, expression tag, memory tag escrita por outro
script, etc) - decide se existe uma corrida entre a foto horaria e o
self-test/movimento de PTZ apos o boot.

Cole este arquivo inteiro no Script Console e rode checar().
"""

import system

PATH = u"[example_provider]Sites/RegionB/Stations/STB-00001/Camera/Picture/Request"


def checar():
    [cfg] = system.tag.getConfiguration(PATH)
    print "Configuracao de %s:" % PATH
    for k in cfg:
        print "    %s = %r" % (k, cfg[k])

    print ""
    [tag] = system.tag.readBlocking([PATH])
    print "Valor atual: %r (quality=%s, timestamp=%s)" % (tag.value, tag.quality, tag.timestamp)


if __name__ == "__main__":
    checar()
