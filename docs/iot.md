# IoT: aparelhos ligados ao sistema

O módulo **IoT** (`modulos/iot`) recebe avisos dos aparelhos (alguém tocou a
campainha) e manda pedidos para eles (tocar a campainha). Ele não depende de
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
  "eventos": [{"tipo": "tocou", "id": "a1b2-17", "ha_segundos": 0, "dados": {}}],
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
{"comandos": [{"id": 42, "acao": "tocar"}], "erros": [], "proxima_em": 3}
```

- `comandos`: execute e devolva o `id` em `resultados` na próxima chamada.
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
| `campainha` | `tocou` | `tocar` |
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

Enter avisa que alguém tocou; os pedidos feitos na tela aparecem no terminal.
