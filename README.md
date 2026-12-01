<div align="center">
  <img src="docs/screenshots/cutpilot-readme-banner.png" alt="CutPilot AI — plataforma de criação assistida de vídeos curtos" width="100%" />

  # CutPilot AI
  **Plataforma local de produção assistida de vídeos curtos com inteligência artificial**

  [![Python](https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
  [![Flask](https://img.shields.io/badge/Flask-3.x-333333?style=flat-square&logo=flask&logoColor=white)](https://flask.palletsprojects.com/)
  [![License: MIT](https://img.shields.io/badge/Licen%C3%A7a-MIT-2ea66b?style=flat-square)](LICENSE)
  ![Estado](https://img.shields.io/badge/Estado-prot%C3%B3tipo%20experimental-555?style=flat-square)

  [Interface](#-interface) · [Funcionalidades](#-funcionalidades) · [Instalação](#-instalação-no-windows) · [Testes](#-testes-e-demonstração) · [Limitações](#-limitações-e-uso-responsável)
</div>

---

## ✨ Visão geral

O **CutPilot AI** é uma aplicação web local desenvolvida com **Python e Flask** para ajudar criadores a transformar **gravações autorizadas** em vídeos verticais, reunindo aquisição compatível, transcrição, análise editorial, roteiro, narração opcional, montagem e revisão em um só fluxo.

A aplicação utiliza **Whisper**, **Gemini**, **ElevenLabs**, **FFmpeg** e **SQLite**. A produção é **assistida por IA e supervisionada por pessoas**: seleção de acontecimentos, enquadramento, legendas, direitos e qualidade editorial ainda exigem revisão humana.

> **Estado atual:** protótipo experimental e projeto de portfólio, não serviço comercial pronto. Não garante cortes profissionais automaticamente, viralização, monetização ou compatibilidade com qualquer URL.

## 🖥️ Interface

### Dashboard e fluxo de produção

![Dashboard CutPilot AI em desktop — apresentação com dados fictícios](docs/screenshots/cutpilot-dashboard-showcase.png)

O Dashboard reúne entrada de fonte, acompanhamento das tarefas, vídeos recentes e atalhos. O Autopilot organiza as aprovações por etapa, enquanto a Biblioteca concentra a revisão dos vídeos produzidos.

### Layout responsivo

<div align="center">
  <img src="docs/screenshots/cutpilot-mobile-showcase.png" alt="Interface responsiva CutPilot AI — capturas de demonstração em celular" width="85%" />
</div>

*As imagens são apresentações de capturas da interface com **dados fictícios**. Não representam métricas reais nem resultados comprovados de produção editorial.*

## ✅ Funcionalidades

| Recurso | Estado atual |
| --- | --- |
| Importação de arquivos locais e URLs diretas de mídia autorizadas | Disponível para fontes compatíveis |
| Download de vídeos do YouTube | **Desabilitado** nesta versão pública |
| Transcrição com Faster Whisper | Implementada, com timestamps |
| Seleção de trechos e análise Gemini | Assistida e sujeita à revisão humana |
| Narração ElevenLabs ou áudio fornecido pelo usuário | Opcional, com autorização de uso e cache |
| Autopilot com tarefas persistentes | Implementado, com aprovações e ajustes manuais |
| Montagem FFmpeg e renderização vertical | Implementadas |
| Biblioteca de revisão | Implementada |
| YouTube: OAuth, rascunhos e fluxo de upload supervisionado | Experimental; upload privado já testado |
| Publicação automática no TikTok | **Não implementada** |

O projeto foi exercitado em ambiente isolado com mídia sintética: transcrição e renderização locais reais, mas respostas Gemini e parte do conteúdo de teste simulados. Isso não valida desempenho editorial com qualquer gravação.

## 🧩 Arquitetura

```text
Interface web (Flask + HTML/CSS/JS)
                 │
         Autopilot / SQLite
                 │
   Fonte permitida → Whisper → análise / roteiro
                                  │
                   aprovação humana e orçamento
                                  │
                    ElevenLabs ou áudio próprio
                                  │
                        FFmpeg / montagem
                                  │
                         Biblioteca
                                  │
                   revisão → rascunhos YouTube
```

**Tecnologias principais:** Python 3.13, Flask, SQLite, Faster Whisper, PyAV, FFmpeg, yt-dlp (para fontes compatíveis), HTML, CSS, JavaScript e integrações Google/ElevenLabs. `app.py` inicia o servidor local; `library_routes.py`, `publication_routes.py` e `studio_routes.py` organizam parte das rotas. Os dados de execução ficam em pastas locais ignoradas pelo Git.

## 🚀 Instalação no Windows

### Pré-requisitos

- Python **3.13** e Git.
- **FFmpeg** e **FFprobe** acessíveis pelo terminal.
- Node.js para executar os testes JavaScript e, dependendo da fonte compatível, para o yt-dlp.
- Credenciais **apenas para integrações opcionais** e operações que o usuário autorizar.

```powershell
git clone https://github.com/JrHelder14/cutpilot-ai.git
cd cutpilot-ai
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe app.py
```

Abra **http://127.0.0.1:5000/**. O servidor é destinado ao uso local; **não exponha a porta à internet**. O modelo Whisper poderá exigir download na primeira utilização. A dependência `av==18.1.0` foi mantida por compatibilidade testada.

### Configuração opcional das APIs

Consulte [`.env.example`](.env.example) para os nomes das variáveis. **O aplicativo não carrega automaticamente esse arquivo.** Configure somente as integrações que desejar, no ambiente do processo que executa o servidor.

Exemplo de entrada protegida no PowerShell:

```powershell
$env:GEMINI_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host 'Chave Gemini' -AsSecureString)).Password
$env:GEMINI_MODEL = Read-Host 'Modelo Gemini disponível na sua conta'
```

- `ELEVENLABS_API_KEY` e `ELEVENLABS_VOICE_ID` são utilizados na narração opcional.
- `YOUTUBE_API_KEY` permite consulta de metadados; **não autoriza upload nem download**.
- Para o publicador YouTube, configure um cliente OAuth desktop no Google Cloud e mantenha o JSON **localmente**, em `oauth/client_secret.json` (diretório ignorado pelo Git). O token local utiliza DPAPI no Windows.
- Sem credenciais, as funcionalidades locais e a interface continuam acessíveis; integrações ausentes apresentam mensagens explicativas.

**Navegação:** Dashboard → Autopilot → Biblioteca → Publicações → Configurações. Editor, Creator, Diretor e diagnósticos ficam em **Avançado**. A entrada no Dashboard prepara a fonte para revisão, mas não inicia uma tarefa automaticamente.

## 🧪 Testes e demonstração

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
Get-ChildItem static -Filter *.js | ForEach-Object { node --check $_.FullName }
node tests/test_geometry.js
```

Os testes utilizam simulações de APIs, arquivos temporários e, em alguns casos, amostras audiovisuais opcionais. Consulte a [demonstração segura com dados fictícios](docs/DEMONSTRACAO.md), que não expõe o acervo real ou credenciais.

## ⚠️ Limitações e uso responsável

- **YouTube:** URLs podem ser reconhecidas e metadados consultados mediante ação explícita, porém a **aquisição do conteúdo audiovisual está desabilitada** nesta distribuição, inclusive no Autopilot e na linha de comando. Uma eventual habilitação exige revisão das [políticas dos serviços de API do YouTube, seção III.E.1](https://developers.google.com/youtube/terms/developer-policies) e autorização aplicável. Vídeo público, OAuth ou consentimento do criador não substituem essa aprovação.
- **Fontes diretas:** exigem endereço final autorizado e não aceitam redirecionamentos; o monitoramento remoto está temporariamente desabilitado.
- **Direitos:** processe apenas material cujo acesso, tratamento e reutilização sejam permitidos pelo titular e pelas regras da plataforma.
- **Custos e privacidade:** Gemini e ElevenLabs podem enviar dados para serviços externos e gerar cobranças. Revise conteúdo, consentimento, autorização e orçamento antes de utilizá-los.
- **Qualidade:** o sistema não garante identificação automática do melhor acontecimento, enquadramento universal, sincronização perceptiva ou publicação pública sem revisão.
- **Segurança:** não armazene chaves, tokens, logs privados, modelos, bancos, transcrições nem vídeos de terceiros no Git. Os filtros de logs ajudam, mas não substituem cuidado com segredos.

## 📄 Licença e terceiros

Código e materiais próprios licenciáveis sob [**MIT**](LICENSE) — **Copyright © 2026 Junior Helder de Souza**. A licença **não** estende direitos a gravações, marcas, vozes, modelos ou outros materiais de terceiros.

Consulte [avisos e licenças de terceiros](THIRD_PARTY_NOTICES.md) e o [inventário da distribuição](docs/INVENTARIO_PUBLICO.md).

---

<div align="center">
  Desenvolvido por <strong>Junior Helder de Souza</strong><br />
  <a href="https://github.com/JrHelder14">GitHub</a>
</div>
