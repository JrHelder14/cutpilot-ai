# Inventário da distribuição candidata do CutPilot AI

- Núcleo: `autopilot.py`, `autopilot_budget.py`, `clipper.py`, `editorial.py`, `gemini_director.py`, `elevenlabs_voice.py`, `creator.py`, `two_part_montage.py`, aquisição e serviços de revisão/publicação.
- Interface: `app.py`, módulos de rotas, `templates/` e `static/`.
- Ferramentas avançadas: `director.py`, `rerender.py`, `copilot.py`, `monitor.py`, `semantic.py` e auxiliares. São opcionais para alguns fluxos, mas podem ser chamados pela interface.
- Diagnósticos e benchmarks: `event_diagnostic.py`, `editorial_validation.py`, `benchmark_director.py`, `benchmark_monitor.py`, `diagnose_editorial.py` e `calibrate.py`; também têm chamadas CLI, imports ou testes e são mantidos.
- Dependência histórica: `clipper_v01.py` é importado por `clipper.py` e não pode ser excluído sem migração.
- Scripts específicos dos episódios e respectivos testes são mantidos no repositório privado e excluídos da distribuição candidata. `CONTEXT.md`, `ROADMAP.md` e histórico experimental também ficam fora do pacote por conterem informações operacionais; o histórico Git privado não é copiado.

Para gerar uma cópia candidata, revise `public_manifest.txt` e execute `.\.venv\Scripts\python.exe tools\export_public.py output\nome-da-copia`. O destino deve ser novo; o script não sobrescreve arquivos. Revise a cópia completa antes de qualquer compartilhamento: o manifesto e as verificações por nome não garantem ausência de informações sensíveis no conteúdo.

## Bloqueios antes de publicar

1. Confirmar rotação/revogação da credencial OAuth anteriormente exposta. Uma varredura de padrões comuns não comprova ausência de segredos.
2. Revisar manualmente conteúdo, direitos de marcas, nomes, links, dados de autoria e exemplos; validar novamente o manifesto e a ausência de arquivos privados no pacote final.
3. Preservar o aviso e o texto da licença MIT para o código e materiais próprios licenciáveis. Ela não concede direitos sobre vídeos, músicas, vozes, marcas ou modelos de terceiros.
4. Revisar os termos e licenças das dependências e serviços antes de divulgar. A instalação já foi exercitada em ambiente Python 3.13 independente; repita-a quando os requisitos mudarem.
5. Criar repositório público separado **somente após autorização**, sem copiar o histórico privado, e manter publicação/contas protegidas.

## Licença de código

O proprietário aprovou a licença MIT; consulte `LICENSE`. Ela não substitui a revisão de direitos de materiais de terceiros.

O inventário de dependências e serviços consta em `THIRD_PARTY_NOTICES.md`. A política YouTube para clientes de API restringe o download de conteúdo audiovisual sem aprovação prévia escrita da plataforma; o fluxo de aquisição existente exige decisão de conformidade antes da divulgação.

P.8: o download YouTube está desabilitado no ponto de aquisição, Autopilot e interface. A aquisição direta recusa redirecionamentos; o monitoramento remoto fica temporariamente indisponível para evitar redirecionamentos não verificados. A política não autentica direitos declarados nem comprova disponibilidade remota.
