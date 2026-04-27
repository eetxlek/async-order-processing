# scripts/enviar_pedido.py
# Productor — simula carga continua via gateway (trigger). CTRL+C para parar.
# Cubre 3 escenarios: confirmado (stock), en_espera (monitor sin stock), rechazado (cantidad <= 0)

#import json
#import pika
import httpx
import time
import random
import uuid

GATEWAY_URL = "http://localhost:8000/v1/pedidos"
API_KEY = "clave-local-dev"
PRODUCTOS = ["laptop", "teclado", "monitor"]  # monitor sin stock — prueba en_espera

# connection = pika.BlockingConnection(
#    pika.ConnectionParameters(host="localhost"))
# channel = connection.channel()

print("Enviando pedidos. CTRL+C para parar.")

while True:
    pedido = {
        "id": str(uuid.uuid4()),
        "producto": random.choice(PRODUCTOS),
        "cantidad": random.randint(-1, 5)  # -1 y 0 prueban rechazo
    }

    # channel.basic_publish(
    #    exchange="",
    #    routing_key="pedidos",
    #    body=json.dumps(pedido))

    response = httpx.post(
        GATEWAY_URL,
        json=pedido,
        headers={"X-API-Key": API_KEY}
    )

    print(f"Enviado: {pedido} → {response.status_code}")
    time.sleep(2)
