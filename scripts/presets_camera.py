
"""
Leitura dos presets atuais das cameras das estacoes STA.
Alvo: Ignition 8.1 / Jython 2.7 - Script Console, Gateway Event ou botao Perspective.

Sugestao de local: Project Library -> cameras.presets

Estrutura validada no export de tags STA-00003 (sta39.json):

  [example_provider]Sites/RegionA/Stations/<CODIGO>/Camera
      UDT: Internas/Cameras/Hikvision/Camera
      Presets/PresetNNN/{Nome, Ativo, Azimute, Elevacao, Zoom Absoluto}   NNN = 000..031
      Preset Atual        -> ex.: "preset002"
      Nome Preset Atual
      Tem Camera
      API Camera / API URL -> ex.: http://192.0.2.39:9080  (Hikvision ISAPI)
      Picture/Request      -> .../ISAPI/Streaming/channels/101/picture
      Picture/Falha Captura Imagem
      PTZ/{Pan, Tilt, Zoom, PTZ Status, Is PTZ}

Os presets NAO estao em tabela de banco. A unica coisa de camera no banco e a
imagem capturada (TELEMETRIA_INTEGRADA -> imagens.imagem_s3), usada aqui apenas
como sinal de saude.
"""

import csv
import os
import re
import unicodedata
import system


# ---------------------------------------------------------------------------
# Configuracao
# ---------------------------------------------------------------------------

# Uma entrada por rede. O prefixo do codigo (STA / STB) escolhe a base.
#
# RS   confirmado no export de tags e no LEIAME dos scripts de coordenada.
# SC   a nomenclatura das pastas e IGUAL a do RS (STB-00010, zfill 5) - visto no
#      export estacoesstbig.json, 172 estacoes com pasta Camera, mesma UDT
#      Internas/Cameras/Hikvision. Prefixo confirmado no gateway em 2026-08-10
#      ([example_provider]Sites/RegionB/Stations/STB-00011).
REDES = {
    "STA": {
        "provider": "example_provider",
        "base": "Sites/RegionA/Stations",
        "confirmado": True,
    },
    "STB": {
        "provider": "example_provider",
        "base": "Sites/RegionB/Stations",
        "confirmado": True,
    },
}

# Candidatos testados por descobrir_base() quando a base nao esta confirmada.
CANDIDATOS_BASE = {
    "STB": [
        ("example_provider", "Sites/RegionB/Stations"),
        ("example_provider", "Sites/RegionC/Stations"),
        ("sc_dc_tags", "Estacoes"),
        ("sc_dc_tags", "Estacoes/Vale Itajai"),
    ],
}

DB_IMAGENS = "TELEMETRIA_INTEGRADA"

# Codigos da planilha vem como STA-003; as tags usam 5 digitos (STA-00003).
DIGITOS_CODIGO = 5

# Propriedades lidas de cada preset.
PROPS_PRESET = ["Nome", "Ativo", "Azimute", "Elevacao", "Zoom Absoluto"]

# O que conta como preset de regua. NAO existe lista fixa de quais presets
# deveriam existir: isso depende dos lances instalados naquela estacao e e
# calculado por build_planilha_semanal.py, que tem acesso ao Postgres.
# Aqui so se reporta o que EXISTE - foi confiar numa lista fixa que gerou
# falso positivo (acusar "Regua 3m" faltando em estacao de 2 lances).
MARCA_REGUA = "regua"

LIMITE_HORAS_SEM_IMAGEM = 6

ATIVIDADE_ALVO = "Complementacao de reguas"

# Caminhos sao resolvidos em tempo de execucao a partir do home do usuario -
# hardcodar "C:\Users\<nome>" quebra com acento no nome da pasta e quebra de
# novo quando o script sai do Designer e vai rodar no Gateway.
CANDIDATOS_AGENDA = [
    "Downloads/atividades_campo_presets.csv",
    "Documents/atividades_campo_presets.csv",
]

NOME_SAIDA = "presets_camera_status.csv"
NOME_SAIDA_DETALHE = "presets_camera_detalhe.csv"

