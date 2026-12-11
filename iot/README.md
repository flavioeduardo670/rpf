# Dispositivos IoT para controle da água

Este documento traz duas propostas de hardware para medir a água da fábrica e
mandar os dados ao módulo **Utilidades** do sistema:

- **Proposta A (barata):** montada pela equipe a partir de componentes, com ESP32.
- **Proposta B (pronta):** analisadores e transmissores industriais, com gateway.

As duas falam com o sistema do mesmo jeito: `POST /utilidades/api/leituras/`
com uma chave de aparelho. Por isso dá para começar com a A e trocar sensor
por sensor pela B, sem mexer no sistema.

> **Preços:** são estimativas de dez/2026 para o mercado brasileiro (lojas de
> eletrônica e cotações típicas). Servem para comparar as propostas. Confira
> antes de comprar.

## Arquivos desta pasta

| Arquivo | Para que serve |
|---|---|
| `firmware/esp32-agua/` | Firmware do nó ESP32 (Arduino). Lê os sensores, faz alarme local e envia médias por minuto. Guarda as leituras se a internet cair. |
| `gateway-raspberry/` | Gateway Modbus RTU/TCP → sistema, para Raspberry Pi (proposta B). Usa fila em SQLite. |
| `ferramentas/enviar_teste.py` | Faz o papel de um aparelho sem hardware. Serve para testar a chave e os sensores cadastrados. |

---

## 1. O que medir e por quê

Numa fábrica de sucos a água é **ingrediente** e também é usada na **limpeza (CIP)**.
Os pontos que mais importam:

| Medida | Onde | Por quê | Faixa de referência* |
|---|---|---|---|
| **Cloro residual livre** | saída do reservatório, antes do uso | desinfecção: abaixo do mínimo, a água pode contaminar o produto | mín. 0,2 mg/L; o demo usa 0,5–2,0 mg/L |
| **pH** | saída do reservatório | o cloro perde eficácia com pH alto; também indica corrosão e incrustação | 6,0–9,0 (o demo usa 6,5–8,0) |
| **Turbidez** | saída do filtro ou reservatório | partículas protegem microrganismos do cloro | ≤ 5 uT na distribuição; pós-filtração ≤ 0,5 uT |
| **Condutividade** | saída da osmose reversa | mostra o desgaste da membrana | conforme o projeto da osmose (o demo usa ≤ 50 µS/cm) |
| **Temperatura** | junto do pH e da condutividade | corrige pH e condutividade; acelera o consumo de cloro | — |
| **Vazão / volume** | entrada geral, CIP, linhas | consumo por setor e o indicador **litros de água por litro de suco** | — |
| **Nível** | reservatórios | evitar falta de água e transbordamento; controlar o enchimento | — |

\* Valores de potabilidade da Portaria GM/MS nº 888/2021. O responsável
técnico da fábrica define as faixas internas; confirme na versão vigente da
norma. **A medição online não substitui as análises oficiais (laudos)**: ela
avisa em minutos o que o laudo só mostraria dias depois.

### Quem controla o quê

- **O sistema monitora, registra e avisa.** Ele abre alerta, cria ideia de
  melhoria e guarda o histórico.
- **O controle fica sempre no local.** Exemplos: dosagem de cloro, válvula de
  enchimento e intertravamentos.
- **O controle não depende de internet nem do servidor.** Se a rede cair, a
  água continua tratada.
- Por isso:
  - o firmware tem **alarme local** e **controle de nível** que funcionam
    sem rede;
  - a dosagem de cloro deve ser feita por **bomba dosadora com controlador
    próprio** (proporcional à vazão ou ao residual).

---

## 2. Arquitetura

```
 PROPOSTA A (barata)                         PROPOSTA B (pronta)
 ┌─────────────┐  Wi-Fi/Ethernet             ┌──────────────────┐  RS-485 / Modbus RTU
 │ Nó ESP32    │ ─────────────┐              │ Analisador cloro │ ──┐
 │ + ADS1115   │              │              │ pH / turbidez    │   │   ┌──────────────┐
 │ + sondas    │              │              └──────────────────┘   ├──▶│ Gateway      │
 └─────────────┘              │              ┌──────────────────┐   │   │ (Raspberry,  │
 ┌─────────────┐              ▼              │ Medidor de vazão │ ──┘   │ CLP ou       │
 │ Nó ESP32    │      HTTPS   ┌─────────┐    │ eletromagnético  │ Modbus│ gateway IIoT)│
 │ hidrômetros │ ───────────▶ │ Sistema │ ◀──└──────────────────┘  TCP  └──────┬───────┘
 └─────────────┘  JSON+chave  │ /utili- │ ◀──────────────────────────────────────┘ HTTPS
                              │ dades/  │
                              └─────────┘
```

