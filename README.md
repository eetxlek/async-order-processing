# Módulo de Procesamiento de Pedidos

Un laboratorio práctico de arquitectura de software.  
Cada fase plantea un problema real del día a día (un servicio que falla, un pico de tráfico, una integración frágil), se toma una decisión técnica y se implementa.  

⚠️ **El objetivo no es el código — es documentar el razonamiento detrás de cada decisión.**

---

## Qué cubre

- Arquitectura hexagonal (dominio, puertos, adaptadores)
- Mensajería asíncrona con cola de eventos (RabbitMQ)
- Resiliencia: dead letter, backoff exponencial, republicación
- Escalado horizontal y throttling
- Gateway HTTP como punto de entrada

---

## Diagrama de flujo

![Diagrama de flujo del sistema asíncrono](diagrama_flujo.png)

---

## Stack local / Azure

```
Azure real                    Local (este módulo)
──────────────────────────    ──────────────────────────
Service Bus Queue          →  RabbitMQ (Docker)
Azure Functions trigger    →  rabbit_consumer.py (pika)
Application Insights       →  Logs en consola
Storage Account            →  No necesario
Azure API Management       →  FastAPI (gateway)
host.json / settings       →  docker-compose.yml (variables de entorno)
```

El dominio y los puertos no cambian al migrar a Azure. Solo los adaptadores.

---

## Estructura

```
FunctionProcesPedidos/
├── Dockerfile
├── docker-compose.yml                      # RabbitMQ + gateway + consumer
├── requirements.txt
├── domain/
│   ├── pedido.py                           # Entidad — qué es un pedido
│   └── pedido_service.py                   # Servicio — qué se hace con un pedido
├── ports/
│   └── stock_repository.py                 # Puerto — contrato hacia el stock
├── adapters/
│   ├── rabbit_consumer.py                  # Adaptador primario — escucha la cola
│   ├── in_memory_stock_repository.py       # Adaptador secundario — stock simulado
│   └── gateway/
│       └── api.py                          # Adaptador primario — escucha HTTP
├── scripts/
│   └── enviar_pedido.py                    # Productor — simula carga via gateway
├── tests/
│   ├── test_processor.py                   # Tests del dominio
│   └── test_rabbit_consumer.py             # Tests del adaptador (mocks)
└── README.md
```

---

## Cómo arrancar

```bash
# Levantar infraestructura
docker compose up --build

# Instalar dependencias
pip install -r requirements.txt

# Ejecutar tests (sin infraestructura)
pytest tests/

# Arrancar el consumidor en local (sin Docker)
python adapters/rabbit_consumer.py

# Simular carga
python scripts/enviar_pedido.py

# Management UI de RabbitMQ
http://localhost:15672  (guest / guest)

# Escalar consumidores
docker compose up --scale consumer=4
```

---

## Flujo completo

```
enviar_pedido.py
      ↓ POST /v1/pedidos + API Key
gateway/api.py              — valida payload, autentica, publica
      ↓
RabbitMQ (cola: pedidos)
      ↓
rabbit_consumer.py          — gestiona ack, nack, backoff, dead letter
      ↓
PedidoService               — valida negocio, consulta stock
      ↓
InMemoryStockRepository     — implementación del puerto de stock
      ↓
rabbit_consumer.py          — decide ack / nack / dead letter
```

Caminos posibles:

| Estado | Condición | Acción |
|---|---|---|
| Confirmado | Válido + stock | ack |
| En espera | Válido + sin stock | ack |
| Rechazado | Inválido | nack → dead letter |
| Error técnico | Fallo inesperado | nack → backoff → reencola |

---

## Pruebas básicas

Con el stack levantado (`docker compose up --build`) puedes verificar los tres caminos:

### Health check
```powershell
Invoke-RestMethod http://localhost:8000/health
# {"status":"ok"}
```

### Pedido confirmado — producto con stock
PowerShell:
```powershell
Invoke-RestMethod -Method Post http://localhost:8000/v1/pedidos `
  -Headers @{"X-API-Key"="clave-local-dev"; "Content-Type"="application/json"} `
  -Body '{"id":"001","producto":"laptop","cantidad":2}'
# {"mensaje":"Pedido recibido","id":"001"}
```

bash:
```bash
curl -X POST http://localhost:8000/v1/pedidos \
  -H "X-API-Key: clave-local-dev" \
  -H "Content-Type: application/json" \
  -d '{"id":"001","producto":"laptop","cantidad":2}'
```

### Pedido en espera — sin stock
PowerShell:
```powershell
Invoke-RestMethod -Method Post http://localhost:8000/v1/pedidos `
  -Headers @{"X-API-Key"="clave-local-dev"; "Content-Type"="application/json"} `
  -Body '{"id":"002","producto":"monitor","cantidad":1}'
```

bash:
```bash
curl -X POST http://localhost:8000/v1/pedidos \
  -H "X-API-Key: clave-local-dev" \
  -H "Content-Type: application/json" \
  -d '{"id":"002","producto":"monitor","cantidad":1}'
```

