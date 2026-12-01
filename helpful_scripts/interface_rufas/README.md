# Comparação NASEM: RuFaS não linear nativo × PuLP/CBC

## Objetivo atual do trabalho

Executar o otimizador não linear **original do RuFaS** e comparar com o estudo
linear iterativo NASEM, com dieta, custo, consumo, tempo, convergência e conferência
cruzada. A interface atual é exclusivamente NASEM. Objetivo: custo mínimo por
vaca/dia para uma meta fixa de leite. Não há maximização de litros.

O identificador atual é `comparacao-nasem-nativo-vs-pulp-v1`. Os PDFs e resultados
anteriores da versão v4.1 descrevem uma interface de planejamento com chamada
própria ao SLSQP, não esta comparação. Essa camada anterior continua no código
para referência, mas `Formulator.solve()` não é o motor da tela comparativa.

## Os dois caminhos realmente executados

**Não linear:** `RationOptimizer.attempt_optimization()` em
`RUFAS/biophysical/animal/ration/ration_optimizer.py`. É a classe original,
sem subclasses, sem troca de suas funções de restrição e sem patch do SLSQP.
Recebe os objetos NASEMFeed, exigências nativas e a dieta inicial determinística
via `previous_ration`, parâmetro público do método. Os 11 balanços nativos são
conferidos novamente após a chamada, além dos limites de alimentos e premix.

**Linear:** `LinearFormulation` em `comparacao_nasem.py`, adaptação das equações de
`helpful_scripts/nasem2021_dieta_lp/dieta_pulp.py` para as entradas comuns. PuLP
modela; CBC resolve cada LP. Entre rodadas são atualizados consumo, amido%, fator
microbiano e PB microbiana. Até 100 rodadas, diferença relativa máxima <1e-8.
Exige status Optimal de cada LP e recálculo final das restrições com o estado da
própria dieta, não apenas os coeficientes congelados da última rodada.

Os arquivos originais `RUFAS/`, `input/`, `nrc2001_dieta_lp/` e
`nasem2021_dieta_lp/` permanecem intactos.

## O que é comum e o que difere

Comuns: perfil HO, peso, peso adulto, DEL, paridade, gestação, meta/composição do
leite, biblioteca NASEM, alimentos selecionados, preços convertidos para R$/kg MS,
limites de estoque, teto de caroço e premix fixo de 0,49 kg MS/dia. Tifton não é
substituído por outro feno: usam-se os candidatos com correspondência validada
na biblioteca comum. Os ajustes de absorção e cálcio específicos do script LP
original não são aplicados silenciosamente à biblioteca comum.

O perfil inicial vem da holandesa HO 115561 na população de exemplo do RuFaS.
Valores extraídos do animal/configuração e hipóteses ficam no JSON. Ambos recebem
os mesmos valores efetivos que o usuário informa. O ganho estrutural utilizado
no LP é derivado da entrada fisiológica do calculador nativo para esse perfil;
as fórmulas de energia de crescimento dos modelos continuam distintas. Reservas
são zero neste estudo. O LP é para vacas multíparas (paridade >=2).

Diferentes: equações de energia/proteína/absorção, exigências, faixa de consumo e
conjunto de restrições. O nativo normalmente permite consumo entre 70% e 130% do
previsto e PM até 1,5 vez o mínimo, além de FDN máxima. O LP inclui PB máxima,
amido máximo, PDR mínima, combinações de fibra, gordura suplementar e cinco
macrominerais. Tem 26 condições do estudo mais limites/budget quando aplicável.

O campo opcional de consumo de referência do LP reproduz a ideia do script:
a faixa fica entre o previsto pela equação e o valor informado. Em branco, ambos
os extremos são o consumo previsto pela equação, sem supor que o consumo da
Tabela 21-1 vale para qualquer vaca. O valor 29,4 kg só deve ser usado como uma
referência explícita, não como uma constante universal.

O nativo calcula com exigências, metano e N urinário fixados pela candidata
inicial de referência; o LP atualiza seus próprios estados/perdas entre rodadas.
As perdas da referência vêm dos módulos nativos de metano IPCC e excreção.
Não se usa a solução de um solver como partida obrigatória do outro.

O orçamento é uma restrição no LP. A API nativa não aceita esse balanço extra:
o resultado nativo é conferido posteriormente contra o teto, sem modificar o
método original. Se exceder o teto, é rejeitado na comparação.

**Não é um experimento que isola apenas o algoritmo.** Um custo menor não prova
superioridade de SLSQP ou CBC. A interface avalia cada dieta nos dois modelos e
mostra as condições que deixam de ser atendidas no outro. Essa é uma comparação
de formulações/implementações e suas hipóteses.

