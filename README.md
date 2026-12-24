# cameras — presets, calibração e diagnóstico de frota (STA/STB)

Scripts Jython (Ignition Script Console) para gerenciar as câmeras PTZ da
frota de estações hidrometeorológicas, via ISAPI e tags do Ignition.

## Estrutura

- `scripts/` — ferramentas de diagnóstico e escrita usadas internamente
  (checagem de reboot, offset de norte, comparação de preset, sincronização
  de UDT). Ver comentário no topo de cada arquivo para o que faz e como
  rodar.
- `share/` — os dois scripts do dia a dia (`checar_presets.py` e
  `camera_estacao.py`), com README próprio detalhando uso passo a passo.

## Convenções da frota

- IP fixo por estação: `192.0.2.<NNN>` (STA) / `198.51.100.<NNN>` (STB),
  sem depender de tag de IP.
- 1 lance de 1 metro = 1 preset de câmera. RS conta o lance do zero; SC usa
  cota absoluta.
- Credenciais da câmera via variáveis de ambiente `CAMERA_USER`/`CAMERA_PASS`
  (setadas no processo do Ignition Gateway) — não hardcoded no código.

## Calibração de norte

Rotina de calibração via landmark/estrada + ISAPI, documentada nos scripts
de referência (`checar_referencia_stb001.py`). Quando o landmark está muito
próximo (erro de GPS), usa-se referência de bússola com lat/lon da estação.
