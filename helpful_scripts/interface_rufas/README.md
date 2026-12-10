# NASEM: RuFaS original e PuLP/CBC com as mesmas 11 condições

## Escopo da revisão

O caminho PuLP agora usa as mesmas variáveis de quantidade por alimento, preços,
estoques, limites, exigências e as **11 funções nutricionais originais** do RuFaS.
Não há alterações no catálogo, alimentos selecionados, preços, premix, estoques,
teto de caroço nem composição dos alimentos. `rufas_solver.Formulator` continua
somente preparando as entradas do comparador. Seu `solve()` antigo não é usado.

O estudo `helpful_scripts/nasem2021_dieta_lp/dieta_pulp.py`, com 26 condições e
equações próprias, permanece intacto como referência, sem ser o motor da tela.
O identificador novo é `comparacao-nasem-mesmas-11-v2`.

## Formulação comum

As variáveis são kg MS de cada alimento por vaca/dia, incluindo premix fixo
quando presente. A função objetivo é soma de preço por kg MS × quantidade.
As 11 funções de `RationOptimizer` são:

1. calcium_constraint
2. phosphorus_constraint
3. protein_constraint_lower
4. protein_constraint_upper
5. NDF_constraint_lower
6. NDF_constraint_upper
7. forage_NDF_constraint
8. fat_constraint
9. DMI_constraint_upper
10. DMI_constraint_lower
11. NASEM_net_energy_constraint

O `RationConfig` é comum no comparador: mesmos requisitos iniciais e atuais,
peso, perdas de metano/N urinário, alimentos e limites. Não se usa uma exigência
própria do LP nem faixa exclusiva de consumo. O campo `consumo_referencia` foi
retirado; requisições antigas com esse campo preenchido são rejeitadas com uma
explicação. Os limites fisiológicos integrantes das 11 condições são preservados.
O teto opcional de custo é conferido após resolver, nos dois caminhos, pois o
método nativo original não recebe essa condição adicional.

## Por que o LP ainda é uma aproximação

O nativo chama `RationOptimizer.attempt_optimization()`, usando SciPy/SLSQP sem
modificar o núcleo. `lp_nativo.NativeLinearProblem` resolve LPs sequenciais por
PuLP 2.9.0/CBC. Oito condições são afins: Ca, P, DMI mínima/máxima e quatro de
composição após multiplicação pela MS positiva. As duas funções de PM e a de
energia continuam não lineares e recebem aproximações locais por diferenças
finitas. Os coeficientes vêm das próprias funções nativas; não das equações de
PM/energia do LP histórico. Não existe equivalência linear global para essas três.

Cada LP tem exatamente os mesmos 11 nomes de condições. Regiões de confiança
limitam passos temporariamente; se necessário uma fase I usa folgas auxiliares
para restaurar viabilidade. São mecanismos numéricos, não novos limites
nutricionais. Folgas nunca aprovam uma dieta: só as 11 funções ORIGINAIS e os
limites físicos aprovam o resultado final. Há limite de 100 LPs, 15 s por CBC,
teste de descida/viabilidade e estacionariedade local. Não há fallback para SLSQP
no caminho PuLP nem resultado predefinido favorecendo qualquer solver.

O JSON inclui `mesmas_restricoes_nutricionais`, `mesmas_variaveis`, exigências,
perdas e histórico com violações originais, raio e fase de restauração. A
conferência cruzada avalia agora as mesmas condições e deve coincidir para
soluções aprovadas. Pequenas diferenças numéricas de custo não indicam superioridade.

## Integração temporal

Cada trajetória executa um processo novo do motor `SimulationEngine` em modo
ANIMALS_ONLY. `temporal_linear.attach()` prepara um RationConfig com as MESMAS
exigências nativas agregadas por animal, MS/PM iniciais e perdas que o lote
receberia no caminho nativo. Usa o mesmo NativeLinearProblem do comparador, aplica
a dieta aprovada pelo procedimento nativo e confere novamente após arredondar.
Os demais grupos continuam no nativo. Dietas e estados divergem ao longo das
trajetórias; igualdade de configuração é referente ao mesmo estado do lote,
não a exigir que rebanhos que já divergiram tenham requisitos idênticos.

População, catálogo, preços e manejo desta seção foram preservados: coorte
holandesa adulta multípara fechada, sem novilhas iniciais nem compras de reposição;
nascimentos e descartes ativos. Preços comuns de Goiás, sem estoque limitado e
sem premix fixo neste ensaio. Os campos do comparador pontual não alteram esse
cenário. Semente comum não fixa os eventos posteriores, pois estados e consumo
de números aleatórios podem divergir. Falha de um solver é reportada, sem troca
silenciosa pelo outro. Receita e margem alimentar continuam iguais em definição.

## Convenções e limites científicos

A comparação fiel preserva também convenções problemáticas do original: amido
em kg/dia numa correção com referência percentual; tratamento de não gestante
antes de DEL 100; e oferta de PM nativa documentada como NRC mesmo quando a
configuração seleciona NASEM. Ambos os caminhos usam as mesmas funções. Não se
corrigem essas diferenças escondido só em um solver. As 11 condições não cobrem
todos os minerais, vitaminas e aminoácidos nem certificam ingestão real ou saúde.
Aprovação significa viabilidade no modelo e tolerância numérica, não ótimo global.

## Uso local, saídas e verificação

Python 3.12/3.13 com dependências RuFaS e PuLP 2.9.0. A instalação local opcional
`.deps-comparacao/` é ignorada no Git; em outra máquina use:

```bash
python -m pip install -r helpful_scripts/interface_rufas/requirements-comparacao.txt
python abrir_interface.py --port 8080
```

`--lan` permite o celular na mesma rede, usando `http://IP_DO_NOTEBOOK:8080`.
Sem essa opção, o padrão é acesso somente pelo notebook. Reinicie o servidor
após alterar código Python. A interface mantém a fila, cancelamento, JSON e CSV.
Uma tarefa por vez, até três na fila, limite total de 10 minutos; cancelamento
encerra o grupo de processos, inclusive CBC. Não se exige Metabase.

POST `/api/comparacao/jobs` ou `/api/temporal/jobs`; GET `/api/.../jobs/<id>`;
POST `/api/.../jobs/<id>/cancel`. Resultados são preservados em
`output/estudo_dieta/`. O leite é meta no comparador e cálculo do RuFaS no temporal.
Receita pressupõe venda integral do leite; margem alimentar não é lucro líquido.

```bash
python -m unittest discover -s helpful_scripts/interface_rufas -p test_lp_nativo.py -v
python -m unittest discover -s helpful_scripts/interface_rufas -p test_comparacao.py -v
python -m unittest discover -s helpful_scripts/interface_rufas -p test_pareado.py -v
```

Os PDFs anteriores descrevem a versão de 26 condições; precisam ser lidos como
histórico da implementação, não como formulação desta revisão de 11 condições.
