"""Sequential lecture queue. Individual failures must not abort the batch."""
from pathlib import Path
from datetime import datetime
import json
import traceback
import uuid
from core import process, atomic

def run_batch(jobs,dest,stop,progress,log,runner=process,on_result=None):
    dest=Path(dest).resolve()
    dest.mkdir(parents=True,exist_ok=True)
    report=dest/('queue_'+datetime.now().strftime('%Y%m%d_%H%M%S')+'_'+uuid.uuid4().hex[:8]+'.json')
    records=[{'source':str(path),'status':'Ожидает','output':None,'errors':[]} for path,opt in jobs]
    def persist():
        try:atomic(report,json.dumps(records,ensure_ascii=False,indent=2))
        except OSError as exc:log(f'Не удалось сохранить отчёт очереди: {exc}')
    persist()
    n=len(jobs)
    for i,(path,opt) in enumerate(jobs):
        if stop.is_set():break
        prefix=f'[{i+1}/{n}] {Path(path).name}'
        rec=records[i];rec['status']='Обработка';persist()
        log(prefix)
        def update(f,msg):
            progress(None if f is None else (i+max(0,min(1,f)))/n,prefix+' · '+msg)
        try:
            out,status,errors=runner(path,dest,opt,stop,update,log)
            rec.update(status=status,output=str(out),errors=list(errors))
        except Exception as exc:
            rec.update(status='Ошибка',errors=[str(exc)])
            log(traceback.format_exc())
        persist()
        if on_result:on_result(dict(rec))
        log(prefix+' · '+rec['status'])
        if stop.is_set() or rec['status']=='Остановлено':break
    done=sum(r['status']=='Готово' for r in records)
    failed=sum(r['status'] in ('Ошибка','Завершено с ошибками') for r in records)
    pending=sum(r['status'] in ('Ожидает','Остановлено') for r in records)
    status=f'Очередь: готово {done}/{n}, ошибок {failed}, осталось {pending}'
    errors=[Path(r['source']).name+': '+err for r in records for err in r['errors']]
    log(status);log('Отчёт очереди: '+str(report))
    if not pending:progress(1,status)
    return dest,status,errors