## Convenções do original que não são corrigidas ocultamente

O otimizador original passa kg de amido/dia à correção dNDF com referência 26 em
% MS. Isso é preservado para executar o nativo como solicitado. Também se
preserva o tratamento original de não gestante antes de DEL 100, que pode criar
exigência gestacional positiva a partir de pesos uterinos ausentes/zero.
As correções `NASEMRequirementsAdapter` e a unidade corrigida do planejador
anterior não são usadas neste caminho. Limitações são declaradas no resultado.
O teste de comparação registra que a classe original foi chamada e impede
qualquer uso acidental de `Formulator.solve()`.

## Estoque, tempo e falhas

Comparação diária no DEL inicial. Dias de disponibilidade e número de lactantes
convertem estoque total em limite uniforme por vaca/dia. Não se simula reprodução,
evolução corporal nem o horizonte completo. Vazio = sem teto de estoque; zero =
sem uso. O leite é meta, não previsão. Não há certificação de vitaminas, todos os
minerais, nove aminoácidos ou ótimo global do modelo não linear.

Uma falha nativa não descarta o resultado do LP e vice-versa. O status global
`sucesso` indica que o relatório foi produzido; `duas_dietas_validas` indica
aprovação de ambos em suas condições. Cada lado tem seu próprio status e sucesso.
Resultados não aprovados não têm custo/dieta apresentados como válidos na tela.

Tempo mede cada resolução sem importações/preparação inicial. Iterações SLSQP e
rodadas LP não são a mesma operação. O CBC tem limite de 15 s por LP. O limite da
tarefa é 600 s. Cancelamento/timeout encerram o grupo de processos do worker,
incluindo o CBC em POSIX. Uma tarefa executa por vez, até três na fila.

## Instalação local e rede

Use Python 3.12/3.13 com as dependências do RuFaS instaladas. Acrescente PuLP:

```bash
python -m pip install -r helpful_scripts/interface_rufas/requirements-comparacao.txt
python abrir_interface.py --port 8080
```

A dependência é PuLP 2.9.0 com CBC. A instalação local desta revisão está em
`.deps-comparacao/` (ignorada no Git); o worker procura ali se o pacote não estiver
no ambiente. Essa pasta não deve ser versionada. Outra máquina pode instalar
normalmente no próprio ambiente com o comando acima.

Celular na mesma rede Wi-Fi: `abrir_interface.py --lan --port 8080` e acessar
`http://IP_WIFI_DO_NOTEBOOK:8080`. Sem --lan, a escuta continua em loopback.
Origin deve corresponder a Host, sem CORS irrestrito. O notebook mantém os cálculos.

## Arquivos, API e evidências

- `comparacao_nasem.py`: entradas comuns, chamada nativa, LP iterativo e conferência cruzada.
- `worker_comparacao.py`: processo isolado, protocolo JSON-lines.
- `jobs_nasem.py`: fila histórica agora também agenda comparação.
- `test_comparacao.py`: testes dos dois caminhos reais, falhas e conferências.
- `interface/app.js`, `index.html`: comparação e download.

POST `/api/comparacao/jobs`; GET `/api/comparacao/jobs/<id>`;
POST `/api/comparacao/jobs/<id>/cancel`. Perfil e alimentos usam as rotas nativas
já existentes. Os antigos endpoints de planejamento permanecem para referência,
mas a tela comparativa não os utiliza.

JSON salvo em `output/estudo_dieta/comparacao_<id>.json`, incluindo entradas,
referência, constantes, dietas, restrições, estados, versões e hashes das fontes.

```bash
env -u DISPLAY MPLCONFIGDIR=/tmp/rufas-mpl python -m unittest discover -s helpful_scripts/interface_rufas -p test_comparacao.py -v
```

O script PuLP original preservado continua reproduzindo seu caso de referência:
R$40,35/dia, 29,4 kg MS e 7 rodadas nesta revisão. Esse número não deve ser
comparado diretamente com a tela se perfil, composição, consumo ou candidatos
forem diferentes. Os resultados anteriores não são certificados científicos.

## Evolução temporal na página

A seção temporal executa duas trajetórias NASEM, conforme descrito abaixo. A
comparação pontual continua independente e utiliza os campos do seu próprio
formulário. Gráficos SVG são locais, sem Metabase obrigatório. CSV e JSON podem
ser usados em análises externas.

