"""CBC sequential LP approximation of the ELEVEN original NASEM conditions.

Same feed quantities, RationConfig and objective. Eight conditions are affine
(after multiplying composition ratios by positive DMI); energy and both protein
conditions are linearized locally. Only the ORIGINAL functions approve a diet.
Trust bounds and phase-I slacks are numerical devices, not nutrition changes.
"""
import sys
import time
from pathlib import Path
import numpy as np
from scipy.optimize import OptimizeResult
from rufas_solver import RationOptimizer, AnimalCombination
try:
    import pulp
except ImportError:
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'.deps-comparacao'))
    import pulp

TOL=1e-5
RATIO_NAMES={'NDF_constraint_lower','NDF_constraint_upper','forage_NDF_constraint','fat_constraint'}


class NativeLinearProblem:
    def __init__(self,config):
        self.config=config;self.optimizer=RationOptimizer();self.optimizer.set_constraints(config)
        self.conditions=self.optimizer._select_constraints(AnimalCombination.LAC_COW)
        if len(self.conditions)!=11:raise ValueError('Esperadas exatamente 11 condições NASEM.')
        self.names=[c['fun'].__name__ for c in self.conditions]
        self.bounds=np.array(RationOptimizer._build_bounds(config),float)
        self.prices=np.array(config.price_list,float)
        self.scales=np.array([1000. if 'protein' in n else 100. if ('calcium' in n or 'phosphorus' in n) else 10. if ('energy' in n or 'DMI' in n) else 25. for n in self.names])
        self.affine_scales=self.scales*np.array([max(1.,config.initial_dry_matter_requirement) if n in RATIO_NAMES else 1. for n in self.names])

    def original(self,x):
        if sum(x)<=0:raise ValueError('Consumo de MS deve ser positivo.')
        values=np.array([c['fun'](np.asarray(x,float),self.config) for c in self.conditions],float)
        if not np.all(np.isfinite(values)):raise ValueError('Função nutricional não finita.')
        return values

    def transformed(self,x):
        g=self.original(x)
        return g*np.array([sum(x) if n in RATIO_NAMES else 1. for n in self.names])/self.affine_scales

    def checks(self,x):
        raw=self.original(x)
        checks=[dict(nome=n,folga=float(v),escala=float(scale),unidade=('g/dia' if ('protein' in n or 'calcium' in n or 'phosphorus' in n) else 'Mcal/dia' if 'energy' in n else 'kg MS/dia' if 'DMI' in n else '% MS'),atendida=bool(v>=-TOL*scale)) for n,v,scale in zip(self.names,raw,self.scales)]
        return checks

    def feasible(self,x):
        return bool(np.all(self.original(x)>=-TOL*self.scales) and np.all(x>=self.bounds[:,0]-1e-7) and np.all(x<=self.bounds[:,1]+1e-7))

    def linearize(self,x):
        g=self.transformed(x);jac=np.zeros((11,len(x)))
        for i,(lo,hi) in enumerate(self.bounds):
            if hi-lo<1e-10:continue
            step=1e-4*max(1.,abs(x[i]));a=x.copy();b=x.copy()
            a[i]=max(lo,x[i]-step);b[i]=min(hi,x[i]+step)
            jac[:,i]=(self.transformed(b)-self.transformed(a))/(b[i]-a[i])
        return g,jac

    def build(self,x,radius,elastic=False):
        g,jac=self.linearize(x)
        model=pulp.LpProblem('NASEM_mesmas_11',pulp.LpMinimize)
        variables=[pulp.LpVariable(f'x_{feed.rufas_id}',lowBound=float(max(lo,x[i]-radius)),upBound=float(min(hi,x[i]+radius))) for i,(feed,(lo,hi)) in enumerate(zip(self.config.feeds_used,self.bounds))]
        slacks=[]
        for j,name in enumerate(self.names):
            expr=float(g[j])+pulp.lpSum(float(jac[j,i])*(v-float(x[i])) for i,v in enumerate(variables))
            if elastic:
                slack=pulp.LpVariable('restauracao_'+name,lowBound=0);slacks.append(slack);expr+=slack
            model.addConstraint(expr>=0,name)
        cost=pulp.lpSum(float(c)*v for c,v in zip(self.prices,variables))
        model.setObjective(pulp.lpSum(slacks)+1e-9*cost if elastic else cost)
        return model,variables

    def solve(self,initial,progress=None,max_rounds=100):
        started=time.perf_counter();x=np.clip(np.array(initial,float),self.bounds[:,0],self.bounds[:,1]);history=[]
        if len(x)!=len(self.prices):raise ValueError('Vetor inicial não coincide com alimentos.')
        price_scale=max(1.,abs(self.prices@x));radius=max(1.,self.config.initial_dry_matter_requirement*.12)
        def violation(z):return float(np.maximum(-self.original(z)/self.scales,0).sum())
        def merit(z):return float(self.prices@z)/price_scale+1000*violation(z)
        best=x.copy() if self.feasible(x) else None
        termination='limite_rodadas'
        for iteration in range(1,max_rounds+1):
            current_merit=merit(x)
            model,variables=self.build(x,radius)
            model.solve(pulp.PULP_CBC_CMD(msg=False,timeLimit=15))
            elastic=False
            if model.status!=pulp.LpStatusOptimal or model.sol_status!=pulp.LpSolutionOptimal:
                elastic=True;model,variables=self.build(x,radius,True);model.solve(pulp.PULP_CBC_CMD(msg=False,timeLimit=15))
            if model.status!=pulp.LpStatusOptimal or model.sol_status!=pulp.LpSolutionOptimal:
                termination='LP_sem_otimo';break
            proposed=np.array([v.value() for v in variables],float)
            step=proposed-x;accepted=False;alpha=1.
            for _ in range(18):
                candidate=np.clip(x+alpha*step,self.bounds[:,0],self.bounds[:,1])
                if merit(candidate)<current_merit-1e-10 or (self.feasible(candidate) and self.feasible(x) and abs(self.prices@(candidate-x))<1e-8 and np.max(abs(candidate-x))<1e-5):
                    accepted=True;break
                alpha*=.5
            if accepted:
                actual_step=float(np.max(abs(candidate-x)));x=candidate
                if self.feasible(x) and (best is None or self.prices@x<self.prices@best):best=x.copy()
                if actual_step<1e-6 and self.feasible(x):termination='estacionario';break
                if alpha>=.99:radius=min(radius*1.3,15.)
            else:
                actual_step=0.;radius*=.5
            history.append(dict(rodada=iteration,custo=float(self.prices@x),consumo_ms=float(sum(x)),amido_pct=float(sum(v*f.starch for v,f in zip(x,self.config.feeds_used))/sum(x)),erro_estado=float(np.max(abs(step))/max(1.,np.max(abs(x)))),violacao_original=violation(x),raio=radius,fase_restauracao=elastic,passo_aceito=accepted))
            if progress:progress(f'PuLP/CBC: LP {iteration}, custo {self.prices@x:.4f}, violação original {violation(x):.3g}.')
            if radius<1e-6:
                termination='estacionario' if best is not None else 'sem_viabilidade';break
        final=best if best is not None else x
        success=bool(self.feasible(final) and termination=='estacionario')
        return OptimizeResult(x=final,fun=float(self.prices@final),success=success,status=0 if success else 1,message=termination,nit=iteration,tempo_segundos=time.perf_counter()-started),history