**ESP32 ou Raspberry Pi?** Os dois, em papéis diferentes.

| | ESP32 | Raspberry Pi |
|---|---|---|
| Papel | **nó de campo**: lê sensores analógicos e pulsos | **gateway**: conversa Modbus com equipamentos prontos, guarda fila, VPN |
| Entradas analógicas | tem (ADC ruim; usamos ADS1115) | não tem (precisa de ADC externo) |
| Liga após queda de energia | em ~1 s | ~30 s; o cartão SD pode corromper |
| Consumo | ~0,5 W | 3–7 W |
| Preço | R$ 45–70 | R$ 450–800 (Pi 4/5 + fonte + cartão) |
| Quando usar | um nó por ponto de medição | quando houver vários equipamentos Modbus, ou para juntar vários ESP32 em RS-485 |

**E PIC?** Um microcontrolador PIC (por ex. PIC18F46K22) daria conta das
leituras, mas não tem Wi-Fi: seria preciso somar um módulo de rede e escrever
a pilha TCP/TLS. O ESP32 já traz Wi-Fi, TLS e dois núcleos pelo mesmo preço.
O PIC só valeria em um nó sem rede, em RS-485 até o gateway. Ainda assim, o
ESP32 com MAX3485 faz o mesmo.

---

## 3. Proposta A — montada pela equipe (ESP32)

### 3.1 Nó de qualidade da água (reservatório)

| Função | Componente / CI | Observação | Preço estim. |
|---|---|---|---|
| Microcontrolador | **ESP32-WROOM-32E** (placa DevKitC) ou **WT32-ETH01** (ESP32 + Ethernet LAN8720) | Prefira Ethernet onde o Wi-Fi for fraco (galpão com inox) | R$ 45–110 |
| Conversor analógico | **ADS1115** (16 bits, I²C, 4 canais) | O ADC interno do ESP32 não é linear; com 2 placas (0x48/0x49) são 8 canais | R$ 25–40 cada |
| pH | eletrodo combinado BNC **de imersão contínua** + módulo condicionador (DFRobot Gravity pH V2 ou PH-4502C) | Eletrodo de laboratório barato dura pouco em linha. Use **saída ≤ 3,3 V** (divisor se o módulo for de 5 V) | R$ 150–450 |
| Cloro (indireto) | eletrodo **ORP** + módulo (DFRobot Gravity ORP) | O ORP (mV) acompanha o cloro, mas depende do pH: serve para **tendência e alarme**, calibrado toda semana contra o kit DPD | R$ 350–600 |
| Turbidez | **opção 1:** DFRobot SEN0189 (barato, só detecta eventos fortes); **opção 2 (recomendada):** nefelômetro caseiro com LED IR 860 nm + sensor de luz **TSL2591** a 90°, em câmara escura | A opção 2 chega a < 1 NTU se calibrada com padrões de formazina | R$ 50–90 / R$ 120–200 |
| Condutividade | sonda **K = 1** (ou K = 0,1 para água de osmose) + módulo EC (DFRobot DFR0300) ou TDS (SEN0244) | Compensação de temperatura feita no firmware | R$ 90–450 |
| Temperatura | **DS18B20** à prova d'água (1-Wire) + resistor 4,7 kΩ | Também corrige pH e condutividade | R$ 15–25 |
| **Isolação das sondas** | isolador de sinal analógico (DFRobot DFR0504) **ou** isolador I²C **ISO1540** + conversor DC-DC isolado **B0505S-1W** por sonda | **Obrigatório** quando pH, ORP e condutividade estão na mesma água: sem isolação, as sondas interferem entre si (laço de terra) e as leituras ficam erradas | R$ 90–150 por sonda |
| Entrada 4–20 mA | resistor shunt **150 Ω 0,1 %** + diodo TVS no ADS1115 | Para ligar um sensor industrial (proposta B) neste mesmo nó | R$ 5 |
| Alimentação | fonte trilho DIN **24 V** (ex.: Mean Well HDR-15-24) → regulador buck **MP1584/LM2596** 5 V; fusível rearmável; TVS **SMBJ24A** | 24 V é o padrão dos sensores industriais | R$ 120–180 |
| Saídas | módulo relé com **optoacoplador** (ou SSR) para sirene/válvula; MOSFET **IRLZ44N** + diodo **1N4007** para solenoide 12/24 V | Válvula de enchimento NF (fecha sem energia) | R$ 25–60 |
| Rede cabeada (opcional) | **MAX3485/SP3485** (RS-485 3,3 V) | Leva o nó até o gateway a 1 km, com par trançado | R$ 10–20 |
| Célula de fluxo | célula em PVC/acrílico com as sondas, registro de amostra e dreno | Sondas **não** ficam dentro do reservatório: uma derivação de água passa pela célula | R$ 80–200 |
| Gabinete | caixa **IP65** com trilho DIN, prensa-cabos PG7/PG9 | Montar longe de respingos do CIP | R$ 80–150 |
| Placa | começar na protoboard → placa perfurada → **placa de circuito impresso** própria (KiCad, fabricação ~US$ 2 + frete por 5 placas) | Placa-base com soquete do ESP32, ADS1115, isoladores, bornes | R$ 30–150 |
| Soluções de calibração | pH 4,00 / 7,00 / 10,00; ORP 225 mV; condutividade 1413 µS/cm; kit DPD de cloro | Consumível; calibrar pH e ORP **toda semana** no início | R$ 150–300 |