# Usada quando o CSV nao esta acessivel na maquina que roda o script.
# Agenda de exemplo (valores ficticios).
AGENDA_PADRAO = [
    {"data": "2026-01-18", "estacao": "STA-004", "municipio": "City A"},
    {"data": "2026-01-17", "estacao": "STB-012", "municipio": "City B"},
    {"data": "2026-01-18", "estacao": "STB-013", "municipio": "City C"},
    {"data": "2026-01-19", "estacao": "STB-014", "municipio": "City D"},
    {"data": "2026-01-20", "estacao": "STB-006", "municipio": "City E"},
    {"data": "2026-01-21", "estacao": "STB-015", "municipio": "City F"},
    {"data": "2026-01-22", "estacao": "STB-016", "municipio": "City G"},
    {"data": "2026-01-23", "estacao": "STB-017", "municipio": "City H"},
]

logger = system.util.getLogger("cameras.presets")


def dir_usuario():
    """Home do usuario que roda a JVM (Designer ou Gateway).

    Via java.lang.System para nao depender de encoding da variavel de ambiente -
    e o que faz 'Usuario' virar 'Usuario' corretamente.
    """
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


def resolver_agenda(caminho=None):
    """Devolve o caminho do CSV da agenda, ou None se nao achar."""
    if caminho:
        return caminho if os.path.exists(caminho) else None
    base = dir_usuario()
    for rel in CANDIDATOS_AGENDA:
        p = os.path.join(base, *rel.split("/"))
        if os.path.exists(p):
            return p
    return None


# ---------------------------------------------------------------------------
# Utilitarios
# ---------------------------------------------------------------------------

def normalizar_codigo(codigo, digitos=DIGITOS_CODIGO):
    """STA-003 -> STA-00003. Devolve intacto o que nao casar com o padrao."""
    if not codigo:
        return codigo
    codigo = codigo.strip()
    if "-" not in codigo:
        return codigo
    prefixo, numero = codigo.rsplit("-", 1)
    if not numero.isdigit():
        return codigo
    return "%s-%s" % (prefixo, numero.zfill(digitos))


def sem_acento(txt):
    """'Régua 1m' -> 'regua 1m'. Evita depender de encoding na comparacao."""
    if txt is None:
        return ""
    if not isinstance(txt, unicode):
        txt = unicode(str(txt), "utf-8", "ignore")
    return unicodedata.normalize("NFKD", txt).encode("ascii", "ignore").strip().lower()


def rede_de(codigo):
    """STA-003 -> 'STA'. Decide qual base de tags usar."""
    return (codigo or "").strip().upper().split("-")[0]


def path_estacao(codigo):
    rede = REDES.get(rede_de(codigo))
    if rede is None:
        raise ValueError("Rede desconhecida para o codigo %r. "
                         "Adicione em REDES." % codigo)
    return "[%s]%s/%s" % (rede["provider"], rede["base"], normalizar_codigo(codigo))


def path_camera(codigo):
    return "%s/Camera" % path_estacao(codigo)


def descobrir_base(rede="STB", codigo_exemplo=None):
    """Testa os caminhos candidatos e diz qual responde ao browse.

    Rode uma vez no Script Console e grave o vencedor em REDES[rede]['base'].
    """
    achados = []
    for provider, base in CANDIDATOS_BASE.get(rede, []):
        caminho = "[%s]%s" % (provider, base)
        try:
            res = system.tag.browse(caminho)
            filhos = res.getResults()
        except:
            print "  x  %-52s (nao existe)" % caminho
            continue
        nomes = [unicode(r["name"]) for r in filhos]
        print "  OK %-52s %d filhos" % (caminho, len(nomes))
        for n in nomes[:5]:
            print "         %s" % n
        achados.append((provider, base, len(nomes)))

    if codigo_exemplo:
        print "\nTestando leitura de camera em %s:" % codigo_exemplo
        for provider, base, _ in achados:
            p = "[%s]%s/%s/Camera/Presets" % (provider, base,
                                              normalizar_codigo(codigo_exemplo))
            try:
                n = len(system.tag.browse(p).getResults())
                print "  OK %-60s %d presets" % (p, n)
            except:
                print "  x  %s" % p

    if not achados:
        print "Nenhum candidato respondeu. Liste os providers com:"
        print "  print system.tag.getConfiguration('', False)"
    return achados


def _valor(qv):
    """Valor de um QualifiedValue, ou None se a qualidade for ruim."""
    if qv is None or not qv.quality.isGood():
        return None
    return qv.value


# ---------------------------------------------------------------------------
# Leitura das tags
# ---------------------------------------------------------------------------

