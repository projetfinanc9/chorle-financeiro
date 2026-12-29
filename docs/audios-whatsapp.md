# Áudios recebidos pelo LACA

Aplique a migração 20270103000100_audios.sql antes de ativar a captura. Ela cria a tabela privada, adiciona o vínculo ao histórico de envios e agenda a limpeza por hora com pg_cron. O servidor precisa das configurações existentes do Supabase, LACA_CHATBOT_SEGREDO e LACA_LAURA_OPENAI_KEY. Trocar o segredo sem migrar os arquivos impede a leitura dos áudios existentes.

## Piloto

1. Publique servidor e painel. O padrão LACA_AUDIO_ATIVO=piloto atende apenas telefones autorizados nos canais em teste. Mantenha LACA_AUDIO_HISTORICO desligado.
2. Confirme o domínio de mídia usado pela conta. LACA_AUDIO_HOSTS aceita uma lista de domínios exatos separados por vírgulas. Na ausência dessa variável são aceitos api.zenvia.com, media.zenvia.com e files.zenvia.com. O servidor recusa redirecionamentos. Nunca inclua URLs assinadas, tokens ou domínios genéricos de hospedagem compartilhada. O token da Zenvia só acompanha pedidos de arquivos em api.zenvia.com nas rotas /v1 ou /v2 de files e media.
3. Envie um áudio curto de um telefone de teste pedindo uma renegociação sem citar dados reais. Verifique a solicitação de CPF por escrito, a reprodução no atendimento após pedir ATENDENTE e a transcrição. Um áudio na etapa de CPF deve pedir texto sem enviá-lo à OpenAI. Confira se o navegador suporta o formato de origem.
4. LACA_AUDIO_MODELO permite alterar o modelo de transcrição, inicialmente gpt-transcribe. As chamadas da API são cobradas na conta configurada. Se o arquivo não puder ser baixado, o painel indica a indisponibilidade. Se apenas a transcrição falhar, o original continua disponível.
5. LACA_AUDIO_ATIVO=1 expande para produção. Com isso, LACA_AUDIO_HISTORICO=1 também inclui o histórico manual. Para interromper nova captura defina LACA_AUDIO_ATIVO=0.

Cada evento aceita o primeiro áudio identificado, até 5 MiB. O servidor guarda o arquivo cifrado por 30 dias. O texto segue o histórico da conversa. O player usa a sessão do painel e não expõe URLs da Zenvia. Revise volume, retenção, permissões e comunicação de privacidade antes de ampliar o uso.