**Total estimado de um nó de qualidade: R$ 1.500–2.800.**

### 3.2 Nó de consumo de água (vazão e nível)

| Função | Componente | Observação | Preço estim. |
|---|---|---|---|
| Vazão em linha pequena (até 1") | sensor de efeito Hall **YF-S201** (½") ou **YF-DN40** | ~450 pulsos/L; precisão ±10 %, bom para tendência | R$ 30–150 |
| Volume em linha principal | **hidrômetro com saída pulsada** (reed switch, 1 pulso a cada 1, 10 ou 100 L) | Mais preciso que o Hall; o certo para o indicador L água/L suco | R$ 250–600 |
| Nível | ultrassônico **JSN-SR04T** (à prova d'água) **ou** transmissor de pressão submersível 4–20 mA | Ultrassom sofre com espuma e condensação; o de pressão é mais confiável | R$ 50–80 / R$ 300–600 |
| Pressão da rede | transdutor 0–10 bar, saída 0,5–4,5 V (divisor para 3,3 V) | Mostra vazamentos e bomba falhando | R$ 60–120 |

**Total estimado de um nó de consumo: R$ 300–900** (sem obra hidráulica).

### 3.3 Ligações (nó de qualidade)

```
ESP32 DevKitC         ADS1115 #1 (0x48)          Sondas (cada uma com isolador)
  3V3 ───────────────── VDD                        A0 ◀── pH (módulo, 0–3 V)
  GND ───────────────── GND, ADDR                  A1 ◀── ORP (módulo)
  GPIO21 (SDA) ──────── SDA                        A2 ◀── turbidez
  GPIO22 (SCL) ──────── SCL                        A3 ◀── 4–20 mA (shunt 150 Ω ao GND)
  GPIO4  ── DS18B20 (dado + 4,7 kΩ ao 3V3)
  GPIO27 ── pulsos do medidor de vazão (pull-up 10 kΩ ao 3V3; filtro RC 1 kΩ/100 nF)
  GPIO26 ── relé de alarme local (sirene/sinaleiro)
  GPIO25 ── relé da válvula de enchimento (só com CONTROLE_NIVEL = 1)
```

Nenhuma entrada do ADS1115 alimentado em 3,3 V pode passar de 3,3 V: use
divisor resistivo nos módulos de 5 V.

### 3.4 Limites da proposta A (diga isso no pitch)

- **Deriva e calibração.** As sondas baratas desviam. O pH precisa de
  calibração semanal no começo, e os eletrodos duram de 6 a 12 meses.
- **Cloro indireto.** O ORP não mede cloro em mg/L; o valor exato depende do
  pH. Para um número confiável de cloro, é preciso o sensor da proposta B.
- **Sem certificação.** Não vale como medição oficial: é monitoramento e alarme.
- **Instalação.** A célula de fluxo precisa de manutenção (limpeza de biofilme).

---

## 4. Proposta B — equipamentos prontos

Os sensores são industriais, com sinal **4–20 mA ou Modbus**. Um **gateway**
lê esses sinais e manda os dados ao sistema.

| Função | O que comprar | Exemplos de fabricantes (para pedir cotação) | Preço estim. |
|---|---|---|---|
| Cloro livre + pH (+ controle de dosagem) | controlador com sensor **amperométrico** de cloro e eletrodo de pH, saída 4–20 mA/Modbus e saída para bomba dosadora | ProMinent (DULCOMETER), Endress+Hauser (Liquiline + Memosens), Hach (CL17sc, SC4500), Jesco, Digimed e Policontrol (nacionais) | R$ 12.000–45.000 por painel |
| Turbidez | turbidímetro online de baixa faixa (0–100 NTU) | Hach (TU5300sc), Endress+Hauser (Turbimax), Digimed | R$ 15.000–40.000 |
| Condutividade (osmose) | transmissor de condutividade K = 0,1 | Endress+Hauser, Mettler, Digimed, Incontrol | R$ 3.000–8.000 |
| Vazão | medidor **eletromagnético** DN25–DN80, 4–20 mA + pulso/Modbus; ou hidrômetro ultrassônico com saída de comunicação | Krohne, Endress+Hauser (Promag), Siemens, Incontrol, Contech | R$ 5.000–15.000 cada |
| Nível | transmissor **radar** compacto ou hidrostático 4–20 mA | VEGA (VEGAPULS C 11), Nivetec, Sense | R$ 1.500–5.000 |
| Dosagem de cloro | bomba dosadora com entrada de pulso (proporcional ao hidrômetro) ou 4–20 mA | ProMinent, Etatron, Grundfos | R$ 2.000–6.000 |
| Gateway | **um destes:**<br>• **CLP + gateway**: CLP da fábrica (Siemens S7-1200, WEG, Altus) com módulo de rede, ou Node-RED num PC industrial;<br>• **Raspberry industrial**: Revolution Pi, Strato Pi (trilho DIN, 24 V, RS-485);<br>• **ESP32 industrial**: Norvi, Industrial Shields (trilho DIN, entradas 4–20 mA, RS-485) | `gateway-raspberry/gateway.py` serve para os dois primeiros; o `firmware/` serve para o terceiro (entradas `ADS_4_20MA`) | R$ 1.500–6.000 |

**Total estimado de um ponto completo (cloro + pH + turbidez + vazão +
gateway): R$ 40.000–110.000**, sem instalação. A instalação elétrica e
hidráulica costuma somar mais 15–30 %.

**Vantagens sobre a proposta A:**

- O cloro é medido **em mg/L** e de forma direta.
- A calibração é mensal, não semanal.
- O equipamento tem certificado de calibração.
- O controle de dosagem já vem pronto e testado.
- A assistência técnica é nacional.

---

## 5. Recomendação para a Tropical

Uma combinação em três passos:

1. **Pitch (dez/2026):** um nó da **proposta A** na bancada, com água de
   torneira, mandando dados ao sistema ao vivo. Para provocar o alerta de
   cloro, use `--cloro-baixo` no simulador ou dilua a amostra.
2. **Piloto (1–3 meses):**
   - **Consumo:** hidrômetros pulsados com ESP32. É barato, preciso e dá o
     indicador L água/L suco por linha, cruzando com a Produção.
   - **Qualidade:** um nó da proposta A com isolação, mais o **sensor
     industrial de cloro** (4–20 mA) ligado na entrada `ADS_4_20MA` do
     mesmo ESP32.
3. **Produção:** trocar as medições críticas para segurança do alimento
   (cloro e pH na água de processo) pela **proposta B**, com dosagem
   automática. O ESP32 fica para consumo, nível e pressão.

---

## 6. Como ligar ao sistema

1. Em **Utilidades → Sensores e chaves**:
   - cadastre um sensor para cada medida, com o **código** igual ao do
     firmware ou gateway (ex.: `cloro-reservatorio`);
   - preencha a faixa aceitável de cada sensor;
   - para o ORP, use a medida "Outra medida", unidade `mV`.
2. Gere uma **chave de aparelho**. Ela aparece uma vez só: guarde no
   gerenciador de senhas da equipe.
3. Teste sem hardware:
   ```
   python iot/ferramentas/enviar_teste.py --url https://SEU-SISTEMA --chave SUA_CHAVE --cloro-baixo
   ```
   A resposta `200 {'aceitas': 75, 'erros': []}` confirma que tudo está ok.
   Um alerta de cloro deve aparecer no painel.

**Formato aceito pela API** (até 500 leituras por envio):

```json
{"leituras": [
  {"sensor": "cloro-reservatorio", "valor": 0.82, "em": "2026-12-08T14:30:00-03:00"},
  {"sensor": "ph-reservatorio", "valor": 7.1}
]}
```

- Cabeçalho: `Authorization: Bearer <chave>`.
- `em` é opcional; sem ele, vale a hora da chegada.

| Resposta | Significado |
|---|---|
| `401` | chave errada |
| `404` | módulo Utilidades desligado |
| `422` | nenhuma leitura aceita (sensor não cadastrado) |

### Firmware ESP32

1. Instale o **Arduino IDE 2**:
   - núcleo **esp32 (Espressif) 3.x**;
   - bibliotecas **Adafruit ADS1X15**, **OneWire** e **DallasTemperature**.
2. Copie `config.example.h` para `config.h` e preencha Wi-Fi, URL, chave e a
   tabela `CANAIS`. O `config.h` está no `.gitignore`.
3. Placa "ESP32 Dev Module" → Carregar. Acompanhe pelo Monitor Serial
   (115200), que mostra cada envio e a resposta do servidor.

O firmware ainda **não foi testado em hardware**; teste na bancada antes de
instalar.

**HTTPS.** O ESP32 confere o certificado do servidor. Para pegar o
certificado raiz:

```
openssl s_client -connect SEU-SISTEMA.onrender.com:443 -showcerts </dev/null
```

Copie o **último** certificado da cadeia (o raiz) para `ROOT_CA`.
`PERMITIR_SEM_CERTIFICADO 1` existe só para teste de bancada.

### Calibração

| Tipo de sonda | Fórmula | Como obter a e b |
|---|---|---|
| pH (2 pontos) | `pH = a × V + b` | Meça a tensão nas soluções pH 7 (V7) e pH 4 (V4). Calcule `a = 3 / (V7 − V4)` e `b = 7 − a × V7`. |
| ORP | `mV = a × V + b` | Siga o módulo e confira na solução de 225 mV. |
| Turbidez | — | Meça a água limpa (≈ 0 NTU) e um padrão de formazina. Ajuste a reta entre os dois. |
| Condutividade | — | Use a solução de 1413 µS/cm. Ligue `compensar = 1`. |
| 4–20 mA | — | `a` e `b` são o início e o fim da escala do transmissor (ex.: 0 e 5 mg/L). |

### Gateway Raspberry (proposta B)

```
sudo apt install python3-venv
python3 -m venv venv && venv/bin/pip install -r requirements.txt
cp gateway.example.toml gateway.toml   # preencha com o mapa Modbus do equipamento
CHAVE_APARELHO=... venv/bin/python gateway.py gateway.toml
```

Para rodar como serviço, use `gateway.service` (systemd). As leituras ficam
num SQLite local até o sistema confirmar o recebimento.

## 7. Segurança

- **Uma chave por aparelho.** Se um ESP32 sumir, desative só a chave dele em
  Utilidades.
- **Segredos fora do código.** Senha do Wi-Fi e chave ficam em `config.h`,
  `gateway.toml` e `/etc/gateway-agua.env`, todos fora do git.
- **Rede separada.** Ponha os aparelhos numa rede (VLAN) só deles, com saída
  apenas para o endereço do sistema.
- **Aparelho só envia.** Ele não recebe comandos do servidor, então não há
  como alguém de fora ligar uma válvula pela internet.
