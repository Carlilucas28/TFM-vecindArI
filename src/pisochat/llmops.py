"""LLMOps: trazas de cada llamada al modelo de lenguaje (tokens, latencia, coste, herramienta).

Cada llamada a Claude se guarda como una línea JSON en `logs/llm_trazas.jsonl` y en
memoria para mostrar métricas en la app. Así se puede responder con datos a preguntas
como «¿cuánto cuesta cada consulta?», «¿cuánto tarda?» o «¿cuántas veces falla y se cae
al modo reglas?».

Precios en USD por millón de tokens (entrada, salida), tarifa estándar de la Claude
Platform consultada el 01/12/2026 en https://platform.claude.com/docs/en/about-claude/pricing
(Haiku 5.5: precio para prompts de hasta 100.000 tokens). Revísalos si cambian.
"""
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Optional

PRECIOS_USD_MTOK: dict[str, tuple[float, float]] = {
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
}
LOG_PATH = Path(__file__).resolve().parents[2] / "logs" / "llm_trazas.jsonl"


def coste_usd(modelo: str, tokens_entrada: int, tokens_salida: int) -> Optional[float]:
    precios = PRECIOS_USD_MTOK.get(modelo)
    if precios is None:
        return None
    return (tokens_entrada * precios[0] + tokens_salida * precios[1]) / 1_000_000


@dataclass
class Traza:
    ts: str
    modelo: str
    latencia_ms: float
    tokens_entrada: int = 0
    tokens_salida: int = 0
    coste_usd: Optional[float] = None
    herramienta: Optional[str] = None
    ok: bool = True
    error: Optional[str] = None
    mensaje_chars: int = 0  # longitud del mensaje; el texto no se guarda (privacidad)


@dataclass
class Trazador:
    path: Optional[Path] = LOG_PATH
    trazas: list[Traza] = field(default_factory=list)

    def registrar(self, t: Traza) -> None:
        self.trazas.append(t)
        if self.path is not None:
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(asdict(t), ensure_ascii=False) + "\n")
            except OSError:
                pass  # el registro nunca debe romper la aplicación

    def resumen(self) -> dict:
        ok = [t for t in self.trazas if t.ok]
        n = len(self.trazas)
        lat = sorted(t.latencia_ms for t in ok)
        costes = [t.coste_usd for t in ok if t.coste_usd is not None]
        return {
            "llamadas": n,
            "errores": n - len(ok),
            "latencia_media_ms": sum(lat) / len(lat) if lat else None,
            "latencia_p95_ms": lat[min(len(lat) - 1, int(0.95 * len(lat)))] if lat else None,
            "tokens_entrada": sum(t.tokens_entrada for t in ok),
            "tokens_salida": sum(t.tokens_salida for t in ok),
            "coste_total_usd": sum(costes) if costes else None,
            "coste_medio_usd": sum(costes) / len(costes) if costes else None,
        }


class Cronometro:
    def __enter__(self):
        self.t0 = time.perf_counter()
        return self

    def __exit__(self, *exc):
        self.ms = (time.perf_counter() - self.t0) * 1000


def ahora() -> str:
    return datetime.now().isoformat(timespec="seconds")
