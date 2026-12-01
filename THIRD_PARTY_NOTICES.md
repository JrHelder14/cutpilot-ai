# Dependências, serviços e direitos de terceiros

Este inventário descreve a distribuição de código-fonte, não um pacote de bibliotecas: os componentes abaixo são instalados separadamente. As licenças dos respectivos projetos continuam aplicáveis. A licença MIT do CutPilot AI não licencia marcas, conteúdo, modelos ou serviços de terceiros. Versões e metadados foram conferidos no ambiente isolado da candidata em dezembro de 2026; confira novamente ao atualizar dependências.

| Dependência direta | Versão fixada | Licença declarada | Fonte oficial |
| --- | --- | --- | --- |
| faster-whisper | 1.2.1 | MIT | [LICENSE](https://github.com/SYSTRAN/faster-whisper/blob/v1.2.1/LICENSE) |
| av (PyAV) | 18.1.0 | BSD-3-Clause | [LICENSE](https://github.com/PyAV-Org/PyAV/blob/master/LICENSE.txt) |
| yt-dlp | 2026.10.26 | Unlicense | [LICENSE](https://github.com/yt-dlp/yt-dlp/blob/master/LICENSE) |
| Flask | 3.1.3 | BSD-3-Clause | [LICENSE](https://github.com/pallets/flask/blob/main/LICENSE.txt) |
| google-auth-oauthlib | 1.5.0 | Apache-2.0 | [LICENSE](https://github.com/googleapis/google-auth-library-python-oauthlib/blob/main/LICENSE) |
| google-api-python-client | 2.202.0 | Apache-2.0 | [LICENSE](https://github.com/googleapis/google-api-python-client/blob/main/LICENSE) |
| tzdata | 2026.6 | Apache-2.0 | [LICENSE](https://github.com/python/tzdata/blob/master/LICENSE) |

MIT e BSD exigem a manutenção dos avisos e termos correspondentes quando aplicáveis à redistribuição dos componentes. Apache-2.0 exige observar sua licença, avisos NOTICE eventualmente existentes e indicação de modificações, conforme o caso. Unlicense não elimina a necessidade de examinar componentes adicionais da distribuição efetiva. Se for criado um instalador com dependências incorporadas, revise também as dependências transitivas, binários, fontes, licenças e avisos da versão efetivamente distribuída: este inventário não é uma relação completa deles.

O FFmpeg é instalado separadamente; seus termos dependem da compilação e das bibliotecas habilitadas. O PyAV pode incluir bibliotecas FFmpeg em seus pacotes. Consulte [FFmpeg — licença](https://ffmpeg.org/legal.html) e os avisos dos binários utilizados. Modelos Whisper, mecanismos e vozes Piper são adquiridos separadamente e possuem seus próprios termos; o [Piper atual](https://github.com/OHF-Voice/piper1-gpl/blob/main/docs/LICENSING.md) e o [cartão da voz Cadu](https://huggingface.co/rhasspy/piper-voices/blob/main/pt/pt_BR/cadu/medium/MODEL_CARD) precisam ser avaliados na versão usada, inclusive quanto a dados e voz. A licença do código de integração não concede licença sobre modelos ou vozes.

## Serviços e conteúdos

- [Gemini API — termos](https://ai.google.dev/gemini-api/terms): o tratamento de dados varia conforme a modalidade, região e conta. As condições para a modalidade gratuita descrevem utilização dos dados para melhoria e possível revisão humana, com exceções regionais. Envie somente conteúdo autorizado e adequado aos termos aplicáveis.
- [ElevenLabs — termos](https://elevenlabs.io/terms-of-use): condições variam conforme localidade, plano, serviço e voz; os termos não EEE distinguem usos gratuitos não comerciais de usos em planos pagos. Confirme os direitos específicos antes de uso comercial.
- [YouTube API — políticas](https://developers.google.com/youtube/terms/developer-policies): a seção III.E.1 proíbe que clientes de API habilitem download ou armazenamento de conteúdo audiovisual do YouTube sem aprovação prévia escrita do YouTube. Permissão do titular do conteúdo não substitui automaticamente a aprovação da plataforma. O fluxo existente que combina metadados oficiais e aquisição via yt-dlp exige revisão e decisão de conformidade antes da divulgação/uso. OAuth e publicação também permanecem sujeitos às políticas de API e direitos do conteúdo.
- Outros serviços ou modelos opcionais, incluindo Ollama e vozes Windows, têm termos e licenças próprios. Confira as versões utilizadas. Nenhuma API paga é autorizada por este arquivo.

As capturas da demonstração foram produzidas com dados fictícios; o pacote não inclui gravações, vozes ou modelos dos exemplos privados. Menções a GTA, Rockstar, YouTube, Gemini ou ElevenLabs identificam referências ou integrações e não indicam afiliação ou endosso. Direitos de gravação, música, voz, marca, publicação e processamento externo devem ser confirmados para cada uso.
