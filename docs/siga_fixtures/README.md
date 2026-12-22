# Fixtures acadêmicas do SIGA

Os arquivos representam amostras fornecidas pela escola. Contêm nomes de alunos e devem permanecer em acesso restrito.

## Leituras registradas

- `GET /api/v1/diario/diario/lista/` com filtros de período, curso, série, turma e disciplina.
- `GET /api/v1/diario/diario_aula/` com diário, paginação e situação da aula. A amostra contém a primeira página, com 10 de 28 aulas.
- `GET /api/v1/diario/diario_frequencia/montar/` com diário e aula.

## Escritas a confirmar em 2027

Na abertura do calendário, registrar os contratos oficiais das duas operações de criar aula e salvar frequência, incluindo campos obrigatórios e resposta. Os caminhos e formatos de POST ainda não foram confirmados.

## Vínculos locais

Configure `SIGA_LINKS_FILE` para um JSON com esta estrutura. Substitua os exemplos pelos vínculos oficiais antes de processar a fila.

```json
{
  "classes": [
    {
      "turma_local_id": "3ª Série A",
      "disciplina_local_id": "GEOGRAFIA",
      "siga_turma_id": "131",
      "siga_disciplina_id": "8"
    }
  ],
  "students": {"42": "161"}
}
```

O modelo local usa os textos de turma e disciplina como identificadores. As chaves de `students` são os IDs locais dos alunos.

## Operação local

O worker dedicado prepara registros em `DRY_RUN`. Vínculos ausentes vão para `FAILED_REVIEW`.

```bash
python -m app.workers.siga_worker
python -m app.cli.siga_queue_status
python -m app.cli.siga_queue_status --replay-failed
```

A concorrência é limitada a 1 ou 2 pelo worker dedicado. O intervalo configura o limite de tarefas por worker Celery.

O arquivo `academic_links.json` incluído é um exemplo. Os IDs locais de alunos de 1 a 15 são fictícios. Substitua-os pelos IDs reais do banco antes de usar o worker. Os identificadores SIGA vêm das fixtures fornecidas.
