# IoT: aparelhos ligados ao sistema

O módulo **IoT** (`modulos/iot`) manda pedidos para os aparelhos (tocar a
campainha) e recebe avisos deles (alguém apertou o botão). Ele não depende de
nenhum circuito: qualquer aparelho que faça HTTPS serve, como um ESP32.

## Ligar o módulo

- **Minha organização → Módulos → IoT.** Vale para qualquer organização. Na
  Portão e no pacote padrão do segmento moradia ele já vem ligado; as outras
  organizações precisam marcar a caixa.
- **Acessos → IoT.** *Visualizar* mostra o painel. *Editar* cadastra aparelhos e
  envia pedidos.

## Cadastrar um aparelho

Em **IoT → Novo aparelho**. Ao salvar, a tela mostra a chave dele **uma única
vez**. Cada aparelho tem a sua, e o sistema guarda só o resumo (hash). Se uma
chave vazar, gere outra na página do aparelho: a antiga para na hora.

## Alertas

O sistema abre um alerta, a campainha toca e alguém aperta o botão do aparelho
para dizer que atendeu. Também dá para atender pela tela.

- O botão encerra **todos** os alertas abertos daquele aparelho.
- A campainha toca uma vez por pedido. Abrir de novo com o mesmo motivo, enquanto
  o alerta está aberto, toca outra vez sem criar outro.
- Se o aparelho estiver sem internet por mais de 1 minuto, ele não toca, mas o
  alerta continua aberto na tela.

Hoje o alerta é aberto no painel. Para outra origem (um módulo, uma rotina):

```python
from core.organizacao_atual import na_organizacao
from modulos.iot.servicos import abrir_alerta

with na_organizacao(aparelho.organizacao):  # dispensável dentro de um acesso de usuário
    abrir_alerta(aparelho, 'Reunião em 10 minutos', origem='reunioes')
```

## Contrato da API

O aparelho chama sempre o mesmo endereço, a cada poucos segundos. Como é ele que
chama, não é preciso abrir porta no roteador.

```
POST /iot/api/sincronizar/
Authorization: Bearer iot_...
Content-Type: application/json
```

```json
{
  "eventos": [{"tipo": "atendido", "id": "a1b2-17", "ha_segundos": 0, "dados": {}}],
  "resultados": [{"comando": 42, "ok": true, "detalhe": ""}]
}
```

Tudo é opcional: um corpo vazio serve só para dizer "estou aqui" e buscar comandos.

| Campo do evento | Para que serve |
| --- | --- |
| `tipo` | O que aconteceu. Precisa existir no tipo do aparelho. |
| `id` | Identificador único do aviso. Com ele, reenviar não duplica. Não reinicie a contagem quando o aparelho desligar: junte um número sorteado ao ligar. |
| `ha_segundos` | Há quanto tempo aconteceu, para avisos guardados sem internet (até 7 dias). O aparelho não precisa saber a hora. |
| `dados` | Objeto livre com detalhes (ex.: bateria). |

Resposta:

```json
{"comandos": [{"id": 42, "acao": "tocar"}], "alertas_abertos": 1, "mensagem": "Chegou entrega", "erros": [], "proxima_em": 3}
```

- `comandos`: execute e devolva o `id` em `resultados` na próxima chamada.
- `alertas_abertos`: quantos esperam atendimento (serve para acender um LED).
- `mensagem`: o que a telinha deve mostrar agora, com até 80 caracteres e numa
  linha só. Os acentos vão junto; o aparelho troca o que a tela dele não mostrar.
  É o motivo do alerta aberto mais recente. Vem em **toda** resposta, e
  vazia quando não há alerta aberto: aí a tela volta ao normal. Ao apertar o
  botão, o aparelho pode limpar a tela na hora, sem esperar a resposta.
- `erros`: itens recusados. Não adianta reenviar; os outros foram gravados.
- `proxima_em`: segundos até a próxima chamada. Se houver aviso novo, chame na hora.

| Status | O que o aparelho faz |
| --- | --- |
| 200 | Apaga os avisos enviados. |
| 400, 413 | Mensagem malformada ou maior que 16 KB. Reenviar igual não adianta. |
| 401 | Chave errada, trocada ou aparelho desativado. |
| 403 | Módulo desligado na organização. |
| outros, ou sem resposta | Guarda os avisos e tenta de novo, esperando cada vez mais. |

Cada comando é entregue **uma única vez** e vale por **1 minuto**, para a
campainha não tocar com atraso quando a internet voltar. Se a resposta se perder
no caminho, o comando aparece como "Entregue, sem confirmação".

## Tipos de aparelho

Ficam em `modulos/iot/catalogo.py`:

| Tipo | Avisos | Pedidos |
| --- | --- | --- |
| `campainha` | `atendido` (o botão) | `tocar` |
| `interruptor` | `ligou`, `desligou` | `ligar`, `desligar` |
| `sensor_porta` | `abriu`, `fechou` | nenhum |
| `outro` | qualquer nome (letras minúsculas, números e `_`) | nenhum |

Para integrar um aparelho novo, acrescente uma entrada nesse arquivo e rode
`python manage.py makemigrations iot` (a lista de tipos faz parte do campo).
Telas, API e validações leem dali.

## Testar sem aparelho

```bash
python scripts/iot/aparelho_simulado.py --url http://localhost:8000 --chave iot_...
```

Enter aperta o botão de atendido; os pedidos feitos na tela aparecem no terminal.
