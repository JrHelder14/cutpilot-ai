"""Planos editoriais para revisão; nenhum modelo executa comandos ou publica."""
import math
import os
import re
from difflib import SequenceMatcher

import creator
from editorial import tokenize


def draft_from_analysis(analysis, source, start, end, transcript, authorized):
    """Cria rascunho extrativo; a análise e a identidade da fonte exigem conferência."""
    if isinstance(analysis,dict) and isinstance(analysis.get('result'),dict):
        analysis=analysis['result']
    if not isinstance(analysis, dict) or analysis.get('rejeitar') is not False:
        raise ValueError('A análise deve ser um candidato não rejeitado.')
    if authorized is not True: raise ValueError('Confirme as permissões da fonte.')
    if not isinstance(source,(str,os.PathLike)) or not str(source).strip(): raise ValueError('Informe o caminho da mídia original no campo de fonte Gemini.')
    if isinstance(start,bool) or isinstance(end,bool) or not isinstance(start,(int,float)) or not isinstance(end,(int,float)) or not math.isfinite(start) or not math.isfinite(end) or start<0 or end<=start:
        raise ValueError('Informe tempos válidos: início não negativo e fim maior que início.')
    if not isinstance(transcript,str) or not transcript.strip() or len(transcript)>12000:
        raise ValueError('Informe a transcrição correspondente.')
    evidence=analysis.get('evidencia'); title=analysis.get('titulo','')
    if not isinstance(evidence,str) or not evidence.strip() or not isinstance(title,str):
        raise ValueError('A análise precisa de título e evidências.')
    sentences=[s.strip() for s in re.split(r'(?<=[.!?])\s+',transcript.strip()) if 20<=len(s.strip())<=1500 and s.strip().endswith(('.', '!', '?'))]
    if not sentences: raise ValueError('Não há fala completa suficiente; escreva o roteiro manualmente.')
    # Somente falas literais; não transforma opinião em fato nem inventa narrativa.
    chosen=[]
    for sentence in sentences[:3]:
        if len(' '.join(chosen+[sentence]))>1500: break
        chosen.append(sentence)
    text=' '.join(chosen)
    project={'source':str(source),'authorized':True,'voice_provider':'elevenlabs','layout':'generic','hook':'',
             'credit':'','permissions':'','segments':[{'start':start,'end':end,'text':text,'audio':'','layout':'generic'}]}
    plan={'version':1,'profile':'rapidos','title':title[:4000], 'hook':'',
          'context':'Falas literais do streamer; revisar erros de transcrição.',
          'development':text,'demonstration':'Fonte selecionada; correspondência visual requer revisão.',
          'commentary':'','conclusion':'','evidence':evidence[:4000], 'project':project}
    validate_plan(plan)
    return plan


class DiagnosticProvider:
    """Reutiliza sinais já calculados; movimento não é compreensão de cena."""
    def analyze(self, report, count, profile):
        if profile not in ('rapidos', 'completos') or type(count) is not int or not 1 <= count <= 10:
            raise ValueError('Perfil ou quantidade inválidos.')
        if not isinstance(report, list) or len(report) > 10000:
            raise ValueError('Diagnóstico inválido.')
        rows = []
        for item in report:
            if not isinstance(item, dict):
                raise ValueError('Candidato inválido.')
            start, end, score = (float(item[k]) for k in ('start', 'end', 'score'))
            if not all(math.isfinite(x) for x in (start, end, score)) or start < 0 or end <= start or not 0 <= score <= 100:
                raise ValueError('Intervalo ou pontuação inválidos.')
            rows.append(dict(item, start=start, end=end, score=score))
        low, high = (20, 45) if profile == 'rapidos' else (61, 90)
        # Preferência, não limiar: intervalos completos fora da faixa continuam disponíveis.
        rows.sort(key=lambda x: (low <= x['end']-x['start'] <= high, x['score']), reverse=True)
        result = []
        for item in rows:
            text = ' '.join(tokenize(str(item.get('text', ''))))
            if any(min(item['end'], x['end']) > max(item['start'], x['start']) or
                   (text and SequenceMatcher(None, text, ' '.join(tokenize(str(x.get('text', ''))))).ratio() >= .8)
                   for x in result):
                continue
            result.append(item)
            if len(result) >= count:
                break
        for item in result:
            item['director_status'] = 'diagnóstico; revisão humana necessária'
            item['director_note'] = 'Pontuação heurística anterior; não comprova relevância, contexto ou ação visual.'
        return result


def validate_plan(plan):
    """Valida estrutura e mídia; não comprova fatos nem permissões."""
    if not isinstance(plan, dict) or plan.get('version') != 1:
        raise ValueError('Plano deve ter version 1.')
    if plan.get('profile') not in ('rapidos', 'completos'):
        raise ValueError('Perfil inválido.')
    for key in ('title', 'hook', 'context', 'development', 'demonstration', 'commentary', 'conclusion', 'evidence'):
        value = plan.get(key, '')
        if not isinstance(value, str) or len(value) > 4000:
            raise ValueError('Campo editorial inválido: ' + key)
    if not plan.get('evidence', '').strip():
        raise ValueError('Informe evidências para revisão humana.')
    project = plan.get('project')
    if not isinstance(project, dict):
        raise ValueError('Projeto Creator ausente.')
    # O fluxo de geração em Creator nunca autoriza geração paga na renderização.
    creator.validate(project)
    seconds = sum(float(s['end']) - float(s['start']) for s in project['segments'])
    chars = sum(len(s['text']) for s in project['segments'])
    return {'project': project, 'duration': round(seconds, 2), 'characters': chars,
            'warning': 'Revisão humana obrigatória: fatos, imagem, direitos e sincronização não foram comprovados. Caracteres não equivalem a créditos.'}
