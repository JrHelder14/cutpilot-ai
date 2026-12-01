# CutPilot AI

Plataforma de produção de vídeos curtos com inteligência artificial. Aplicação local para transformar gravações autorizadas em vídeos verticais para revisão, reunindo aquisição, transcrição, análise editorial, narração, montagem, biblioteca e preparação de publicações YouTube em uma interface Flask.

GTA Radar é um canal que utiliza a plataforma como caso de uso privado; nenhuma mídia desse canal é incluída na distribuição.

O projeto é experimental. A seleção de acontecimentos, os cortes, os direitos e a qualidade editorial exigem revisão humana. O sistema não garante viralização, originalidade ou monetização.

## O que funciona

- Importação de arquivo local e aquisição de URLs diretas de mídia autorizadas. O download de YouTube está desabilitado nesta distribuição.
- Transcrição com Faster Whisper e timestamps por palavra; seleção preliminar baseada em sinais heurísticos.
- Análise de quadros e roteiro pelo Gemini, mediante consentimento e configuração pelo operador.
- Narração opcional ElevenLabs com aprovação de consumo, cache e alinhamento; Creator também aceita áudio fornecido pelo usuário.
- Autopilot com tarefas persistentes, revisão de roteiro e composição e autorização de voz; os intervalos e a facecam ainda podem exigir marcação manual.
- Montagem vertical, biblioteca de revisão e fila YouTube com OAuth, rascunhos e envio sujeito a aprovação. Um upload privado foi validado; agendamento, publicação pública e recuperação real após interrupção continuam pendentes.

O TikTok não possui integração de publicação automática. Captura de lives YouTube em andamento não está validada. A disponibilidade de mídia pode variar por fonte e plataforma.

## Arquitetura

```text
Interface Flask ── Autopilot ── aquisição / Whisper / Gemini
                     │
              ElevenLabs ou áudio existente
                     │
              FFmpeg / montagem ── Biblioteca ── rascunhos YouTube
                                      └── revisão humana obrigatória
```

Python 3.13, Flask, SQLite, Faster Whisper/PyAV, FFmpeg, yt-dlp, HTML/CSS/JavaScript e APIs oficiais Google/ElevenLabs. `app.py` mantém o servidor local e a proteção das requisições; `library_routes.py`, `publication_routes.py` e `studio_routes.py` organizam parte das rotas. Os dados locais ficam em `output/` e `oauth/`.

## Instalação no Windows

Quando houver um repositório público autorizado, clone-o e entre na pasta criada, substituindo a URL e o diretório pelos informados na publicação:

```powershell
git clone <URL_DO_REPOSITORIO_PUBLICO>
cd <PASTA_DO_REPOSITORIO>
```

1. Instale Python 3.13, FFmpeg e FFprobe; confirme que `python --version`, `ffmpeg -version` e `ffprobe -version` funcionam no PowerShell. Node.js é necessário para testes JavaScript e pode ser exigido pelo yt-dlp em fontes compatíveis.
2. Na pasta do projeto, crie o ambiente e instale as dependências:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
```

As dependências podem exigir downloads. O modelo Whisper pode ser baixado na primeira transcrição. O projeto mantém `av==18.1.0` por compatibilidade verificada; não atualize sem testar.

3. Configure apenas as integrações que pretende usar, no ambiente do processo do servidor. [.env.example](.env.example) lista os nomes **sem valores**; o aplicativo não carrega esse arquivo automaticamente. Configure as variáveis diretamente no PowerShell de forma segura, sem compartilhá-las.

Por exemplo, para uma chave, use uma entrada protegida no mesmo PowerShell que iniciará o servidor; repita apenas para as integrações necessárias:

```powershell
$env:GEMINI_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host 'Chave Gemini' -AsSecureString)).Password
$env:GEMINI_MODEL = Read-Host 'Modelo Gemini autorizado na sua conta'
```

`YOUTUBE_API_KEY` serve à consulta de metadados; `ELEVENLABS_API_KEY` e `ELEVENLABS_VOICE_ID` configuram a narração. A disponibilidade de um modelo não comprova gratuidade. Feche a sessão ou remova as variáveis quando não forem mais necessárias.
4. Para uploads YouTube, crie um cliente OAuth desktop no Google Cloud e coloque seu JSON em `oauth/client_secret.json` localmente. O token usa DPAPI no Windows; a pasta é ignorada pelo Git. Uma chave de API YouTube não autoriza upload.
5. Inicie a interface:

```powershell
.\.venv\Scripts\python.exe app.py
```

Abra http://127.0.0.1:5000/. Sem as variáveis, os recursos locais continuam acessíveis e as integrações informam a configuração ausente. Em Publicações, a consulta ao canal é explícita. O servidor destina-se a uso local; não exponha a porta à internet.

Use **Dashboard** para acompanhar a atividade, **Autopilot** para iniciar e revisar uma produção, **Biblioteca** para revisar cortes, **Publicações** para rascunhos e **Configurações** para conferir o estado local das integrações. Editor, Creator, Diretor e diagnósticos ficam em **Avançado**. No Autopilot, a barra de etapas indica o estágio informado pela tarefa; marque intervalos e enquadramento em Configurações avançadas quando forem necessários.

No Dashboard, o campo de fonte transfere o caminho ou endereço para revisão no Autopilot, sem iniciar processamento. O seletor de arquivo transfere o arquivo ao formulário de processamento avançado; a autorização continua obrigatória antes de iniciar.

## Testes e demonstração

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
Get-ChildItem static -Filter *.js | ForEach-Object { node --check $_.FullName }
node tests/test_geometry.js
```