def listar_presets(codigo):
    """Nomes das pastas de preset da estacao (Preset000, Preset001, ...).

    Usa browse para nao depender do numero de slots; se o browse falhar,
    assume os 32 slots vistos no STA-00003.
    """
    base = "%s/Presets" % path_camera(codigo)
    try:
        res = system.tag.browse(base, {"tagType": "UdtInstance"})
        nomes = [str(r["name"]) for r in res.getResults()]
        if nomes:
            return sorted(nomes)
    except Exception, e:
        logger.warn("Browse falhou em %s: %s" % (base, e))
    return ["Preset%03d" % i for i in range(32)]


def ler_presets(codigo):
    """Lista de dicts, um por slot de preset, na ordem PresetNNN."""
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
        dados["nome_norm"] = sem_acento(dados.get("Nome"))
        # Slot vazio = sem nome e sem coordenada.
        dados["configurado"] = bool(dados["nome_norm"]) or dados.get("Azimute") is not None
        presets.append(dados)

    return presets


def ler_camera(codigo):
    """Estado geral da camera da estacao."""
    base = path_camera(codigo)
    paths = [
        "%s/Tem Camera" % base,
        "%s/Preset Atual" % base,
        "%s/Nome Preset Atual" % base,
        "%s/API Camera" % base,
        "%s/Picture/Falha Captura Imagem" % base,
        "%s/Picture/Falha Captura Recente Imagem" % base,
        "%s/PTZ/Is PTZ" % base,
        "%s/PTZ/PTZ Status" % base,
    ]
    v = system.tag.readBlocking(paths)
    return {
        "tem_camera": _valor(v[0]),
        "preset_atual": _valor(v[1]),
        "nome_preset_atual": _valor(v[2]),
        "api": _valor(v[3]),
        "falha_captura": _valor(v[4]),
        "falha_captura_recente": _valor(v[5]),
        "is_ptz": _valor(v[6]),
        "ptz_status": _valor(v[7]),
        "existe": v[0].quality.isGood() or v[3].quality.isGood(),
    }


def ler_ultima_imagem(codigos):
    """codigo -> horario da imagem mais recente (datasource separado das tags)."""
    if not codigos:
        return {}
    ph = ",".join(["?"] * len(codigos))
    sql = """
        select codigo, max(horario) as ultima
        from imagens.imagem_s3
        where upper(codigo) in (%s)
        group by codigo
    """ % ph
    rows = system.db.runPrepQuery(sql, [c.upper() for c in codigos], DB_IMAGENS)
    return dict((r["codigo"].upper(), r["ultima"]) for r in rows)


# ---------------------------------------------------------------------------
# Agenda da semana
# ---------------------------------------------------------------------------

def carregar_agenda(caminho=None, atividade=ATIVIDADE_ALVO):
    """Le o CSV semanal e devolve so as visitas da frente de reguas.

    Sem CSV acessivel, cai para AGENDA_PADRAO em vez de abortar - o script
    roda no Gateway, que normalmente nao enxerga o disco da sua maquina.
    """
    encontrado = resolver_agenda(caminho)
    if encontrado is None:
        logger.warn("CSV da agenda nao encontrado - usando AGENDA_PADRAO "
                    "(%d estacoes)." % len(AGENDA_PADRAO))
        return list(AGENDA_PADRAO)

    visitas = []
    f = open(encontrado, "rb")
    try:
        for linha in csv.DictReader(f, delimiter=";"):
            if atividade and linha.get("atividade", "").strip() != atividade:
                continue
            visitas.append({
                "data": linha.get("data", "").strip(),
                "estacao": linha.get("estacao", "").strip(),
                "municipio": linha.get("municipio", "").strip(),
            })
    finally:
        f.close()

    visitas.sort(key=lambda v: v["data"])
    return visitas


# ---------------------------------------------------------------------------
# Diagnostico
# ---------------------------------------------------------------------------

def presets_de_regua(presets):
    """Nomes dos presets de regua ATIVOS. Nao decide o que deveria existir -
    quem faz a conta e build_planilha_semanal.py, com os lances do Postgres."""
    nomes = []
    for p in presets:
        if not p["configurado"] or p.get("Ativo") is False:
            continue
        if MARCA_REGUA in p["nome_norm"]:
            nomes.append(p["Nome"])
    return nomes


