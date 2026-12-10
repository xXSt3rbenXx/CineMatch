import threading
import time


# Circuit Breaker riutilizzabile: dopo troppi errori di fila smette di chiamare
# un servizio esterno per un po', poi fa passare una sola chiamata di prova (half-open)
class CircuitBreaker:
    def __init__(self, failure_limit: int = 3, cooldown_seconds: float = 30, clock=time.monotonic):
        self.failure_limit = failure_limit        # errori di fila prima di aprire il circuito
        self.cooldown_seconds = cooldown_seconds  # attesa prima del tentativo di prova
        self.clock = clock                        # orologio: nei test lo sostituiamo con uno finto
        self.failures = 0                         # errori di fila finora
        self.opened_at = None                     # momento in cui si è aperto (None = chiuso)
        self.probe_started_at = None              # momento in cui è partita la prova (None = nessuna in corso)
        self.lock = threading.Lock()              # le richieste arrivano in parallelo: un solo controllo alla volta

    # "closed" = tutto normale, "open" = non si chiama, "half_open" = attesa finita, si fa una prova
    @property
    def state(self) -> str:
        if self.opened_at is None:
            return "closed"
        if self.clock() - self.opened_at >= self.cooldown_seconds:
            return "half_open"
        return "open"

    # In half-open passa solo la prima richiesta, le altre ricevono subito il placeholder.
    # Se la prova resta senza esito per un intero cooldown, se ne concede un'altra
    def allow_request(self) -> bool:
        with self.lock:
            state = self.state
            if state == "closed":
                return True
            if state == "open":
                return False
            now = self.clock()
            if self.probe_started_at is None or now - self.probe_started_at >= self.cooldown_seconds:
                self.probe_started_at = now
                return True
            return False

    def record_success(self):
        with self.lock:
            self.failures = 0
            self.opened_at = None
            self.probe_started_at = None

    # Chiamata fallita: al limite il circuito si apre; in half-open basta un errore per riaprirlo
    def record_failure(self):
        with self.lock:
            self.failures += 1
            self.probe_started_at = None
            if self.failures >= self.failure_limit:
                self.opened_at = self.clock()
