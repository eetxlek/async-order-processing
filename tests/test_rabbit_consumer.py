# tests/test_rabbit_consumer.py
from unittest.mock import MagicMock, patch
from adapters.rabbit_consumer import on_message

# Testea rabbit consumer.py -> backoff, contador de retry y deadletter queue  requiere mockeado
# Testea decisiones del adaptador con mocks — sin levantar RabbitMQ.
# Simula Rabbit sin levantar, verifica qué decisiones toma el adaptador según el estado del mensaje. 

#ACK (recibo ok) y NACK (recibo ko)= señales entre emisor y broker

#Helpers simulan el canal y cualquier tipo de llamada: ack,nack,publish
def _mock_channel():
    return MagicMock()

#Simula method RabbitMQ al consumidor (publicar). Delivery_tag (id mensaje) para hacer ack/nack.
def _mock_method():
    m = MagicMock()
    m.delivery_tag = "tag-001"
    return m

# Simula intento — pasando retry_count=0 simula 1º intento, retry_count=3 simula que agotó los reintentos.
def _mock_properties(retry_count=0):
    p = MagicMock()
    p.headers = {"x-retry-count": retry_count}
    return p

#test1 republica
#patch sustituye service por un mock.  — simula un fallo técnico.
#side_effect = al llamar a procesar() -> lanza except
#llama a on_message. Verifica  que canal republica y ack (ok).  -> Simula el 1º intento
def test_error_tecnico_primer_intento_republica():
    channel = _mock_channel()
    with patch("adapters.rabbit_consumer.service") as mock_service:
        mock_service.procesar.side_effect = Exception("timeout")
        on_message(channel, _mock_method(), _mock_properties(0), b'{"id":"1","producto":"laptop","cantidad":2}')
        channel.basic_publish.assert_called_once()
        channel.basic_ack.assert_called_once()

#test2  reintentos agotados, debe ir DLQ
# con on message -> retry_count=3 — agotó los reintentos
#Verifica requeue false (nack ko) -> Manda mensaje DLQ
def test_error_tecnico_max_reintentos_va_a_dead_letter():
    channel = _mock_channel()
    with patch("adapters.rabbit_consumer.service") as mock_service:
        mock_service.procesar.side_effect = Exception("timeout")
        on_message(channel, _mock_method(), _mock_properties(3), b'{"id":"1","producto":"laptop","cantidad":2}')
        channel.basic_nack.assert_called_once_with(
            delivery_tag="tag-001", requeue=False
        )

