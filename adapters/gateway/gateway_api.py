import json
import logging
import os
import pika
from fastapi import FastAPI, HTTPException, Request, status
from pydantic import BaseModel, field_validator

logging.basicConfig(level=logging.INFO)

RABBITMQ_HOST = os.getenv("RABBITMQ_HOST", "localhost")
API_KEY = os.getenv("API_KEY", "clave-local-dev")
RATE_LIMIT = int(os.getenv("RATE_LIMIT", 10))  # máx requests por minuto

app = FastAPI(title="Pedidos Gateway", version="1.0.0")


# --- Modelo de entrada --- validacion Pydantic field_validator

class PedidoRequest(BaseModel):
    id: str
    producto: str
    cantidad: int

    @field_validator("cantidad")
    @classmethod
    def cantidad_positiva(cls, v):
        if v <= 0:
            raise ValueError("La cantidad debe ser mayor que 0")
        return v


# --- Autenticación simple ---  API Key vía header

def verificar_api_key(request: Request) -> None:
    key = request.headers.get("X-API-Key")
    if key != API_KEY:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key inválida"
        )


# --- Conexión a RabbitMQ ---

def publicar_en_cola(pedido: PedidoRequest) -> None:
    try:
        connection = pika.BlockingConnection(
            pika.ConnectionParameters(host=RABBITMQ_HOST)
        )
        channel = connection.channel()
        channel.queue_declare(
            queue="pedidos",
            durable=True,
            arguments={"x-dead-letter-exchange": "pedidos.dlx"}
        )
        channel.basic_publish(
            exchange="",
            routing_key="pedidos",
            body=json.dumps(pedido.model_dump()),
            properties=pika.BasicProperties(delivery_mode=2)
        )
        connection.close()
    except Exception as e:
        logging.error(f"Error publicando en cola: {e}")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Error conectando con el broker"
        )


# --- Endpoints ---

@app.post("/v1/pedidos", status_code=status.HTTP_202_ACCEPTED)
def crear_pedido(pedido: PedidoRequest, request: Request):
    """
    Recibe un pedido y lo encola.
    202 Accepted — el procesamiento es asíncrono.
    El cliente no espera resultado, solo confirmación de recepción.
    """
    verificar_api_key(request)
    publicar_en_cola(pedido)
    logging.info(f"Pedido encolado: {pedido.id}")
    return {"mensaje": "Pedido recibido", "id": pedido.id}


@app.get("/health")
def health():
    return {"status": "ok"}