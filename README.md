# Meu Ritmo — Rotina de Estudos

Aplicativo de estudos para Windows com interface nativa Tk/ttk. Não usa navegador, WebView2, servidor de rede, conta, sincronização em nuvem ou conexão com a internet. A interface chama a lógica existente do aplicativo dentro do mesmo processo.

## Dados locais

O banco SQLite fica em `dados\meu_ritmo.sqlite3`, ao lado do executável. A interface nova usa as mesmas tabelas e rotas que já atendiam o aplicativo anterior. A migração de esquema é aditiva; não limpa cursos, tarefas, agenda, atividades, hábitos ou anotações.

Para levar o aplicativo a outro computador, copie `Meu Ritmo.exe` e `_internal` para uma pasta em que sua conta possa gravar. O aplicativo criará um banco local próprio nesse computador.

## Abrir

Abra `Meu Ritmo.exe`. A janela é desenhada com os controles nativos do Windows por meio de Tk; o Microsoft Edge WebView2 Runtime não é necessário. Não abra `index.html` diretamente: os arquivos HTML/CSS/JS antigos são mantidos no projeto, mas o executável agora usa a interface nativa.

## Recursos

- Agenda mensal clicável, com lista do dia e horários de compromissos, tarefas e atividades.
- Compromissos com edição, recorrência, lembretes e aviso de conflito de horário.
- Anotações e lembretes por dia.
- Atividades com cronômetro livre, pausa e conclusão; o tempo continua contando sem limite de duração.
- Tarefas com Hoje, Próximos 7 dias, Caixa de entrada, Atrasadas, Concluídas e Todas; busca e filtro por curso/lista.
- Cursos e listas, detalhes, checklist, prioridade, data, horário, repetição e lembrete.
- Hábitos com vínculo a curso/lista, dias programados e registro diário.
- Resumo semanal de tarefas concluídas e tempo de foco por curso/lista.
- Bilhetes importantes fixos no topo do desktop, com lembrete no horário escolhido, aviso sonoro repetido, opção de concluir e adiamento de 5 minutos.
- Banco SQLite local, sem envio de dados.

Bilhetes agendados e lembretes de tarefas só podem aparecer enquanto o Meu Ritmo estiver aberto. Ao chegar o horário, o bilhete fica à frente das outras janelas e volta a tocar um aviso a cada minuto até ser concluído ou adiado.

## Desenvolvimento e empacotamento

O projeto usa Python, Tkinter/ttk, SQLite da biblioteca padrão e PyInstaller. Para reconstruir, use o ambiente Python `.venv` e o arquivo `Meu Ritmo.spec`. O executável não empacota pywebview nem depende do runtime WebView2.

`database.sql` e `corrigir-permissoes.sql` pertencem à versão antiga com Supabase; não os execute para configurar esta versão local.
