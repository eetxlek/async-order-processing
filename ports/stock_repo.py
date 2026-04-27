from abc import ABC, abstractmethod

# Contrato necesario para consultar el stock, sin esto el service no se puede aislar de la infra
class StockRepository(ABC):
    """
    Puerto secundario.
    Define el contrato que necesita el dominio para consultar stock.
    No sabe si la implementación es una BBDD, una API o un mock.
    """

    @abstractmethod
    def tiene_stock(self, producto: str, cantidad: int) -> bool:
        pass