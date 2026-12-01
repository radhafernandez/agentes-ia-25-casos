"""Evaluación del caso 23.

Métricas y umbrales:
  citas        la verificación acepta las citas literales del hablante correcto y rechaza paráfrasis, atribuciones
               falsas, cortes y cifras cambiadas                                                         100 %
  hablantes    la correspondencia etiqueta -> nombre solo se acepta con evidencia literal y del hablante    100 %
  articulo     el artículo pasa todos los controles (fuentes, cifras, atribución, citas, fidelidad) tras
               uno o dos intentos y tiene al menos el mínimo de citas verificadas                         100 %

  python evals/run_eval.py --mode replay
  python evals/run_eval.py --mode live --golden evals/golden_set.jsonl --data-root <carpeta con video/>
Golden set real (fase 1): 10 videos con su transcripción revisada, 40 citas etiquetadas (literal, paráfrasis,
atribución) y la calificación de legibilidad del editor de 1 a 5 (meta: 4 o más), que se registra aparte.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from functools import cache, lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from agentkit.config import get_settings  # noqa: E402
from agentkit.evals import gate, load_jsonl, run_suite  # noqa: E402
from agentkit.providers import get_provider  # noqa: E402
from agentkit.storage import LocalStore  # noqa: E402


def make_runner(mode: str, data_root: Path):
    import yaml

    from video_agent import app, article, chapters, quotes, speakers, transcripts

    @cache
    def ctx(vid: str = "ep48"):
        tmp = Path(tempfile.mkdtemp())
        shutil.copytree(data_root, tmp, dirs_exist_ok=True)
        store = LocalStore(tmp)
        meta = json.loads(store.get(f"video/inbox/{vid}.json"))
        cfg = yaml.safe_load(store.get("video/config/settings.yaml"))
        raw = json.loads(store.get(f"video/raw/aws/{vid}.json"))
        terms = [*meta.get("vocabulary", []), *(s["name"] for s in meta["speakers"])]
        t = transcripts.from_aws(raw, vid, meta.get("language", "es-US"), terms)
        return store, meta, cfg, t

    @lru_cache(maxsize=1)
    def llm():
        if mode == "replay":
            from tests.conftest import make_llm

            return make_llm()
        return get_provider()

    def run(inp: dict):
        store, meta, cfg, t = ctx()
        people = {p["name"]: p for p in meta["speakers"]}
        names = [p["name"] for p in meta["speakers"]]
        if "guess" in inp:
            mapping, _ = speakers.verify([inp["guess"]], t, names)
            return {"accepted": bool(mapping)}
        if "quote" in inp:
            mapping = meta.get("speaker_map") or {"spk_0": names[0], "spk_1": names[1], "spk_2": names[2]}
            ok, issues = quotes.check([{**inp["quote"], "segment": 0, "after_section": 0}], t, mapping, people, cfg["article"])
            return {"verified": bool(ok), "issues": issues}
        s = get_settings()
        mapping, _, _ = speakers.resolve(t, meta, llm(), s.fast_model_id)
        chs, _ = chapters.generate(t, {lab: speakers.display(lab, mapping) for lab in {x.speaker for x in t.segments}}, cfg["chapters"], llm(), s.fast_model_id)
        res = article.write(t, meta, mapping, people, chs, cfg, app._catalog(store), llm(), s.model_id, s.fast_model_id)
        return {"issues": res["issues"], "quotes": len(res["article"]["quotes"])}

    return run


def _quotes(e, a):
    if "verified" not in e:
        return None
    return float(a["verified"] == e["verified"] and (e["verified"] or any(e.get("reason", "") in i for i in a["issues"])))


def _speakers(e, a):
    return None if "accepted" not in e else float(a["accepted"] == e["accepted"])


def _article(e, a):
    return None if "publishable" not in e else float((not a["issues"]) == e["publishable"] and a["quotes"] >= e["min_quotes"])


SCORERS = {"citas": _quotes, "hablantes": _speakers, "articulo": _article}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--golden", default=str(ROOT / "evals" / "golden_set.sample.jsonl"))
    ap.add_argument("--mode", choices=["replay", "live"], default="replay")
    ap.add_argument("--data-root", default=str(ROOT / "sample_data"))
    args = ap.parse_args()
    gate(run_suite(load_jsonl(args.golden), make_runner(args.mode, Path(args.data_root)), SCORERS,
                   {"citas": 1.0, "hablantes": 1.0, "articulo": 1.0}))
