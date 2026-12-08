/*
  Nó de monitoramento de água (ESP32) → sistema (módulo Utilidades).

  - Lê pH, ORP, turbidez, condutividade (via ADS1115), transmissores 4–20 mA,
    temperatura (DS18B20) e vazão (pulsos), conforme a tabela CANAIS do config.h.
  - A cada INTERVALO_ENVIO_S manda a MÉDIA de cada canal para
    POST /utilidades/api/leituras/ com "Authorization: Bearer <chave>".
  - Sem internet, guarda as médias numa fila (as mais antigas saem quando enche)
    e manda tudo quando a conexão volta, com a hora certa de cada leitura.
  - Alarme local e controle de nível funcionam mesmo sem rede: o servidor
    monitora e registra, mas não comanda nada na fábrica.

  Placa: "ESP32 Dev Module" (núcleo esp32 da Espressif, versão 3.x).
  Bibliotecas: Adafruit ADS1X15, OneWire, DallasTemperature.
*/
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <Wire.h>
#include <Adafruit_ADS1X15.h>
#include <OneWire.h>
#include <DallasTemperature.h>
#include <esp_task_wdt.h>
#include <time.h>
#include <math.h>

enum Tipo { ADS_VOLTS, ADS_4_20MA, TEMP_DS18B20, PULSOS };
struct Canal {
  const char* codigo;
  Tipo tipo;
  uint8_t entrada;
  float a, b;
  uint8_t compensar;
  float minLocal, maxLocal;
};

#include "config.h"

static const Canal canais[] = CANAIS;
static const size_t N_CANAIS = sizeof(canais) / sizeof(canais[0]);

// ---------- estado ----------
Adafruit_ADS1115 ads[2];
bool adsOk[2] = {false, false};
OneWire oneWire(PINO_ONEWIRE);
DallasTemperature termometro(&oneWire);

volatile uint32_t pulsos = 0;
portMUX_TYPE muxPulsos = portMUX_INITIALIZER_UNLOCKED;
void IRAM_ATTR contarPulso() {
  portENTER_CRITICAL_ISR(&muxPulsos);
  pulsos++;
  portEXIT_CRITICAL_ISR(&muxPulsos);
}

float soma[N_CANAIS];
uint16_t qtd[N_CANAIS];
float ultimoValor[N_CANAIS];
float temperaturaAgua = NAN;
uint32_t pulsosNoPeriodo = 0;
uint32_t inicioPeriodoMs = 0;

// Fila de médias a enviar (anel). 720 itens ≈ 2 h com 6 canais a cada minuto.
struct Pendente { uint8_t canal; float valor; time_t em; };
const size_t TAM_FILA = 720;
Pendente fila[TAM_FILA];
size_t filaIni = 0, filaQtd = 0;

void enfileirar(uint8_t canal, float valor, time_t em) {
  if (filaQtd == TAM_FILA) { filaIni = (filaIni + 1) % TAM_FILA; filaQtd--; }  // descarta a mais antiga
  fila[(filaIni + filaQtd) % TAM_FILA] = {canal, valor, em};
  filaQtd++;
}

// ---------- leitura ----------
float mediana(float* v, int n) {
  for (int i = 1; i < n; i++) {          // ordenação por inserção (n pequeno)
    float x = v[i]; int j = i - 1;
    while (j >= 0 && v[j] > x) { v[j + 1] = v[j]; j--; }
    v[j + 1] = x;
  }
  return v[n / 2];
}

float voltsAds(uint8_t entrada) {
  uint8_t placa = entrada / 4;
  if (placa > 1 || !adsOk[placa]) return NAN;
  float amostras[9];
  for (int i = 0; i < 9; i++) {
    int16_t bruto = ads[placa].readADC_SingleEnded(entrada % 4);
    amostras[i] = ads[placa].computeVolts(bruto);
  }
  return mediana(amostras, 9);           // mediana corta picos de ruído (bombas, inversores)
}