# ---------------------------------------------------------------------------
# Correcao de nomenclatura - so o sufixo "m" que falta, nunca azimute/zoom/etc.
#
# Achado em 2026-08-10: STA-00005 tem presets "Regua 1", "Regua 2", "Regua 3"
# (sem o "m"), enquanto build_planilha_semanal.py espera "Regua 1m" etc. -
# aparecia como "falta criar" na planilha por causa do nome, nao porque o
# preset nao existe. Corrigir o NOME resolve sem duplicar preset na camera.
# ---------------------------------------------------------------------------

PADRAO_SEM_SUFIXO = re.compile(r"^regua (\d+)$")


def propor_renomeacoes(codigo):
    """Presets de regua cujo nome esta faltando o sufixo 'm' (ex.: 'Regua 1').
    So LE e devolve a lista de propostas - nao escreve nada na tag. Confira o
    resultado antes de passar para aplicar_renomeacoes()."""
    presets = ler_presets(codigo)
    propostas = []
    for p in presets:
        if not p["configurado"]:
            continue
        nome = (p.get("Nome") or "").strip()
        if PADRAO_SEM_SUFIXO.match(sem_acento(nome)):
            propostas.append((p["slot"], nome, nome + "m"))
    return propostas


def aplicar_renomeacoes(codigo, propostas):
    """Escreve o Nome novo nos slots de 'propostas' (saida de propor_renomeacoes).
    ESCREVE na tag ao vivo - so mexe na propriedade Nome, Azimute/Elevacao/Zoom
    ficam intactos, entao a posicao gravada no preset nao muda."""
    if not propostas:
        print "Nada para renomear."
        return
    base = "%s/Presets" % path_camera(codigo)
    paths = ["%s/%s/Nome" % (base, slot) for slot, _, _ in propostas]
    valores = [novo for _, _, novo in propostas]
    qualidades = system.tag.writeBlocking(paths, valores)
    for (slot, antigo, novo), q in zip(propostas, qualidades):
        status = "OK" if q.isGood() else "FALHOU (%s)" % q
        print "%s: %r -> %r  [%s]" % (slot, antigo, novo, status)


def tem_camera_real(cam, presets):
    """A tag 'Tem Camera' nao e confiavel: na STA-00003 ela volta False mesmo
    com 8 presets configurados e API preenchida. Entao a evidencia de que existe
    camera e ter preset configurado ou endereco de API, nao o flag."""
    if any(p["configurado"] for p in presets):
        return True
    if cam.get("api"):
        return True
    return bool(cam.get("tem_camera"))


def classificar_regua(cam, presets):
    """O que EXISTE de preset de regua. O que DEVERIA existir depende dos lances
    e e decidido fora daqui - ver build_planilha_semanal.py."""
    if not cam["existe"]:
        return "TAG_NAO_ENCONTRADA", "Alta"
    if not any(p["configurado"] for p in presets):
        return "SEM_PRESET", "Alta"
    if not presets_de_regua(presets):
        return "SEM_PRESET_REGUA", "Alta"
    return "TEM_PRESET_REGUA", "Conferir"


def classificar_camera(cam, presets, ultima, agora):
    """Saude da camera - diagnostico paralelo, nao veta o status de regua."""
    if not cam["existe"]:
        return "TAG_NAO_ENCONTRADA"
    if not tem_camera_real(cam, presets):
        return "SEM_CAMERA"
    if cam["falha_captura"]:
        return "FALHA_CAPTURA"
    if ultima is None:
        return "SEM_IMAGEM"
    if system.date.hoursBetween(ultima, agora) > LIMITE_HORAS_SEM_IMAGEM:
        return "IMAGEM_PARADA"
    return "OK"


