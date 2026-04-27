# Adaptador secundario — implementa el puerto
from ports.stock_repo import StockRepository


class InMemoryStockRepository(StockRepository):
    """
    Adaptador secundario — implementación en memoria.
    Simula un repositorio de stock para desarrollo y tests.
    En Azure real se sustituiría por CosmosDB, SQL, o una API.
    """

    def __init__(self):
        self._stock = {
            "laptop": 10,
            "teclado": 5,
            "monitor": 0,   # Sin stock — para probar el flujo en_espera
        }

    def tiene_stock(self, producto: str, cantidad: int) -> bool:
        disponible = self._stock.get(producto, 0)
        return disponible >= cantidad