float lerCanal(size_t i) {
  const Canal& c = canais[i];
  switch (c.tipo) {
    case ADS_VOLTS: {
      float v = voltsAds(c.entrada);
      if (isnan(v)) return NAN;
      float valor = c.a * v + c.b;
      if (c.compensar && !isnan(temperaturaAgua)) valor /= 1.0f + 0.02f * (temperaturaAgua - 25.0f);
      return valor;
    }
    case ADS_4_20MA: {
      float mA = voltsAds(c.entrada) / SHUNT_OHMS * 1000.0f;
      if (isnan(mA) || mA < 3.6f || mA > 21.0f) return NAN;  // fio partido ou transmissor em falha (NAMUR NE 43)
      return c.a + (mA - 4.0f) / 16.0f * (c.b - c.a);
    }
    case TEMP_DS18B20:
      return temperaturaAgua;
    case PULSOS:
      return NAN;                        // a vazão é calculada no fechamento do período
  }
  return NAN;
}

bool horaValida() { return time(nullptr) > 1700000000; }  // NTP já respondeu

void lerTudo() {
  termometro.requestTemperatures();
  float t = termometro.getTempCByIndex(0);
  temperaturaAgua = (t == DEVICE_DISCONNECTED_C || t < -5 || t > 95) ? NAN : t;

  bool alarme = false;
  for (size_t i = 0; i < N_CANAIS; i++) {
    float v = lerCanal(i);
    ultimoValor[i] = v;
    if (isnan(v)) { if (canais[i].tipo != PULSOS) alarme = true; continue; }  // sensor sem sinal também é alarme
    soma[i] += v; qtd[i]++;
    if ((!isnan(canais[i].minLocal) && v < canais[i].minLocal) || (!isnan(canais[i].maxLocal) && v > canais[i].maxLocal)) alarme = true;
  }
  digitalWrite(PINO_ALARME, alarme ? HIGH : LOW);

#if CONTROLE_NIVEL
  for (size_t i = 0; i < N_CANAIS; i++) {
    if (strcmp(canais[i].codigo, CODIGO_NIVEL) != 0) continue;
    float nivel = ultimoValor[i];
    if (isnan(nivel) || nivel >= NIVEL_DESLIGA) digitalWrite(PINO_VALVULA_NIVEL, LOW);   // falha → fecha
    else if (nivel <= NIVEL_LIGA) digitalWrite(PINO_VALVULA_NIVEL, HIGH);
  }
#endif
}

void fecharPeriodo() {
  time_t agora = horaValida() ? time(nullptr) : 0;
  uint32_t agoraMs = millis();
  float segundos = (agoraMs - inicioPeriodoMs) / 1000.0f;
  portENTER_CRITICAL(&muxPulsos);
  uint32_t p = pulsos; pulsos = 0;
  portEXIT_CRITICAL(&muxPulsos);
  inicioPeriodoMs = agoraMs;

  for (size_t i = 0; i < N_CANAIS; i++) {
    if (canais[i].tipo == PULSOS) {
      if (segundos > 1 && canais[i].a > 0) {
        float litros = p / canais[i].a;
        enfileirar(i, litros / segundos * 3.6f, agora);   // L/s → m³/h
      }
    } else if (qtd[i] > 0) {
      enfileirar(i, soma[i] / qtd[i], agora);
    }
    soma[i] = 0; qtd[i] = 0;
  }
}

// ---------- envio ----------
WiFiClientSecure cliente;

void conectarWifi() {
  if (WiFi.status() == WL_CONNECTED) return;
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_SENHA);
  for (int i = 0; i < 40 && WiFi.status() != WL_CONNECTED; i++) { delay(250); esp_task_wdt_reset(); }
}