Os testes usam simulações de APIs e arquivos temporários; alguns testes audiovisuais usam FFmpeg e amostras locais opcionais. Para demonstrar a interface sem dados reais, consulte [Demonstração segura](docs/DEMONSTRACAO.md).

As capturas geradas localmente para inspeção não fazem parte da distribuição. A demonstração segura funciona com dados fictícios.

## Segurança e custos

- Use somente mídia que tenha autorização do titular **e** cuja obtenção seja permitida pela plataforma. O consentimento de um criador não substitui as condições de acesso da plataforma.
- A validação inicial é local e não consulta disponibilidade remota; erros de acesso são informados durante a aquisição. URLs diretas não aceitam redirecionamentos; informe o endereço final autorizado. O monitoramento remoto está temporariamente indisponível porque seus redirecionamentos não são validados. Arquivos locais continuam utilizáveis.
- O YouTube pode ser identificado e seus metadados consultados explicitamente, mas o download está desabilitado, inclusive no Autopilot e na linha de comando. Para avaliar futura habilitação, consulte as [políticas YouTube API, III.E.1](https://developers.google.com/youtube/terms/developer-policies), solicite esclarecimento ou aprovação escrita pelos canais de suporte do [YouTube API Services](https://developers.google.com/youtube/v3/support) e revise a implementação com a autorização efetivamente recebida. Declarações do usuário, OAuth e vídeo público não constituem tal aprovação; não há chave de configuração que a presuma.
- Gemini e ElevenLabs enviam dados a serviços externos e podem ter custos; confirme conta, consentimento e orçamento antes de iniciar. O limite local de caracteres **não é** um limite financeiro de créditos.
- Nunca inclua chaves, tokens, credenciais OAuth, bancos, logs, transcrições privadas, modelos ou mídia de terceiros no Git. Não publique automaticamente.
- Os logs coletados pelo servidor e monitor usam filtros para valores de segredos configurados, cabeçalhos e parâmetros comuns. Essa proteção é complementar: não registre corpos de requisições ou credenciais e revise logs anteriores antes de compartilhá-los; valores desconhecidos podem não ser identificados.
- O código, marcas, vídeos, vozes e modelos possuem direitos distintos. Verifique os direitos de terceiros antes de redistribuir qualquer conteúdo.

## Licença

O código do projeto e os materiais próprios que possam ser licenciados estão disponíveis sob a [licença MIT](LICENSE). Essa licença não concede direitos sobre vídeos, áudios, imagens, modelos, marcas ou gravações de terceiros; esses materiais permanecem sujeitos às suas próprias permissões e termos.

Consulte [dependências e avisos de terceiros](THIRD_PARTY_NOTICES.md), incluindo os termos de serviços e a pendência de conformidade do fluxo de aquisição YouTube.

O [inventário para distribuição](docs/INVENTARIO_PUBLICO.md) registra o que incluir e os bloqueios pendentes. O histórico experimental privado é mantido separadamente no projeto original; não é necessário para instalar ou utilizar o Studio.
