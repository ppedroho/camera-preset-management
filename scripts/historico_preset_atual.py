
"""
Read-only: tenta puxar o historico da tag 'Preset Atual' de STB-00001,
pra ver quando ela mudou de valor pela ultima vez (se history estiver
habilitado nela). Se nao tiver history, vai falhar/vir vazio - isso
tambem e uma informacao (tag sem historico configurado).

Cole este arquivo inteiro no Script Console e rode checar().
"""

import system

PATH = u"[example_provider]Sites/RegionB/Stations/STB-00001/Camera/Preset Atual"


def checar():
    fim = system.date.now()
    inicio = system.date.addDays(fim, -7)

    try:
        ds = system.tag.queryTagHistory(
            paths=[PATH],
            startDate=inicio,
            endDate=fim,
            returnSize=-1,
            returnFormat="Wide"
        )
        pyds = system.dataset.toPyDataSet(ds)
        print "Linhas de historico (ultimos 7 dias): %d" % len(pyds)
        for row in pyds:
            print "  %s -> %r" % (row[0], row[1])
    except Exception, e:
        print "Sem historico ou erro: %s" % e


if __name__ == "__main__":
    checar()
