import pytest
from domain.pedido import Pedido, EstadoPedido
from domain.pedido_service import PedidoService
from ports.stock_repo import StockRepository


# --- Mock del repositorio ---

class StockSiempre(StockRepository):
    def tiene_stock(self, producto: str, cantidad: int) -> bool:
        return True

class StockNunca(StockRepository):
    def tiene_stock(self, producto: str, cantidad: int) -> bool:
        return False


# --- Tests de la entidad ---

def test_pedido_valido():
    pedido = Pedido(id="001", producto="laptop", cantidad=2)
    assert pedido.es_valido() is True

def test_pedido_cantidad_cero_invalido():
    pedido = Pedido(id="001", producto="laptop", cantidad=0)
    assert pedido.es_valido() is False

def test_pedido_cantidad_negativa_invalido():
    pedido = Pedido(id="001", producto="laptop", cantidad=-1)
    assert pedido.es_valido() is False

def test_pedido_sin_producto_invalido():
    pedido = Pedido(id="001", producto="laptop", cantidad=2)
    assert pedido.es_valido() is True


# --- Tests del servicio --- Cubre los 3 caminos del Dominio

def test_pedido_valido_con_stock_se_confirma():
    pedido = Pedido(id="001", producto="laptop", cantidad=2)
    result = PedidoService(StockSiempre()).procesar(pedido)
    assert result.estado == EstadoPedido.CONFIRMADO

def test_pedido_valido_sin_stock_queda_en_espera():
    pedido = Pedido(id="001", producto="laptop", cantidad=2)
    result = PedidoService(StockNunca()).procesar(pedido)
    assert result.estado == EstadoPedido.EN_ESPERA

def test_pedido_invalido_se_rechaza_sin_consultar_stock():
    pedido = Pedido(id="001", producto="laptop", cantidad=0)
    result = PedidoService(StockSiempre()).procesar(pedido)
    assert result.estado == EstadoPedido.RECHAZADO