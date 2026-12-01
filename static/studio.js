// Organização visual sobre os controles existentes; nenhuma ação de produção é automática.
(()=>{
  const main=document.querySelector('main');
  const editor=document.querySelector('#reedit-form').closest('section');
  editor.id='editor';
  const sections={autopilot:document.querySelector('#autopilot'),biblioteca:document.querySelector('#biblioteca'),
    publicacoes:document.querySelector('#publicacoes'),configuracoes:document.querySelector('#configuracoes')};
  for(const [name,section] of Object.entries(sections)){
    const page=document.createElement('div');page.dataset.studioPage=name;section.before(page);page.append(section);
  }
  const advanced=document.createElement('div');advanced.dataset.studioPage='avancado';advanced.id='avancado';
  advanced.innerHTML='<div class="page-intro"><small>FERRAMENTAS</small><h2>Avançado</h2><p>Controles manuais, edição e diagnósticos para produções que precisam de ajustes.</p><div class="tool-links"><a href="#processar">Processamento</a><a href="#creator">Creator</a><a href="#diretor">Diretor</a><a href="#editor">Editor e Copilot</a></div></div>';
  main.append(advanced);
  for(const section of [document.querySelector('#processar'),document.querySelector('#creator'),document.querySelector('#diretor'),editor]) advanced.append(section);
  const resources=document.querySelector('#resources')?.closest('section');if(resources)advanced.append(resources);
  document.querySelector('#channel-name')?.setAttribute('aria-label','Nome do streamer ou canal');
  document.querySelector('#cp-id')?.setAttribute('aria-label','ID do corte para o Copilot');
  document.querySelector('.section-title > select')?.setAttribute('aria-label','Ordenar cortes');
  // Os scripts anteriores adicionavam links; a navegação principal já os contém.
  for(const a of document.querySelectorAll('aside nav a')) if(a.textContent==='Diretor Inteligente'||(a.textContent==='Autopilot'&&a!==document.querySelector('aside nav a[href="#autopilot"]'))) a.remove();
  const pages=[...document.querySelectorAll('[data-studio-page]')];
  const map={inicio:'inicio',autopilot:'autopilot',biblioteca:'biblioteca',publicacoes:'publicacoes',configuracoes:'configuracoes',
    avancado:'avancado',processar:'avancado',creator:'avancado',diretor:'avancado',editor:'avancado'};
  function show(){
    const target=location.hash.slice(1)||'inicio', page=map[target]||'inicio';
    for(const node of pages) node.hidden=node.dataset.studioPage!==page;
    if(page==='biblioteca' && typeof loadClips==='function') loadClips();
    for(const a of document.querySelectorAll('aside nav a')){
      const active=(a.getAttribute('href')==='#'+page);a.classList.toggle('active',active);
      if(active)a.setAttribute('aria-current','page');else a.removeAttribute('aria-current');
    }
    // O navegador também rola para o hash; ajuste após essa navegação nativa.
    setTimeout(()=>{if(target!==page) document.getElementById(target)?.scrollIntoView();
      else window.scrollTo(0,0)},50);
  }
  window.addEventListener('hashchange',show);show();
  const quickForm=document.querySelector('#quick-source-form');
  const quickMessage=document.querySelector('#quick-source-message');
  quickForm.addEventListener('submit',event=>{
    event.preventDefault();
    const source=document.querySelector('#quick-source').value.trim();
    if(!source){quickMessage.textContent='Informe um caminho local ou URL direta para continuar.';return}
    document.querySelector('#ap-url').value=source;
    quickMessage.textContent='Confira a fonte e as autorizações no Autopilot.';
    location.hash='autopilot';
    document.querySelector('#ap-url').focus();
  });
  document.querySelector('#quick-file').addEventListener('change',event=>{
    if(!event.target.files.length)return;
    try{
      const target=document.querySelector('#form input[name="file"]');
      target.files=event.target.files;
      target.dispatchEvent(new Event('change',{bubbles:true}));
      location.hash='processar';
      quickMessage.textContent='Arquivo selecionado; confirme os direitos antes de iniciar.';
    }catch(error){quickMessage.textContent='Não foi possível transferir o arquivo. Selecione-o em Avançado.'}
  });
  document.querySelector('#clips').addEventListener('click',event=>{
    if(event.target instanceof HTMLButtonElement && event.target.textContent==='Reeditar'){
      location.hash='editor';show();
    }
  },true);

  const node=(tag,text)=>{const e=document.createElement(tag);e.textContent=text;return e};
  async function get(url){const r=await fetch(url);if(!r.ok)throw Error('indisponível');return r.json()}
  async function overview(){
    try{
      const latest=await get('/api/autopilot/latest');
      const el=document.querySelector('#dashboard-autopilot');
      if(!latest.id)el.textContent='Nenhuma tarefa Autopilot registrada.';
      else {const job=await get('/api/autopilot/'+encodeURIComponent(latest.id));el.textContent=`Última tarefa: ${job.stage} · ${job.state}${job.worker_active?' · processando':''}${job.data?.error?' · '+job.data.error:''}`;}
    }catch(e){document.querySelector('#dashboard-autopilot').textContent='Estado do Autopilot indisponível.'}
    try{
      const history=await get('/api/history'), list=document.querySelector('#dashboard-history');list.replaceChildren();
      if(!history.length)list.append(node('p','Nenhuma tarefa de processamento registrada.'));
      for(const item of history.slice(0,4)){
        const state=item.ended==null?'em andamento':item.exit_code===0?'concluída':`falha (código ${item.exit_code??'indisponível'})`;
        list.append(node('p',`${item.kind} · ${state}`));
      }
      const lastError=history.find(item=>item.ended!=null&&item.exit_code!=null&&item.exit_code!==0);
      if(lastError)list.append(node('p',`Erro recente: tarefa ${lastError.kind}, código ${lastError.exit_code}. Consulte o histórico na área de recursos.`));
    }catch(e){document.querySelector('#dashboard-history').textContent='Histórico indisponível.'}
    try{
      const clips=await get('/api/clips'), list=document.querySelector('#dashboard-recent');list.replaceChildren();
      if(!clips.length)list.append(node('p','Nenhum vídeo na biblioteca.'));
      for(const clip of [...clips].sort((a,b)=>b.id-a.id).slice(0,3)){
        const a=node('a',`ID ${clip.id} · ${clip.metadata?.revisao_manual?.titulo||'Sem título'} · ${clip.status}`);a.href='#biblioteca';list.append(a);
      }
    }catch(e){document.querySelector('#dashboard-recent').textContent='Biblioteca indisponível.'}
  }
  async function integrations(){
    const list=document.querySelector('#integration-state');
    try{const s=await get('/api/studio/integrations');list.replaceChildren();
      for(const [key,label,yes,no] of [
        ['whisper','Faster Whisper','Instalado','Não encontrado'],['ffmpeg','FFmpeg e FFprobe','Disponíveis','Não encontrados'],
        ['youtube_api','YouTube — consulta','Configurada','Não configurada'],['youtube_oauth_local','YouTube — OAuth','Token local presente; conexão não verificada','Sem token local'],
        ['gemini','Gemini','Configuração presente; conexão não verificada','Não configurado'],['elevenlabs','ElevenLabs','Configuração presente; conexão não verificada','Não configurado']]){
        const row=document.createElement('div');row.append(node('strong',label),node('span',s[key]?yes:no));list.append(row);
      }
    }catch(e){list.textContent='Não foi possível verificar a configuração local.'}
  }
  overview();integrations();setInterval(overview,15000);
})();