POST `/api/temporal/jobs`; GET `/api/temporal/jobs/<id>`; POST
`/api/temporal/jobs/<id>/cancel`. A fila usa os mesmos limites e encerramento de
processos dos demais ensaios. Parâmetros: data entre 2013 e 2019 (clima disponível),
1–365 dias, 20–300 vacas iniciais solicitadas, intervalo 1–60 dias, semente positiva,
preço do leite entre 0 e 30 R$/kg. Duração permitida não garante viabilidade nutricional.
Resultados ficam em `output/estudo_dieta/temporal_<id>.json`.

A comparação é em R$ da tabela de preços do projeto; a versão temporal antiga
com preços Midwest em UM foi substituída. Não se representa o custo econômico
completo da fazenda. O código original de simulação e os arquivos de entrada não
são alterados. Configurações específicas do ensaio são aplicadas em memória.

## Atualização: duas trajetórias NASEM

A seção temporal agora executa o ensaio pareado (`temporal_pareado.py`). Cada
trajetória usa um interpretador novo para isolar singletons do RuFaS. Mesmas
datas, clima, semente e população inicial verificada por ID, peso, DEL e paridade.
A configuração efetiva é salva no JSON. Os lotes em lactação usam respectivamente
RationOptimizer original e a **mesma LinearFormulation** do comparador, através
de `temporal_linear.py`. A dieta LP é aplicada com o procedimento nativo de oferta
e avaliação nutricional. Os demais grupos permanecem no otimizador nativo.
Falha do LP interrompe a trajetória, sem fallback para o nativo.

Este ensaio substitui a versão temporal anterior da tela: usa catálogo comum e
preços de Goiás convertidos para R$/kg MS em ambos os caminhos. Não utiliza os
estoques/valores editados na comparação pontual. Não inclui premix fixo (q=0 nos
dois caminhos), nem restrição de estoque. População inicial multípara: frações
0/0,5/0,3/0,2/0 para paridades 1/2/3/4/5; a coorte é fechada, conforme a seção de correção abaixo.
Se novas primíparas entrarem em lactação, o LP é interrompido, porque o estudo
original é multíparo. Portanto, uma duração anual não garante execução aprovada.

Perfil LP: médias do lote, composição do leite do módulo RuFaS, reservas zero,
consumo da equação do estudo. Os modelos diferem em exigências e restrições;
não se isola apenas o algoritmo. Há também arredondamento das dietas na aplicação
nativa. Mesma semente assegura início reprodutível, mas não eventos idênticos após
a divergência de trajetórias, inclusive consumo diferente de números aleatórios.
Auditoria dos LPs guarda dia, lote, perfil, rodadas e restrições finais.

A tabela e os gráficos apresentam custo/kg leite, eficiência leite/MS, custo e
leite por lactante/dia e totais acumulados. Custo e MS são apenas das lactantes,
incluindo custo formulado nas baias segundo a população do registro diário.
Indicadores do período usam razões de somas; custo/kg não é média simples dos
valores diários. Zero no denominador é indisponível, não zero nem infinito.
Diferenças são LP menos nativo; percentuais usam o nativo como base. CSV tem
coluna solver. JSON contém as duas trajetórias, hipóteses, diagnósticos e hashes.
Os PDFs antigos que dizem que PuLP não controla a trajetória ficaram desatualizados.

### Correção do ensaio com reformulação periódica e margem

A coorte comparativa passou a ser adulta fechada: heiferI/II/III iniciais e mercado
de reposição zerados, limiar de compra zero, nos dois caminhos. A rotina nativa de
nascimento e descarte continua ativa. Isso impede que o estudo multíparo seja
aplicado a novas primíparas vindas de novilhas/reposição. A população pode cair;
não se representa uma fazenda aberta com reposição. A proteção de paridade do LP
continua ativa. Esta mudança altera as condições e os números dos ensaios anteriores.

Na camada adaptadora de ambas as trajetórias, uma lista vazia de alimentos no
caminho nativo de entrada em baia nova é reconstruída pelo mapeamento do grupo
(`get_ration_feeds`), evitando erro de dimensão em bounds; nenhum solver é trocado.
O núcleo permanece intacto. O defeito original usa chaves do dicionário de grupos
como se fossem IDs de alimentos naquele caminho de `_add_animal_to_pen_and_id_map`.

Preço do leite é configurável em R$/kg, padrão 2,75, tanto na comparação pontual
como no ensaio temporal. É um parâmetro econômico de relatório, sem alterar o
objetivo de menor custo. Receita estimada = leite produzido × preço, supondo venda
integral. Margem alimentar = receita estimada − dieta das lactantes; não é lucro
líquido. Não desconta leite destinado aos bezerros, qualidade, mão de obra, recria
ou outros custos. CSV/JSON incluem receitas e margens diárias e acumuladas.
Alimento disponível não é alimento obrigatório: quantidade zero é admissível.