def montar_status(caminho_csv=None):
    """Uma linha por estacao da agenda de reguas."""
    agora = system.date.now()
    visitas = carregar_agenda(caminho_csv)
    codigos = [normalizar_codigo(v["estacao"]) for v in visitas]
    imagens = ler_ultima_imagem(codigos)

    cabecalho = ["data_visita", "estacao", "rede", "municipio", "status_regua",
                 "prioridade", "presets_regua", "qtd_presets",
                 "status_camera", "tem_camera_tag", "is_ptz", "preset_atual",
                 "nome_preset_atual", "ultima_imagem", "dias_sem_imagem"]
    linhas = []

    for v in visitas:
        cod = normalizar_codigo(v["estacao"])
        try:
            cam = ler_camera(cod)
            presets = ler_presets(cod) if cam["existe"] else []
        except ValueError, e:
            logger.warn("%s: %s" % (cod, e))
            cam = {"existe": False, "tem_camera": None, "is_ptz": None,
                   "preset_atual": None, "nome_preset_atual": None,
                   "api": None, "falha_captura": None}
            presets = []
        ultima = imagens.get(cod.upper())

        status_regua, prioridade = classificar_regua(cam, presets)
        status_camera = classificar_camera(cam, presets, ultima, agora)
        reguas = presets_de_regua(presets)

        linhas.append([
            v["data"],
            cod,
            rede_de(cod),
            v["municipio"],
            status_regua,
            prioridade,
            " | ".join([unicode(r) for r in reguas]),
            len([p for p in presets if p["configurado"]]),
            status_camera,
            cam["tem_camera"],
            cam["is_ptz"],
            cam["preset_atual"],
            cam["nome_preset_atual"],
            system.date.format(ultima, "yyyy-MM-dd HH:mm") if ultima else None,
            system.date.daysBetween(ultima, agora) if ultima else None,
        ])

    return system.dataset.toDataSet(cabecalho, linhas)


def montar_detalhe(caminho_csv=None):
    """Uma linha por preset configurado - o 'antes' para comparar pos-visita."""
    visitas = carregar_agenda(caminho_csv)

    cabecalho = ["estacao", "rede", "slot", "nome", "ativo",
                 "azimute_bruto", "azimute_graus",
                 "elevacao_bruto", "elevacao_graus",
                 "zoom_bruto", "zoom_x"]
    linhas = []

    def escala(v):
        # O Designer mostra azimute 1409 como 140,9 graus e zoom 104 como 10,4x:
        # os valores das tags sao x10.
        return None if v is None else round(float(v) / 10.0, 1)

    for v in visitas:
        cod = normalizar_codigo(v["estacao"])
        try:
            presets = ler_presets(cod)
        except ValueError, e:
            logger.warn("%s: %s" % (cod, e))
            continue
        for p in presets:
            if not p["configurado"]:
                continue
            linhas.append([cod, rede_de(cod), p["slot"], p["Nome"], p["Ativo"],
                           p["Azimute"], escala(p["Azimute"]),
                           p["Elevacao"], escala(p["Elevacao"]),
                           p["Zoom Absoluto"], escala(p["Zoom Absoluto"])])

    return system.dataset.toDataSet(cabecalho, linhas)


def exportar_csv(caminho=None, caminho_detalhe=None, caminho_csv=None):
    caminho = caminho or caminho_saida(NOME_SAIDA)
    caminho_detalhe = caminho_detalhe or caminho_saida(NOME_SAIDA_DETALHE)

    pasta = os.path.dirname(caminho)
    if pasta and not os.path.exists(pasta):
        os.makedirs(pasta)

    ds = montar_status(caminho_csv)
    system.file.writeFile(caminho, system.dataset.toCSV(ds, True, False))

    dd = montar_detalhe(caminho_csv)
    system.file.writeFile(caminho_detalhe, system.dataset.toCSV(dd, True, False))

    logger.info("Exportado %d estacoes e %d presets" % (ds.getRowCount(), dd.getRowCount()))
    return caminho, caminho_detalhe


# ---------------------------------------------------------------------------
# Execucao direta no Script Console
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    _fonte = resolver_agenda()
    print "Home: %s" % dir_usuario()
    print "Agenda: %s" % (_fonte or "AGENDA_PADRAO (CSV nao encontrado)")
    print

    for rede, cfg in sorted(REDES.items()):
        marca = "confirmado" if cfg["confirmado"] else "NAO CONFIRMADO"
        print "Rede %-5s [%s]%s  (%s)" % (rede, cfg["provider"], cfg["base"], marca)
    print

    ds = montar_status()
    fmt = "%-12s %-12s %-5s %-18s %-40s %-16s %s"
    print fmt % ("DATA", "ESTACAO", "REDE", "STATUS REGUA", "PRESETS DE REGUA",
                 "STATUS CAMERA", "DIAS S/ IMG")
    for i in range(ds.getRowCount()):
        dias = ds.getValueAt(i, "dias_sem_imagem")
        print fmt % (
            ds.getValueAt(i, "data_visita"),
            ds.getValueAt(i, "estacao"),
            ds.getValueAt(i, "rede"),
            ds.getValueAt(i, "status_regua"),
            ds.getValueAt(i, "presets_regua") or "-",
            ds.getValueAt(i, "status_camera"),
            dias if dias is not None else "-",
        )
