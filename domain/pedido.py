from dataclasses import dataclass
from enum import Enum


class EstadoPedido(Enum):
    PENDIENTE = "pendiente"
    CONFIRMADO = "confirmado"
    EN_ESPERA = "en_espera"
    RECHAZADO = "rechazado"


@dataclass
class Pedido:
    id: str
    producto: str
    cantidad: int
    estado: EstadoPedido = EstadoPedido.PENDIENTE

    def es_valido(self) -> bool:
        return (
            bool(self.id) and
            bool(self.producto) and
            self.cantidad > 0
        )

    def confirmar(self) -> None:
        self.estado = EstadoPedido.CONFIRMADO

    def poner_en_espera(self) -> None:
        self.estado = EstadoPedido.EN_ESPERA

    def rechazar(self) -> None:
        self.estado = EstadoPedido.RECHAZADO