### Pedido rechazado en gateway — cantidad inválida
PowerShell:
```powershell
Invoke-RestMethod -Method Post http://localhost:8000/v1/pedidos `
  -Headers @{"X-API-Key"="clave-local-dev"; "Content-Type"="application/json"} `
  -Body '{"id":"003","producto":"laptop","cantidad":-1}'
# 422 Unprocessable Entity — rechazado antes de llegar a la cola
```

bash:
```bash
curl -X POST http://localhost:8000/v1/pedidos \
  -H "X-API-Key: clave-local-dev" \
  -H "Content-Type: application/json" \
  -d '{"id":"003","producto":"laptop","cantidad":-1}'
```

Verifica los logs del consumer para ver el estado asignado:
```powershell
docker compose logs consumer
```

Y las colas en la management UI de RabbitMQ:
```
http://localhost:15672  (guest / guest)
```

---

## Decisiones por fase

---

### Fase 1 — Cola, hexagonal y dead letter

#### ¿Por qué cola y no HTTP directo?

HTTP es síncrono — el productor espera respuesta y si el consumidor falla,
el mensaje se pierde. La cola desacopla productor y consumidor:
el mensaje persiste aunque el consumidor esté caído,
y el consumidor escala independientemente del productor.

Alternativa descartada: HTTP trigger con retry en el cliente.
Razón: el retry gestionado por el cliente acopla productor y consumidor.
Con cola el broker gestiona la resiliencia, no el código.

#### ¿Por qué arquitectura hexagonal?

El dominio (PedidoService) no sabe nada de RabbitMQ, FastAPI ni Azure.
Recibe un Pedido y devuelve un Pedido con estado. Nada más.
Al migrar a Azure Service Bus solo cambia el adaptador primario.
El dominio y los puertos no se tocan.

```
rabbit_consumer.py          ← adaptador primario (conduce)
      ↓
PedidoService               ← dominio (reglas de negocio)
      ↓
StockRepository             ← puerto (contrato)
      ↓
InMemoryStockRepository     ← adaptador secundario (implementa)
```

Regla que guía todo: las dependencias solo apuntan hacia dentro.
domain/ no importa nada de adapters/ ni de ports/.

#### ¿Por qué separar error de negocio de error técnico?

Hay dos tipos de error con comportamiento distinto:

- Error de negocio (pedido inválido): el mensaje nunca se podrá procesar.
  Reintentarlo es inútil. Va a dead letter directamente.
- Error técnico (timeout, dependencia caída): tiene sentido reintentarlo.
  Azure o RabbitMQ lo reintentarán automáticamente.

Mezclarlos con un except genérico llevaría mensajes inválidos
a reintentarse indefinidamente hasta agotar el límite,
consumiendo recursos sin ningún beneficio.

#### ¿Por qué ack manual?

basic_qos(prefetch_count=1) + ack manual garantiza que un mensaje
no se pierde si el consumidor cae en mitad del procesamiento.
Sin ack manual, RabbitMQ marca el mensaje como entregado al enviarlo,
no al procesarlo.

#### ¿Por qué Dead Letter Queue?

Mensajes que no se pueden procesar van a pedidos.dead_letter.
Permiten auditoría y reprocesado manual sin perder información.
En Azure Service Bus este comportamiento es nativo.
En RabbitMQ se configura con x-dead-letter-exchange.

---

### Fase 2 — Backoff exponencial

#### ¿Por qué no reencolar inmediatamente?

Con requeue=True RabbitMQ reencola el mensaje al instante.
Si la dependencia está caída, el consumidor falla en bucle
a máxima velocidad saturando el sistema y sin dar tiempo
a que la dependencia se recupere.

#### Solución: espera creciente entre reintentos

```
Intento 1 → falla → espera 2s → reencola
Intento 2 → falla → espera 4s → reencola
Intento 3 → falla → espera 8s → reencola
Intento 4 → falla → dead letter inmediato
```

#### ¿Dónde se guarda el contador de intentos?

En las cabeceras del mensaje (x-retry-count).
El productor no sabe nada de esto — lo gestiona el consumidor
en cada republicación. Así el productor permanece agnóstico
a la estrategia de reintento.

#### ¿Por qué republicar en vez de requeue=True?

Con requeue=True RabbitMQ reencola sin cabeceras — se pierde el contador.
Republicando manualmente controlamos la metadata del mensaje
y podemos incrementar el contador en cada intento.

#### ¿Qué no se tocó?

domain/ y ports/ no cambiaron ni una línea.
El backoff es un detalle de infraestructura — vive solo en el adaptador.
Eso valida la separación hexagonal: un cambio de infraestructura
no llega al dominio.

---

### Fase 3 — Escalado y throttling

#### El problema

Con prefetch_count=1 cada instancia procesa un mensaje a la vez.
Si llegan 1000 pedidos, se procesan en serie.
Hay dos problemas distintos con soluciones opuestas:

- Consumidor lento → escalar horizontalmente (más instancias)
- Downstream no aguanta → throttling (reducir velocidad)

Escalar sin throttling puede tumbar el sistema aguas abajo.

