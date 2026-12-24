# Scripts de preset de camera (STA/STB)

Dois scripts Jython pra rodar direto no **Ignition Script Console**. Nao
precisam de nenhuma pasta especifica no PC de quem roda - os CSVs gerados
vao pra pasta `Downloads` do usuario.

## Antes de rodar

1. Abra o Designer do Ignition, va em **Script Console** (Tools > Script Console).
2. Abra o arquivo `.py` desejado num editor de texto, copie o conteudo inteiro.
3. Cole no Script Console.
4. **Edite o topo do arquivo** (`CODIGO`, `REDE`, e `PRESETS_A_ADICIONAR` se for
   o caso de escrita) pra apontar pra estacao certa **antes** de colar/rodar.
5. Rode com o botao de play ou `Ctrl+R`.

## `checar_presets.py` - so leitura, nao escreve nada

Mostra os presets configurados de uma estacao em dois lugares diferentes
onde essa informacao fica guardada:

1. Tags UDT `Camera/Presets/PresetNNN` (fonte de verdade, usada pela camera
   em si).
2. Dataset `Camera/Camera - 1/Preset/Datasets/Opcoes` (usado por uma tela de
   UI, e uma copia separada que precisa ser sincronizada manualmente).

No final ele compara os dois lugares em duas camadas:

- **Secao 3** - quais slots existem em cada lugar (presenca).
- **Secao 4** - pros slots presentes nos dois lados, se os VALORES batem
  (nome, pan/tilt, zoom, ativo), usando a mesma conversao que
  `camera_estacao.py` usa pra escrever o Opcoes. Qualquer divergencia
  aparece como `PresetNNN DIVERGE: ...` com o valor de cada lado.

Use este script sempre que quiser so **conferir** o estado de uma estacao,
sem risco nenhum de alterar nada.

## `camera_estacao.py` - escreve tags e o dataset Opcoes

Faz 4 coisas em sequencia, sempre nessa ordem:

1. Le todos os presets da estacao e salva os que ja estao configurados num
   CSV em `Downloads` (registro do "antes", antes de qualquer escrita).
2. Acha slots vazios (nunca configurados) e escreve a lista
   `PRESETS_A_ADICIONAR` neles. **Nunca sobrescreve um preset que ja existe.**
   Se nao houver slots vazios suficientes pra tudo que esta na lista, o
   script aborta sem escrever nada.
3. Exporta um CSV de detalhe com todos os presets configurados da estacao
   (incluindo os que acabaram de ser escritos).
4. Sincroniza o dataset `Opcoes` a partir dos mesmos presets configurados.

### Pontos de atencao

- **Confira `CODIGO`/`REDE` antes de rodar.** O script imprime um aviso no
  inicio dizendo pra qual estacao ele vai rodar - leia esse aviso antes de
  deixar continuar.
- **Pergunte antes de fechar a lista `PRESETS_A_ADICIONAR`.** Nao presuma
  que so os 4 cardeais (Norte/Leste/Sul/Oeste) bastam - pode haver presets
  extras que a pessoa responsavel pela estacao queira incluir.
- **O passo 4 (sincronizar Opcoes) pode alterar valores de slots que ja
  existiam la**, nao so adicionar os novos. O script imprime um aviso
  `AVISO: N slot(s) vao ter valores alterados` mostrando o valor antigo e o
  novo pra cada um - leia essa lista com atencao antes de considerar o run
  como "so adicionei presets novos".
- Os valores de Azimute/Elevacao/Zoom Absoluto sao gravados no valor real
  (graus ou x de zoom), **nao multiplicado por 10**.
- O offset de norte (`offsetNorte`) da camera e calibrado e salvo separado,
  no Console de Imagens (app local) - isso NAO e feito por este script.

## Se algo parecer errado depois de rodar

O CSV de backup gerado no passo 1 (`presets_<estacao>_backup_<data_hora>.csv`,
em `Downloads`) tem o estado de todos os presets configurados **antes** da
escrita - use ele pra comparar/reverter manualmente se precisar.
