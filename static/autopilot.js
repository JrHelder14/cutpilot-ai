// Interface do orquestrador; chamadas pagas exigem confirmação explícita.
(()=>{
const panel=document.createElement('section'); panel.id='autopilot'; panel.className='panel';
panel.innerHTML=`<div class="page-heading"><div><small>PRODUÇÃO GUIADA</small><h2>Autopilot</h2><p>Da fonte autorizada ao vídeo pronto para sua revisão.</p></div><span class="pill">Uma produção por vez</span></div>
<ol class="production-steps" aria-label="Etapas da produção"><li data-step="fonte">Fonte</li><li data-step="transcricao">Transcrição</li><li data-step="analise">Análise</li><li data-step="roteiro">Roteiro</li><li data-step="voz">Narração</li><li data-step="montagem">Montagem</li><li data-step="revisao">Revisão</li></ol>
<div class="source-notice"><strong>Antes de começar</strong><p>Use conteúdo autorizado. Gemini recebe quadros e transcrição; confirme custos e limites da sua conta. O download do YouTube e o monitoramento remoto estão temporariamente indisponíveis.</p></div>
<label>Arquivo local ou URL direta de mídia<input id="ap-url" placeholder="Caminho local ou https://exemplo.com/video.mp4"></label>
<p>Links de páginas YouTube são identificados, mas a aquisição está desabilitada enquanto não houver aprovação aplicável da plataforma.</p>
<label class="check"><input id="ap-rights" type="checkbox"> Confirmo os direitos de uso e edição da fonte.</label>
<label class="check"><input id="ap-external" type="checkbox"> Autorizo enviar quadros e transcrição ao Gemini e conferi as condições da conta.</label>
<button type="button" id="ap-start">Iniciar produção</button>
<p id="ap-message" role="status"></p><p id="ap-state">Nenhuma tarefa selecionada.</p>
<button type="button" id="ap-continue" class="secondary" hidden>Continuar tarefa</button><button type="button" id="ap-cancel" class="secondary" hidden>Encerrar tarefa</button>
<div id="ap-review" hidden><h3>Revisar roteiro e composição</h3><p>Confira o vídeo original e escolha trechos reais. A região de webcam é manual; não confirme enquadramentos incertos.</p>
<video id="ap-source" controls preload="metadata" style="max-width:100%;max-height:360px"></video>
<p id="ap-candidate"></p><p id="ap-evidence"></p><label>Roteiro<textarea id="ap-script" rows="6"></textarea></label>
<details class="technical-details"><summary>Configurações avançadas · intervalos e enquadramento</summary><p>Confira estas marcações antes de aprovar o roteiro e a composição.</p><div class="grid"><label>Gameplay — início (s)<input id="ap-game-start" type="number" step="0.01"></label><label>Gameplay — fim (s)<input id="ap-game-end" type="number" step="0.01"></label>
<label>Fala original — início (s)<input id="ap-speech-start" type="number" step="0.01"></label><label>Fala original — fim (s)<input id="ap-speech-end" type="number" step="0.01"></label>
<label>Layout da fala<select id="ap-layout"><option value="presenter_safe">Apresentador em destaque</option><option value="generic">Quadro integral</option><option value="split_streamer_top">Streamer em cima / gameplay abaixo</option></select></label>
<label>Mudança para split (s; opcional)<input id="ap-switch" type="number" step="0.01"></label></div>
<p>Para split, informe a webcam normalizada (0 a 1) após conferir a fonte. Mudanças de posição exigem revisão manual; não use uma região incerta.</p>
<div class="grid"><label>Webcam X<input id="ap-x" type="number" step="0.001"></label><label>Webcam Y<input id="ap-y" type="number" step="0.001"></label><label>Largura<input id="ap-w" type="number" step="0.001"></label><label>Altura<input id="ap-h" type="number" step="0.001"></label></div></details>
<label class="check"><input id="ap-approved" type="checkbox"> Revisei e aprovo o roteiro, os intervalos e o enquadramento.</label><button type="button" id="ap-approve">Aprovar roteiro e composição</button><button type="button" class="secondary" id="ap-reject">Rejeitar roteiro e encerrar</button></div>
<div id="ap-voice" hidden><h3>Autorização de narração</h3><button type="button" id="ap-estimate">Conferir voz e estimativa</button><pre id="ap-estimate-text"></pre>
<label>Limite de caracteres para uma chamada<input id="ap-max" type="number" min="1" max="1500"></label><label class="check"><input id="ap-voice-confirm" type="checkbox"> Autorizo uma chamada para o roteiro e voz exibidos, até o limite informado, inclusive se o cache ficar indisponível.</label><button type="button" id="ap-voice-go">Autorizar narração e continuar</button></div>
<div id="ap-result" hidden><h3>Resultado aguardando revisão</h3><video id="ap-video" controls preload="metadata" style="max-height:500px;max-width:100%"></video><p id="ap-result-id"></p><a href="#biblioteca">Abrir Biblioteca</a></div>`;
document.querySelector('#processar').after(panel);
const link=document.createElement('a');link.href='#autopilot';link.textContent='Autopilot';document.querySelector('aside nav').append(link);
const el=id=>panel.querySelector('#ap-'+id); let id=null,estimate=null,loadedReview=null,timer=null;
function fail(e){el('message').textContent=e.message||String(e)}
function number(name){const v=el(name).value;if(v==='')throw Error('Informe '+name+'.');const n=Number(v);if(!Number.isFinite(n))throw Error('Valor inválido: '+name);return n}
async function refresh(){if(!id)return;try{const r=await fetch('/api/autopilot/'+encodeURIComponent(id));const j=await r.json();if(!r.ok)throw Error(j.error||'Tarefa indisponível');const d=j.data||{};
const stageMap={aquisicao:'fonte',transcricao:'transcricao',selecao:'analise',analise:'analise',roteiro:'roteiro',revisao:'roteiro',autorizacao_voz:'voz',voz:'voz',montagem:'montagem',qualidade:'revisao',concluida:'revisao'};const steps=[...panel.querySelectorAll('[data-step]')],current=steps.findIndex(s=>s.dataset.step===stageMap[j.stage]);steps.forEach((step,index)=>{step.classList.toggle('current',index===current);step.classList.toggle('done',current>=0&&index<current);if(index===current)step.setAttribute('aria-current','step');else step.removeAttribute('aria-current')});
el('state').textContent=`Tarefa ${id} — etapa: ${j.stage}; estado: ${j.state}${j.worker_active?' (processando)':''}. Progresso por etapa; percentual indisponível.`;
if(d.error||j.worker_error)el('message').textContent=d.error||j.worker_error;
el('continue').hidden=j.worker_active||!['pronta','falha local','em andamento'].includes(j.state);
el('cancel').hidden=j.worker_active||['concluida','cancelada','resultado incerto'].includes(j.state);
const editing=j.stage==='revisao'||(j.stage==='montagem'&&j.state==='falha local');el('review').hidden=!editing;el('voice').hidden=j.stage!=='autorizacao_voz';el('result').hidden=j.stage!=='concluida';
if(editing&&loadedReview!==id){loadedReview=id;el('script').value=d.script||'';el('evidence').textContent='Evidências: '+(d.script_evidence||d.analysis?.result?.evidencia||'não informadas');el('candidate').textContent='Candidato sugerido: '+(d.candidate?`${d.candidate.start}–${d.candidate.end} s`:'não informado');el('source').src='/api/autopilot/'+encodeURIComponent(id)+'/source';}
if(j.stage==='montagem'&&j.state==='falha local')el('message').textContent=(d.error||'Falha na montagem.')+' Ajuste a composição sem alterar o roteiro; a voz será reutilizada.';
if(j.stage==='concluida'&&d.review_id){el('video').src='/api/clips/'+d.review_id+'/video';el('result-id').textContent='Biblioteca: ID '+d.review_id+' — aguardando revisão.';}
if(j.worker_active){clearTimeout(timer);timer=setTimeout(refresh,2000)}
}catch(e){fail(e)}}
el('start').onclick=async()=>{try{el('message').textContent='';const r=await post('/api/autopilot',{url:el('url').value,rights:el('rights').checked,external:el('external').checked});id=r.id;loadedReview=null;await refresh()}catch(e){fail(e)}};
el('continue').onclick=async()=>{try{await post('/api/autopilot/'+id+'/continue',{});el('message').textContent='';await refresh()}catch(e){fail(e)}};
el('cancel').onclick=async()=>{try{if(!confirm('Encerrar esta tarefa sem publicar?'))return;await post('/api/autopilot/'+id+'/cancel',{confirmed:true});await refresh()}catch(e){fail(e)}};
el('reject').onclick=async()=>{try{if(!confirm('Rejeitar o roteiro e encerrar esta tarefa?'))return;await post('/api/autopilot/'+id+'/cancel',{confirmed:true});await refresh()}catch(e){fail(e)}};
el('approve').onclick=async()=>{try{const gs=number('game-start'),ge=number('game-end'),ss=number('speech-start'),se=number('speech-end'),layout=el('layout').value;
const face=layout==='split_streamer_top'?[number('x'),number('y'),number('w'),number('h')]:null;
let comp=[{start:ss,end:se,layout,...(face?{facecam:face}:{})}];
if(layout==='split_streamer_top'&&el('switch').value!==''){const t=number('switch');comp=[{start:ss,end:t,layout:'presenter_safe'},{start:t,end:se,layout,facecam:face}]}
await post('/api/autopilot/'+id+'/approve',{script:el('script').value,gameplay:[{start:gs,end:ge,layout:'gameplay'}],speech:[ss,se],compositions:comp,confirmed:el('approved').checked});estimate=null;el('message').textContent='';await refresh()}catch(e){fail(e)}};
el('estimate').onclick=async()=>{try{const r=await fetch('/api/autopilot/'+id+'/voice-estimate');const j=await r.json();if(!r.ok)throw Error(j.error);estimate=j;el('max').value=j.characters;el('voice-confirm').checked=false;el('estimate-text').textContent=`Voz: ${j.voice_id}\nModelo: ${j.model}\nCaracteres: ${j.characters}\nCache: ${j.cache?'disponível':'não encontrado'}\nChave no servidor: ${j.key_available?'configurada':'não configurada'}\n${j.warning}\n\nRoteiro aprovado:\n${j.script}`}catch(e){fail(e)}};
el('voice-go').onclick=async()=>{try{if(!estimate)throw Error('Confira a estimativa primeiro.');await post('/api/autopilot/'+id+'/voice',{script:estimate.script,voice_id:estimate.voice_id,max_chars:number('max'),confirmed:el('voice-confirm').checked});estimate=null;el('message').textContent='';await refresh()}catch(e){fail(e)}};
fetch('/api/autopilot/latest').then(r=>r.json()).then(j=>{if(j.id){id=j.id;return refresh()}}).catch(fail);
})();
