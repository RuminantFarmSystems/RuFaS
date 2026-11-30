"""Isolated NASEM comparison worker; same JSON-lines contract as the local queue."""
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
        from comparacao_nasem import compare
        scenario=json.load(sys.stdin)
        with redirect_stdout(sys.stderr):
            result=compare(scenario,progress=lambda message:emit({'progresso':message}))
        emit({'resultado':result})
    except Exception as exc:
        import traceback
        traceback.print_exc(file=sys.stderr)
        emit({'resultado':dict(sucesso=False,status='falha_comparacao',mensagem=str(exc))})
        sys.exit(1)
