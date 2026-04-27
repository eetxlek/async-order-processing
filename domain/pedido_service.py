# Servicio — qué se hace con un pedido
import logging
from domain.pedido import Pedido, EstadoPedido
from ports.stock_repo import StockRepository


class PedidoService:
    """
    Lógica de negocio pura.
    No sabe nada de RabbitMQ, Azure, ni ninguna infraestructura.
    Recibe el repositorio de stock por inyección de dependencias (puerto).
    """

    def __init__(self, stock_repository: StockRepository):
        self.stock_repository = stock_repository

    def procesar(self, pedido: Pedido) -> Pedido:
        logging.info(f"Procesando pedido {pedido.id}")

        # Regla 1: validación estructural
        if not pedido.es_valido():
            logging.warning(f"Pedido inválido: {pedido.id}")
            pedido.rechazar()
            return pedido

        # Regla 2: comprobación de stock
        hay_stock = self.stock_repository.tiene_stock(
            pedido.producto,
            pedido.cantidad
        )

        if not hay_stock:
            logging.warning(f"Sin stock para {pedido.producto}, pedido en espera")
            pedido.poner_en_espera()
            return pedido

        # Regla 3: confirmar
        pedido.confirmar()
        logging.info(f"Pedido confirmado: {pedido.id}")
        return pedido