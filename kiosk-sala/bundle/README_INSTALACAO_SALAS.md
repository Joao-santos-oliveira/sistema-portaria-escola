# Instalação do Leitor RFID nas 14 Salas — CES Sarom

Tempo por sala: **menos de 2 minutos**. Você precisa de: este pendrive, o número da sala (1 a 14) e o **X-Device-Token das salas** (fornecido pela coordenação/TI).

## Windows (PCs das salas)
1. Conecte o leitor USB 125 kHz no PC.
2. Se o PC não tiver Python: instale em python.org (marque **Add Python to PATH**).
3. Abra a pasta do pendrive, clique com o botão direito em `install_windows.ps1` → **Executar com o PowerShell**.
4. Digite o **número da sala** e o **token**. Enter no endereço (já vem preenchido).
5. **Teste:** aproxime um cartão de aluno do leitor. Em até 5 s a leitura aparece no painel direto em **`https://<SEU-DOMINIO>/salas`** (sem precisar passar pela portaria).

O agente inicia sozinho a cada login do Windows e captura o leitor em segundo plano (não precisa de janela aberta).

## Linux
```bash
sudo bash install_linux.sh      # escolha a sala, cole o token e selecione o leitor
journalctl -u ces-kiosk-sala -f # aproxime um cartão para ver a leitura
```

## Se a internet cair
Nada a fazer: cada leitura é salva no PC (`.offline_buffer_sala-XX.json`) com o horário real e enviada sozinha quando a rede voltar — sem duplicar presença.

## Problemas comuns
| Sintoma | Solução |
|---|---|
| Nada aparece no painel | Confira se o leitor apita; rode o teste manual: `python kiosk_agent.py --sala-id sala-01 --api-url <URL> --token <TOKEN> listen-stdin` e passe o cartão |
| "Sala não encontrada" | No painel, clique em **Inicializar 14 Salas** |
| Status `UNSCHEDULED_SLOT` | Não há aula na Grade Horária desse horário para a sala |
| Status `CLASS_MISMATCH` | Aluno passou o cartão na sala de outra turma |
| No Windows, números aparecem no documento aberto | Normal: o leitor age como teclado; o agente captura mesmo assim |
