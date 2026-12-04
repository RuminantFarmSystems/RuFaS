"""Isolated native temporal worker; same JSON-lines contract as the local queue."""
import json
import os
import sys
import tempfile
from pathlib import Path
from contextlib import redirect_stdout
os.environ.pop('DISPLAY',None)
os.environ.setdefault('MPLCONFIGDIR',str(Path(tempfile.gettempdir())/'rufas-matplotlib'))

def emit(payload):
    print(json.dumps(payload,ensure_ascii=False,allow_nan=False),flush=True,file=sys.__stdout__)

if __name__=='__main__':
    try:
        import sys
        sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
        from simulacao_temporal import simulate
        scenario=json.load(sys.stdin)
        with redirect_stdout(sys.stderr):
            if '--trajetoria' in sys.argv:
                result=simulate(scenario,progress=lambda message:emit({'progresso':message}),solver=sys.argv[-1])
            else:
                from temporal_pareado import paired
                result=paired(scenario,lambda message:emit({'progresso':message}))
        emit({'resultado':result})
    except Exception as exc:
        import traceback
        traceback.print_exc(file=sys.stderr)
        emit({'resultado':dict(sucesso=False,status='falha_simulacao',mensagem=str(exc))})
        sys.exit(1)
