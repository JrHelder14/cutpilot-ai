"""Reservas locais conservadoras para chamadas de narração de um lote.

Não calcula créditos ElevenLabs nem autoriza chamadas por si só.
"""
from contextlib import closing
from pathlib import Path
import sqlite3
import time

DB=Path(__file__).resolve().parent/'output'/'autopilot.sqlite3'


def connect(path=DB):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(path,timeout=10)
    db.execute('CREATE TABLE IF NOT EXISTS voice_batches (id TEXT PRIMARY KEY, max_calls INTEGER NOT NULL, max_chars INTEGER NOT NULL, approved INTEGER NOT NULL, created REAL NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS voice_reservations (id INTEGER PRIMARY KEY, batch_id TEXT NOT NULL, chars INTEGER NOT NULL, state TEXT NOT NULL, created REAL NOT NULL, FOREIGN KEY(batch_id) REFERENCES voice_batches(id))')
    db.commit(); return db


def create_batch(identifier,max_calls,max_chars,confirmed,path=DB):
    if not isinstance(identifier,str) or not identifier or len(identifier)>80: raise ValueError('Identificador inválido.')
    if type(max_calls) is not int or not 1<=max_calls<=3 or type(max_chars) is not int or not 1<=max_chars<=4500: raise ValueError('Orçamento inválido.')
    if confirmed is not True: raise ValueError('Confirme o orçamento do lote.')
    with closing(connect(path)) as db:
        db.execute('INSERT INTO voice_batches VALUES (?,?,?,?,?)',(identifier,max_calls,max_chars,1,time.time()));db.commit()


def reserve(identifier,chars,path=DB):
    if type(chars) is not int or not 1<=chars<=1500: raise ValueError('Quantidade de caracteres inválida.')
    with closing(connect(path)) as db:
        db.execute('BEGIN IMMEDIATE')
        batch=db.execute('SELECT max_calls,max_chars,approved FROM voice_batches WHERE id=?',(identifier,)).fetchone()
        if not batch or not batch[2]: raise ValueError('Lote não autorizado.')
        if db.execute("SELECT 1 FROM voice_reservations WHERE batch_id=? AND state IN ('reservada','incerta')",(identifier,)).fetchone(): raise ValueError('Há chamada pendente ou resultado incerto; confira antes de repetir.')
        calls,total=db.execute('SELECT count(*),coalesce(sum(chars),0) FROM voice_reservations WHERE batch_id=?',(identifier,)).fetchone()
        if calls>=batch[0] or total+chars>batch[1]: raise ValueError('Limite do lote atingido.')
        cursor=db.execute('INSERT INTO voice_reservations(batch_id,chars,state,created) VALUES (?,?,?,?)',(identifier,chars,'reservada',time.time()));db.commit()
        return cursor.lastrowid


def finish(identifier,state,path=DB):
    if state not in ('concluida','incerta'): raise ValueError('Estado inválido.')
    with closing(connect(path)) as db:
        cursor=db.execute("UPDATE voice_reservations SET state=? WHERE id=? AND state='reservada'",(state,identifier))
        if cursor.rowcount!=1: raise ValueError('Reserva não está pendente.')
        db.commit()


def generate_voice(identifier,text,voice_id,cache,path=DB):
    """Reutiliza cache antes de reservar; falha externa deixa reserva incerta."""
    import elevenlabs_voice
    try:
        return elevenlabs_voice.generate(text,voice_id,cache,allow_paid=False)
    except ValueError as exc:
        if str(exc)!='Narração não está em cache; gere a prévia após confirmar consumo.': raise
    reservation=reserve(identifier,len(text),path)
    try:
        try:
            result=elevenlabs_voice.generate(text,voice_id,cache,allow_paid=False)
        except ValueError as exc:
            if str(exc)!='Narração não está em cache; gere a prévia após confirmar consumo.': raise
            result=elevenlabs_voice.generate(text,voice_id,cache,allow_paid=True,max_chars=min(1500,len(text)))
    except Exception:
        finish(reservation,'incerta',path)
        raise
    finish(reservation,'concluida',path)
    return result
