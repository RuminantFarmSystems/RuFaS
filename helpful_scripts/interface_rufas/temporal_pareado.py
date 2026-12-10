"""Two fresh interpreter processes; equal initial conditions, independent trajectories."""
import json
import subprocess
import sys
from pathlib import Path


def indicators(series,price=2.75):
    milk=sum(r['leite_kg'] for r in series);cost=sum(r['custo_lactantes'] for r in series)
    ms=sum(r['ms_lactantes'] for r in series);cowdays=sum(r['lactantes'] for r in series)
    div=lambda a,b:a/b if b else None
    for r in series:
        r['receita_leite']=r['leite_kg']*price
        r['margem_alimentar']=r['receita_leite']-r['custo_lactantes']
        r['custo_por_kg']=div(r['custo_lactantes'],r['leite_kg'])
        r['eficiencia_ms']=div(r['leite_kg'],r['ms_lactantes'])
        r['ms_por_lactante']=div(r['ms_lactantes'],r['lactantes'])
        r['custo_por_lactante']=div(r['custo_lactantes'],r['lactantes'])
    return dict(receita_total=milk*price,margem_alimentar_total=milk*price-cost,leite_total_kg=milk,custo_total=cost,ms_total_kg=ms,custo_por_kg=div(cost,milk),eficiencia_ms=div(milk,ms),leite_por_lactante=div(milk,cowdays),custo_por_lactante=div(cost,cowdays))


def paired(body,progress):
    from simulacao_temporal import parameters
    body=parameters(body)[0];runs={}
    worker=Path(__file__).with_name('worker_temporal.py')
    for solver in ('nativo','linear'):
        progress('Executando trajetória '+solver+'…')
        with subprocess.Popen([sys.executable,'-u',str(worker),'--trajetoria',solver],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=sys.stderr,text=True) as proc:
            proc.stdin.write(json.dumps(body));proc.stdin.close();result=None
            for line in proc.stdout:
                event=json.loads(line)
                if 'progresso' in event:progress(solver+': '+event['progresso'])
                if 'resultado' in event:result=event['resultado']
            proc.wait()
        if not result or not result.get('sucesso'):
            return dict(sucesso=False,mensagem='Trajetória '+solver+' falhou: '+str((result or {}).get('mensagem','motor interrompido')),trajetorias=runs,falha=result)
        result['notas']=['Trajetória '+solver+' do ensaio pareado; prevalecem as hipóteses no relatório pai.', 'Catálogo comum, preços em R$, multíparas; sem premix fixo.']
        result['indicadores']=indicators(result['serie'],body['preco_leite_kg']);runs[solver]=result
    if runs['nativo']['populacao_inicial']!=runs['linear']['populacao_inicial']:raise ValueError('Populações iniciais não coincidem.')
    if [r['data'] for r in runs['nativo']['serie']] != [r['data'] for r in runs['linear']['serie']]:raise ValueError('Datas não coincidem.')
    differences={}
    for key,a in runs['nativo']['indicadores'].items():
        b=runs['linear']['indicadores'][key]
        differences[key]=dict(absoluta=b-a if a is not None and b is not None else None,percentual=100*(b-a)/a if a not in (None,0) and b is not None else None)
    import hashlib
    root=worker.parents[2]
    sources=['helpful_scripts/interface_rufas/temporal_pareado.py','helpful_scripts/interface_rufas/temporal_linear.py','helpful_scripts/interface_rufas/lp_nativo.py','helpful_scripts/interface_rufas/comparacao_nasem.py','helpful_scripts/nrc2001_dieta_lp/alimentos_precos.csv']
    hashes={p:hashlib.sha256((root/p).read_bytes()).hexdigest() for p in sources}
    return dict(fontes=hashes,sucesso=True,tipo='temporal_pareado',modelo='nasem-pareado-mesmas-11-v2',parametros=body,trajetorias=runs,diferencas=differences,
        notas=['Receita estimada supondo venda de todo o leite produzido, sem descontos de qualidade ou leite destinado aos bezerros. Margem alimentar = receita do leite menos custo das dietas das lactantes. Não é lucro líquido; exclui recria, mão de obra e outros custos.', 'Duas trajetórias reais: só os lotes em lactação mudam de solver; demais grupos mantêm o nativo.',
        'Mesma população multípara inicial, semente, datas, clima, catálogo e preços de Goiás em R$/kg MS. Sem estoque limitado e sem premix fixo neste ensaio temporal.',
        'LP usa o mesmo NativeLinearProblem do comparador: mesmas 11 funções, exigências por animal agregadas pelo RuFaS, perdas, alimentos e limites. As três funções não lineares recebem aproximações locais e são conferidas no original. As trajetórias divergem depois do início.',
        'Coorte adulta multípara fechada: sem novilhas iniciais e sem compras de reposição nas duas trajetórias. Nascimentos e descartes nativos são preservados. A população pode diminuir.',
        'Indicadores usam apenas lactantes. Custo acumulado / leite acumulado, não média simples dos custos/kg diários.',
        'Mesma semente não impede divergência do rebanho após o início: cada dieta afeta o estado e a sequência de eventos.'])