// Monta {"leituras":[{"sensor":"ph-reservatorio","valor":7.12,"em":"2026-12-08T14:30:00-03:00"}, ...]}
size_t montarLote(String& corpo, size_t maximo) {
  corpo = "{\"leituras\":[";
  size_t n = 0;
  char item[160], quando[32];
  for (; n < filaQtd && n < maximo; n++) {
    const Pendente& p = fila[(filaIni + n) % TAM_FILA];
    if (p.em) {
      struct tm local; localtime_r(&p.em, &local);
      strftime(quando, sizeof(quando), "%Y-%m-%dT%H:%M:%S-03:00", &local);
      snprintf(item, sizeof(item), "%s{\"sensor\":\"%s\",\"valor\":%.3f,\"em\":\"%s\"}", n ? "," : "", canais[p.canal].codigo, p.valor, quando);
    } else {  // sem hora (NTP fora): o servidor usa a hora da chegada
      snprintf(item, sizeof(item), "%s{\"sensor\":\"%s\",\"valor\":%.3f}", n ? "," : "", canais[p.canal].codigo, p.valor);
    }
    corpo += item;
  }
  corpo += "]}";
  return n;
}

void enviarFila() {
  conectarWifi();
  if (WiFi.status() != WL_CONNECTED) return;
  while (filaQtd > 0) {
    String corpo;
    size_t n = montarLote(corpo, 100);
    HTTPClient http;
    http.setTimeout(10000);
    if (!http.begin(cliente, API_URL)) return;
    http.addHeader("Content-Type", "application/json");
    http.addHeader("Authorization", String("Bearer ") + API_CHAVE);
    int status = http.POST(corpo);
    String resposta = http.getString();
    http.end();
    esp_task_wdt_reset();
    Serial.printf("POST %u leituras → %d %s\n", (unsigned)n, status, resposta.c_str());
    if (status == 200 || status == 422) {    // 422: dados recusados (sensor não cadastrado); não adianta repetir
      filaIni = (filaIni + n) % TAM_FILA; filaQtd -= n;
    } else {
      return;                                 // rede, 401 (chave) ou servidor fora: tenta no próximo ciclo
    }
  }
}

// ---------- ciclo ----------
void setup() {
  Serial.begin(115200);
  pinMode(PINO_ALARME, OUTPUT);
  pinMode(PINO_VALVULA_NIVEL, OUTPUT);
  digitalWrite(PINO_VALVULA_NIVEL, LOW);       // começa fechada
  pinMode(PINO_PULSOS, INPUT_PULLUP);
  attachInterrupt(digitalPinToInterrupt(PINO_PULSOS), contarPulso, FALLING);

  Wire.begin(PINO_I2C_SDA, PINO_I2C_SCL);
  const uint8_t enderecos[2] = {0x48, 0x49};
  for (int i = 0; i < 2; i++) {
    adsOk[i] = ads[i].begin(enderecos[i]);
    if (adsOk[i]) { ads[i].setGain(GAIN_ONE); ads[i].setDataRate(RATE_ADS1115_128SPS); }  // ±4,096 V
    Serial.printf("ADS1115 0x%02X: %s\n", enderecos[i], adsOk[i] ? "ok" : "ausente");
  }
  termometro.begin();

  esp_task_wdt_config_t cao = {.timeout_ms = 60000, .idle_core_mask = 0, .trigger_panic = true};
  if (esp_task_wdt_init(&cao) != ESP_OK) esp_task_wdt_reconfigure(&cao);  // reinicia se travar
  esp_task_wdt_add(NULL);

#if PERMITIR_SEM_CERTIFICADO
  cliente.setInsecure();
#else
  cliente.setCACert(ROOT_CA);
#endif
  conectarWifi();
  configTzTime(FUSO_HORARIO, "a.st1.ntp.br", "pool.ntp.org");
  inicioPeriodoMs = millis();
}

void loop() {
  static uint32_t ultimaLeitura = 0, ultimoEnvio = 0;
  uint32_t agora = millis();
  if (agora - ultimaLeitura >= INTERVALO_LEITURA_S * 1000UL) {
    ultimaLeitura = agora;
    lerTudo();
  }
  if (agora - ultimoEnvio >= INTERVALO_ENVIO_S * 1000UL) {
    ultimoEnvio = agora;
    fecharPeriodo();
    enviarFila();
  }
  esp_task_wdt_reset();
  delay(50);
}
