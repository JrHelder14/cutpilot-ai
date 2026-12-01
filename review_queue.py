"""Fila local; alterações de estado são explícitas e manuais."""
import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3

DB = Path(__file__).resolve().parent/'output'/'review_queue.sqlite3'
STATES = ('aguardando revisão','aprovado','rejeitado','publicado')


def connect(path=DB):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(path)
    db.execute('CREATE TABLE IF NOT EXISTS clips (id INTEGER PRIMARY KEY, file TEXT UNIQUE NOT NULL, status TEXT NOT NULL, metadata TEXT NOT NULL)')
    return db


def add(file, metadata, path=DB):
    file=Path(file).resolve()
    if not file.is_file() or file.suffix.lower()!='.mp4': raise ValueError('MP4 inexistente')
    with closing(connect(path)) as db:
        db.execute('INSERT OR IGNORE INTO clips(file,status,metadata) VALUES (?,?,?)',
                   (str(file),STATES[0],json.dumps(metadata,ensure_ascii=False)))
        db.commit()


def existing_files(path=DB):
    with closing(connect(path)) as db:
        return [row[0] for row in db.execute('SELECT file FROM clips')]


def set_status(identifier, status, path=DB):
    if status not in STATES: raise ValueError('status inválido')
    with closing(connect(path)) as db:
        row=db.execute('SELECT status FROM clips WHERE id=?',(identifier,)).fetchone()
        if not row: raise ValueError('vídeo não encontrado')
        if status=='publicado' and row[0]!='aprovado': raise ValueError('publicação manual exige aprovação prévia')
        db.execute('UPDATE clips SET status=? WHERE id=?',(status,identifier)); db.commit()


def edit_details(identifier, title, description, hashtags, path=DB):
    with closing(connect(path)) as db:
        row=db.execute('SELECT metadata FROM clips WHERE id=?',(identifier,)).fetchone()
        if not row: raise ValueError('vídeo não encontrado')
        data=json.loads(row[0]); data['revisao_manual']={**data.get('revisao_manual',{}),'titulo':title,'descricao':description,'hashtags':hashtags}
        db.execute('UPDATE clips SET metadata=? WHERE id=?',(json.dumps(data,ensure_ascii=False),identifier)); db.commit()


def recheck(identifier, path=DB):
    import quality
    with closing(connect(path)) as db:
        row=db.execute('SELECT file,metadata FROM clips WHERE id=?',(identifier,)).fetchone()
        if not row: raise ValueError('vídeo não encontrado')
        files=[x[0] for x in db.execute('SELECT file FROM clips WHERE id<>?',(identifier,))]
        data=json.loads(row[1]); data['quality']=quality.inspect(row[0],data,files)
        db.execute('UPDATE clips SET metadata=? WHERE id=?',(json.dumps(data,ensure_ascii=False),identifier)); db.commit()
        return data['quality']


def main():
    p=argparse.ArgumentParser(description='Fila local: publicação é sempre manual')
    sub=p.add_subparsers(dest='action',required=True)
    sub.add_parser('listar')
    for action in ('aprovar','rejeitar','publicado'):
        a=sub.add_parser(action); a.add_argument('id',type=int)
    a=sub.add_parser('verificar'); a.add_argument('id',type=int)
    a=sub.add_parser('editar'); a.add_argument('id',type=int); a.add_argument('--titulo',required=True); a.add_argument('--descricao',required=True); a.add_argument('--hashtags',nargs='*',default=[])
    args=p.parse_args()
    if args.action=='listar':
        with closing(connect()) as db:
            for id,file,status,metadata in db.execute('SELECT id,file,status,metadata FROM clips ORDER BY id'):
                print(json.dumps({'id':id,'arquivo':file,'status':status,'dados':json.loads(metadata)},ensure_ascii=False))
    elif args.action=='editar':
        try: edit_details(args.id,args.titulo,args.descricao,args.hashtags)
        except ValueError as exc: p.error(str(exc))
    elif args.action=='verificar':
        try: print(json.dumps(recheck(args.id),ensure_ascii=False,indent=2))
        except ValueError as exc: p.error(str(exc))
    else:
        try: set_status(args.id,{'aprovar':'aprovado','rejeitar':'rejeitado','publicado':'publicado'}[args.action])
        except ValueError as exc: p.error(str(exc))


if __name__=='__main__': main()
