"""Evalúa el asistente: extracción de filtros, elección de herramienta, latencia y coste.

    python eval/run_eval.py --extractor rules
    python eval/run_eval.py --extractor claude [--model claude-sonnet-5-5]   # con ANTHROPIC_API_KEY
    python eval/run_eval.py --extractor rules --min-exact 0.8                 # umbral (lo usa la CI)

Dos conjuntos:
  queries.jsonl  {"q", "prev", "expected"}: filtros que deberían quedar tras el mensaje.
                 Se compara el ESTADO resultante, no el JSON crudo, así que formas
                 equivalentes de decir lo mismo puntúan igual.
  routing.jsonl  {"q", "accion"}: herramienta que debería elegir (buscar, estimar_precio,
                 estadisticas_zona).

Métricas: exact match y acierto por campo (filtros), acierto de enrutado, y con Claude
latencia media/p95, tokens y coste por consulta. Cada ejecución se registra en MLflow
(experimento «evaluacion_asistente») si está instalado.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("MLFLOW_DISABLE_AGENT_HINT", "1")

from pisochat.extractor import ClaudeExtractor, RuleBasedExtractor  # noqa: E402
from pisochat.llmops import Trazador  # noqa: E402
from pisochat.schema import SearchFilters, apply_update  # noqa: E402

DEFAULT = SearchFilters().model_dump()


def non_default(f: SearchFilters) -> dict:
    return {k: (sorted(v) if isinstance(v, list) else v)
            for k, v in f.model_dump().items() if v != DEFAULT[k]}


def cargar(nombre: str) -> list[dict]:
    return [json.loads(l) for l in open(ROOT / "eval" / nombre, encoding="utf-8") if l.strip()]


def evaluar_filtros(ext, rows):
    exact = hits = total = 0
    fails, por_campo, por_campo_ok = [], Counter(), Counter()
    for r in rows:
        prev = SearchFilters(**r["prev"])
        try:
            res = ext.extract(r["q"], prev)
            got = (non_default(apply_update(prev, res.update)) if res.accion == "buscar"
                   else {"__accion__": res.accion})
        except Exception as e:  # un fallo de la API cuenta como error de la consulta
            got = {"__error__": f"{type(e).__name__}: {e}"}
        exp = non_default(SearchFilters(**r["expected"]))
        ok_all = True
        for k in set(exp) | set(got):
            hit = exp.get(k) == got.get(k)
            total, hits = total + 1, hits + hit
            por_campo[k] += 1
            por_campo_ok[k] += hit
            ok_all &= hit
        exact += ok_all
        if not ok_all:
            fails.append({"q": r["q"], "esperado": exp, "obtenido": got})
    return exact, hits, total, fails, por_campo, por_campo_ok


def evaluar_enrutado(ext, rows):
    ok, fails = 0, []
    for r in rows:
        try:
            got = ext.extract(r["q"], SearchFilters()).accion
        except Exception as e:
            got = f"error: {type(e).__name__}"
        ok += got == r["accion"]
        if got != r["accion"]:
            fails.append({"q": r["q"], "esperado": r["accion"], "obtenido": got})
    return ok, fails


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--extractor", choices=["rules", "claude"], default="rules")
    ap.add_argument("--model")
    ap.add_argument("--min-exact", type=float, help="falla (exit 1) si el exact match es menor")
    ap.add_argument("--no-mlflow", action="store_true")
    a = ap.parse_args()

    trazador = Trazador(path=None)
    if a.extractor == "claude":
        if not os.getenv("ANTHROPIC_API_KEY"):
            sys.exit("Falta ANTHROPIC_API_KEY para evaluar el extractor Claude.")
        ext = ClaudeExtractor(model=a.model, trazador=trazador)
        nombre = f"claude:{ext.model}"
    else:
        ext, nombre = RuleBasedExtractor(), "reglas"

    q, rt = cargar("queries.jsonl"), cargar("routing.jsonl")
    exact, hits, total, fails, por_campo, por_campo_ok = evaluar_filtros(ext, q)
    r_ok, r_fails = evaluar_enrutado(ext, rt)

    met = {"exact_match": exact / len(q), "field_accuracy": hits / total,
           "routing_accuracy": r_ok / len(rt)}
    print(f"Extractor: {nombre}")
    print(f"  Filtros   · exact match {exact}/{len(q)} = {met['exact_match']:.0%} · "
          f"acierto por campo {hits}/{total} = {met['field_accuracy']:.0%}")
    print(f"  Enrutado  · {r_ok}/{len(rt)} = {met['routing_accuracy']:.0%}")
    if trazador.trazas:
        s = trazador.resumen()
        met |= {"latencia_media_ms": s["latencia_media_ms"], "latencia_p95_ms": s["latencia_p95_ms"],
                "tokens_entrada_medios": s["tokens_entrada"] / len(trazador.trazas),
                "tokens_salida_medios": s["tokens_salida"] / len(trazador.trazas),
                "errores_api": s["errores"]}
        if s["coste_medio_usd"] is not None:
            met["coste_usd_por_1000_consultas"] = s["coste_medio_usd"] * 1000
        print(f"  LLMOps    · latencia media {s['latencia_media_ms']:.0f} ms (p95 "
              f"{s['latencia_p95_ms']:.0f} ms) · tokens medios {met['tokens_entrada_medios']:.0f} "
              f"entrada / {met['tokens_salida_medios']:.0f} salida"
              + (f" · {met['coste_usd_por_1000_consultas']:.3f} $ por 1.000 consultas"
                 if "coste_usd_por_1000_consultas" in met else ""))
    print("  Por campo: " + ", ".join(f"{k} {por_campo_ok[k]}/{por_campo[k]}" for k in sorted(por_campo)))
    if fails or r_fails:
        print("\nFallos:")
        for f in fails + r_fails:
            print(f"  - {f['q']}\n      esperado: {f['esperado']}\n      obtenido: {f['obtenido']}")

    out = ROOT / "eval" / f"results_{nombre.replace(':', '_')}.json"
    out.write_text(json.dumps({"metricas": met, "fallos_filtros": fails, "fallos_enrutado": r_fails},
                              ensure_ascii=False, indent=2), encoding="utf-8")

    if not a.no_mlflow:
        try:
            import mlflow
            mlflow.set_tracking_uri(f"sqlite:///{ROOT / 'mlflow.db'}")
            mlflow.set_experiment("evaluacion_asistente")
            with mlflow.start_run(run_name=nombre):
                mlflow.log_params({"extractor": a.extractor, "modelo": getattr(ext, "model", "-"),
                                   "n_consultas_filtros": len(q), "n_consultas_enrutado": len(rt)})
                mlflow.log_metrics({k: v for k, v in met.items() if v is not None})
                mlflow.log_artifact(str(out))
        except ImportError:
            pass

    if a.min_exact is not None and met["exact_match"] < a.min_exact:
        sys.exit(f"Exact match {met['exact_match']:.0%} por debajo del umbral {a.min_exact:.0%}")


if __name__ == "__main__":
    main()
