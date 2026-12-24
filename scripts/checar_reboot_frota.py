
"""
Varre a frota STA/STB via ISAPI (/System/status) e coleta deviceUpTime +
totalRebootCount de cada camera, para achar se o padrao de reboot-loop visto
em STB-001 (uptime ~440s, totalRebootCount ~23821) e um caso isolado
(fonte/PoE local) ou generalizado na frota (aponta pra causa compartilhada,
ex.: switch/injetor PoE ruim, lote de fonte defeituosa).

Nao le tags de IP - usa a convencao fixa de IP (ver reference_camera_ip_convention):
  STA: 192.0.2.<NNN>   STB: 198.51.100.<NNN>
So usa Ignition (system.tag.browse) pra listar quais codigos de estacao
existem de verdade na tag tree - a mesma fonte que presets_camera_fleet.py usa.

Cole este arquivo inteiro no Script Console e rode exportar_reboot_frota().

Requer as variaveis de ambiente CAMERA_USER / CAMERA_PASS setadas no
processo do Ignition Gateway (nao no shell onde o Designer roda).
"""

import os
import re
import system

from java.net import URL
from java.lang import String
from org.apache.commons.codec.binary import Base64


REDES = {
    "STA": {
        "provider": "example_provider",
        "base": "Sites/RegionA/Stations",
        "ip_prefixo": "192.0.2",
    },
    "STB": {
        "provider": "example_provider",
        "base": "Sites/RegionB/Stations",
        "ip_prefixo": "198.51.100",
    },
}

USUARIO = os.environ.get("CAMERA_USER", "")
SENHA = os.environ.get("CAMERA_PASS", "")
PORTA = 9080
TIMEOUT_MS = 6000

logger = system.util.getLogger("cameras.reboot_frota")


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


def listar_estacoes(rede):
    cfg = REDES.get(rede)
    if cfg is None:
        raise ValueError("Rede desconhecida: %r" % rede)
    caminho = "[%s]%s" % (cfg["provider"], cfg["base"])
    res = system.tag.browse(caminho)
    codigos = sorted(str(r["name"]) for r in res.getResults())
    return codigos


def numero_estacao(codigo):
    """STA-00002 / STB-00001 -> 57 / 1 (int, sem zeros a esquerda)."""
    m = re.search(r"(\d+)$", codigo or "")
    if not m:
        return None
    return int(m.group(1))


def ip_da_estacao(codigo, rede_cfg):
    n = numero_estacao(codigo)
    if n is None:
        return None
    return "%s.%d" % (rede_cfg["ip_prefixo"], n)


def _auth_header():
    token = "%s:%s" % (USUARIO, SENHA)
    codificado = String(Base64.encodeBase64(String(token).getBytes()))
    return "Basic %s" % codificado.toString()


def _extrair_tag(xml, tag):
    m = re.search(r"<%s>([^<]*)</%s>" % (tag, tag), xml)
    return m.group(1) if m else None


def status_camera(ip):
    """GET /ISAPI/System/status na camera. Retorna dict ou dict com 'erro'."""
    url_str = "http://%s:%d/ISAPI/System/status" % (ip, PORTA)
    try:
        url = URL(url_str)
        conn = url.openConnection()
        conn.setRequestProperty("Authorization", _auth_header())
        conn.setConnectTimeout(TIMEOUT_MS)
        conn.setReadTimeout(TIMEOUT_MS)
        conn.setRequestMethod("GET")
        code = conn.getResponseCode()
        if code != 200:
            return {"erro": "HTTP %d" % code}

        stream = conn.getInputStream()
        buf = []
        b = stream.read()
        while b != -1:
            buf.append(chr(b))
            b = stream.read()
        stream.close()
        xml = "".join(buf)

        uptime = _extrair_tag(xml, "deviceUpTime")
        reboots = _extrair_tag(xml, "totalRebootCount")
        cpu = _extrair_tag(xml, "cpuUtilization")

        return {
            "deviceUpTime": int(uptime) if uptime is not None else None,
            "totalRebootCount": int(reboots) if reboots is not None else None,
            "cpuUtilization": int(cpu) if cpu is not None else None,
        }
    except Exception, e:
        return {"erro": str(e)}


def checar_frota(redes=("STA", "STB"), faixa=None):
    """faixa: (inicio, fim) inclusive, filtra pelo numero final do codigo da
    estacao (ex.: faixa=(1, 7) roda so STB-00001..STB-00007)."""
    cabecalho = ["estacao", "rede", "ip", "deviceUpTime_s", "deviceUpTime_min",
                 "totalRebootCount", "cpuUtilization", "erro"]
    linhas = []

    for rede in redes:
        cfg = REDES[rede]
        codigos = listar_estacoes(rede)
        if faixa is not None:
            ini, fim = faixa
            codigos = [c for c in codigos
                       if numero_estacao(c) is not None
                       and ini <= numero_estacao(c) <= fim]
        print "%s: %d estacoes na tag tree" % (rede, len(codigos))

        for cod in codigos:
            ip = ip_da_estacao(cod, cfg)
            if ip is None:
                linhas.append([cod, rede, None, None, None, None, None,
                               "codigo sem numero final"])
                continue

            r = status_camera(ip)
            if "erro" in r:
                linhas.append([cod, rede, ip, None, None, None, None, r["erro"]])
                print "  FALHOU %s (%s): %s" % (cod, ip, r["erro"])
                continue

            uptime_s = r["deviceUpTime"]
            uptime_min = round(uptime_s / 60.0, 1) if uptime_s is not None else None
            linhas.append([cod, rede, ip, uptime_s, uptime_min,
                           r["totalRebootCount"], r["cpuUtilization"], None])

    ds = system.dataset.toDataSet(cabecalho, linhas)
    return ds


def exportar_reboot_frota(redes=("STA", "STB"), faixa=None, nome_csv="checar_reboot_frota.csv"):
    ds = checar_frota(redes, faixa=faixa)
    caminho = caminho_saida(nome_csv)
    system.file.writeFile(caminho, system.dataset.toCSV(ds, True, False))
    print "Exportado: %d linhas -> %s" % (ds.getRowCount(), caminho)
    return caminho


if __name__ == "__main__":
    print "Home: %s" % dir_usuario()
    print
    # Teste rapido: so STB-00007.
    exportar_reboot_frota(redes=("STB",), faixa=(7, 7), nome_csv="checar_reboot_stb_007.csv")
