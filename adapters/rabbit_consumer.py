import json
import logging
import os
import threading
import time
import pika
from domain.pedido import Pedido
from domain.pedido_service import PedidoService
from adapters.in_memo_stock_repo import InMemoryStockRepository
from contextlib import contextmanager

# Adaptador primario — escucha la cola -Suspcriptor  # procesa stock

logging.basicConfig(level=logging.INFO)

# Configuración desde variables de entorno
RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "localhost")
PREFETCH_COUNT = int(os.getenv("PREFETCH_COUNT", 1))
MAX_REINTENTOS = int(os.getenv("MAX_REINTENTOS", 4))
 
# Throttling — máximo de mensajes procesados por segundo por instancia
MAX_POR_SEGUNDO = int(os.getenv("MAX_POR_SEGUNDO", 5))
_semaforo = threading.Semaphore(MAX_POR_SEGUNDO)

# Composición en el adaptador — el dominio no sabe qué repositorio usa
stock_repo = InMemoryStockRepository()
service = PedidoService(stock_repo)

@contextmanager
def _adquirir_slot():
    """
    Throttling simple con semáforo.
    Limita cuántos mensajes se procesan en paralelo por instancia.
    Evita saturar el downstream aunque RabbitMQ entregue más mensajes.
    """
    _semaforo.acquire()
    try:
        yield
    finally:
        _semaforo.release()

def on_message(channel, method, properties, body):
    """
    Adaptador primario — escucha RabbitMQ y delega al dominio.
    Responsabilidades:
      - Deserializar el mensaje
      - Aplicar throttling
      - Llamar al servicio de dominio
      - Decidir ack / nack / backoff según el resultado
    """
    with _adquirir_slot():
        try:
            data = json.loads(body)
            pedido = Pedido(
                id=data["id"],
                producto=data["producto"],
                cantidad=data["cantidad"]
            )

            pedido = service.procesar(pedido)

            if pedido.estado.value == "rechazado":
                # Error de negocio — no retry-> DLQ
                logging.warning(f"Pedido rechazado, enviando a dead letter: {pedido.id}")
                channel.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
            else:
                # ok — procesado 
                channel.basic_ack(delivery_tag=method.delivery_tag)

        except (KeyError, json.JSONDecodeError) as e:
            # Mensaje malformado — no retry -> DLQ
            logging.error(f"Mensaje malformado, dead letter: {e}")
            channel.basic_nack(delivery_tag=method.delivery_tag, requeue=False) 

        except Exception as e:
            # Error técnico — retry (requeue=True)  Implementa backoff exponencial para proteger consumidor y controlar mejor metadata.
            headers = properties.headers or {}
            intento = headers.get("x-retry-count", 0) + 1
            # fallo red puntual 3 es sufi. Servicio ext que tarda en arrancar 4 mejor. BD con failover lento (sincro red lenta config incorrect..)
            if intento >= MAX_REINTENTOS:
                logging.error(f"Max reintentos alcanzado, dead letter: {e}")
                channel.basic_nack(delivery_tag=method.delivery_tag, requeue=False)
            else:
                espera = 2 ** intento  # backoff exponencial: 2s, 4s, 8s → dead letter
                logging.warning(f"Error técnico, reintento {intento} en {espera}s: {e}")
                time.sleep(espera)
                
                # Republicar con cabecera, ahora con backoff y contador - requeue=True pierde el contador
                channel.basic_publish(
                    exchange="",
                    routing_key="pedidos",
                    body=body,
                    properties=pika.BasicProperties(
                        headers={"x-retry-count": intento},
                        delivery_mode=2  # mensaje persistente
                    )
                )
                channel.basic_ack(delivery_tag=method.delivery_tag)
           

def connect_with_retry(host, retries=5, delay=5):
    for intento in range(retries):
        try:
            return pika.BlockingConnection(
                pika.ConnectionParameters(host=host)
            )
        except Exception as e:
            logging.warning(f"Conexión fallida, reintento {intento + 1}/{retries} en {delay}s: {e}")
            time.sleep(delay)
    raise Exception("No se pudo conectar a RabbitMQ")


def start_consumer():
    connection =connect_with_retry(host=RABBITMQ_HOST)
    
    channel = connection.channel()

    channel.queue_declare(
        queue="pedidos",
        durable=True,
        arguments={"x-dead-letter-exchange": "pedidos.dlx"}
    )

    # Dead letter exchange
    channel.exchange_declare(exchange="pedidos.dlx", exchange_type="fanout")
    channel.queue_declare(queue="pedidos.dead_letter", durable=True)
    channel.queue_bind(queue="pedidos.dead_letter", exchange="pedidos.dlx")

    # Fase 3: prefetch configurable — cuántos mensajes por instancia en paralelo
    channel.basic_qos(prefetch_count=PREFETCH_COUNT)
    channel.basic_consume(queue="pedidos", on_message_callback=on_message)

    logging.info(f"Consumidor arrancado. prefetch={PREFETCH_COUNT} throttle={MAX_POR_SEGUNDO}/s")
    channel.start_consuming()


if __name__ == "__main__":
    start_consumer()