#### ¿Por qué prefetch_count > 1?

Subir prefetch_count permite que cada instancia tenga varios mensajes
en vuelo simultáneamente, mejorando el throughput sin añadir instancias.

Valor elegido: 2. Conservador — mejora el rendimiento
sin saturar el downstream en este contexto de aprendizaje.
Spring AMQP usa 250 por defecto en entornos de producción.

#### ¿Por qué replicas en vez de threads?

Varias instancias compitiendo por la cola es más robusto
que threads dentro de un mismo proceso.
Si una instancia cae, las otras siguen procesando.
RabbitMQ reparte automáticamente.

Alternativa descartada: threading dentro del consumer.
Razón: un fallo en un thread puede afectar al proceso completo.
Con replicas el fallo queda aislado en una instancia.

#### ¿Por qué throttling si ya tenemos prefetch?

Prefetch actúa en el broker — controla cuántos mensajes
coge RabbitMQ para una instancia antes de esperar acks.
Throttling actúa en el código — controla cuántos
se procesan en paralelo realmente.

Sin throttling, un pico de mensajes puede saturar el downstream
aunque el broker lo gestione bien.

#### ¿Por qué variables de entorno?

PREFETCH_COUNT, MAX_REINTENTOS y MAX_POR_SEGUNDO se configuran
desde el compose sin tocar código.
En Azure se mapearían a Application Settings.
El comportamiento cambia por entorno sin modificar el adaptador.

#### ¿Por qué healthcheck en RabbitMQ?

El consumer no arranca hasta que RabbitMQ pase el healthcheck.
Sin esto el consumer arrancaría antes que RabbitMQ y fallaría al conectar.
Docker ejecuta rabbitmq-diagnostics ping dentro del contenedor de RabbitMQ
— es un proceso interno, no una llamada de red externa.

---

### Fase 4 — Gateway HTTP

El gateway actúa como punto de entrada. Autentica, valida y publica eventos.

#### ¿Por qué un gateway?

Sin gateway, el productor publica directamente en RabbitMQ.
Cualquiera con acceso al broker puede publicar mensajes,
no hay autenticación, no hay versionado, no hay validación en entrada.
El cliente está acoplado al broker directamente.

Con gateway, hay un único punto de entrada HTTP que centraliza:
autenticación, validación de payload, rate limiting y versionado.
El cliente no sabe que hay una cola detrás.

#### ¿Por qué 202 Accepted y no 200 OK? Cuestión semántica

El procesamiento es asíncrono — el gateway encola el pedido
pero no espera a que se procese. Devolver 200 implicaría
que el pedido ya está procesado, lo cual es falso.
202 Accepted desacopla la ingesta del procesamiento, 
comunica al cliente que el pedido llegó correctamente al gateway
y será procesado, sin comprometerse a cuándo.

#### ¿Por qué validar en el gateway y también en el dominio?

El gateway valida el formato (Pydantic) — evita que mensajes
malformados lleguen a la cola y consuman recursos del consumer.
El dominio valida las reglas de negocio — cantidad positiva,
producto existente, etc. Son capas distintas con responsabilidades distintas.
Un mensaje puede ser válido en formato pero inválido en negocio.

#### ¿Por qué el gateway es un adaptador primario?

El gateway traduce HTTP en llamadas al broker, igual que
rabbit_consumer.py traduce AMQP en llamadas al dominio.
Ninguno contiene lógica de negocio — solo traducen el protocolo externo.
En Azure este adaptador se sustituiría por Azure API Management
apuntando al trigger de la Function.

---

## Migración a Azure (plan de evolución)

Actualmente el módulo funciona con RabbitMQ local.  
La tabla muestra cómo se mapearía a Azure Service Bus cuando se despliegue en la nube.

El dominio y los puertos no cambiarían — solo los adaptadores:

```
Local                              Azure
──────────────────────────         ──────────────────────────
rabbit_consumer.py             →   function_app.py (trigger Service Bus)
gateway/api.py (FastAPI)       →   Azure API Management
docker-compose.yml             →   host.json + Application Settings
InMemoryStockRepository        →   CosmosDB / SQL adapter
pika                           →   azure-servicebus SDK
```

domain/ y ports/ no se tocan.

---

## CI/CD con Azure DevOps (experiencia en prácticas)

En un proyecto real de integración de datos industriales, el código se versiona y despliega mediante:

- **Azure Repos**   → control de versiones, pull requests, ramas
- **Azure Pipelines** → build, tests, despliegue automático
- **Azure Key Vault** → secretos inyectados en pipelines (sin hardcode)

Este módulo está preparado para ser desplegado con el mismo flujo.

--- 

## Fases planificadas

- [x] Fase 1 — Cola, hexagonal, dead letter
- [x] Fase 2 — Backoff exponencial
- [x] Fase 3 — Escalado y throttling
- [x] Fase 4 — Gateway HTTP
- [ ] Fase 5 — Notificaciones (adaptador secundario real, email, webhook)
- [ ] Fase 6 — Métricas y observabilidad (logs estructurados)