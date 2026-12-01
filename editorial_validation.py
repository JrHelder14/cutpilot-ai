"""Preparação offline e validação conservadora para revisão editorial."""
import argparse
import json
import math
import os
import subprocess
from pathlib import Path

import clipper


def prepare(candidate, rows, length, index):
    start=float(candidate['gameplay']['start']); speech_start=float(candidate['inicio']); speech_end=float(candidate['fim'])
    if not all(math.isfinite(v) for v in (start,speech_start,speech_end,length)) or not 0<=start<speech_start<speech_end<=length:
        raise ValueError('Intervalo de candidato inválido.')
    left=max(0,start-5); right=min(length,speech_end+5)
    if right-left>60: raise ValueError('Contexto excede limite de 60 segundos do Gemini existente.')
    excerpts=[{'start':r['start'],'end':r['end'],'text':r['text']} for r in rows if r['end']>left and r['start']<right]
    if not any(r['start']<=speech_start+.01 and r['end']>=speech_end-.01 and r['text']==candidate['fala'] for r in excerpts):
        raise ValueError('A fala não corresponde à transcrição no intervalo informado.')
    positions=[left,(left+right)/2,max(left,right-.1)]
    return {'index':index,'contexto':{'inicio':left,'fim':right},'fala':{'inicio':speech_start,'fim':speech_end,'texto':candidate['fala']},
            'gameplay_preliminar':candidate['gameplay'],'transcricao':excerpts,'quadros':[{'tempo':round(t,3),'arquivo':f'c{index}_q{i}.jpg'} for i,t in enumerate(positions,1)],
            'mudanca_visual_maxima':candidate.get('mudanca_visual_maxima'),
            'estado':'aguardando revisão humana ou análise autorizada',
            'decisao':'não avaliado','motivo':'Evidências visuais ainda não foram interpretadas nem comparadas ao texto.',
            'limitacoes':['Quadros amostrados não demonstram continuidade nem desfecho.',
                          'Movimento não é reconhecimento de ação; identidade do jogo não verificada.',
                          'Timestamps e falas exigem conferência; duração da voz é preliminar.']}


def evaluate(response, prepared, repeated=False):
    """Resposta atual Gemini pode rejeitar, mas não comprova história completa."""
    result=response.get('result',response) if isinstance(response,dict) else None
    if not isinstance(result,dict) or type(result.get('rejeitar')) is not bool:
        return {'decisao':'rejeitado','motivo':'Resposta incompleta ou sem booleano rejeitar.'}
    if repeated: return {'decisao':'rejeitado','motivo':'Sobreposição com episódio informado pelo operador.'}
    if result['rejeitar']: return {'decisao':'rejeitado','motivo':'A análise rejeitou o candidato.'}
    if any(not isinstance(result.get(k),str) or not result[k].strip() for k in ('titulo','gancho','roteiro','evidencia','incertezas')):
        return {'decisao':'rejeitado','motivo':'Resposta incompleta; evidências, incertezas e campos editoriais são obrigatórios.'}
    if not prepared.get('transcricao') or not prepared.get('quadros'):
        return {'decisao':'rejeitado','motivo':'Faltam transcrição ou quadros de contexto.'}
    return {'decisao':'revisão humana necessária','motivo':'O esquema atual não comprova causa, consequência ou correspondência entre fala e imagens.',
            'proposta':{'gancho':result['gancho'],'resumo':result['roteiro'],
                        'gameplay_preliminar':[prepared['gameplay_preliminar']], 'fala_original':prepared['fala'],
                        'evidencia_alegada':result['evidencia'],'incertezas':result['incertezas'],
                        'duracao_voz':'desconhecida; ajustar após geração autorizada',
                        'enquadramento':'facecam e HUD exigem marcação e revisão humana'}}


def main():
    p=argparse.ArgumentParser(description='Preparar até três candidatos offline para revisão')
    p.add_argument('video',type=Path);p.add_argument('transcricao',type=Path);p.add_argument('diagnostico',type=Path)
    p.add_argument('--saida',type=Path,required=True);p.add_argument('--quantidade',type=int,default=3)
    args=p.parse_args()
    if not 1<=args.quantidade<=3: p.error('quantidade deve ser de 1 a 3')
    length=clipper.duration(args.video); rows=clipper.load_transcript(args.transcricao,length)
    candidates=json.loads(args.diagnostico.read_text(encoding='utf-8'))
    if not isinstance(candidates,list): raise ValueError('Diagnóstico inválido.')
    prepared=[prepare(c,rows,length,i) for i,c in enumerate(candidates[:args.quantidade],1)]
    args.saida.mkdir(parents=True,exist_ok=False)
    for candidate in prepared:
        for frame in candidate['quadros']:
            subprocess.run(['ffmpeg','-v','error','-n','-ss',str(frame['tempo']),'-i',str(args.video.resolve()),
                            '-frames:v','1','-vf','scale=640:-2',str(args.saida/frame['arquivo'])],check=True,timeout=30)
    report={'fonte':str(args.video.resolve()),'modelo':os.environ.get('GEMINI_MODEL') or 'não configurado neste processo',
            'quantidade':len(prepared),'solicitacoes_externas':0,'solicitacoes_potenciais':len(prepared),
            'cache':'não verificado; chave exata depende da requisição Gemini',
            'estimativa_tokens':'indisponível sem consulta ao provedor',
            'candidatos':prepared}
    with (args.saida/'relatorio.json').open('x',encoding='utf-8') as f: json.dump(report,f,ensure_ascii=False,indent=2)
    print('Preparados',len(prepared),'candidatos; nenhuma chamada externa.')


if __name__=='__main__': main()
