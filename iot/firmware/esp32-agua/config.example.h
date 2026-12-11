// Configuração de UM nó ESP32. Copie este arquivo para "config.h" (o config.h
// fica fora do git, porque leva a senha do Wi-Fi e a chave do aparelho).
#pragma once

// ---------- Rede e sistema ----------
#define WIFI_SSID   "rede-da-fabrica"
#define WIFI_SENHA  "senha-do-wifi"
// Endereço do sistema + /utilidades/api/leituras/
#define API_URL     "https://SEU-SISTEMA.onrender.com/utilidades/api/leituras/"
// Chave gerada em Utilidades → Configurar → "Gerar chave de aparelho" (aparece uma vez só).
#define API_CHAVE   "cole-a-chave-aqui"

// Certificado raiz do servidor (PEM). Como obter: veja iot/README.md, seção "HTTPS".
// Sem ele o ESP32 não tem como saber se está falando com o servidor certo.
static const char ROOT_CA[] = R"PEM(
-----BEGIN CERTIFICATE-----
COLE-AQUI-O-CERTIFICADO-RAIZ
-----END CERTIFICATE-----
)PEM";
// 1 = aceita qualquer certificado. Só para teste de bancada, NUNCA na fábrica.
#define PERMITIR_SEM_CERTIFICADO 0

// ---------- Tempo ----------
#define INTERVALO_LEITURA_S  10   // lê os sensores a cada 10 s
#define INTERVALO_ENVIO_S    60   // manda o lote a cada 60 s (média das leituras do período)
#define FUSO_HORARIO         "<-03>3"   // Brasília, sem horário de verão

// ---------- Pinos (ESP32 DevKitC) ----------
#define PINO_I2C_SDA        21    // ADS1115
#define PINO_I2C_SCL        22
#define PINO_ONEWIRE        4     // DS18B20 (resistor de 4,7 kΩ para 3,3 V)
#define PINO_PULSOS         27    // medidor de vazão / hidrômetro pulsado (pull-up de 10 kΩ)
#define PINO_ALARME         26    // LED/sirene/relé de alarme local (ativo em nível alto)
#define PINO_VALVULA_NIVEL  25    // relé da válvula solenoide de enchimento do reservatório

// Resistor de leitura das entradas 4–20 mA (0,1 % ou 1 %). 150 Ω → 0,6 a 3,0 V no ADS1115.
#define SHUNT_OHMS 150.0f

// ---------- Canais ----------
// tipo:
//   ADS_VOLTS   valor = a × volts + b                (pH, ORP, turbidez, TDS/EC com módulo)
//   ADS_4_20MA  valor = a + (mA − 4) / 16 × (b − a)  (transmissor industrial: a = início, b = fim da escala)
//   TEMP_DS18B20 temperatura em °C (a e b ignorados)
//   PULSOS      a = pulsos por litro; manda vazão em m³/h
// entrada: 0–3 = ADS1115 em 0x48 (ADDR no GND); 4–7 = segundo ADS1115 em 0x49 (ADDR no VDD)
// compensar: 1 = corrige condutividade para 25 °C usando o DS18B20 (2 %/°C)
// min/max locais: fora da faixa liga o PINO_ALARME mesmo sem internet (use NAN para "sem limite")
// O "codigo" tem de ser igual ao código do sensor cadastrado no sistema.
// Os valores de a e b abaixo são EXEMPLOS: calibre cada sonda (iot/README.md, "Calibração").
#define CANAIS { \
  /* codigo                    tipo        entrada a         b       compensar min    max  */ \
  { "ph-reservatorio",         ADS_VOLTS,   0,  -5.70f,  21.34f, 0,  6.5f,  8.0f }, \
  { "orp-reservatorio",        ADS_VOLTS,   1, 1000.0f, -1500.f, 0,  NAN,   NAN  }, \
  { "turbidez-reservatorio",   ADS_VOLTS,   2,  -1.12f,   4.70f, 0,  NAN,   1.0f }, \
  { "cloro-reservatorio",      ADS_4_20MA,  3,   0.00f,   5.00f, 0,  0.5f,  2.0f }, \
  { "temperatura-reservatorio",TEMP_DS18B20,0,   0.00f,   0.00f, 0,  NAN,   NAN  }, \
  { "vazao-cip",               PULSOS,      0,  450.0f,   0.00f, 0,  NAN,  25.0f }, \
}

// ---------- Controle local de nível (opcional) ----------
// Liga a válvula de enchimento abaixo de NIVEL_LIGA e desliga acima de NIVEL_DESLIGA.
// Se o sensor de nível falhar, a válvula FECHA (não transborda o reservatório).
#define CONTROLE_NIVEL  0
#define CODIGO_NIVEL    "nivel-reservatorio"
#define NIVEL_LIGA      35.0f
#define NIVEL_DESLIGA   85.0f
